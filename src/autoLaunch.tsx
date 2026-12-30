import { callable } from '@decky/api';
import { DialogButton, Focusable } from '@decky/ui';
import { ReactNode, useEffect, useRef, useState } from 'react';
import { backendText, t } from './i18n';
import { ANSWERS, AutoRow, Covering, pendingAttempt, uncoveredGames } from './autoMatch';
import { blocker, Seat } from './session';
import { takeNavFocus } from './steamPageNav';
import { SECONDARY } from './fold';
import type { ImageValues } from './imageChoice';

export type AutoCandidate = { id: string; label: string; level: string; confidence: number; when: string; reasons: string[];
  use_goldberg: boolean; steam_api_paths: string[]; steam_api_variant: string; eos: boolean; photon: boolean };
export type AutoAttempt = { row: AutoRow; candidate: string; label: string; created: number };
type Detected = { ok: boolean; error?: string; level: string; reasons: string[]; candidates: AutoCandidate[]; notices?: string[] };
type Answer = { ok: boolean; error?: string; verdict?: string; reason?: string; saved?: string; next?: AutoCandidate | null; row?: AutoRow };
export type Prepared = { ok: boolean; error?: string; exe: string; start_dir: string; launch_options: string; players: number; game: string; guest?: boolean; notices?: string[] };

const detect = callable<[AutoRow], Detected>('auto_detect');
const prepareAuto = callable<[AutoRow, string, Seat[], string, number, number, ImageValues], Prepared>('prepare_auto_session');
const answerSession = callable<[string], Answer>('auto_session_result');

type Props = {
  games: Covering[]; seats: Seat[]; layout: string; image: ImageValues; blocked: boolean; attempt: AutoAttempt | null; sessionEnded: boolean;
  screen: () => [number, number]; launch: (prepare: () => Promise<Prepared>) => Promise<Prepared>;
  ready: (candidate: AutoCandidate) => boolean; emulator: (candidate: AutoCandidate) => ReactNode; onSaved: (id: string) => Promise<unknown>;
};

/** « Jouer à deux avec un autre jeu »: a GameDeck game without a game profile, its detected settings, and the players' answer after the session. */
export function AutoLaunch(props: Props) {
  const [rows, setRows] = useState<AutoRow[] | null>(null);
  const [row, setRow] = useState<AutoRow | null>(null);
  const [found, setFound] = useState<Detected | null>(null);
  const [candidate, setCandidate] = useState<AutoCandidate | null>(null);
  const [answered, setAnswered] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const root = useRef<HTMLDivElement>(null);
  const restoreFocus = useRef(false);
  const inFlight = useRef(false);
  const pending = pendingAttempt(props.attempt, props.sessionEnded, answered);
  const launchState = useRef({ ...props, pending });
  launchState.current = { ...props, pending };
  const canStart = (chosen: AutoCandidate) => {
    const current = launchState.current;
    return current.seats.length === 2 && !current.blocked && !current.pending && current.ready(chosen);
  };
  useEffect(() => {
    if (busy || !restoreFocus.current) return;
    restoreFocus.current = false;
    const timer = setTimeout(() => {
      const element = root.current?.querySelector<HTMLElement>(
        '.splitdeck-emulator-install:not(.Disabled):not([disabled]), .splitdeck-auto-start:not(.Disabled):not([disabled])')
        || root.current?.querySelector<HTMLElement>('.splitdeck-auto-list');
      if (element && !takeNavFocus(element)) element.focus();
    }, 100);
    return () => clearTimeout(timer);
  }, [busy]);
  const run = async (action: () => Promise<void>) => {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true); setMessage('');
    try { await action(); } catch (error: any) { setMessage('✕ ' + t(String(error?.message || error))); }
    finally { inFlight.current = false; setBusy(false); }
  };
  const list = () => run(async () => {
    const library = await (window as any).DeckyBackend.call('loader/call_plugin_method', 'GameDeck', 'get_library');
    const games = uncoveredGames(props.games, library);
    setRows(games); setRow(null); setCandidate(null);
    if (!games.length) setMessage(t('Tous les jeux Windows installés ont déjà un profil de jeu.'));
  });
  const start = async (target: AutoRow, chosen: AutoCandidate) => {
    if (!canStart(chosen)) return;
    const { screen, seats, layout, launch, image } = launchState.current;
    setMessage(t('Préparation…'));
    const [width, height] = screen();
    const prepared = await launch(() => prepareAuto(target, chosen.id, seats, layout, width, height, image));
    if (!prepared.ok) { setMessage('✕ ' + backendText(prepared.error)); return; }
    restoreFocus.current = false;
    setMessage(t('Lancé avec le réglage automatique : {label}.', { label: chosen.label }));
  };
  const choose = (next: AutoRow) => run(async () => {
    restoreFocus.current = true;
    setRow(next); setFound(null); setCandidate(null);
    setMessage(t('Analyse du jeu…'));
    const result = await detect(next);
    setMessage('');
    const first = result.candidates[0] || null;
    setFound(result); setCandidate(first);
    if (!result.ok) { setMessage('✕ ' + backendText(result.error)); return; }
    // 12/12/2026: an installation notice (demonstration build) is read before the session: no automatic start.
    if (result.notices?.length) { setMessage('⚠ ' + result.notices.map((notice) => backendText(notice)).join(' ')); return; }
    if (first) await start(next, first);
  });
  const reply = (answer: string) => run(async () => {
    const result = await answerSession(answer);
    if (!result.ok) { setMessage('✕ ' + backendText(result.error)); return; }
    setAnswered(pending?.created || 0);
    if (result.verdict === 'environment') {
      setRow(null); setCandidate(null);
      restoreFocus.current = true;
      setMessage(backendText(result.reason));
      return;
    }
    if (result.saved || result.verdict === 'abandon') {
      setRow(null); setCandidate(null);
      if (result.saved) setMessage(t('Réglage gardé : le jeu figure maintenant dans la liste.'));
      await props.onSaved(result.saved || '');
      return;
    }
    if (result.row) setRow(result.row);
    setCandidate(result.next || null);
    restoreFocus.current = Boolean(result.next);
    // 19/12/2026: a failure that ends the chain says why (an edition refused by the game's service, a store build…).
    const why = !result.next && result.verdict === 'echec' && result.reason ? backendText(result.reason) + ' · ' : '';
    setMessage(result.next ? t('Variante suivante : {label}.', { label: result.next.label })
      : why + t('Aucune autre variante : ce jeu demande un profil de jeu écrit à la main.'));
  });
  const target = row || pending?.row || null;
  const reasons = candidate ? [...(found?.reasons || []).slice(0, 3), ...candidate.reasons.slice(0, 3)] : [];
  return <div ref={root}><Focusable flow-children="column" style={{ marginTop: 8, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 6 }}>
    {pending && <div style={{ marginBottom: 10 }}>
      <p>{t('Essai automatique de {game} ({label}) : avez-vous joué ensemble ?', { game: pending.row.title, label: pending.label })}</p>
      <Focusable style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }} flow-children="row">
        {ANSWERS.map(([key, text]) => <DialogButton key={key} className="splitdeck-secondary" disabled={busy} style={SECONDARY} onClick={() => void reply(key)}>{t(text)}</DialogButton>)}
        <DialogButton className="splitdeck-secondary" disabled={busy} style={SECONDARY} onClick={() => void reply('abandon')}>{t('Abandonner')}</DialogButton>
      </Focusable>
    </div>}
    <DialogButton className="splitdeck-auto-list splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={() => void list()}>{t('Jouer à deux avec un autre jeu')}</DialogButton>
    {rows && !row && rows.map((item) => <DialogButton key={item.executable} className="splitdeck-row" disabled={busy} style={{ ...SECONDARY, minWidth: 360 }} onClick={() => void choose(item)}>
      {t('Lancer {game} à deux', { game: item.title })}
    </DialogButton>)}
    {target && candidate && <div style={{ marginTop: 8 }}>
      <p style={{ margin: '0 0 4px' }}>{target.title} · {candidate.label} · {t('confiance {level}', { level: t(candidate.level) })}</p>
      {reasons.map((reason) => <p key={reason} style={{ fontSize: 16, opacity: .8, margin: 0 }}>{reason}</p>)}
      {candidate.use_goldberg && props.emulator(candidate)}
      {blocker(props.seats) === 'missing' && <p>{t('Une manette par joueur : il en manque {n}.',
        { n: props.seats.filter((seat) => !seat.controller).length })}</p>}
      <DialogButton className="splitdeck-auto-start splitdeck-secondary" disabled={busy || !canStart(candidate)} style={{ ...SECONDARY, marginTop: 8 }} onClick={() => void run(() => start(target, candidate))}>
        {t('Lancer à deux')}</DialogButton>
    </div>}
    {!!message && <p role="status">{message}</p>}
  </Focusable></div>;
}

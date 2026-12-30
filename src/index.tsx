import { callable, definePlugin, routerHook, toaster } from '@decky/api';
import { ButtonItem, DialogButton, Focusable, Navigation, PanelSection, PanelSectionRow, staticClasses } from '@decky/ui';
import * as ui from '@decky/ui';
import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import { FaUsers } from 'react-icons/fa';
import { backendText, language, t } from './i18n';
import { displayGameName, endedWhen, endIsStale, gameFacts, initialGame, initialLayout, orderGames, splitName, textEntryHelp, variantLabel } from './gameList';
import { takeNavFocus } from './steamPageNav';
import { Settings } from './updates';
import { Fold, SECONDARY } from './fold';
import { Installations } from './installations';
import { ImageChoice } from './image';
import type { ImageValues } from './imageChoice';
import { gameDeckLocations, type GameDeckLocation } from './installationsMatch';
import { AutoAttempt, AutoLaunch, Prepared } from './autoLaunch';
import { steamRuntimeReady } from './emulator';
import { applySteamPagePatch, takePendingGame } from './steamPage';
import { ensureShortcutArtwork } from './shortcutArtwork';
import { findOwnShortcut, findShortcutByName, isOwnShortcutName, migratedName, shortcutName } from './shortcut';
import { assignPressed, autoSeats, blocker, canStopSession, Controller, cycleController, endedInstances, logLines, padFamily, PREVIEW, reconcileSeats, Seat, Session } from './session';
import { clearStaleTrialMark, notifyWith, type NovaLevel } from './notify';
import { watchGameActivity } from './gameActivity';
import { Activity, JOIN_PROGRESS, JOIN_RESULT, joinProgress, joinResult, LanInfo, PRESENCE_REQUEST, PRESENCE_UPDATE, presenceDetail, presenceKey,
  readJoinRequest, SPLITDECK_JOIN } from './presence';

const ROUTE = '/splitdeck';
/** Decky's own hook when the loader has it; an older loader keeps the panel's rounds as before. */
const useQuickAccessVisible: () => boolean = typeof (ui as any).useQuickAccessVisible === 'function' ? (ui as any).useQuickAccessVisible : () => true;
const SHORTCUT_KEY = 'splitdeck.shortcut';
const LAST_GAME_KEY = 'splitdeck.lastGame';

function lastGame(): string { try { return localStorage.getItem(LAST_GAME_KEY) || ''; } catch { return ''; } }
function rememberGame(id: string) { try { localStorage.setItem(LAST_GAME_KEY, id); } catch { /* this session only */ } }

/** « La session le 4 décembre à 21:17 s’est arrêtée… »: an ended session always says when, so an old one is not read as
 *  the state of the moment. */
function endedNotes(session: Session): string[] {
  if (session.state !== 'ended') return [];
  const when = session.updated ? endedWhen(session.updated, Date.now() / 1000, language()) : '';
  const out: string[] = [];
  if (session.code) out.push(t('La session {when} s’est arrêtée en erreur (code {code}). Consulter le journal de session.', { when, code: session.code }).replace('  ', ' '));
  if (session.end_reason === 'out_of_memory') out.push(t('La session {when} a été arrêtée par le système faute de mémoire. Réduire la qualité ou fermer d’autres applications avant de relancer.', { when }).replace('  ', ' '));
  if (session.end_reason === 'runner_disappeared') out.push(t('La session {when} s’est interrompue sans résultat de sortie. Consulter le journal de session.', { when }).replace('  ', ' '));
  return out;
}

type Game = { id: string; name: string; info?: string; installed: boolean; error?: string; min_players?: number; max_players?: number; native_split?: boolean; proton_tool?: string; proton_missing?: boolean; notes?: string; windows?: boolean; joinable?: boolean;
  use_goldberg?: boolean; steam_api_paths?: string[]; steam_api_variant?: string; steam_appid?: number; exec?: string; game_root?: string; installation_bound?: boolean; installation_error?: string; installation_detected?: boolean; java_missing?: boolean; ready_for_two?: boolean;
  tried_for_two?: boolean; needs_mouse?: boolean; edition_error?: string; linux_edition?: string; text_entry?: boolean };
type Emulator = { installed: boolean; regular_api_ready?: boolean; experimental_api_ready?: boolean; release: string; download_bytes: number; needs_7z: boolean; license: string; upstream: string;
  progress: { state: string; done: number; total: number; error: string } };
type State = { ok: boolean; version: string; missing: string[]; proton: string; games: Game[]; controllers: Controller[]; session: Session; steam_emulator: Emulator; installation_error?: string;
  text_entry_available?: boolean;
  auto_attempt?: AutoAttempt | null };
type SessionStatus = Session & { auto_attempt?: AutoAttempt | null };

const getState = callable<[GameDeckLocation[]], State>('get_state');
const layoutsFor = callable<[number, string, number, number], { id: string; label: string; preferred?: boolean }[]>('layouts_for');
const identifyController = callable<[number], { ok: boolean; controller: Controller | null; cancelled?: boolean }>('identify_controller');
const cancelIdentify = callable<[], { ok: boolean }>('cancel_identify');
const prepareSession = callable<[string, Seat[], string, number, number, GameDeckLocation[], ImageValues], Prepared>('prepare_session');
const sessionStatus = callable<[], SessionStatus>('session_status');
const stopSession = callable<[], { ok: boolean; stopped?: boolean; error?: string }>('stop_session');
const sessionLog = callable<[number], string>('session_log');
const getDeckLinkActivity = callable<[], Activity>('get_decklink_activity');
// The players' picture choice (image_choice) is left out: the backend takes the one stored for the joined game.
const prepareJoin = callable<[LanInfo, Seat[], number, number, ImageValues?], Prepared>('prepare_join');
const listControllers = callable<[], Controller[]>('list_controllers');
const rumbleController = callable<[string], { ok: boolean; error?: string }>('rumble_controller');
const emulatorStatus = callable<[], Emulator>('steam_emulator_status');
const installEmulator = callable<[], { ok: boolean; error?: string }>('install_steam_emulator');

/** Steam emulator per player (gbe_fork): installed on the player's request, its download told as it goes. */
function EmulatorSection({ state, onDone, game }: { state: Emulator; onDone: () => void; game: Game }) {
  const [busy, setBusy] = useState(false);
  const [line, setLine] = useState('');
  if (steamRuntimeReady(state, game)) return null;
  const install = async () => {
    setBusy(true); setLine(t('Téléchargement…'));
    const timer = setInterval(() => void emulatorStatus().then((value) => {
      const { done, total, state: step } = value.progress;
      setLine(step === 'extracting' ? t('Extraction…') : t('Téléchargement… {a} / {b} Mo', { a: Math.round(done / 1048576), b: Math.round(total / 1048576) }));
    }), 1000);
    try {
      const result = await installEmulator();
      setLine(result.ok ? t('Émulateur Steam installé') : '✕ ' + backendText(result.error));
      if (result.ok) onDone();
    } finally { clearInterval(timer); setBusy(false); }
  };
  return <div style={{ margin: '8px 0 0' }}>
    <p style={{ fontSize: 16, opacity: .85, margin: '0 0 6px' }}>{t('Ce jeu ne se joue ensemble que par Steam : chaque joueur reçoit un Steam émulé, logiciel libre téléchargé depuis son dépôt officiel ({n} Mo).', { n: Math.round(state.download_bytes / 1048576) })}</p>
    {state.needs_7z && <p style={{ color: '#ffd28a', margin: '0 0 6px' }}>{t('7z est nécessaire sur la console pour l’installer.')}</p>}
    <DialogButton className="splitdeck-emulator-install splitdeck-secondary" style={SECONDARY} disabled={busy || state.needs_7z} onClick={() => void install()}>
      {t(state.installed ? 'Compléter l’installation de l’émulateur Steam' : 'Installer l’émulateur Steam')}</DialogButton>
    {!!line && <p style={{ margin: '6px 0 0' }}>{line}</p>}
  </div>;
}

/** Game Mode's screen, in pixels. Plugin code runs in a hidden 1×1 window; the main window is read
 *  from Steam's window store, else from the page's own window. */
function screenSize(view?: Window | null): [number, number] {
  const main = (window as any).SteamUIStore?.WindowStore?.GamepadUIMainWindowInstance?.m_BrowserWindow;
  const source: any = view && view.innerWidth > 1 ? view : main && main.innerWidth > 1 ? main : window;
  return [Math.round(source.innerWidth * (source.devicePixelRatio || 1)), Math.round(source.innerHeight * (source.devicePixelRatio || 1))];
}

function shortcutId(): number { return Number(localStorage.getItem(SHORTCUT_KEY) || 0) >>> 0; }
function shortcutRunning(): boolean {
  const id = shortcutId();
  try { return !!id && ((window as any).SteamUIStore?.RunningApps || []).some((app: any) => (Number(app?.appid) >>> 0) === id); }
  catch { return false; }
}
function personaName(): string {
  try { return String((window as any).friendStore?.m_FriendsUIFriendStore?.m_self?.m_persona?.m_strPlayerName || '').slice(0, 32); }
  catch { return ''; }
}

/** DeckLink: SplitDeck tells it what its session is (a friend at a distance sees the game, and joins its server when the
 *  game has one), and starts a session that joins a friend's server when DeckLink asks. */
function startDeckLinkBridge(): () => void {
  let last = '', stopped = false, joining = false;
  const announce = async (force = false) => {
    if (stopped) return;
    let activity: Activity;
    try { activity = await getDeckLinkActivity(); } catch { return; }
    const appid = shortcutId(), key = presenceKey(activity, appid);
    if (!force && key === last) return;
    last = key;
    const nonce = Math.random().toString(36).slice(2, 14);
    try { window.dispatchEvent(new CustomEvent(PRESENCE_UPDATE, { detail: presenceDetail(activity, activity.version || '', appid, Date.now(), nonce) })); } catch {}
  };
  const onRequest = () => { void announce(true); };
  const tell = (detail: Record<string, unknown>, name: string) => { try { window.dispatchEvent(new CustomEvent(name, { detail })); } catch {} };
  const onJoin = async (event: any) => {
    const request = readJoinRequest(event?.detail);
    if (!request) return;
    if (joining) { tell(joinResult(request.nonce, false, { error: t('Une jonction est déjà en cours') }), JOIN_RESULT); return; }
    joining = true;
    try {
      tell(joinProgress(request.nonce, 'starting', t('Préparation de la partie à deux…')), JOIN_PROGRESS);
      const prepared = await launchSession(async () => {
        const pads = await listControllers();
        const seats = autoSeats(1, pads, () => personaName() || t('Joueur {n}', { n: 1 }));
        const [width, height] = screenSize();
        return prepareJoin(request.lan, seats.filter((seat) => seat.controller), width, height);
      }, () => tell(joinProgress(request.nonce, 'session', t('Le jeu démarre…')), JOIN_PROGRESS));
      if (!prepared.ok) { tell(joinResult(request.nonce, false, { error: backendText(prepared.error) }), JOIN_RESULT); return; }
      tell(joinResult(request.nonce, true, { name: prepared.game, note: t('Jonction à la partie de votre ami') }), JOIN_RESULT);
      setTimeout(() => void announce(), 4000);
    } catch (error: any) {
      tell(joinResult(request.nonce, false, { error: String(error?.message || error).slice(0, 200) }), JOIN_RESULT);
    } finally { joining = false; }
  };
  window.addEventListener(PRESENCE_REQUEST, onRequest);
  window.addEventListener(SPLITDECK_JOIN, onJoin);
  // Every 5 s while the session runs (the server comes up a few seconds after the launch), and once at its end.
  let wasRunning = false;
  const timer = setInterval(() => {
    const running = shortcutRunning();
    if (running || wasRunning) void announce();
    wasRunning = running;
  }, 5000);
  void announce(true);
  return () => { stopped = true; clearInterval(timer); window.removeEventListener(PRESENCE_REQUEST, onRequest); window.removeEventListener(SPLITDECK_JOIN, onJoin); };
}

/** Stops the session like Steam stops a game (its reaper ends every process), then asks the backend as a fallback. */
async function stopAll() {
  const id = shortcutId();
  const apps = (window as any).SteamClient?.Apps;
  if (id && apps?.TerminateApp) {
    try { await Promise.resolve(apps.TerminateApp(((BigInt(id) << 32n) | 0x02000000n).toString(), false)); } catch {}
  }
  return stopSession();
}

/** One notification: ConsoleDeck's queue when it runs, else Steam's toaster; the sound follows the level. */
function notify(body: string, level: NovaLevel) {
  notifyWith({ source: 'SplitDeck', title: t('Jeu à deux'), body, level, key: 'splitdeck-session' }, (data) => toaster.toast(data));
}

/** « Session arrêtée » only once the stop is confirmed (the runner gone, Steam's shortcut closed); else
 *  the reason, for the view that asked. Empty when stopped. */
async function stopAndConfirm(): Promise<string> {
  let result: { ok: boolean; error?: string };
  try { result = await stopAll(); } catch (error: any) { return String(error?.message || error); }
  if (!result?.ok) return backendText(result?.error) || t('L’arrêt de la session n’a pas été confirmé.');
  for (let attempt = 0; attempt < 16; attempt++) {
    try { if (!canStopSession((await sessionStatus()).state, shortcutRunning())) { notify(t('Session arrêtée'), 'info'); return ''; } } catch { /* asked again */ }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  return t('L’arrêt de la session n’a pas été confirmé.');
}

/** The session's Steam shortcut (« Jeu à deux », shortcut.ts): Steam runs the session like a game, so Game Mode shows it
 *  and gives it the focus. Found by its App ID, else by its program and folder (a lost id must not add a second one). */
async function runShortcut(prepared: Prepared): Promise<number> {
  const apps = (window as any).SteamClient?.Apps;
  if (!apps?.AddShortcut || !apps?.RunGame) throw new Error('SteamClient.Apps indisponible');
  let id = Number(localStorage.getItem(SHORTCUT_KEY) || 0) >>> 0;
  const known = id && (window as any).appStore?.GetAppOverviewByAppID?.(id);
  if (!known) {
    try { id = findOwnShortcut(await Promise.resolve(apps.GetAllShortcuts?.()), prepared.exe, prepared.start_dir); } catch { id = 0; }
    if (!id) id = findShortcutByName((window as any).appStore?.allApps);
    if (!id) id = Number(await apps.AddShortcut(shortcutName(language()), `"${prepared.exe}"`, `"${prepared.start_dir}"`, '')) >>> 0;
    localStorage.setItem(SHORTCUT_KEY, String(id));
  }
  apps.SetShortcutName?.(id, shortcutName(language()));
  apps.SetShortcutExe?.(id, `"${prepared.exe}"`);
  apps.SetShortcutStartDir?.(id, `"${prepared.start_dir}"`);
  apps.SetShortcutLaunchOptions?.(id, prepared.launch_options);
  void ensureShortcutArtwork(apps, id);
  await new Promise((resolve) => setTimeout(resolve, 400));
  await Promise.resolve(apps.RunGame(((BigInt(id) << 32n) | 0x02000000n).toString(), '', -1, 100));
  return id;
}

// All three launch paths prepare the same session-plan.json and use the same Steam shortcut.
let launching = false;
async function launchSession(prepare: () => Promise<Prepared>, onReady?: () => void): Promise<Prepared> {
  if (launching || shortcutRunning()) throw new Error(t('Arrêter la session précédente avant de relancer.'));
  launching = true;
  try {
    const prepared = await prepare();
    if (prepared.ok) {
      onReady?.();
      await runShortcut(prepared);
    }
    return prepared;
  } finally { launching = false; }
}

/** One colour per player, the same on the controller row and in the layout diagram. */
const PLAYER_COLORS = ['#5aa9ff', '#ff9e64', '#c792ea', '#ffd54f'];
function PlayerDot({ index }: { index: number }) {
  return <span aria-hidden="true" style={{ display: 'inline-block', width: 14, height: 14, borderRadius: 7, flex: '0 0 14px',
    background: PLAYER_COLORS[index % PLAYER_COLORS.length] }} />;
}

function LayoutPreview({ layout }: { layout: string }) {
  return <div style={{ position: 'relative', width: 88, height: 52, border: '2px solid #5a6470', borderRadius: 4, background: '#161b21' }}>
    {(PREVIEW[layout] || []).map(([x, y, w, h], index) => { const color = PLAYER_COLORS[index % PLAYER_COLORS.length];
      return <div key={index} style={{ position: 'absolute', left: `${x * 100}%`, top: `${y * 100}%`, width: `${w * 100}%`, height: `${h * 100}%`,
        boxSizing: 'border-box', border: `2px solid ${color}`, background: `${color}33`, display: 'flex', alignItems: 'center', justifyContent: 'center',
        fontSize: 16, fontWeight: 700, color: '#f4f7fb' }}>{index + 1}</div>; })}
  </div>;
}

/** Console style: colours from --cx-* with a fallback, a double ring for the focus of chips and cards,
 *  a flat fill for list rows, the choice marked by an accent bar on its left and a light tint (no ✓ in the text, 19/12/2026), never like the focus. Scoped to this page. */
const PAGE_CSS = `.splitdeck-page .splitdeck-chip,.splitdeck-page .splitdeck-card,.splitdeck-page .splitdeck-secondary,.splitdeck-page .splitdeck-row{background:var(--cx-surface,#232c36)!important;color:var(--cx-text,#eaf2f5)!important;border-radius:8px!important}
.splitdeck-page .splitdeck-selected{background:rgba(116,239,209,.14)!important;background:color-mix(in srgb,var(--cx-accent,#74efd1) 14%,var(--cx-surface,#232c36))!important;box-shadow:inset 4px 0 0 var(--cx-accent,#74efd1)!important;font-weight:700!important}
.splitdeck-page .splitdeck-chip.gpfocus,.splitdeck-page .splitdeck-card.gpfocus,.splitdeck-page .splitdeck-secondary.gpfocus{box-shadow:0 0 0 2px var(--cx-ink,#0b1016),0 0 0 5px var(--cx-accent,#74efd1)!important}
.splitdeck-page .splitdeck-row.gpfocus{background:var(--cx-accent,#74efd1)!important;color:var(--cx-ink,#0b1016)!important;box-shadow:none!important}
.splitdeck-page .splitdeck-primary{background:var(--cx-accent,#74efd1)!important;color:var(--cx-ink,#0b1016)!important;font-size:20px!important;font-weight:700!important;border-radius:8px!important}
.splitdeck-page .splitdeck-primary.gpfocus{box-shadow:0 0 0 2px var(--cx-ink,#0b1016),0 0 0 5px #f4f7fb!important}
.splitdeck-page .splitdeck-primary:disabled,.splitdeck-page .splitdeck-primary.Disabled{opacity:.45}`;
const DIR_UP = 9;
const FIRST_ROW = '.splitdeck-top, .splitdeck-game, .splitdeck-show-all';

/** Up from the first row of the page stops there, the page back to its top (title shown), instead of reaching Steam's
 *  search field. */
function useTopRow(rootRef: RefObject<HTMLDivElement>, ready: boolean) {
  useEffect(() => {
    const root = rootRef.current, doc = root?.ownerDocument;
    if (!ready || !root || !doc) return;
    const firstRow = (element: Element | null): element is HTMLElement => {
      if (!element || !root.contains(element)) return false;
      const tops = Array.from(root.querySelectorAll(FIRST_ROW)).map((item) => item.getBoundingClientRect().top);
      return !!tops.length && element.getBoundingClientRect().top <= Math.min(...tops) + 4;
    };
    const toTop = () => { try { root.scrollTop = 0; root.scrollIntoView({ block: 'start' }); } catch { /* older client */ } };
    const onButton = (evt: any) => {
      if (Number(evt?.detail?.button ?? -1) !== DIR_UP) return;
      const origin = ((evt?.target as HTMLElement | null)?.closest?.(FIRST_ROW) || doc.querySelector('.gpfocus')?.closest(FIRST_ROW)) as HTMLElement | null;
      if (!firstRow(origin)) return;
      try { evt.preventDefault?.(); evt.stopPropagation?.(); evt.stopImmediatePropagation?.(); } catch {}
      // Steam may already have moved the focus while dispatching the press: it is taken back.
      setTimeout(() => { if (!root.contains(doc.querySelector('.gpfocus'))) takeNavFocus(origin); toTop(); }, 0);
    };
    const onFocus = (evt: FocusEvent) => { if (firstRow((evt.target as HTMLElement | null)?.closest?.(FIRST_ROW) || null)) toTop(); };
    doc.addEventListener('vgp_onbuttondown', onButton, true);
    root.addEventListener('focusin', onFocus);
    return () => { doc.removeEventListener('vgp_onbuttondown', onButton, true); root.removeEventListener('focusin', onFocus); };
  }, [ready]);
}

/** Notes written for whoever maintains the game profile (tools and versions): folded, out of the main screen. */
function TechDetails({ lines }: { lines: string[] }) {
  if (!lines.length) return null;
  return <Fold className="splitdeck-details" label={t('Détails techniques')} openLabel={t('Masquer les détails techniques')}>
    {() => lines.map((line) => <p key={line} style={{ fontSize: 16, opacity: .85, margin: 0, overflowWrap: 'anywhere' }}>{line}</p>)}
  </Fold>;
}

function StepTitle({ children }: { children: ReactNode }) {
  return <h2 style={{ fontSize: 20, fontWeight: 600, margin: '0 0 8px', opacity: .9 }}>{children}</h2>;
}

function Page() {
  const [state, setState] = useState<State | null>(null);
  const [game, chooseGame] = useState('');
  const [showAll, setShowAll] = useState(false);
  const [picking, setPicking] = useState(false);
  const setGame = (id: string) => { chooseGame(id); if (id) rememberGame(id); };
  const [count, setCount] = useState(2);
  const [layoutChoices, setLayoutChoices] = useState<{ count: number; rows: { id: string; label: string }[] }>({ count: 0, rows: [] });
  const layouts = layoutChoices.count === count ? layoutChoices.rows : [];
  const [layout, setLayout] = useState('2h');
  const [seats, setSeats] = useState<Seat[]>([]);
  const [waiting, setWaiting] = useState(-1);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  // « Image » (resolution and scaling): this game's choice and the general one, as ImageChoice reads them.
  const [image, setImage] = useState<{ game: ImageValues; general: ImageValues }>({ game: { resolution: '', scaling: '' }, general: { resolution: '', scaling: '' } });
  const rootRef = useRef<HTMLDivElement>(null);
  // Console style: no round of the page while a game runs (the session included); one when it ends.
  const [inGame, setInGame] = useState(false);
  useEffect(() => watchGameActivity(setInGame), []);

  const refresh = async () => {
    const next = await getState(await gameDeckLocations());
    setState(next);
    return next;
  };
  useEffect(() => { void refresh().then((next) => {
    // Opened from a game's Steam page (« Jouer à deux »): that game.
    const first = initialGame(next.games, takePendingGame(), lastGame());
    if (first) chooseGame(first);
  }).catch((error) => setMessage(String(error?.message || error))); }, []);
  useEffect(() => {
    if (inGame) return;
    let disposed = false;
    let timer: ReturnType<typeof setTimeout>;
    const update = async () => {
      try {
        const [{ auto_attempt, ...session }, controllers] = await Promise.all([sessionStatus(), listControllers()]);
        if (!disposed) setState((current) => current && (
          JSON.stringify(current.session) === JSON.stringify(session) && JSON.stringify(current.controllers) === JSON.stringify(controllers)
            && JSON.stringify(current.auto_attempt) === JSON.stringify(auto_attempt)
            ? current : { ...current, session, controllers, auto_attempt }));
      } catch { /* Keep the current selection during a transient backend failure. */ }
      finally { if (!disposed) timer = setTimeout(() => void update(), 2000); }
    };
    timer = setTimeout(() => void update(), 0);
    return () => { disposed = true; clearTimeout(timer); };
  }, [inGame]);
  // 30/12/2026: the layout with the larger picture for this game is selected (a fixed 960×600 used 45 % of the width top/bottom);
  // a layout the players chose for this number of players stays theirs.
  const pickedLayout = useRef<{ count: number; id: string }>({ count: 0, id: '' });
  const chooseLayout = (id: string) => { pickedLayout.current = { count, id }; setLayout(id); };
  useEffect(() => {
    let active = true;
    const [width, height] = screenSize(rootRef.current?.ownerDocument?.defaultView);
    void layoutsFor(count, game, width, height).then((rows) => {
      if (!active) return;
      setLayoutChoices({ count, rows });
      setLayout(initialLayout(rows, pickedLayout.current, count));
    });
    return () => { active = false; };
  }, [count, game]);
  const controllerSignature = JSON.stringify(state?.controllers || []);
  // 30/12/2026: also when the state arrives with no controller at all (« [] » before and after): the seats were never built,
  // the page showed no player and no « il en manque » line, and Lancer stayed enabled.
  useEffect(() => { if (state) setSeats((previous) => reconcileSeats(previous, count, state.controllers, (n) => t('Joueur {n}', { n }))); }, [count, controllerSignature, !!state]);

  const selected = state?.games.find((row) => row.id === game);
  const min = Math.max(2, selected?.min_players || 1);
  const max = selected?.max_players || 4;
  useEffect(() => { setCount((current) => Math.min(max, Math.max(min, current))); }, [min, max]);
  const validCount = count >= min && count <= max && seats.length === count;
  const validLayout = selected?.native_split || layouts.some((row) => row.id === layout);
  // « Manette 1 (Xbox) »: two identical pads differ by their place in the console's list.
  const controllerName = (id: string) => {
    const index = state?.controllers.findIndex((row) => row.id === id) ?? -1;
    if (index < 0) return t('Aucune manette');
    const family = padFamily(state!.controllers[index].name);
    return family ? t('Manette {n} ({family})', { n: index + 1, family }) : t('Manette {n}', { n: index + 1 });
  };
  const problem = seats.length < count ? 'missing' : blocker(seats);
  const autoPlayers = reconcileSeats(seats, 2, state?.controllers || [], (n) => t('Joueur {n}', { n }));
  const autoLayout = layout === '2v' ? layout : '2h';
  const pickerOpen = picking || !selected;

  // Where the focus goes after a change of the page: the chosen game's card, or the list of games when it opens.
  const focusNext = useRef<'' | 'card' | 'list'>('');
  const moveFocus = (where: 'card' | 'list') => { focusNext.current = where; };
  useEffect(() => {
    const where = focusNext.current;
    if (!where) return;
    focusNext.current = '';
    const timer = setTimeout(() => {
      const root = rootRef.current;
      const target = where === 'card'
        ? root?.querySelector<HTMLElement>('.splitdeck-game-current')
        : root?.querySelector<HTMLElement>(`[data-splitdeck-game="${CSS.escape(game)}"]`) || root?.querySelector<HTMLElement>('.splitdeck-game:not([disabled])');
      if (!target) return;
      if (!takeNavFocus(target)) target.focus();
      try { target.scrollIntoView({ block: 'center' }); } catch { /* older client */ }
    }, 60);
    return () => clearTimeout(timer);
  }, [picking, game]);
  const openPicker = () => { moveFocus('list'); setPicking(true); };
  const closePicker = () => { moveFocus('card'); setPicking(false); };

  // The focus starts on the chosen game (console pass, 6/12/2026: nothing had the focus, A did nothing). Steam mounts
  // the route in several passes: tried again.
  const focused = useRef(false);
  useEffect(() => {
    if (!state || focused.current) return;
    const timers = [0, 250, 800].map((delay) => setTimeout(() => {
      if (focused.current) return;
      const root = rootRef.current;
      const target = root?.querySelector<HTMLElement>('.splitdeck-game-current') || root?.querySelector<HTMLElement>('.splitdeck-game:not([disabled])');
      if (target && takeNavFocus(target)) focused.current = true;
    }, delay));
    return () => timers.forEach(clearTimeout);
  }, [state, game]);

  useTopRow(rootRef, !!state);

  // B while « En attente d’un appui sur A… » cancels the wait (25/12/2026: it left the page, and the wait ran on 10 s).
  const identifyCancelled = useRef(false);
  const identify = async (index: number) => {
    if (waiting >= 0) return;
    identifyCancelled.current = false;
    setWaiting(index); setMessage(t('En attente d’un appui sur A…'));
    try {
      const found = await identifyController(10);
      if (identifyCancelled.current || found.cancelled) setMessage(t('Identification annulée'));
      else if (found.ok && found.controller) { setSeats((current) => assignPressed(current, index, found.controller!.id)); setMessage(''); }
      else setMessage(t('Aucun appui reçu'));
    } finally { setWaiting(-1); }
  };
  const cancelIdentification = (evt?: any) => {
    try { evt?.stopPropagation?.(); } catch { /* older client */ }
    identifyCancelled.current = true;
    setMessage(t('Identification annulée'));
    void cancelIdentify().catch(() => undefined);
  };

  const launch = async () => {
    if (!selected || !validCount || !validLayout || busy) return;
    if (shortcutRunning()) { setMessage(t('Arrêter la session précédente avant de relancer.')); return; }
    setBusy(true); setMessage(t('Préparation…'));
    try {
      // The page is drawn in Steam's main window; this code runs in another, hidden one (27/11/2026: « 1x1 »).
      const [width, height] = screenSize(rootRef.current?.ownerDocument?.defaultView);
      const prepared = await launchSession(async () => prepareSession(selected.id, seats, layout, width, height,
        selected.installation_detected ? await gameDeckLocations() : [], image.game));
      if (!prepared.ok) { setMessage('✕ ' + backendText(prepared.error)); return; }
      const notices = (prepared.notices || []).map((notice) => t(notice));
      setMessage(t(selected.native_split ? 'Lancé : rejoindre le mode partagé dans le jeu.' : 'Lancé : chaque joueur a sa fenêtre et sa manette.')
        + (notices.length ? ' ⚠ ' + notices.join(' ') : ''));
    } catch (error: any) {
      setMessage('✕ ' + String(error?.message || error));
    } finally { setBusy(false); }
  };

  // B: the list of games closes first (the installation list closes itself), then the page is left.
  const onBack = (evt?: any) => {
    try { evt?.stopPropagation?.(); } catch { /* older client */ }
    // The focus may have left the controller's row while it waits: B still cancels the wait first.
    if (waiting >= 0) { cancelIdentification(); return; }
    if (picking && selected) { closePicker(); return; }
    Navigation.NavigateBack();
  };

  if (!state) return <div style={{ padding: 60, fontSize: 18 }}>{message || '…'}</div>;
  const ready = state.games.filter((row) => row.installed && !row.error);
  const lang = language();
  const listed = orderGames(state.games, showAll, lang);
  const ended = endedNotes(state.session);
  const section = { margin: '0 0 16px' } as const;
  const chosen = (on: boolean) => on ? 'splitdeck-selected' : '';
  const details = [selected?.notes || '', selected?.use_goldberg
    ? [t('Émulateur Steam par joueur : gbe_fork (LGPL-3.0)'), steamRuntimeReady(state.steam_emulator, selected) ? state.steam_emulator.release : ''].filter(Boolean).join(' · ')
    : ''].filter(Boolean);
  const stop = async () => {
    setMessage(t('Arrêt de la session…'));
    const error = await stopAndConfirm();
    setMessage(error ? '✕ ' + error : t('Session arrêtée'));
    await refresh().catch(() => undefined);
  };
  const current = selected ? splitName(selected.name) : null;
  const facts = selected ? [current?.variant ? variantLabel(current.variant, lang) : '', selected.joinable ? t('un ami à distance peut rejoindre') : '',
    ...gameFacts(selected).map((fact) => t(fact))].filter(Boolean) : [];
  const launchable = !busy && !!selected && validCount && !!validLayout && !selected.proton_missing && !selected.java_missing && !selected.edition_error && !problem
    && !state.missing.length && steamRuntimeReady(state.steam_emulator, selected);
  // The page keeps room under its last button for Steam's legend (« Vérifier » was drawn under it).
  return <Focusable ref={rootRef as any} className="splitdeck-page" onCancelButton={onBack} onCancelActionDescription={t('Retour')}
    style={{ padding: '52px 2.8vw 120px', color: 'var(--cx-text, #eaf2f5)', fontSize: 18, overflowY: 'auto', height: '100%', boxSizing: 'border-box',
      scrollPaddingTop: 64, scrollPaddingBottom: 120 }} flow-children="column">
    <style>{PAGE_CSS}</style>
    <h1 style={{ fontSize: 28, fontWeight: 700, margin: 0 }}>{t('Jeu à deux')}</h1>
    <div aria-hidden="true" style={{ width: 26, height: 3, borderRadius: 2, background: 'var(--cx-accent, #74efd1)', margin: '8px 0 14px' }} />
    {!!state.installation_error && <p role="alert">{backendText(state.installation_error)}</p>}
    {!!state.missing.length && <p style={{ color: '#ffb4b4' }}>{t('Outils manquants sur la console : {list}', { list: state.missing.join(', ') })}</p>}
    <div style={section}><StepTitle>{t('1 · Jeu')}</StepTitle>
      {selected && current && <Focusable flow-children="row" style={{ display: 'flex', gap: 12 }}>
        <DialogButton className="splitdeck-card splitdeck-top splitdeck-game-current" aria-expanded={pickerOpen} onClick={() => pickerOpen ? closePicker() : openPicker()}
          style={{ width: 'auto', minWidth: 360, maxWidth: '100%', display: 'flex', alignItems: 'center', gap: 18, padding: '10px 20px', textAlign: 'left' }}>
          <span style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}>
            <span style={{ fontSize: 20, fontWeight: 700 }}>{current.base}</span>
            {!!facts.length && <span style={{ fontSize: 16, opacity: .8 }}>{facts.join(' · ')}</span>}
          </span>
          <span style={{ fontSize: 16, opacity: .75, marginLeft: 'auto' }}>{pickerOpen ? t('Fermer la liste') : t('Changer de jeu')}</span>
        </DialogButton>
      </Focusable>}
      {!ready.length && <p>{t('Aucun jeu prêt. Un jeu apparaît ici quand son profil de jeu est installé et le jeu présent.')}</p>}
      {!pickerOpen && <TechDetails key={selected?.id || ''} lines={details} />}
      {/* Equal columns (25/12/2026: a ragged flex-wrap); a long name wraps inside its cell. */}
      {pickerOpen && <Focusable className="splitdeck-games" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(240px, 1fr))', gap: 10, marginTop: selected ? 12 : 0 }} flow-children="grid">
        {listed.shown.map((row) => { const { base, variant } = splitName(row.name); const off = !row.installed || !!row.error;
          return <DialogButton key={row.id} disabled={off} className={`splitdeck-game splitdeck-chip ${chosen(game === row.id)}`} data-splitdeck-game={row.id} aria-pressed={game === row.id}
            style={{ width: '100%', minWidth: 0, boxSizing: 'border-box', display: 'flex', flexDirection: 'column', alignItems: 'flex-start', justifyContent: 'flex-start', gap: 2, padding: '8px 16px', textAlign: 'left', overflowWrap: 'anywhere' }}
            onClick={() => { setGame(row.id); closePicker(); }}>
            <span>{base}</span>
            {(!!variant || off) && <span style={{ fontSize: 16, opacity: .75 }}>{[variantLabel(variant, lang), off ? t(row.linux_edition ? 'édition Linux installée' : 'non installé') : ''].filter(Boolean).join(' · ')}</span>}
          </DialogButton>; })}
        {(listed.hidden > 0 || showAll) && <DialogButton className="splitdeck-show-all splitdeck-chip" style={{ width: '100%', minWidth: 0, boxSizing: 'border-box', opacity: .85 }} onClick={() => setShowAll(!showAll)}>
          {showAll ? t('Masquer les jeux non installés') : t('Afficher les {n} jeux non installés', { n: listed.hidden })}</DialogButton>}
      </Focusable>}
      {!!selected?.proton_missing && <p role="alert">{t('Proton requis introuvable : {tool}', { tool: selected.proton_tool || 'Proton' })}</p>}
      {!!selected?.java_missing && <p role="alert">{t('Java introuvable : installer le runtime requis par ce jeu')}</p>}
      {!!selected?.edition_error && <p role="alert">{backendText(selected.edition_error)}</p>}
      {!!selected?.use_goldberg && <EmulatorSection state={state.steam_emulator} game={selected} onDone={() => void refresh()} />}
    </div>
    <div style={section}><StepTitle>{t('2 · Joueurs et disposition')}</StepTitle>
      <Focusable style={{ display: 'flex', gap: 10, flexWrap: 'wrap', alignItems: 'stretch' }} flow-children="row">
        {[2, 3, 4].filter((n) => n >= min && n <= max).map((n) => <DialogButton key={n} className={`splitdeck-count splitdeck-chip ${chosen(count === n)}`} aria-pressed={count === n}
          style={{ width: 'auto', minWidth: 130 }} onClick={() => setCount(n)}>{t('{n} joueurs', { n })}</DialogButton>)}
        {!selected?.native_split && layouts.map((row) => <DialogButton key={row.id} className={`splitdeck-layout splitdeck-card ${chosen(layout === row.id)}`} aria-pressed={layout === row.id}
          style={{ width: 'auto', minWidth: 150, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 4, padding: '6px 12px' }}
          onClick={() => chooseLayout(row.id)}><LayoutPreview layout={row.id} /><span style={{ fontSize: 16 }}>{t(row.label)}</span></DialogButton>)}
      </Focusable>
      {selected?.native_split && <p style={{ fontSize: 16 }}>{t('Multijoueur local intégré : les manettes choisies partagent le profil du premier joueur. Rejoindre depuis le menu du jeu.')}</p>}
      <ImageChoice gameId={selected?.id || ''} players={count} onChange={(game, general) => setImage({ game, general })} />
    </div>
    <div style={section}><StepTitle>{t('3 · Manettes')}</StepTitle>
      {seats.map((seat, index) => <Focusable key={index} style={{ display: 'flex', gap: 10, alignItems: 'center', marginBottom: 8 }} flow-children="row"
        onCancelButton={waiting === index ? cancelIdentification : undefined} onCancelActionDescription={waiting === index ? t('Annuler l’identification') : undefined}>
        <div style={{ minWidth: 130, display: 'flex', alignItems: 'center', gap: 8 }}><PlayerDot index={index} />{t('Joueur {n}', { n: index + 1 })}</div>
        <DialogButton className="splitdeck-prev splitdeck-chip" aria-label={t('Manette précédente')} style={{ width: 50, minWidth: 50 }} onClick={() => setSeats(cycleController(seats, index, state.controllers, -1))}>◀</DialogButton>
        <div style={{ minWidth: 230 }}>{controllerName(seat.controller)}</div>
        <DialogButton className="splitdeck-next splitdeck-chip" aria-label={t('Manette suivante')} style={{ width: 50, minWidth: 50 }} onClick={() => setSeats(cycleController(seats, index, state.controllers, 1))}>▶</DialogButton>
        <DialogButton className="splitdeck-identify splitdeck-secondary" style={SECONDARY} disabled={waiting >= 0} onClick={() => void identify(index)}>
          {waiting === index ? t('En attente d’un appui sur A…') : t('Identifier : appuyer sur A')}</DialogButton>
        {state.controllers.find((pad) => pad.id === seat.controller)?.rumble && <DialogButton className="splitdeck-rumble splitdeck-secondary" style={SECONDARY}
          onClick={() => void rumbleController(seat.controller).then((result) => { if (!result.ok) notify(t(result.error || 'Vibration non prise en charge par cette manette'), 'error'); }).catch(() => undefined)}>
          {t('Faire vibrer')}</DialogButton>}
      </Focusable>)}
      {problem === 'missing' && <p style={{ color: '#ffd28a' }}>{t('Une manette par joueur : il en manque {n}.', { n: Math.max(count - seats.filter((seat) => seat.controller).length, 0) })}</p>}
      {problem === 'duplicate' && <p style={{ color: '#ffd28a' }}>{t('Deux joueurs ont la même manette.')}</p>}
    </div>
    <div style={section}><StepTitle>{t('4 · Jouer')}</StepTitle>
      <Focusable style={{ display: 'flex', gap: 12, alignItems: 'center' }} flow-children="row">
        <DialogButton className="splitdeck-launch splitdeck-primary" style={{ width: 'auto', minWidth: 280, padding: '12px 32px' }} disabled={!launchable} onClick={() => void launch()}>
          {t('Lancer')}</DialogButton>
        {canStopSession(state.session.state, shortcutRunning()) && <DialogButton className="splitdeck-secondary" style={SECONDARY} onClick={() => void stop()}>{t('Arrêter la session')}</DialogButton>}
      </Focusable>
      {textEntryHelp(selected, state.text_entry_available) === 'help' && <p style={{ fontSize: 14, opacity: .75, margin: '8px 0 0' }}>{t('Taper un code ou une adresse dans le jeu, à la manette : maintenir Select et appuyer sur Y. Croix haut/bas change le caractère (LB/RB : chiffres, lettres, symboles), A ou droite le garde, B ou gauche efface, X/Y champ suivant/précédent, Start valide (Entrée). Select + Y quitte sans valider.')}</p>}
      {textEntryHelp(selected, state.text_entry_available) === 'unavailable' && <p style={{ fontSize: 14, opacity: .75, margin: '8px 0 0' }}>{t('Saisie de texte à la manette indisponible : xdotool absent de la console.')}</p>}
      {!!message && <p role="status">{message}</p>}
      {ended.map((note) => <p role="status" key={note} style={{ opacity: endIsStale(state.session.updated, Date.now() / 1000) ? .6 : 1 }}>{note}</p>)}
      {state.session.state === 'ended' && !!state.session.error && <p role="alert">{backendText(state.session.error)}</p>}
      {state.session.state === 'running' && !!state.session.server_ended && <p role="alert">{t('Le serveur de la partie s’est arrêté (code {code}) : les amis ne peuvent plus la rejoindre.', { code: state.session.server_ended.code })}</p>}
      {state.session.state === 'running' && !!state.session.network_ended && <p role="alert">{t('Le réseau isolé des joueurs s’est arrêté (code {code}) : les joueurs ne se voient plus.', { code: state.session.network_ended.code })}</p>}
      {endedInstances(state.session).map(({slot, code}) => <p role="status" key={slot}>{t('Instance {n} arrêtée (code {code}). Les autres joueurs peuvent continuer.', {n:slot, code})}</p>)}
    </div>
    <div style={section}><StepTitle>{t('Autres jeux installés')}</StepTitle>
      <Installations games={state.games} selected={selected?.id || ''} onDone={refresh} onChosen={setGame} />
      <AutoLaunch games={state.games} seats={autoPlayers} layout={autoLayout} image={image.general} attempt={state.auto_attempt || null}
        sessionEnded={state.session.state === 'ended' && !shortcutRunning()
          && (state.session.plan_created == null
            ? (state.session.started || 0) >= (state.auto_attempt?.created || 0)
            : state.session.plan_created === state.auto_attempt?.created)}
        blocked={busy || !!blocker(autoPlayers) || !!state.missing.length
          || canStopSession(state.session.state, shortcutRunning())}
        screen={() => screenSize(rootRef.current?.ownerDocument?.defaultView)} launch={launchSession}
        ready={(candidate) => steamRuntimeReady(state.steam_emulator, candidate)}
        emulator={(candidate) => <EmulatorSection state={state.steam_emulator} onDone={() => void refresh()}
          game={{ id: 'auto', name: '', installed: true, use_goldberg: candidate.use_goldberg, steam_api_paths: candidate.steam_api_paths, steam_api_variant: candidate.steam_api_variant }} />}
        onSaved={async (id) => { await refresh(); if (id) setGame(id); }} />
    </div>
    <Fold className="splitdeck-settings" label={t('Paramètres')} openLabel={t('Masquer les paramètres')}>
      {() => <Settings version={state.version} />}
    </Fold>
  </Focusable>;
}

/** The session log in the quick access panel: a bounded box whose lines take the focus one by one, so the D-pad scrolls
 *  it (25/12/2026: the log ran past the panel and nothing in it could be reached). */
function SessionLog({ text }: { text: string }) {
  return <Focusable className="splitdeck-log" flow-children="column"
    style={{ maxHeight: 300, overflowY: 'auto', fontFamily: 'monospace', fontSize: 14, background: 'rgba(0,0,0,.25)', borderRadius: 4, padding: '4px 6px' }}>
    {logLines(text).map((line, index) => <Focusable key={index} onActivate={() => undefined} noFocusRing={false}
      style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere', padding: '2px 0' }}>{line}</Focusable>)}
  </Focusable>;
}

function Panel() {
  const [session, setSession] = useState<Session>({ state: 'idle' });
  const [log, setLog] = useState('');
  const [stopping, setStopping] = useState(false);
  const [stopError, setStopError] = useState('');
  // Console style: the panel asks only while the quick access menu is shown.
  const visible = useQuickAccessVisible();
  useEffect(() => {
    if (!visible) return;
    let alive = true;
    const tick = () => { void sessionStatus().then((value) => { if (alive) setSession(value); }).catch(() => undefined); };
    tick();
    const timer = setInterval(tick, 3000);
    return () => { alive = false; clearInterval(timer); };
  }, [visible]);
  const stop = async () => {
    setStopping(true); setStopError('');
    try {
      const error = await stopAndConfirm();
      setStopError(error);
      setSession(await sessionStatus().catch(() => session));
    } finally { setStopping(false); }
  };
  const running = session.state === 'running' || session.state === 'starting';
  const stoppable = canStopSession(session.state, shortcutRunning());
  return <PanelSection title={t('Jeu à deux')}>
    <PanelSectionRow><div style={{ fontSize: 15 }}>{running ? t('Session en cours : {game}, {n} joueur(s)', { game: displayGameName(session.game || '', language()), n: session.active_players ?? session.players ?? 0 }) : stoppable ? t('Session terminée. Arrêter la session avant de relancer.') : t('Aucune session en cours')}</div></PanelSectionRow>
    {endedInstances(session).map(({slot, code}) => <PanelSectionRow key={slot}><div role="status" style={{ fontSize: 15 }}>{t('Instance {n} arrêtée (code {code}). Les autres joueurs peuvent continuer.', {n:slot, code})}</div></PanelSectionRow>)}
    <PanelSectionRow><ButtonItem layout="below" onClick={() => { Navigation.CloseSideMenus(); Navigation.Navigate(ROUTE); }}>{t('Ouvrir Jeu à deux')}</ButtonItem></PanelSectionRow>
    {!endIsStale(session.updated, Date.now() / 1000) && endedNotes(session).map((note) => <PanelSectionRow key={note}><div role="status" style={{ fontSize: 15 }}>{note}</div></PanelSectionRow>)}
    {stoppable && <PanelSectionRow><ButtonItem layout="below" disabled={stopping} onClick={() => void stop()}>{stopping ? t('Arrêt de la session…') : t('Arrêter la session')}</ButtonItem></PanelSectionRow>}
    {!!stopError && <PanelSectionRow><div role="alert" style={{ fontSize: 15 }}>✕ {stopError}</div></PanelSectionRow>}
    <PanelSectionRow><ButtonItem layout="below" onClick={() => void sessionLog(30).then(setLog)}>{t('Journal de session')}</ButtonItem></PanelSectionRow>
    {!!log && <PanelSectionRow><SessionLog text={log} /></PanelSectionRow>}
  </PanelSection>;
}

export default definePlugin(() => {
  clearStaleTrialMark();
  routerHook.addRoute(ROUTE, Page, { exact: true });
  const stopBridge = startDeckLinkBridge();
  const steamPage = applySteamPagePatch();
  // Existing shortcuts also receive artwork after an update, before the next game session, and the name of this version
  // (0.3.319: « SplitDeck » becomes « Jeu à deux » / “Two-player game”), renamed in place: same App ID, artwork, options.
  let artworkTimer: ReturnType<typeof setTimeout> | undefined;
  let artworkAttempts = 0;
  const restoreArtwork = () => {
    artworkAttempts++;
    try {
      let id = shortcutId();
      if (!id || !(window as any).appStore?.GetAppOverviewByAppID?.(id)) {
        const found = findShortcutByName((window as any).appStore?.allApps);
        if (found) { id = found; localStorage.setItem(SHORTCUT_KEY, String(found)); }
      }
      if (!id) return;
      const app = (window as any).appStore?.GetAppOverviewByAppID?.(id);
      const apps = (window as any).SteamClient?.Apps;
      if (app && apps?.SetCustomArtworkForApp) {
        if (!isOwnShortcutName(app.display_name)) return;
        const renamed = migratedName(app.display_name, language());
        if (renamed) apps.SetShortcutName?.(id, renamed);
        void ensureShortcutArtwork(apps, id);
        return;
      }
    } catch { /* Steam may still be populating its library. */ }
    if (artworkAttempts < 12) artworkTimer = setTimeout(restoreArtwork, 5000);
  };
  restoreArtwork();
  return {
    name: 'SplitDeck',
    titleView: <div className={staticClasses?.Title}>{t('Jeu à deux')}</div>,
    content: <Panel />,
    icon: <FaUsers />,
    onDismount() { clearTimeout(artworkTimer); stopBridge(); steamPage.remove(); routerHook.removeRoute(ROUTE); },
  };
});


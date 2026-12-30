import { callable } from '@decky/api';
import { DialogButton, Focusable } from '@decky/ui';
import { useEffect, useRef, useState } from 'react';
import { backendText, language, t } from './i18n';
import { boundInstallations, choiceLabels, installationChoices, InstallationChoice, InstallationHandler } from './installationsMatch';
import { displayGameName } from './gameList';
import { Fold, SECONDARY } from './fold';
import { takeNavFocus } from './steamPageNav';

const bind = callable<[string, string], { ok: boolean; error?: string }>('set_game_installation');
const resolveWrappers = callable<[unknown[]], { ok: boolean; rows: unknown[]; error?: string }>('resolve_installation_wrappers');
async function choose(handler: string, executable: string) {
  const result = await bind(handler, executable);
  if (!result.ok) throw new Error(backendText(result.error) || t('Installation impossible'));
}

/** « Shape of Dreams (Windows, network) » in the interface's language, like the game's chip. */
function displayName(name: string): string { return displayGameName(name, language()); }

export function Installations({ games, selected = '', onDone, onChosen }: { games: InstallationHandler[]; selected?: string; onDone: () => Promise<unknown>; onChosen?: (handler: string) => void }) {
  const [choices, setChoices] = useState<InstallationChoice[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const openRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  // The list opened with the focus left on its button, hidden under Steam's bar, and « Fermer » left
  // nothing focused. The first choice takes the focus; closing gives it back to the button, in the middle of the screen.
  const focusMove = useRef<'' | 'list' | 'button'>('');
  useEffect(() => {
    const move = focusMove.current;
    if (!move || busy) return;
    focusMove.current = '';
    const timer = setTimeout(() => {
      const target = move === 'list'
        ? listRef.current?.querySelector<HTMLElement>('.splitdeck-installation:not([disabled])') || listRef.current?.querySelector<HTMLElement>('.splitdeck-installations-close')
        : openRef.current?.querySelector<HTMLElement>('.splitdeck-installations-open');
      if (!target) return;
      if (!takeNavFocus(target)) target.focus();
      try { target.scrollIntoView({ block: 'center' }); } catch { /* older client */ }
    }, 60);
    return () => clearTimeout(timer);
  }, [choices, busy]);
  const close = () => { focusMove.current = 'button'; setChoices(null); };
  // B closes the list only: the page's own B (leave the page) is not reached.
  const cancel = (evt?: any) => { try { evt?.stopPropagation?.(); } catch { /* older client */ } close(); };
  const run = async (action: () => Promise<void>) => {
    setBusy(true); setMessage('');
    try { await action(); } catch (e: any) { setMessage(t(String(e?.message || e))); } finally { setBusy(false); }
  };
  const labels = choices ? choiceLabels(choices, (name) => displayName(name)) : [];
  // The selected game's own « Détection automatique » stays in view; the other chosen installations are folded.
  const bound = boundInstallations(games, selected);
  const restore = (g: InstallationHandler) => <div key={g.id}>
    {!!g.installation_error && <p style={{ fontSize: 16, margin: '0 0 6px' }}>{displayName(g.name)} · {g.installation_error}</p>}
    <DialogButton className="splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void run(async()=>{await choose(g.id,'');await onDone();onChosen?.(g.id);setMessage(t('Détection automatique rétablie.'));})}>{t('Détection automatique : {game}',{game:displayName(g.name)})}</DialogButton>
  </div>;
  return <Focusable flow-children="column" style={{ marginTop: 0, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8 }}>
    <div ref={openRef}>
      <DialogButton className="splitdeck-installations-open splitdeck-secondary" style={SECONDARY} disabled={busy} onClick={()=>void run(async()=>{
        const rows = await (window as any).DeckyBackend.call('loader/call_plugin_method','GameDeck','get_library');
        const direct = installationChoices(games, rows); focusMove.current = 'list'; setChoices(direct);
        const extra = await resolveWrappers(rows.map((row: any)=>({title: row?.title, executable: row?.executable, install_dir: row?.install_dir})));
        if (!extra.ok) throw new Error(backendText(extra.error) || t('Jeux installés indisponibles'));
        const found = installationChoices(games, [...rows, ...extra.rows]); focusMove.current = 'list'; setChoices(found);
        if (!found.length) setMessage(t('Aucun jeu installé ne correspond aux profils de jeu disponibles.'));
      })}>{t('Choisir un jeu installé')}</DialogButton>
    </div>
    {choices && <Focusable ref={listRef as any} flow-children="column" onCancelButton={cancel}
      style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8 }}>
      <p style={{ fontSize: 16, margin: 0 }}>{t('Choisir le jeu installé à utiliser. Aucun fichier du jeu ni sauvegarde ne sera modifié.')}</p>
      {choices.map((c, index)=><DialogButton key={c.handler+'\0'+c.executable} className="splitdeck-installation splitdeck-row" style={{ ...SECONDARY, minWidth: 360, display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 2 }}
        disabled={busy} onClick={()=>void run(async()=>{await choose(c.handler,c.executable);await onDone();onChosen?.(c.handler);focusMove.current='button';setChoices(null);setMessage(t('Installation choisie.'));})}>
        <span>{labels[index].title}</span>
        {!!labels[index].folder && <span style={{ fontSize: 16, opacity: .8 }}>{t('Dossier : {folder}', { folder: labels[index].folder })}</span>}
      </DialogButton>)}
      <DialogButton className="splitdeck-installations-close splitdeck-row" style={{ ...SECONDARY, minWidth: 160 }} disabled={busy} onClick={close}>{t('Fermer')}</DialogButton>
    </Focusable>}
    {!!bound.current && restore(bound.current)}
    {!!bound.others.length && <Fold className="splitdeck-installations-bound" label={t('Installations choisies ({n})', { n: bound.others.length })}
      openLabel={t('Masquer les installations choisies')}>
      {() => bound.others.map(restore)}
    </Fold>}
    {!!message && <p role="status" style={{ margin: 0 }}>{message}</p>}
  </Focusable>;
}

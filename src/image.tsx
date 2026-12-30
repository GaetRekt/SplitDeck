import { callable } from '@decky/api';
import { DialogButton, Focusable } from '@decky/ui';
import { useEffect, useState } from 'react';
import { backendText, t } from './i18n';
import { Fold } from './fold';
import { effectiveImage, hasOwnImage, hasWindowImage, imageSummary, RESOLUTIONS, SCALINGS, SEATS, summaryValue, windowValues, type ImageSettings, type ImageValues } from './imageChoice';

const imageSettings = callable<[string], ImageSettings>('image_settings');
const setImageSettings = callable<[string, string, string], ImageSettings>('set_image_settings');
// 19/12/2026: one window's own picture (seat from 0), in this game's setting or the general one.
const setPlayerImageSettings = callable<[string, number, string, string], ImageSettings>('set_player_image_settings');
const NONE: ImageValues = { resolution: '', scaling: '' };
const GENERAL: ImageValues = { resolution: 'auto', scaling: 'auto' };

function Chips<T extends string>({ rows, value, onPick, follow, followLabel }: { rows: { id: T; label: string }[]; value: T | ''; onPick: (id: T | '') => void; follow?: boolean; followLabel?: string }) {
  const all: { id: T | ''; label: string }[] = follow ? [{ id: '', label: followLabel || 'Comme le réglage général' }, ...rows] : rows;
  return <Focusable style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }} flow-children="row">
    {all.map((row) => <DialogButton key={row.id || 'general'} className={`splitdeck-image splitdeck-chip ${value === row.id ? 'splitdeck-selected' : ''}`}
      aria-pressed={value === row.id} style={{ width: 'auto', minWidth: 0, padding: '8px 16px' }} onClick={() => onPick(row.id)}>
      {t(row.label)}</DialogButton>)}
  </Focusable>;
}

/** « Image » under step 2: the resolution each game renders at and how it fills its cell, for this game and for every
 *  game, and (19/12/2026) « Par fenêtre »: each player's window may have its own values over the shared ones. The fold's
 *  button keeps the current choice visible on one line; ``onChange`` gives the page what « Lancer » sends: the values
 *  for this game, and the general ones for the automatic launches. ``players``: the session's number of windows. */
export function ImageChoice({ gameId, players = SEATS, onChange }: { gameId: string; players?: number; onChange: (game: ImageValues, general: ImageValues) => void }) {
  const [general, setGeneral] = useState<ImageValues>(GENERAL);
  const [own, setOwn] = useState<ImageValues | null>(null);
  const [fill, setFill] = useState(true);
  const [error, setError] = useState('');
  // « Par fenêtre »: this game's windows (default when a game is chosen) or every game's.
  const [windowScope, setWindowScope] = useState<'game' | 'general'>('game');
  const apply = (result: ImageSettings) => {
    if (!result.ok) { setError(backendText(result.error)); return; }
    setError(''); setGeneral(result.general); setOwn(result.game);
    if (result.fill_supported !== undefined) setFill(result.fill_supported);
  };
  useEffect(() => { void imageSettings(gameId).then(apply).catch((reason) => setError(String(reason?.message || reason))); }, [gameId]);
  const current = effectiveImage(general, gameId ? own : null);
  const generalOnly = effectiveImage(general, null);
  const signature = JSON.stringify([current, generalOnly]);
  useEffect(() => { onChange(current, generalOnly); }, [signature]);
  const fail = (reason: any) => setError(String(reason?.message || reason));
  const save = (scope: string, values: ImageValues) =>
    void setImageSettings(scope, values.resolution, values.scaling).then(apply).catch(fail);
  const scope = gameId && windowScope === 'game' ? gameId : '';
  const saveWindow = (slot: number, resolution: string, scaling: string) =>
    void setPlayerImageSettings(scope, slot, resolution, scaling).then(apply).catch(fail);
  const seats = Math.max(1, Math.min(SEATS, Math.floor(players) || SEATS));
  const windowSource = scope ? own : general;
  const scalings = SCALINGS.filter((row) => fill || row.id !== 'fill');
  const words = imageSummary(current);
  const perWindow = hasWindowImage(current, seats);
  const summary = t(gameId && hasOwnImage(own)
    ? (perWindow ? 'Image de ce jeu : {value} · réglée par fenêtre' : 'Image de ce jeu : {value}')
    : (perWindow ? 'Image : {value} · réglée par fenêtre' : 'Image : {value}'),
    { value: summaryValue(t(words.resolution), t(words.scaling)) });
  const caption = { fontSize: 16, opacity: .8, margin: '4px 0 0' } as const;
  return <Fold className="splitdeck-image-fold" label={summary} openLabel={t('Masquer les réglages d’image')}>
    {() => <Focusable flow-children="column" style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
      {!!gameId && <>
        <p style={caption}>{t('Pour ce jeu · résolution du jeu')}</p>
        <Chips rows={RESOLUTIONS} value={own?.resolution ?? ''} follow onPick={(id) => save(gameId, { ...(own || NONE), resolution: id })} />
        <p style={caption}>{t('Pour ce jeu · affichage dans la case')}</p>
        <Chips rows={scalings} value={own?.scaling ?? ''} follow onPick={(id) => save(gameId, { ...(own || NONE), scaling: id })} />
      </>}
      <p style={caption}>{t('Réglage général · résolution du jeu')}</p>
      <Chips rows={RESOLUTIONS} value={general.resolution} onPick={(id) => save('', { ...general, resolution: id || 'auto' })} />
      <p style={caption}>{t('Réglage général · affichage dans la case')}</p>
      <Chips rows={scalings} value={general.scaling} onPick={(id) => save('', { ...general, scaling: id || 'auto' })} />
      {scalings.filter((row) => row.id !== 'auto').map((row) => <p key={row.id} style={caption}>{t(row.hint)}</p>)}
      <p style={{ ...caption, fontSize: 18, opacity: 1, marginTop: 12 }}>{t('Par fenêtre')}</p>
      <p style={caption}>{t('Chaque joueur peut avoir sa propre résolution et son propre affichage ; « Comme les autres » reprend le réglage ci-dessus.')}</p>
      {!!gameId && <Chips rows={[{ id: 'game' as const, label: 'Pour ce jeu' }, { id: 'general' as const, label: 'Pour tous les jeux' }]}
        value={windowScope} onPick={(id) => setWindowScope(id || 'game')} />}
      {Array.from({ length: seats }, (_, slot) => {
        const values = windowValues(windowSource, slot);
        return <Focusable key={slot} flow-children="column" className="splitdeck-image-window" style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <p style={caption}>{t('Joueur {n} · résolution du jeu', { n: slot + 1 })}</p>
          <Chips rows={RESOLUTIONS} value={values.resolution} follow followLabel="Comme les autres" onPick={(id) => saveWindow(slot, id, values.scaling)} />
          <p style={caption}>{t('Joueur {n} · affichage dans la fenêtre', { n: slot + 1 })}</p>
          <Chips rows={scalings} value={values.scaling} follow followLabel="Comme les autres" onPick={(id) => saveWindow(slot, values.resolution, id)} />
        </Focusable>;
      })}
      <p style={{ fontSize: 16, margin: '4px 0 0' }}>{t('Plus la résolution est haute, plus le jeu demande de puissance ; deux jeux à la fois doublent la charge.')}</p>
      {!!error && <p role="alert">{error}</p>}
    </Focusable>}
  </Fold>;
}

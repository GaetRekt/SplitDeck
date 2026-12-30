// The players' picture choice (py_modules/splitdeck/image.py): pure helpers, tested in tests/session_cases.ts.
export type Resolution = 'auto' | 'case' | '540' | '720' | '900' | '1080';
export type Scaling = 'auto' | 'fit' | 'stretch' | 'fill';
/** One window's override (19/12/2026): '' follows the shared choice. */
export type WindowValues = { resolution: Resolution | ''; scaling: Scaling | '' };
/** '' (per game only): « Comme le réglage général ». ``players``: per-window overrides, one per seat, only when one has a value. */
export type ImageValues = { resolution: Resolution | ''; scaling: Scaling | ''; players?: WindowValues[] };
export type ImageSettings = { ok: boolean; general: ImageValues; game: ImageValues | null; effective: ImageValues; fill_supported?: boolean; error?: string };

/** Seats that may have their own picture (plan.build accepts 1 to 4 players). */
export const SEATS = 4;

export const RESOLUTIONS: { id: Resolution; label: string; short: string }[] = [
  { id: 'auto', label: 'Selon le jeu', short: 'Selon le jeu' },
  { id: 'case', label: 'Taille de la case', short: 'Taille de la case' },
  { id: '540', label: '540 p minimum — léger', short: '540 p minimum' },
  { id: '720', label: '720 p minimum', short: '720 p minimum' },
  { id: '900', label: '900 p minimum', short: '900 p minimum' },
  { id: '1080', label: '1080 p minimum — le plus lourd', short: '1080 p minimum' },
];
/** « Étirer pour remplir » is the way to fill the window without cutting anything. */
export const SCALINGS: { id: Scaling; label: string; hint: string }[] = [
  { id: 'auto', label: 'Selon le jeu', hint: 'Selon le jeu : le réglage prévu par son profil.' },
  { id: 'fit', label: 'Garder les proportions', hint: 'Garder les proportions : bandes noires autour de l’image.' },
  { id: 'stretch', label: 'Étirer pour remplir', hint: 'Étirer pour remplir : toute la fenêtre, rien n’est coupé, l’image peut être déformée. Conseillé pour remplir.' },
  { id: 'fill', label: 'Remplir et rogner', hint: 'Remplir et rogner : toute la fenêtre, les bords de l’image sont coupés.' },
];

/** The choice that applies to a game: its own values where it has them, else the general ones; per window, the game's
 *  override, else the general one. */
export function effectiveImage(general: ImageValues, game: ImageValues | null): { resolution: Resolution; scaling: Scaling; players?: WindowValues[] } {
  const shared = { resolution: (game?.resolution || general.resolution || 'auto') as Resolution, scaling: (game?.scaling || general.scaling || 'auto') as Scaling };
  const players = mergeWindows(game?.players, general.players);
  return players.length ? { ...shared, players } : shared;
}

/** Per seat and per value, the first list's override, else the second's; [] when none has a value. */
export function mergeWindows(first?: WindowValues[], second?: WindowValues[]): WindowValues[] {
  const rows = Array.from({ length: SEATS }, (_, slot) => ({
    resolution: (first?.[slot]?.resolution || second?.[slot]?.resolution || '') as Resolution | '',
    scaling: (first?.[slot]?.scaling || second?.[slot]?.scaling || '') as Scaling | '' }));
  return rows.some((row) => row.resolution || row.scaling) ? rows : [];
}

/** One window's own override ('' follows), seat ``slot`` from 0. */
export function windowValues(values: ImageValues | null | undefined, slot: number): WindowValues {
  const row = values?.players?.[slot];
  return { resolution: row?.resolution || '', scaling: row?.scaling || '' };
}

/** Whether one of the first ``count`` windows has its own value (the summary then says « par fenêtre »). */
export function hasWindowImage(values: ImageValues | null | undefined, count: number = SEATS): boolean {
  return !!values?.players?.slice(0, Math.max(0, count)).some((row) => !!row?.resolution || !!row?.scaling);
}

/** The French labels of a summary line (« 720 p minimum », « Étirer pour remplir »), to translate with t(). */
export function imageSummary(values: { resolution: Resolution; scaling: Scaling }): { resolution: string; scaling: string } {
  return { resolution: RESOLUTIONS.find((row) => row.id === values.resolution)?.short || RESOLUTIONS[0].short,
    scaling: SCALINGS.find((row) => row.id === values.scaling)?.label || SCALINGS[0].label };
}

/** The summary's value from its two translated words: one word when both say the same (« Selon le jeu · Selon le jeu »
 *  read as a stutter, 25/12/2026). */
export function summaryValue(resolution: string, scaling: string): string {
  return resolution === scaling ? resolution : `${resolution} · ${scaling}`;
}

/** Whether a game has a value of its own (the summary then says « ce jeu »). */
export function hasOwnImage(game: ImageValues | null): boolean {
  return !!game && (!!game.resolution || !!game.scaling || hasWindowImage(game));
}

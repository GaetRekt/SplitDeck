// The game list of the SplitDeck page, made for a controller (pure, tested under Node). Checked on a console:
// more than a hundred buttons, most of them « not installed », mixed with the installed ones, English variants
// (« Windows, network ») in the French interface, and no focus when the page opened.

export type Lang = 'fr' | 'en';
export type ListedGame = { id: string; name: string; installed: boolean; error?: string };

/** 30/12/2026 (console report): what the chosen game's card says before « Lancer », as French keys for `t`: tried for two
 *  on this console, then how it is played, « souris nécessaire » when its profile says a mouse is needed, « à la manette »
 *  when it was played for two with the controllers. */
export function gameFacts(game: { tried_for_two?: boolean; ready_for_two?: boolean; needs_mouse?: boolean } | undefined): string[] {
  if (!game) return [];
  const tried = !!(game.tried_for_two ?? game.ready_for_two);
  return [tried ? 'Essayé à deux sur cette console' : '', game.needs_mouse ? 'souris nécessaire' : tried ? 'à la manette' : ''].filter(Boolean);
}

/** The controller's text entry line under « Lancer »: its help when the console can type (xdotool), the reason when it
 *  cannot, nothing for a game where the mode is off (built-in split screen, `splitdeck_text_entry: false`). */
export function textEntryHelp(game: { native_split?: boolean; text_entry?: boolean } | undefined, available: boolean | undefined): '' | 'help' | 'unavailable' {
  if (!game || game.native_split || game.text_entry === false) return '';
  return available === false ? 'unavailable' : 'help';
}

/** The layout selected for `count` players: the one the players chose for that number, else the one the backend marks
 *  `preferred` (larger picture for this game), else the first. */
export function initialLayout(rows: { id: string; preferred?: boolean }[], picked: { count: number; id: string }, count: number): string {
  if (picked.count === count && rows.some((row) => row.id === picked.id)) return picked.id;
  return rows.find((row) => row.preferred)?.id || rows[0]?.id || '';
}

/** « Sun Haven (Windows, network) » → base « Sun Haven », variant « Windows, network ». */
export function splitName(name: string): { base: string; variant: string } {
  const match = /^(.*\S)\s*\(([^()]*)\)\s*$/.exec(name || '');
  return match ? { base: match[1], variant: match[2] } : { base: name || '', variant: '' };
}

const PHRASES: [RegExp, string][] = [
  [/\bonline co-op\b/gi, 'coop en ligne'], [/\bCreative co-op\b/g, 'coop créative'], [/\bcooperative city\b/gi, 'ville coopérative'],
  [/\bsource multiplayer\b/gi, 'multijoueur, source'], [/\bLinux packages\b/g, 'paquets Linux'],
];
const WORDS: [RegExp, string][] = [
  [/\bnetwork\b/gi, 'réseau'], [/\bco-op\b/gi, 'coop'], [/\bcooperative\b/gi, 'coopératif'], [/\bonline\b/gi, 'en ligne'],
  [/\bpackages\b/gi, 'paquets'], [/\bprivate\b/gi, 'privé'],
];

/** The variant in the interface's language (handler names are written in English). */
export function variantLabel(variant: string, lang: Lang): string {
  if (lang !== 'fr' || !variant) return variant;
  let out = variant;
  for (const [pattern, text] of PHRASES) out = out.replace(pattern, text);
  for (const [pattern, text] of WORDS) out = out.replace(pattern, text);
  return out;
}

/** « Shape of Dreams (Windows, network) » → « Shape of Dreams (Windows, réseau) »: the variant said like the game's chip. */
export function displayGameName(name: string, lang: Lang): string {
  const { base, variant } = splitName(name);
  return variant ? `${base} (${variantLabel(variant, lang)})` : base;
}

export function playable(game: ListedGame): boolean { return game.installed && !game.error; }

/** Installed games first, by name; the others after, hidden unless asked for. */
export function orderGames<T extends ListedGame>(games: T[], showAll: boolean, lang: Lang): { shown: T[]; hidden: number } {
  const collator = new Intl.Collator(lang === 'fr' ? 'fr' : 'en', { sensitivity: 'base', numeric: true });
  const byName = (a: T, b: T) => collator.compare(splitName(a.name).base, splitName(b.name).base) || collator.compare(a.name, b.name);
  const ready = games.filter(playable).sort(byName);
  const rest = games.filter((game) => !playable(game)).sort(byName);
  return { shown: showAll ? [...ready, ...rest] : ready, hidden: showAll ? 0 : rest.length };
}

/** The game the page opens on: the one asked for (from a Steam page), else the last one chosen, else the first ready. */
export function initialGame(games: ListedGame[], wanted: string, last: string): string {
  const ready = games.filter(playable);
  return (ready.find((game) => game.id === wanted) || ready.find((game) => game.id === last) || ready[0])?.id || '';
}

/** An error of a session two days old was shown as the state of the moment. */
export const STALE_END_S = 6 * 3600;
export function endIsStale(updated: number | undefined, now: number): boolean {
  return !updated || now - updated > STALE_END_S;
}

/** « 4 décembre à 21:17 » / « December 4 at 9:17 PM »; « aujourd’hui à 21:17 » / « today at 9:17 PM » the same day. */
export function endedWhen(updated: number, now: number, lang: Lang): string {
  const date = new Date(updated * 1000), today = new Date(now * 1000);
  const locale = lang === 'fr' ? 'fr-FR' : 'en-US';
  const time = date.toLocaleTimeString(locale, { hour: 'numeric', minute: '2-digit' });
  if (date.toDateString() === today.toDateString()) return lang === 'fr' ? `aujourd’hui à ${time}` : `today at ${time}`;
  const day = date.toLocaleDateString(locale, { day: 'numeric', month: 'long' });
  return lang === 'fr' ? `le ${day} à ${time}` : `on ${day} at ${time}`;
}

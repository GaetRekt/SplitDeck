// GameDeck games no SplitDeck handler covers, offered to the automatic profile (pure, tested under Node).

export type AutoRow = { title: string; install_dir: string; executable: string; steam_appid?: number; store_appid?: number;
  artwork?: Record<string, string>;
  onlinefix_profile?: { dll_overrides: string[] }; dll_overrides?: string[]; steam_split_screen?: boolean; delivered_edition?: string };
export type Covering = { exec?: string; error?: string; installed?: boolean; game_root?: string; gamedeck_executable?: string };

function safePath(value: unknown): value is string {
  return typeof value === 'string' && value.startsWith('/') && value.length <= 4096 && !value.includes('\0') && !value.split('/').includes('..');
}

/** Windows games of the GameDeck library (rc734 get_library) whose executable no handler names, each once, by title. */
export function uncoveredGames(games: Covering[], library: unknown): AutoRow[] {
  if (!Array.isArray(library)) throw new Error('Bibliothèque de jeux invalide');
  const covered = new Set(games.flatMap((game) => {
    if (!game.installed || game.error || !game.exec || !safePath(game.game_root)) return [];
    const root = game.game_root.replace(/\/+$/, '');
    const paths = [root + '/' + game.exec];
    if (game.gamedeck_executable) paths.push(root + '/' + game.gamedeck_executable);
    return paths;
  }));
  const out: AutoRow[] = [], seen = new Set<string>();
  for (const row of library.slice(0, 5000)) {
    const exe = row?.executable, root = row?.install_dir;
    if (!safePath(exe) || !safePath(root) || !/\.exe$/i.test(exe) || !exe.startsWith(root.replace(/\/+$/, '') + '/')) continue;
    if (seen.has(exe) || covered.has(exe)) continue;
    seen.add(exe);
    const profile = row?.onlinefix_profile && typeof row.onlinefix_profile === 'object' ? row.onlinefix_profile : null;
    const overrides = Array.isArray(profile?.dll_overrides) ? profile.dll_overrides.filter((item: unknown) => typeof item === 'string').slice(0, 16) : null;
    const storeId = Number.isInteger(row?.store_appid) && row.store_appid > 0 && row.store_appid < 2 ** 31 ? row.store_appid : null;
    // Older GameDeck rows carry the store App ID in Steam artwork, separate from the shortcut App ID.
    const artwork = !storeId && row?.artwork && typeof row.artwork === 'object' && !Array.isArray(row.artwork)
      ? Object.fromEntries(Object.entries(row.artwork).filter((entry): entry is [string, string] =>
        typeof entry[1] === 'string' && entry[1].length <= 1024 && /\/steam\/apps\/\d{1,9}\//.test(entry[1])))
      : null;
    out.push({ title: String(row?.title || exe.split('/').pop() || '').slice(0, 120), install_dir: root, executable: exe,
      ...(Number.isInteger(row?.steam_appid) && row.steam_appid > 0 ? { steam_appid: row.steam_appid } : {}),
      ...(storeId ? { store_appid: storeId } : {}),
      ...(artwork && Object.keys(artwork).length ? { artwork } : {}),
      ...(overrides ? { onlinefix_profile: { dll_overrides: overrides } } : {}),
      ...(row?.steam_split_screen === true ? { steam_split_screen: true } : {}),
      // GameDeck rc853: the edition found at install time (« microsoft-store », « gog »), a hint for the detection.
      ...(typeof row?.delivered_edition === 'string' && /^[a-z][a-z0-9-]{0,31}$/.test(row.delivered_edition)
        ? { delivered_edition: row.delivered_edition } : {}) });
  }
  return out.sort((a, b) => a.title.localeCompare(b.title));
}

/** The players' answers after an automatic session, as the backend reads them. */
export const ANSWERS: [string, string][] = [
  ['joue', 'Oui, on a joué ensemble : garder ce réglage'],
  ['separes', 'Le jeu tourne, mais on ne se retrouve pas'],
  ['manette', 'La manette ne répond pas : essayer la conversion clavier/souris'],
  ['image', 'Le jeu tourne, mais l’image reste noire, blanche ou figée'],
  // 19/12/2026: an interface cut off at the window's size gets a taller render (autoprofile « resolution »).
  ['coupee', 'Le jeu tourne, mais son interface est coupée'],
  ['rien', 'Le jeu n’a pas démarré'],
];

/** The question is asked once per attempt, after its session ended. */
export function pendingAttempt<T extends { created: number }>(attempt: T | null | undefined, sessionEnded: boolean, answered: number): T | null {
  return attempt && sessionEnded && attempt.created !== answered ? attempt : null;
}

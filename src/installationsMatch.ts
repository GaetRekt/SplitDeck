export type InstallationHandler = { id: string; name: string; exec?: string; error?: string; installation_bound?: boolean; game_root?: string; installation_error?: string };
export type InstallationChoice = { handler: string; game: string; title: string; executable: string };

/** The games whose installation was chosen by hand (« Détection automatique : … » gives theirs back): the selected game's
 *  apart, shown with the steps, and the others, folded (25/12/2026: 186 buttons stood between the steps and the settings). */
export function boundInstallations<T extends InstallationHandler>(games: T[], selected: string): { current: T | null; others: T[] } {
  const bound = games.filter((game) => game.installation_bound);
  return { current: bound.find((game) => game.id === selected) || null, others: bound.filter((game) => game.id !== selected) };
}

/** GameDeck rc734 get_library: explicit executable, not steam_appid (which may be a shortcut). */
export function installationChoices(games: InstallationHandler[], library: unknown): InstallationChoice[] {
  if (!Array.isArray(library)) throw new Error('Bibliothèque de jeux invalide');
  const out: InstallationChoice[] = [], seen = new Set<string>();
  for (const game of games.filter(g => g.exec && !g.error)) {
    for (const row of library.slice(0, 5000)) {
      const exe = row?.executable;
      if (typeof exe !== 'string' || !exe.startsWith('/') || exe.includes('\0') || exe.split('/').includes('..') || !exe.endsWith('/' + game.exec)) continue;
      const key = game.id + '\0' + exe;
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ handler: game.id, game: game.name, title: String(row.title || game.name).slice(0, 200), executable: exe });
    }
  }
  return out;
}
export type GameDeckLocation = { store_appid: number; install_dir: string; executable: string };

export async function gameDeckLocations(): Promise<GameDeckLocation[]> {
  try {
    const library = await (window as any).DeckyBackend.call('loader/call_plugin_method', 'GameDeck', 'get_library');
    if (!Array.isArray(library) || library.length > 5000) return [];
    return library.flatMap((row): GameDeckLocation[] => (
      Number.isInteger(row?.store_appid) && row.store_appid > 0 && row.store_appid < 2 ** 31
      && typeof row.install_dir === 'string' && row.install_dir.length <= 4096
      && typeof row.executable === 'string' && row.executable.length <= 4096
        ? [{ store_appid: row.store_appid, install_dir: row.install_dir, executable: row.executable }]
        : []));
  } catch {
    return [];
  }
}

/** « Duck Game · Duck Game » said once; the folder only when one game has several installations. */
export function choiceLabels(choices: InstallationChoice[], base: (name: string) => string): { title: string; folder: string }[] {
  const count = new Map<string, number>();
  for (const choice of choices) count.set(choice.handler, (count.get(choice.handler) || 0) + 1);
  return choices.map((choice) => {
    const game = base(choice.game), same = game.localeCompare(choice.title, undefined, { sensitivity: 'base' }) === 0;
    const parts = choice.executable.split('/').filter(Boolean);
    return { title: same ? game : `${choice.title} · ${game}`, folder: (count.get(choice.handler) || 0) > 1 ? parts[parts.length - 2] || '' : '' };
  });
}

/** The Steam shortcut that runs a session. Console style: no product name on screen, so
 *  it is named for the player in Steam's language; the plugin's name stays under « À propos » and in technical data.
 *  The shortcut is known by its identity (the App ID kept by the plugin, else its program and folder), never by name:
 *  an older install named it after the plugin, and it is renamed in place, App ID, artwork and launch options kept. */
export const SHORTCUT_NAMES = { fr: 'Jeu à deux', en: 'Two-player game' } as const;
/** The name given before 0.3.319, only recognised to rename it. */
export const LEGACY_SHORTCUT_NAME = 'SplitDeck';

export function shortcutName(language: 'fr' | 'en'): string {
  return SHORTCUT_NAMES[language] ?? SHORTCUT_NAMES.fr;
}

/** A name this plugin gave its shortcut (any language, or the old one): only those are renamed, never a player's own. */
export function isOwnShortcutName(name: unknown): boolean {
  return name === LEGACY_SHORTCUT_NAME || Object.values(SHORTCUT_NAMES).includes(name as any);
}

/** The name to set, or '' when the shortcut already has it or was renamed by the player. */
export function migratedName(current: unknown, language: 'fr' | 'en'): string {
  const wanted = shortcutName(language);
  return isOwnShortcutName(current) && current !== wanted ? wanted : '';
}

const unquote = (value: unknown) => String(value ?? '').trim().replace(/^"(.*)"$/, '$1').replace(/\/+$/, '');

/** Among Steam's non-Steam shortcuts (SteamClient.Apps.GetAllShortcuts), the App ID of the one that runs this plugin's
 *  sessions: same program and folder, the session runner in its launch options preferred. 0 when there is none. */
export function findOwnShortcut(shortcuts: unknown, exe: string, startDir: string): number {
  if (!Array.isArray(shortcuts) || !exe || !startDir) return 0;
  let found = 0, best = -1;
  for (const row of shortcuts) {
    const appid = Number(row?.appid) >>> 0;
    const data = row?.data || {};
    if (appid < 0x80000000) continue;
    if (unquote(data.strExePath) !== unquote(exe) || unquote(data.strStartDir ?? data.strShortcutPath) !== unquote(startDir)) continue;
    const options = String(data.strLaunchOptions ?? data.strArguments ?? '');
    const score = (options.includes('py_modules/splitdeck/runner.py') ? 2 : 0) + (isOwnShortcutName(data.strAppName) ? 1 : 0);
    if (score > best) { best = score; found = appid; }
  }
  return found;
}

/** Steam's non-Steam shortcut type in `appStore` (k_EAppTypeShortcut). */
const SHORTCUT_APP_TYPE = 1073741824;

/** When the kept App ID is lost and the client has no `GetAllShortcuts` (Steam client of 16/12/2026), the shortcut is
 *  found in Steam's library by one of the names this plugin gives it, the most played, else the last played (a lost
 *  id had added a second shortcut while the first kept its 118 hours). 0 when there is none. */
export function findShortcutByName(allApps: unknown): number {
  if (!Array.isArray(allApps)) return 0;
  let found = 0, best = -1;
  for (const app of allApps) {
    if (Number(app?.app_type) !== SHORTCUT_APP_TYPE || !isOwnShortcutName(app?.display_name)) continue;
    const appid = Number(app?.appid) >>> 0;
    if (appid < 0x80000000) continue;
    // Steam keeps no play time for shortcuts here: the last one played wins, play time first when there is some.
    const played = (Number(app?.minutes_playtime_forever) || 0) * 1e10 + (Number(app?.rt_last_time_played) || 0);
    if (played > best) { best = played; found = appid; }
  }
  return found;
}

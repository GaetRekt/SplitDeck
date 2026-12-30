export type SteamRuntime = { installed: boolean; regular_api_ready?: boolean; experimental_api_ready?: boolean };
export type SteamRequirements = { use_goldberg?: boolean; steam_api_paths?: string[]; steam_api_variant?: string };

/** Old installations remain usable; only handlers requesting extra libraries require completion. */
export function steamRuntimeReady(state: SteamRuntime, game: SteamRequirements): boolean {
  if (!game.use_goldberg) return true;
  if (!state.installed) return false;
  if (!game.steam_api_paths?.length) return true;
  return game.steam_api_variant === 'experimental' ? !!state.experimental_api_ready : !!state.regular_api_ready;
}

// SplitDeck ↔ DeckLink (provider contract 1, as ROMDeck and GameDeck use it; pure helpers, tested under Node).
// SplitDeck announces its session on `window` with `deck-presence:update` and answers `deck-presence:request`. A friend's
// DeckLink asks SplitDeck to join a session with its own event, `splitdeck:join` (GameDeck answers every
// `deck-presence:join` carrying a local game, whoever it is for); the answer and the steps go back on the shared
// `deck-presence:join-result` and `deck-presence:join-progress`, with the request's nonce.

export const PRESENCE_UPDATE = 'deck-presence:update';
export const PRESENCE_REQUEST = 'deck-presence:request';
export const SPLITDECK_JOIN = 'splitdeck:join';
export const JOIN_RESULT = 'deck-presence:join-result';
export const JOIN_PROGRESS = 'deck-presence:join-progress';

export type LanInfo = { address: string; port: number; protocol: 'udp' | 'tcp'; store_appid: number; game: string };
export type Activity = {
  state: 'running' | 'stopped' | 'idle'; game: string; mode?: string; version?: string; players?: number; joinability?: string; joinReason?: string;
  lanInfo?: LanInfo; releaseInfo?: { version: string; source: string; release: string };
};

/** The event detail DeckLink reads (`activity` left out when idle, as the contract says). 30/12/2026: `game` is the game's
 *  own title (« Hypersomnia »), `mode` « Écran partagé · 2 joueurs » apart (also the start of `joinReason`), and
 *  `releaseInfo` the game's version, sent only when the backend knows it (SplitDeck's version is `providerVersion`). */
export function presenceDetail(activity: Activity, version: string, appid: number, at: number, nonce: string): Record<string, unknown> {
  const state = activity.state;
  const base = { contract: 1, provider: 'splitdeck', providerVersion: version, at, nonce, appid: state === 'idle' ? 0 : appid >>> 0, state };
  if (state === 'idle') return base;
  return { ...base, activity: {
    game: activity.game,
    ...(state === 'running' && activity.mode ? { mode: activity.mode } : {}),
    joinability: activity.joinability || 'unavailable', joinReason: activity.joinReason || '',
    ...(activity.lanInfo ? { lanInfo: activity.lanInfo } : {}),
    ...(activity.releaseInfo ? { releaseInfo: activity.releaseInfo } : {}),
  } };
}

/** What changes the announcement (the time and nonce do not): a new event only when this changes. */
export function presenceKey(activity: Activity, appid: number): string {
  return JSON.stringify([activity.state, appid >>> 0, activity.game, activity.players || 0, activity.joinability || '', activity.lanInfo || null]);
}

const IPV4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/;
/** Private or loopback IPv4 (DeckLink's rule): a friend's game on this network, or the local end of DeckLink's tunnel. */
export function privateIpv4(value: unknown): string {
  const text = typeof value === 'string' ? value.trim() : '';
  const match = IPV4.exec(text);
  if (!match) return '';
  const parts = match.slice(1).map(Number);
  if (parts.some((part, index) => part > 255 || String(part) !== match[index + 1])) return '';
  const [a, b] = parts;
  return a === 10 || a === 127 || (a === 172 && b >= 16 && b <= 31) || (a === 192 && b === 168) ? text : '';
}

/** A join request from DeckLink, or null (the backend checks the target again before anything starts). */
export function readJoinRequest(detail: unknown): { nonce: string; lan: LanInfo } | null {
  const raw = detail && typeof detail === 'object' ? detail as Record<string, any> : null;
  if (!raw || raw.contract !== 1 || typeof raw.nonce !== 'string' || !/^[A-Za-z0-9_-]{8,64}$/.test(raw.nonce)) return null;
  const lan = raw.lan && typeof raw.lan === 'object' ? raw.lan : null;
  const address = privateIpv4(lan?.address), port = Number(lan?.port), store = Number(lan?.store_appid ?? 0);
  if (!address || !Number.isInteger(port) || port < 1 || port > 65535 || (lan.protocol !== 'udp' && lan.protocol !== 'tcp')) return null;
  return { nonce: raw.nonce, lan: { address, port, protocol: lan.protocol, store_appid: Number.isInteger(store) && store >= 0 && store <= 0xffffffff ? store : 0,
    game: typeof lan.game === 'string' ? lan.game.slice(0, 120) : '' } };
}

export function joinResult(nonce: string, ok: boolean, text: { name?: string; note?: string; error?: string }): Record<string, unknown> {
  return { contract: 1, provider: 'splitdeck', nonce, ok, ...(ok ? { name: text.name || '', note: text.note || '' } : { error: text.error || 'Jonction impossible' }) };
}

export function joinProgress(nonce: string, step: 'starting' | 'session' | 'joined', text = ''): Record<string, unknown> {
  return { contract: 1, provider: 'splitdeck', nonce, step, ...(text ? { text } : {}) };
}

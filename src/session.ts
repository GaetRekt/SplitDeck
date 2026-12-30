// Pure helpers of the session setup (tested under Node).

export type Controller = { id: string; event: string; name: string; ident: string; steam_virtual: boolean; rumble?: boolean };
export type Seat = { name: string; controller: string };
export type Session = { state: string; game?: string; players?: number; active_players?: number; code?: number;
  instance_codes?: (number | null)[]; stop_requested?: boolean; error?: string; end_reason?: string; updated?: number;
  started?: number; plan_created?: number; server_ended?: { code: number; at: number }; network_ended?: { code: number; at: number } };

/** Hotplug preserves surviving assignments and names; only unassigned seats get free pads. */
export function reconcileSeats(previous: Seat[], count: number, controllers: Controller[], names: (n: number) => string): Seat[] {
  const available = new Set(controllers.map((pad) => pad.id));
  const taken = new Set<string>();
  const next = Array.from({ length: count }, (_, index) => {
    const old = previous[index];
    const id = old && available.has(old.controller) && !taken.has(old.controller) ? old.controller : '';
    if (id) taken.add(id);
    return { name: old?.name || names(index + 1), controller: id };
  });
  const free = autoSeats(controllers.length, controllers, names).map((seat) => seat.controller).filter((id) => !taken.has(id));
  for (const seat of next) if (!seat.controller) seat.controller = free.shift() || '';
  return next.length === previous.length && next.every((seat, i) => seat.name === previous[i].name && seat.controller === previous[i].controller) ? previous : next;
}

/** A clean exit is also visible, without calling it a crash. */
export function endedInstances(session: Session): { slot: number; code: number }[] {
  if (session.state !== 'running' || session.stop_requested) return [];
  return (session.instance_codes || []).flatMap((code, index) => code === null ? [] :
    [{ slot: index + 1, code: code < 0 ? 128 - code : code }]);
}

/** Steam can keep its shortcut active after a runner crash; stopping must remain available. */
export function canStopSession(state: string, steamRunning: boolean): boolean {
  return steamRunning || state === 'running' || state === 'starting';
}

/** Default seats: one controller each, physical controllers first, in the order the console lists them. */
export function autoSeats(count: number, controllers: Controller[], names: (n: number) => string): Seat[] {
  const ordered = [...controllers].sort((a, b) => Number(a.steam_virtual) - Number(b.steam_virtual));
  return Array.from({ length: count }, (_, index) => ({ name: names(index + 1), controller: ordered[index]?.id || '' }));
}

/** The next controller for a seat (◀ ▶), skipping the ones other seats already hold. */
export function cycleController(seats: Seat[], index: number, controllers: Controller[], step: 1 | -1): Seat[] {
  const taken = new Set(seats.filter((_, other) => other !== index).map((seat) => seat.controller));
  const free = controllers.filter((row) => !taken.has(row.id));
  if (!free.length) return seats;
  const current = free.findIndex((row) => row.id === seats[index].controller);
  const next = free[(current + step + free.length) % free.length];
  return seats.map((seat, other) => (other === index ? { ...seat, controller: next.id } : seat));
}

/** A controller a player pressed A on goes to that seat; a seat that had it gets the one this seat left. */
export function assignPressed(seats: Seat[], index: number, controllerId: string): Seat[] {
  const previous = seats[index].controller;
  return seats.map((seat, other) => {
    if (other === index) return { ...seat, controller: controllerId };
    if (seat.controller === controllerId) return { ...seat, controller: previous };
    return seat;
  });
}

/** Why the session cannot start yet, or '' when it can. */
export function blocker(seats: Seat[]): 'missing' | 'duplicate' | '' {
  if (seats.some((seat) => !seat.controller)) return 'missing';
  const ids = seats.map((seat) => seat.controller);
  return new Set(ids).size !== ids.length ? 'duplicate' : '';
}

/** Cells of a layout as fractions, for the preview (same table as the backend). */
export const PREVIEW: Record<string, [number, number, number, number][]> = {
  '1': [[0, 0, 1, 1]],
  '2h': [[0, 0, 1, .5], [0, .5, 1, .5]],
  '2v': [[0, 0, .5, 1], [.5, 0, .5, 1]],
  '3t': [[0, 0, 1, .5], [0, .5, .5, .5], [.5, .5, .5, .5]],
  '3l': [[0, 0, .5, 1], [.5, 0, .5, .5], [.5, .5, .5, .5]],
  '3c': [[0, 0, 1 / 3, 1], [1 / 3, 0, 1 / 3, 1], [2 / 3, 0, 1 / 3, 1]],
  '4': [[0, 0, .5, .5], [.5, 0, .5, .5], [0, .5, .5, .5], [.5, .5, .5, .5]],
};

/** « Microsoft X-Box 360 pad 0 » → « Xbox »: the family a player recognises; another name without its trailing index. */
const PAD_FAMILIES: [RegExp, string][] = [
  [/x-?box|xinput/i, 'Xbox'], [/dualsense|dualshock|playstation|sony|\bps[345]\b/i, 'PlayStation'],
  [/nintendo|switch|joy-?con/i, 'Nintendo'], [/8bitdo/i, '8BitDo'], [/steam deck|steam controller|valve/i, 'Steam'],
];
export function padFamily(name: string): string {
  for (const [pattern, family] of PAD_FAMILIES) if (pattern.test(name || '')) return family;
  return String(name || '').replace(/\s+\d+$/, '').trim().slice(0, 24);
}

/** The session log's lines for the quick access panel, each one a focusable row (blank lines dropped). */
export function logLines(text: string): string[] {
  return String(text || '').split(/\r?\n/).map((line) => line.trimEnd()).filter(Boolean);
}

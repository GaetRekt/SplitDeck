// The console's single notification queue (ConsoleDeck, contract 1): a host under Symbol.for('nova.notify') with
// send(note) → true when it takes the note. Without a host, or when it refuses, the caller draws its own toast.
export const NOVA_NOTIFY = Symbol.for('nova.notify');
/** Sound follows importance (console style): info is silent, action and error a short sound, call the ring. */
export type NovaLevel = 'info' | 'action' | 'error' | 'call';
export type NovaNote = { source: string; title: string; body?: string; level?: NovaLevel; urgent?: boolean; key?: string };

export function novaSend(note: NovaNote, scope: any = globalThis): boolean {
  try {
    const host = scope?.[NOVA_NOTIFY];
    if (!host || typeof host !== 'object' || typeof host.send !== 'function' || !(Number(host.version) >= 1)) return false;
    return host.send(note) === true;
  } catch { return false; }
}

/** Steam's own toast when no host takes the note. ToastMiscShort (7) plays nothing in Game Mode: never asked for;
 *  ToastMisc (6) for a short sound, ToastMessage (4) for a call, no sound for an information. */
export function fallbackToast(note: NovaNote): { title: string; body: string; playSound: boolean; sound?: number } {
  const level = note.level || 'info';
  if (level === 'info') return { title: note.title, body: note.body || '', playSound: false };
  return { title: note.title, body: note.body || '', playSound: true, sound: level === 'call' ? 4 : 6 };
}

/** The trial mark read by ConsoleDeck: while a test sets `SplitDeckTrial` on Steam's window, SplitDeck says nothing
 *  itself (no queue note, no toast, no sound), so a trial leaves nothing behind on the player's console; under 'wake' the
 *  note still goes to the console's queue only. */
export const TRIAL_MARK = 'SplitDeckTrial';
export function trialActive(scope: any = globalThis): boolean {
  try { return Boolean(scope?.[TRIAL_MARK]); } catch { return false; }
}

export function trialWake(scope: any = globalThis): boolean {
  try { return scope?.[TRIAL_MARK] === 'wake'; } catch { return false; }
}

/** A mark still set when the plugin loads comes from an interrupted trial: cleared, with one line in the log, so the
 *  plugin is not left silent. True when it was set. */
export function clearStaleTrialMark(scope: any = globalThis, log: (line: string) => void = console.info): boolean {
  if (!trialActive(scope)) return false;
  try { delete scope[TRIAL_MARK]; } catch { /* read-only: set to 0 below */ }
  try { if (scope[TRIAL_MARK]) scope[TRIAL_MARK] = 0; } catch { /* nothing more to do */ }
  log(`[SplitDeck] trial mark ${TRIAL_MARK} was still set at load; cleared`);
  return true;
}

/** One notification: the queue when it runs, else Steam's toaster (passed in, so this file stays testable under Node).
 *  Nothing at all under the trial mark. */
export function notifyWith(note: NovaNote, toast: (data: any) => unknown, scope: any = globalThis): void {
  if (trialActive(scope)) {
    // ConsoleDeck 0.34.0: 'wake' asks for the real wake-up path: the queue draws the note and keeps nothing; no Steam toast.
    if (trialWake(scope)) novaSend(note, scope);
    return;
  }
  if (novaSend(note, scope)) return;
  try { toast(fallbackToast(note)); } catch { /* no toaster: the page shows the state itself */ }
}

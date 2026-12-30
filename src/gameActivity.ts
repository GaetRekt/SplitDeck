/** Pause page work for any running Steam game; resume from Steam's lifetime notifications. */
export function watchGameActivity(change: (running: boolean) => void, win: any = window): () => void {
  const running = new Set<number>();
  const read = () => {
    running.clear();
    for (const app of win.SteamUIStore?.RunningApps || []) if (Number(app?.appid)) running.add(Number(app.appid) >>> 0);
  };
  read();
  let last = running.size > 0, stopped = false;
  change(last);
  const emit = () => { const value = running.size > 0; if (!stopped && value !== last) { last = value; change(value); } };
  let subscription: { unregister?: () => void } | undefined;
  try {
    subscription = win.SteamClient?.GameSessions?.RegisterForAppLifetimeNotifications?.((note: any) => {
      const id = Number(note?.unAppID ?? note?.nAppID ?? 0) >>> 0;
      if (!id) return;
      if (note.bRunning) running.add(id); else running.delete(id);
      emit();
    });
  } catch {}
  // Old clients without the notification API only inspect the running-app list, never the DOM.
  const timer = subscription ? undefined : win.setInterval(() => { read(); emit(); }, 1000);
  return () => { stopped = true; if (timer !== undefined) win.clearInterval(timer); subscription?.unregister?.(); };
}

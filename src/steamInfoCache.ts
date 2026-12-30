import type { SteamPageInfo } from './steamPageText';

/** Short-lived UI data only. Preparing a session always validates files again in the backend. */
export class SteamInfoCache {
  private index: { at: number; ids: Set<number> } | null = null;
  private indexPending: Promise<Set<number>> | null = null;
  private values = new Map<number, { at: number; value: SteamPageInfo }>();
  private pending = new Map<number, Promise<SteamPageInfo>>();
  private ids: () => Promise<number[]>;
  private detail: (id: number) => Promise<SteamPageInfo>;
  private now: () => number;
  constructor(ids: () => Promise<number[]>, detail: (id: number) => Promise<SteamPageInfo>, now = Date.now) {
    this.ids = ids; this.detail = detail; this.now = now;
  }
  private async supported(): Promise<Set<number>> {
    if (this.index && this.now() - this.index.at < 10000) return this.index.ids;
    if (!this.indexPending) this.indexPending = this.ids().then(ids => {
      const result = new Set(ids); this.index = { at: this.now(), ids: result }; return result;
    }).finally(() => { this.indexPending = null; });
    return this.indexPending;
  }
  async get(id: number): Promise<SteamPageInfo> {
    if (!(await this.supported()).has(id)) return { splitdeck: false };
    const cached = this.values.get(id);
    if (cached && this.now() - cached.at < 10000) return cached.value;
    if (!this.pending.has(id)) this.pending.set(id, this.detail(id).then(value => {
      if (this.values.size >= 128) this.values.delete(this.values.keys().next().value!);
      this.values.set(id, { at: this.now(), value }); return value;
    }).finally(() => { this.pending.delete(id); }));
    return this.pending.get(id)!;
  }
}

import { callable, routerHook } from '@decky/api';
import { afterPatch, appDetailsClasses, basicAppDetailsSectionStylerClasses, createReactTreePatcher, DialogButton, findInReactTree, Focusable, Navigation, playSectionClasses } from '@decky/ui';
import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { t } from './i18n';
import { steamPageLine, type SteamPageInfo } from './steamPageText';
import { useSteamPageNav } from './steamPageNav';
import { watchGameActivity } from './gameActivity';
import { SteamInfoCache } from './steamInfoCache';
import { gameDeckLocations, type GameDeckLocation } from './installationsMatch';

/** « Écran partagé » on the Steam page of a game SplitDeck has a handler for. Same placement as ROMDeck
 *  and GameDeck (a block right after Steam's Play row, its own markers so the three patch the page side by side). Nothing
 *  for any other game: the backend answers { splitdeck: false }. */
const ROUTE = '/library/app/:appid';
const MARK = '__splitdeckDetailsPatched';
const KEY = 'splitdeck-steam-page-';
export const SPLITDECK_ROUTE = '/splitdeck';

const steamPageInfo = callable<[number, GameDeckLocation[]], SteamPageInfo>('steam_page_info');
const steamHandlerIds = callable<[], number[]>('steam_handler_ids');
const cache = new SteamInfoCache(steamHandlerIds, async (id) => {
  const info = await steamPageInfo(id, []);
  if (!info.splitdeck || info.installed) return info;
  const locations = (await gameDeckLocations()).filter(game => game.store_appid === id);
  return locations.length ? steamPageInfo(id, locations) : info;
});

/** The game the SplitDeck page opens with, chosen from a Steam page. */
let pendingGame = '';
export function takePendingGame(): string { const value = pendingGame; pendingGame = ''; return value; }

function appIdOf(ret: any): number {
  const node = findInReactTree(ret, (x: any) => x?.props?.children?.props?.overview != null) as any;
  return Number(node?.props?.children?.props?.overview?.appid || 0);
}

function isPlayNode(node: any): boolean {
  const name = typeof node?.props?.className === 'string' ? node.props.className : '';
  const container = (playSectionClasses as any)?.Container, section = (basicAppDetailsSectionStylerClasses as any)?.PlaySection;
  return !!name && ((!!container && name.includes(container)) || (!!section && name.includes(section)));
}

export function SteamPagePanel({ appId }: { appId: number }) {
  const [info, setInfo] = useState<SteamPageInfo | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let live = true;
    setInfo(null);
    const unwatch = watchGameActivity(running => {
      if (!running) void cache.get(appId).then(value => { if (live) setInfo(value); }).catch(() => undefined);
    });
    return () => { live = false; unwatch(); };
  }, [appId]);
  useSteamPageNav(panelRef, !!info?.splitdeck, '.splitdeck-steam-page-actions button:not(:disabled)');
  if (!info?.splitdeck) return null;
  const open = () => { pendingGame = info.id || ''; Navigation.Navigate(SPLITDECK_ROUTE); };
  return <Focusable ref={panelRef as any} className="splitdeck-steam-page" style={{ margin: '6px 2.8vw 12px', padding: '12px 18px', borderRadius: 6,
    background: 'rgba(13, 18, 24, 0.72)', color: '#e6eef4', display: 'flex', alignItems: 'center', gap: 16, flexWrap: 'wrap', boxSizing: 'border-box',
    scrollMarginTop: 56, scrollMarginBottom: 56 }}>
    <Focusable className="splitdeck-steam-page-actions" style={{ display: 'flex', gap: 10 }} flow-children="row">
      <DialogButton className="splitdeck-steam-page-open" style={{ width: 'auto', minWidth: 220 }} disabled={!info.installed} onClick={open}>
        {t('Jouer à deux')}</DialogButton>
    </Focusable>
    <div style={{ fontSize: 16, opacity: 0.85, flex: '1 1 260px' }}>{steamPageLine(info)}</div>
  </Focusable>;
}

/** Placed in the DOM right after Steam's Play row when the React tree has no Play node to put it after (ROMDeck's way). */
export function settledAfter(row: Element, node: Element): boolean {
  if (node.parentElement !== row.parentElement) return false;
  for (let element = row.nextElementSibling; element; element = element.nextElementSibling) {
    if (element === node) return true;
    if (!Array.from(element.attributes).some((attribute) => /^data-[a-z0-9-]*host$/.test(attribute.name))) return false;
  }
  return false;
}

function PlayRowPortal({ children }: { children: ReactNode }) {
  const bridge = useRef<HTMLSpanElement>(null);
  const [host, setHost] = useState<HTMLElement | null>(null);
  useLayoutEffect(() => {
    const marker = bridge.current, doc = marker?.ownerDocument, win = doc?.defaultView;
    if (!marker || !doc || !win) return;
    const names = [(basicAppDetailsSectionStylerClasses as any)?.PlaySection, (playSectionClasses as any)?.Container].filter(Boolean);
    const node = doc.createElement('div');
    node.dataset.splitdeckPlayRowHost = '1'; node.style.width = '100%'; node.style.boxSizing = 'border-box';
    let paused = false;
    let alive = true, observer: MutationObserver | null = null, watched: Node | null = null, timer = 0, delay = 1000;
    const place = () => {
      if (!alive || paused) return;
      const root = marker.closest<HTMLElement>(`.${(appDetailsClasses as any)?.InnerContainer}`) || doc.body;
      const row = names.map((name) => root.querySelector<HTMLElement>(`.${name}`)).find(Boolean) || null;
      if (row?.parentElement) {
        if (!settledAfter(row, node) && !node.contains(doc.activeElement)) { row.parentElement.insertBefore(node, row.nextSibling); delay = 1000; }
        else delay = Math.min(8000, delay * 2);
        if (watched !== row.parentElement) { observer?.disconnect(); watched = row.parentElement; observer = new win.MutationObserver(() => place()); observer.observe(row.parentElement, { childList: true }); }
        setHost((current) => current || node);
      }
      win.clearTimeout(timer); timer = win.setTimeout(place, delay);
    };
    const unwatch = watchGameActivity(running => {
      paused = running; win.clearTimeout(timer);
      if (running) { observer?.disconnect(); watched = null; } else place();
    });
    return () => { alive = false; unwatch(); win.clearTimeout(timer); observer?.disconnect(); node.remove(); setHost(null); };
  }, []);
  return <><span ref={bridge} aria-hidden="true" style={{ display: 'none' }}/>{host ? createPortal(children, host) : null}</>;
}

function playAnchor(value: any, depth = 0): { owner: any[]; index: number } | null {
  if (depth > 10 || value == null) return null;
  const children = Array.isArray(value) ? value : value?.props?.children;
  if (Array.isArray(children)) {
    let last = -1;
    children.forEach((child: any, index: number) => { if (isPlayNode(child)) last = index; });
    if (last >= 0) return { owner: children, index: last };
    for (const child of children) { const found = playAnchor(child, depth + 1); if (found) return found; }
    return null;
  }
  return playAnchor(children, depth + 1);
}

export function applySteamPagePatch(): { remove: () => void } {
  let token: any;
  const patched = new Set<any>();
  const unpatches = new Set<any>();
  const patch = (tree: any) => {
    const route = findInReactTree(tree, (x: any) => typeof x?.renderFunc === 'function') as any;
    if (!route || route.renderFunc?.[MARK]) return tree;
    const patcher = createReactTreePatcher(
      [(inner: any) => findInReactTree(inner, (x: any) => x?.props?.children?.props?.overview != null)?.props?.children],
      (_args: any[], ret: any) => {
        try {
          const appId = appIdOf(ret);
          if (!appId) return ret;
          const container = findInReactTree(ret, (x: any) => Array.isArray(x?.props?.children) && typeof x?.props?.className === 'string'
            && !!appDetailsClasses?.InnerContainer && x.props.className.includes(appDetailsClasses.InnerContainer)) as any;
          const children = container?.props?.children;
          if (!Array.isArray(children)) return ret;
          for (let index = children.length - 1; index >= 0; index--)
            if (String(children[index]?.key || '').startsWith(KEY)) children.splice(index, 1);
          const panel = <SteamPagePanel key={`${KEY}${appId}-panel`} appId={appId}/>;
          const anchor = playAnchor(children);
          if (anchor) for (let index = anchor.owner.length - 1; index >= 0; index--)
            if (String(anchor.owner[index]?.key || '').startsWith(KEY)) { anchor.owner.splice(index, 1); if (index < anchor.index) anchor.index -= 1; }
          if (anchor) anchor.owner.splice(anchor.index + 1, 0, panel);
          else children.splice(Math.min(2, children.length), 0, <PlayRowPortal key={`${KEY}${appId}`}>{panel}</PlayRowPortal>);
        } catch (error) { console.warn('[SplitDeck] Steam page patch', error); }
        return ret;
      });
    const unpatch = afterPatch(route, 'renderFunc', patcher) as any;
    if (unpatch?.unpatch) unpatches.add(unpatch);
    route.renderFunc[MARK] = true;
    patched.add(route.renderFunc);
    return tree;
  };
  try { token = routerHook.addPatch(ROUTE, patch as any); } catch (error) { console.error('[SplitDeck] Steam page route patch', error); }
  return { remove: () => {
    try { if (token) routerHook.removePatch(ROUTE, token); } catch { /* already gone */ }
    for (const fn of patched) { try { delete fn[MARK]; } catch { /* frozen */ } }
    for (const item of unpatches) { try { item.unpatch?.(); } catch { /* already restored */ } }
    patched.clear(); unpatches.clear();
  } };
}

import { useEffect, type RefObject } from 'react';
import { getGamepadNavigationTrees } from '@decky/ui';
import { navigationIndex, focusFromIndex } from './navIndex';
import { watchGameActivity } from './gameActivity';

import { downFromBelow, nearestAction, steamPageNavPlan, type Box } from './steamPageNavPlan';
const DIR_UP = 9, DIR_DOWN = 10;
// end of the pure part

export function takeNavFocus(element: HTMLElement | null, nodes = navNodes()): boolean {
  return focusFromIndex(element, nodes);
}

function box(element: Element): Box | null {
  try { const r = element.getBoundingClientRect(); return r.width > 0 && r.height > 0 ? { top: r.top, bottom: r.bottom, left: r.left, right: r.right } : null; }
  catch { return null; }
}

/** Every element Steam's navigation knows, with its node (one walk per press). */
function navNodes(): Map<Element, any> {
  try { return navigationIndex(getGamepadNavigationTrees() || []); }
  catch { return new Map(); }
}

/** Steam's focusable leaves drawn on the page (containers and panels left out), outside the block.
 *  « STEAM CLOUD: UP TO DATE », drawn right under the block, is `focusable: false`; counted as the row below, Up from the
 *  row Steam really goes to (« Yes ») skipped the block. */
function steamLeaves(doc: Document, block: HTMLElement, nodes: Map<Element, any>): { element: HTMLElement; box: Box }[] {
  const out: { element: HTMLElement; box: Box }[] = [];
  for (const element of Array.from(doc.querySelectorAll<HTMLElement>('.Focusable'))) {
    if (block.contains(element) || element.querySelector('.Focusable')) continue;
    if (nodes.get(element)?.m_Properties?.focusable === false) continue;
    const found = box(element);
    if (found && found.bottom - found.top < 200) out.push({ element, box: found });
  }
  return out;
}

export function useSteamPageNav(blockRef: RefObject<HTMLElement | null>, ready: boolean, actionsSelector: string) {
  useEffect(() => {
    const block = blockRef.current, doc = block?.ownerDocument;
    if (!ready || !block || !doc) return;
    let paused = false;
    const unwatch = watchGameActivity(value => { paused = value; });
    let below: { at: number; origin: HTMLElement } | null = null;
    const onButton = (evt: any) => {
      if (paused) return;
      const button = Number(evt?.detail?.button ?? -1);
      if (button !== DIR_UP && button !== DIR_DOWN) return;
      const target = (evt?.target as HTMLElement | null)?.closest?.('.Focusable') as HTMLElement | null || doc.querySelector<HTMLElement>('.gpfocus');
      const area = box(block), origin = target && box(target);
      if (!target || !area || !origin) return;
      if (!block.contains(target) && downFromBelow(button, origin, area)) { below = { at: Date.now(), origin: target }; return; }
      const nodes = navNodes();
      const leaves = steamLeaves(doc, block, nodes);
      const plan = steamPageNavPlan(button, origin, block.contains(target), area, leaves.map(item => item.box),
        leaves.map(item => item.element.getAttribute('role') === 'tab' && item.element.getAttribute('aria-selected') === 'true'));
      if (!plan) return;
      const actions = Array.from(block.querySelectorAll<HTMLElement>(actionsSelector));
      const dest = plan.kind === 'enter' ? actions[nearestAction(origin, actions.map(box))] : leaves[plan.index].element;
      if (!dest || !takeNavFocus(dest, nodes)) return;
      try { evt.preventDefault?.(); evt.stopPropagation?.(); evt.stopImmediatePropagation?.(); } catch {}
    };
    // With the focus on the actions, Steam scrolled only to them and the facts and the
    // description stayed below the screen, never seen (nothing in them takes the focus). The whole block is shown.
    let timer = 0;
    // Steam moves the focus while it dispatches the press, before this page's listener sees it: the check waits a turn.
    const reveal = () => {
      if (paused) return;
      window.clearTimeout(timer);
      timer = window.setTimeout(() => {
        if (paused) return;
        if (below && Date.now() - below.at < 500) { const back = below.origin; below = null; takeNavFocus(back); return; }
        timer = window.setTimeout(() => { if (paused) return; try { block.scrollIntoView({ block: 'nearest' }); } catch {} }, 90);
      }, 0);
    };
    block.addEventListener('focusin', reveal);
    doc.addEventListener('vgp_onbuttondown', onButton, true);
    return () => { unwatch(); window.clearTimeout(timer); block.removeEventListener('focusin', reveal); doc.removeEventListener('vgp_onbuttondown', onButton, true); };
  }, [ready]);
}

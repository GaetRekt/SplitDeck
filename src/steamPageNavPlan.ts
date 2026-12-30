// Pure part of the Steam page navigation (tested under Node), adapted from ROMDeck (MIT).
export const DIR_UP = 9, DIR_DOWN = 10;
/** Farthest gap, in pixels, between the block and the Steam control it hands the focus to (GameDeck uses the same). */
const NEAR = 360;

export type Box = { top: number; bottom: number; left: number; right: number };
export type NavPlan = { kind: 'enter' } | { kind: 'leave'; index: number } | null;

/** Steam's row drawn right above (dir -1) or right below (dir 1) the block: the leaves nearest to it, within NEAR. */
function nearestRow(block: Box, leaves: Box[], dir: number): number[] {
  const gaps = leaves.map(box => dir < 0 ? block.top - box.bottom : box.top - block.bottom);
  const near = gaps.map((gap, index) => ({ gap, index })).filter(item => item.gap >= -4 && item.gap <= NEAR);
  if (!near.length) return [];
  const best = Math.min(...near.map(item => item.gap));
  return near.filter(item => item.gap <= best + 24).map(item => item.index);
}

/** Adapted from ROMDeck (MIT). One controller press on Steam's game page (pure, tested under Node). The block is drawn by a portal after
 *  Steam's Play row, outside the place Steam's navigation gives it: Play ↓ the block ↓ Steam's tabs, and back up, are
 *  resolved from what is drawn. Up from the block goes to the leftmost control of the row above (Steam's Play), Down to
 *  the control of the row below nearest to the one left. Nothing near: Steam keeps the press. */
export function steamPageNavPlan(button: number, origin: Box, inBlock: boolean, block: Box, leaves: Box[], selected: boolean[] = []): NavPlan {
  if (button !== DIR_UP && button !== DIR_DOWN) return null;
  const dir = button === DIR_DOWN ? 1 : -1;
  if (inBlock) {
    const row = nearestRow(block, leaves, dir);
    if (!row.length) return null;
    // Down onto Steam's tabs: the open one, as Steam does, not the nearest (it would switch the tab).
    const open = dir > 0 ? row.find(index => selected[index]) : undefined;
    if (open !== undefined) return { kind: 'leave', index: open };
    const centre = (origin.left + origin.right) / 2;
    const score = (index: number) => dir < 0 ? leaves[index].left : Math.abs((leaves[index].left + leaves[index].right) / 2 - centre);
    return { kind: 'leave', index: row.reduce((best, index) => score(index) < score(best) ? index : best) };
  }
  // Steam side: only a control of the row drawn right above (Down) or right below (Up) enters the block.
  const row = nearestRow(block, leaves, -dir);
  const gap = dir > 0 ? block.top - origin.bottom : origin.top - block.bottom;
  if (gap < -4 || gap > NEAR || !row.length) return null;
  const rowGap = Math.min(...row.map(index => dir > 0 ? block.top - leaves[index].bottom : leaves[index].top - block.bottom));
  return gap <= rowGap + 24 ? { kind: 'enter' } : null;
}
/** Entering the block: the action drawn nearest, across, to the control left (Steam's gear, right, gives the last one). */
export function nearestAction(origin: Box, actions: (Box | null)[]): number {
  const centre = (origin.left + origin.right) / 2;
  let best = -1, score = Infinity;
  actions.forEach((item, index) => {
    if (!item) return;
    const distance = Math.max(0, item.left - centre, centre - item.right);
    if (distance < score) { score = distance; best = index; }
  });
  return best;
}
/** Steam's navigation tree has the block after the tabs (the block is drawn by a portal higher up): Down from a tab
 *  with nothing under it took the focus up into the block, and the page jumped up and down (empty
 *  « Activity »). A Down pressed below the block never lands in it. */
export function downFromBelow(button: number, origin: Box, block: Box): boolean {
  return button === DIR_DOWN && origin.top >= block.bottom - 4;
}

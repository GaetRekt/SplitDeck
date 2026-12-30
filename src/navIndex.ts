/** One bounded traversal, reused to select a destination and to focus its nearest navigation ancestor. */
export function navigationIndex(trees: any[]): Map<Element, any> {
  const out = new Map<Element, any>(), seen = new Set<any>();
  const stack = trees.map(tree => tree?.m_Root || tree?.Root).filter(Boolean);
  while (stack.length && seen.size < 20000) {
    const node = stack.pop(); if (!node || seen.has(node)) continue; seen.add(node);
    const element = node.m_element || node.Element; if (element) out.set(element, node);
    for (const child of node.m_rgChildren || node.Children || []) stack.push(child);
  }
  return out;
}

export function focusFromIndex(element: HTMLElement | null, nodes: Map<Element, any>): boolean {
  for (let target = element, depth = 0; target && depth < 4; target = target.parentElement, depth++) {
    const node = nodes.get(target); if (!node) continue;
    try {
      if (typeof node.BTakeFocus === 'function') return node.BTakeFocus(3) !== false;
      if (typeof node.TakeFocus === 'function') { node.TakeFocus(3); return true; }
    } catch { return false; }
  }
  return false;
}

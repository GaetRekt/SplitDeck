import { DialogButton, Focusable } from '@decky/ui';
import { useState, type ReactNode } from 'react';

/** Secondary actions: contained width, text to the left (full-width buttons read as bars). */
export const SECONDARY = { width: 'auto', minWidth: 0, maxWidth: '100%', alignSelf: 'flex-start', padding: '10px 20px', textAlign: 'left' } as const;

/** A folded section (« Détails techniques », « Paramètres », « Avancé »): closed by default, out of the way of the steps. */
export function Fold({ label, openLabel, className, children }: { label: string; openLabel: string; className?: string; children: () => ReactNode }) {
  const [open, setOpen] = useState(false);
  return <Focusable flow-children="column" style={{ display: 'flex', flexDirection: 'column', alignItems: 'flex-start', gap: 8, marginTop: 14 }}>
    <DialogButton className={`splitdeck-secondary ${className || ''}`} style={SECONDARY} aria-expanded={open} onClick={() => setOpen(!open)}>
      {open ? openLabel : label}</DialogButton>
    {open && children()}
  </Focusable>;
}

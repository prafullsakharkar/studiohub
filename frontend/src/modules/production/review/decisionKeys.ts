import type { Decision } from '@/api/production/review';

const KEYS: Record<string, Decision> = { a: 'approve', r: 'retake', k: 'keep_going' };

/**
 * A `keydown` listener for A, R and K. Silent while something is being typed or a dialog is open, for a held key or one
 * with a modifier, and right after G: "g a" and "g r" go to other pages (`useKeyboardNavigation`).
 */
export function decisionKey(decide: (decision: Decision) => void) {
  let afterG = 0;
  return (event: KeyboardEvent): void => {
    const target = event.target instanceof Element ? event.target : null;
    if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
    if (target?.closest('input, select, textarea, [contenteditable="true"], [role="combobox"], [role="listbox"]') || document.querySelector('[role="dialog"]')) return;
    const key = event.key.toLowerCase();
    const goTo = Date.now() - afterG < 1000;
    afterG = key === 'g' && !goTo ? Date.now() : 0;
    const decision = KEYS[key];
    if (!decision || goTo) return;
    event.preventDefault();
    decide(decision);
  };
}

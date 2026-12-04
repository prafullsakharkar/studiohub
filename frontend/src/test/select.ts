import { fireEvent, waitFor, within } from '@testing-library/react';
import type { ByRoleOptions, waitForOptions } from '@testing-library/react';

/** The open menu (listbox) of the SearchableSelect whose field is `field`. */
export function selectMenu(field: HTMLElement): HTMLElement {
  const listId = field.getAttribute('aria-controls');
  const list = listId ? document.getElementById(listId) : null;
  if (!list) throw new Error('The select menu is not open.');
  return list;
}

/** Opens the SearchableSelect `field` (if it is closed) and returns its menu. */
export function openSelect(field: HTMLElement): HTMLElement {
  if (field.getAttribute('aria-expanded') !== 'true') fireEvent.click(field);
  return selectMenu(field);
}

/**
 * Opens `field` (waiting while it is disabled) and waits until its menu lists at least `atLeast` options (they
 * arrive with a request); returns the menu, left open. Use this, never optionLabels/optionValues inside `waitFor`:
 * those open and close the menu, a change that makes `waitFor` run them again, for ever.
 */
export async function openWithOptions(field: HTMLElement, atLeast = 1, options?: waitForOptions): Promise<HTMLElement> {
  return waitFor(() => {
    const menu = openSelect(field);
    if (within(menu).queryAllByRole('option').length < atLeast) throw new Error(`Fewer than ${atLeast} options.`);
    return menu;
  }, options);
}

/** Chooses `option` (its label) in the SearchableSelect `field`, as a user does: open it, click the option. */
export function chooseOption(field: HTMLElement, option: ByRoleOptions['name']): void {
  fireEvent.click(within(openSelect(field)).getByRole('option', { name: option }));
}

/** Chooses the option whose value is `value` in the SearchableSelect `field` (through the menu, as a user does). */
export function chooseValue(field: HTMLElement, value: string): void {
  const option = within(openSelect(field))
    .queryAllByRole('option')
    .find((o) => o.getAttribute('data-value') === value);
  if (!option) throw new Error(`No option with the value "${value}".`);
  fireEvent.click(option);
}

/**
 * Waits until the field `field()` finds can be opened and offers `value`, then chooses it: a field that saves on change
 * is disabled until the server answers, and its options follow the new state (a native select took a change even
 * while disabled; this one, like a user, cannot).
 */
export async function chooseWhenOffered(field: () => HTMLElement, value: string, options?: waitForOptions): Promise<void> {
  const option = await waitFor(() => {
    const found = within(openSelect(field()))
      .queryAllByRole('option')
      .find((o) => o.getAttribute('data-value') === value);
    if (!found) throw new Error(`No option with the value "${value}" yet.`);
    return found;
  }, options);
  fireEvent.click(option);
}

/** The value of the SearchableSelect `field` (what a native select's `.value` was). */
export const selectedValue = (field: HTMLElement): string => field.getAttribute('data-value') ?? '';

/** The values of the options of the SearchableSelect `field`, in order (the menu is closed again after). */
export function optionValues(field: HTMLElement): string[] {
  const wasOpen = field.getAttribute('aria-expanded') === 'true';
  const values = within(openSelect(field))
    .queryAllByRole('option')
    .map((o) => o.getAttribute('data-value') ?? '');
  if (!wasOpen) fireEvent.click(field);
  return values;
}

/** The labels of the options of the SearchableSelect `field`, in order (the menu is closed again after). */
export function optionLabels(field: HTMLElement): string[] {
  const wasOpen = field.getAttribute('aria-expanded') === 'true';
  const labels = within(openSelect(field))
    .queryAllByRole('option')
    .map((o) => o.textContent?.trim() ?? '');
  if (!wasOpen) fireEvent.click(field);
  return labels;
}

/** The labels of the options of `field`, its menu opened and left open: safe inside `waitFor` (it opens only once). */
export const menuLabels = (field: HTMLElement): string[] =>
  within(openSelect(field))
    .queryAllByRole('option')
    .map((o) => o.textContent?.trim() ?? '');

/** The values of the options of `field`, its menu opened and left open: safe inside `waitFor` (it opens only once). */
export const menuValues = (field: HTMLElement): string[] =>
  within(openSelect(field))
    .queryAllByRole('option')
    .map((o) => o.getAttribute('data-value') ?? '');

/** The label the closed field shows (the chosen option, or the placeholder). */
export const shownOption = (field: HTMLElement): string => field.textContent?.trim() ?? '';

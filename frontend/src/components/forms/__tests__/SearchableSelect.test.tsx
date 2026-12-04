import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Modal } from '@/shared/components/Modal';
import { chooseOption, optionLabels, selectMenu, shownOption } from '@/test/select';
import { SearchableSelect, type SelectOption } from '../SearchableSelect';

const PERMISSIONS: SelectOption[] = [
  { value: '', label: 'Choose a permission…' },
  { value: 'p1', label: 'identity.user.view' },
  { value: 'p2', label: 'identity.user.manage' },
  { value: 'p3', label: 'production.project.view' },
  { value: 'p4', label: 'delivery.view', disabled: true },
];

function Harness({ options = PERMISSIONS, initial = '', onChange }: { options?: SelectOption[]; initial?: string; onChange?: (v: string) => void }) {
  const [value, setValue] = useState(initial);
  return (
    <>
      <label htmlFor="perm">Permission</label>
      <SearchableSelect
        id="perm"
        value={value}
        options={options}
        onChange={(v) => {
          setValue(v);
          onChange?.(v);
        }}
      />
      <span data-testid="value">{value}</span>
    </>
  );
}

const field = () => screen.getByRole('combobox', { name: 'Permission' });
const search = () => screen.getByRole('searchbox', { name: 'Search permission' });

afterEach(cleanup);

describe('SearchableSelect', () => {
  it('is named by its label and shows the chosen option', () => {
    render(<Harness initial="p2" />);

    expect(shownOption(field())).toBe('identity.user.manage');
    expect(field().getAttribute('aria-expanded')).toBe('false');
  });

  it('opens on a click with the search box focused, and picking closes it and returns to the field', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    fireEvent.click(field());
    expect(document.activeElement).toBe(search());
    expect(selectMenu(field()).getAttribute('aria-label')).toBe('Permission options'); // not the field's own name, which a label lookup must find once

    chooseOption(field(), 'production.project.view');

    expect(onChange).toHaveBeenCalledWith('p3');
    expect(shownOption(field())).toBe('production.project.view');
    expect(field().getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(field());
  });

  it('filters the options as you type, highlighting the match, and says when nothing matches', () => {
    render(<Harness />);
    fireEvent.click(field());

    fireEvent.change(search(), { target: { value: 'USER' } });
    const shown = within(selectMenu(field())).getAllByRole('option');
    expect(shown.map((o) => o.textContent)).toEqual(['identity.user.view', 'identity.user.manage']);
    expect(shown[0].querySelector('mark')?.textContent).toBe('user');

    fireEvent.change(search(), { target: { value: 'zzz' } });
    expect(within(selectMenu(field())).queryAllByRole('option')).toHaveLength(0);
    expect(selectMenu(field()).textContent).toContain('Nothing matches “zzz”');
  });

  it('works from the keyboard: arrows open on the chosen option, Enter picks the active one', () => {
    const onChange = vi.fn();
    render(<Harness initial="p1" onChange={onChange} />);

    fireEvent.keyDown(field(), { key: 'ArrowDown' });
    expect(search().getAttribute('aria-activedescendant')).toBe(within(selectMenu(field())).getByRole('option', { name: 'identity.user.view' }).id);

    fireEvent.keyDown(search(), { key: 'ArrowDown' });
    fireEvent.keyDown(search(), { key: 'Enter' });

    expect(onChange).toHaveBeenCalledWith('p2');
    expect(field().getAttribute('aria-expanded')).toBe('false');
  });

  it('typing on the closed field opens it with that search', () => {
    render(<Harness />);

    fireEvent.keyDown(field(), { key: 'd' });

    expect(search()).toHaveProperty('value', 'd');
    expect(optionLabels(field())).toEqual(['identity.user.view', 'identity.user.manage', 'production.project.view', 'delivery.view']);
  });

  it('a disabled option cannot be chosen', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);

    chooseOption(field(), 'delivery.view');

    expect(onChange).not.toHaveBeenCalled();
    expect(field().getAttribute('aria-expanded')).toBe('true');
  });

  it('Escape closes without choosing, returns to the field, and is not left for a dialog to act on', () => {
    const onChange = vi.fn();
    const outer = vi.fn();
    document.addEventListener('keydown', outer);
    render(<Harness onChange={onChange} />);

    fireEvent.click(field());
    fireEvent.keyDown(search(), { key: 'Escape' });

    expect(field().getAttribute('aria-expanded')).toBe('false');
    expect(document.activeElement).toBe(field());
    expect(onChange).not.toHaveBeenCalled();
    expect(outer.mock.calls.every(([e]) => (e as KeyboardEvent).defaultPrevented)).toBe(true);
    document.removeEventListener('keydown', outer);
  });

  it('a press outside closes it', () => {
    render(<Harness />);
    fireEvent.click(field());

    fireEvent.mouseDown(document.body);

    expect(field().getAttribute('aria-expanded')).toBe('false');
  });

  it('shows the placeholder for a value that is none of the options', () => {
    render(
      <SearchableSelect aria-label="Role" value="gone" placeholder="Choose a role…" options={[{ value: 'r1', label: 'Artist' }]} onChange={() => {}} />
    );

    expect(shownOption(screen.getByRole('combobox', { name: 'Role' }))).toBe('Choose a role…');
  });

  it('lists grouped options under their group heading', () => {
    render(
      <SearchableSelect
        aria-label="Colour space"
        value=""
        options={[
          { value: '', label: 'The project’s rule' },
          { value: 'acescg', label: 'ACEScg', group: 'ACES' },
          { value: 'srgb', label: 'sRGB', group: 'Display' },
        ]}
        onChange={() => {}}
      />
    );
    fireEvent.click(screen.getByRole('combobox', { name: 'Colour space' }));

    const menu = selectMenu(screen.getByRole('combobox', { name: 'Colour space' }));
    expect(menu.textContent).toBe('The project’s ruleACESACEScgDisplaysRGB');
  });

  it('inside a dialog: an option can be picked and Escape closes the menu, not the dialog', () => {
    const onClose = vi.fn();
    const onChange = vi.fn();
    render(
      <Modal isOpen onClose={onClose} title="Grant a permission">
        <Harness onChange={onChange} />
      </Modal>
    );

    fireEvent.click(field());
    fireEvent.keyDown(search(), { key: 'Escape' });
    expect(onClose).not.toHaveBeenCalled();

    chooseOption(field(), 'identity.user.view');
    expect(onChange).toHaveBeenCalledWith('p1');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('a disabled field does not open', () => {
    render(<SearchableSelect aria-label="Role" value="" disabled options={[{ value: 'r1', label: 'Artist' }]} onChange={() => {}} />);

    fireEvent.click(screen.getByRole('combobox', { name: 'Role' }));

    expect(screen.getByRole('combobox', { name: 'Role' }).getAttribute('aria-expanded')).toBe('false');
  });
});

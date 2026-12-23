import { describe, expect, it } from 'vitest';
import { buildSchema, fromRow, fromLocalInput, isDigits, joinIds, pastedDigits, splitIds, toLocalInput, typedDigits, wireValue } from '../formModel';
import type { FieldDef } from '../types';

const when: FieldDef = { kind: 'datetime', name: 'start_time', label: 'Starts', required: true };

describe('datetime fields (the scheduling API refuses a date-time without a zone)', () => {
  it('goes out as a UTC instant with a Z, whatever the browser zone', () => {
    const sent = String(wireValue(when, '2026-11-04T10:00'));
    expect(sent).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/);
    // the local reading of what was sent is what was typed
    expect(toLocalInput(sent)).toBe('2026-11-04T10:00');
  });
  it('a stored instant is shown in the browser zone and sent back unchanged', () => {
    const shown = toLocalInput('2026-11-04T10:00:00Z');
    expect(shown).toMatch(/^2026-11-0[34]T|^2026-11-04T/);
    expect(fromLocalInput(shown)).toBe('2026-11-04T10:00:00.000Z');
  });
  it('fromRow reads the row key and a blank sends null', () => {
    expect(fromRow([when], { start_time: '2026-11-04T10:00:00Z' }).start_time).toBe(toLocalInput('2026-11-04T10:00:00Z'));
    expect(fromRow([when], { start_time: null }).start_time).toBe('');
    expect(wireValue(when, '')).toBeNull();
  });
  it('something that is not a date is left alone for the server to refuse', () => {
    expect(fromLocalInput('soon')).toBe('soon');
    expect(toLocalInput('soon')).toBe('');
  });
});

describe('multi-entity fields (a list of ids, e.g. a project’s vendors, CR-42)', () => {
  const vendors: FieldDef = { kind: 'multi-entity', name: 'vendor_ids', label: 'Vendors', render: () => null };
  const ids = ['611eec15-0855-4da2-ad73-a4817e1d4de4', 'c41baaf8-21a6-492d-a9b4-0a46fd2ac8a3'];

  it('a saved list is held as one text, in order, and goes out as the same list', () => {
    const held = fromRow([vendors], { vendor_ids: ids }).vendor_ids;
    expect(held).toBe(ids.join(','));
    expect(splitIds(held)).toEqual(ids);
    expect(wireValue(vendors, held)).toEqual(ids);
  });
  it('an empty list sends [] (clears it), never [""] or null', () => {
    expect(fromRow([vendors], { vendor_ids: [] }).vendor_ids).toBe('');
    expect(fromRow([vendors], { vendor_ids: null }).vendor_ids).toBe('');
    expect(wireValue(vendors, '')).toEqual([]);
    expect(joinIds([])).toBe('');
  });
  it('a required one asks to choose', () => {
    const result = buildSchema([{ ...vendors, required: true }]).safeParse({ vendor_ids: '' });
    expect(result.success).toBe(false);
    expect(result.error?.issues[0].message).toBe('Choose vendors.');
  });
});

describe('digits-only phone fields (client and vendor pages: digits only, at most 10)', () => {
  const phone: FieldDef = { kind: 'tel', name: 'phone', label: 'Phone', digits: 10 };
  const problem = (value: string) => {
    const parsed = buildSchema([phone]).safeParse({ phone: value });
    return parsed.success ? undefined : parsed.error.issues[0]?.message;
  };

  it('takes 1 to 10 digits, or nothing', () => {
    expect(problem('9876543210')).toBeUndefined();
    expect(problem('2345678')).toBeUndefined();
    expect(problem('')).toBeUndefined();
  });
  it('refuses more than 10 digits, and anything but digits (an older "+44 20 …" too)', () => {
    expect(problem('98765432101')).toBe('Phone must be digits only, at most 10.');
    expect(problem('+44 20 7946 0000')).toBe('Phone must be digits only, at most 10.');
    expect(problem('98765-4321')).toBe('Phone must be digits only, at most 10.');
  });
  it('a phone field without digits keeps taking any text, as before', () => {
    const office: FieldDef = { kind: 'tel', name: 'phone', label: 'Phone' };
    expect(buildSchema([office]).safeParse({ phone: '+44 20 7946 0000' }).success).toBe(true);
  });
  it('typing keeps the digits only, and stops at the limit', () => {
    expect(typedDigits('98a76-5', 10)).toBe('98765');
    expect(typedDigits('987654321012', 10)).toBe('9876543210');
  });
  it('a paste replaces the selection and keeps the last digits, so a country code falls off', () => {
    expect(pastedDigits('', 0, 0, '+91 98765 43210', 10)).toBe('9876543210');
    expect(pastedDigits('12345', 5, 5, '678', 10)).toBe('12345678');
    expect(pastedDigits('12345', 1, 3, 'x9', 10)).toBe('1945');
    expect(isDigits('0123456789', 10)).toBe(true);
    expect(isDigits('01234567890', 10)).toBe(false);
  });
});

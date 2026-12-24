import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import { PERSON_KEYS } from '../directoryRowKeys';

// CR-105: a person's employee code, captured from the backend (docs/sync/tools/test_capture_person_employee_code_cr105.py).
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('masterdata/_person_employee_code_cr105_flow.json');
const keys = (o: object) => Object.keys(o).sort();
const typed = keys(PERSON_KEYS);
const SENSITIVE = ['date_of_birth', 'email', 'nationality', 'phone', 'security_clearance'];

describe('person row type matches the captured responses', () => {
  it('create has exactly the typed fields', () => {
    expect(keys(flow.create.body)).toEqual(typed);
  });

  // Observed, not new with CR-105: a PATCH answer of a person with no department, team or office leaves their names
  // out, so screens read the names from the row, never from a PATCH answer.
  it.each(['patch_code', 'patch_clear_seniority'])('%s has the typed fields but the three names', (name) => {
    expect(keys(flow[name].body)).toEqual(typed.filter((k) => !['department_name', 'office_name', 'team_name'].includes(k)));
  });

  it.each(['list_search', 'list_filter', 'list_ordering'])('every row of %s has exactly the typed fields', (name) => {
    expect(flow[name].body.results.length).toBeGreaterThan(0);
    for (const row of flow[name].body.results) expect(keys(row)).toEqual(typed);
  });

  it('a reader without the sensitive permission gets every field but the sensitive ones, the code included', () => {
    expect(keys(flow.detail_reader.body)).toEqual(typed.filter((k) => !SENSITIVE.includes(k)));
    expect(flow.detail_reader.body.employee_code).toBe('MA0200');
  });
});

describe('the rules the screens rely on', () => {
  it('keeps the code as given, and changes it', () => {
    expect(flow.create.body.employee_code).toBe('MA0123');
    expect(flow.patch_code.body.employee_code).toBe('MA0200');
  });

  it('refuses a code in use in another case, and one with a space, on the field', () => {
    expect(flow.create_duplicate_400.status).toBe(400);
    expect(flow.create_duplicate_400.body.employee_code[0]).toMatch(/already exists/);
    expect(flow.create_space_400.status).toBe(400);
    expect(flow.create_space_400.body.employee_code[0]).toMatch(/no spaces/);
  });

  it('searches, filters (case ignored) and sorts by it; a reader cannot change it', () => {
    expect(flow.list_search.body.results.map((r: any) => r.name)).toEqual(['Asha Rao']);
    expect(flow.list_filter.body.results.map((r: any) => r.employee_code)).toEqual(['MA0007']);
    expect(flow.list_ordering.body.results.map((r: any) => r.employee_code)).toEqual(['', 'MA0007', 'MA0200']);
    expect(flow.patch_reader_403.status).toBe(403);
  });

  it('a seniority, availability and time zone from the form’s lists are kept, and a seniority cleared', () => {
    expect(flow.create.body).toMatchObject({ seniority: 'Senior', availability_status: 'Available', timezone: 'Asia/Kolkata' });
    expect(flow.patch_clear_seniority.body.seniority).toBe('');
  });
});

import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import type { DefaultReviewers, DefaultReviewersApplied } from '../structure';
import { DEFAULTREVIEWERRULE_KEYS, DEFAULTREVIEWERS_KEYS, DEFAULTREVIEWERSAPPLIED_KEYS, REVIEWERREF_KEYS } from '../structureRowKeys';

/**
 * A project's default reviewers (CR-75, docs/production/CONTRACTS.md C-99 to C-101), pinned to the capture made on the
 * pytest test database: docs/sync/samples/production/_default_reviewers_flow.json.
 */
type Captured = { status: number; body: unknown };
const flow = loadSample<Record<string, Captured>>('production/_default_reviewers_flow.json');
const keys = (o: object) => Object.keys(o).sort();
const read = (key: string) => flow[key].body as DefaultReviewers;
const applied = (key: string) => flow[key].body as DefaultReviewersApplied;
const refusal = (key: string) => flow[key].body as Record<string, unknown>;

describe('C-99: reading the rules', () => {
  it('answers the rules and the supervisor, empty at first', () => {
    expect(flow.empty.status).toBe(200);
    expect(read('empty')).toEqual({ rules: [], supervisor: null, cg_supervisor: null });
    expect(keys(read('empty'))).toEqual(keys(DEFAULTREVIEWERS_KEYS));
  });

  it('names each rule’s task type and reviewer; the rule for every other type has no task type', () => {
    const { rules } = read('read_by_artist');
    expect(rules).toHaveLength(2);
    for (const rule of rules) {
      expect(keys(rule)).toEqual(keys(DEFAULTREVIEWERRULE_KEYS));
      expect(keys(rule.reviewer)).toEqual(keys(REVIEWERREF_KEYS));
    }
    expect(rules.find((r) => r.task_type_id !== null)?.task_type_name).toBe('Compositing');
    expect(rules.find((r) => r.task_type_id === null)?.task_type_name).toBeNull();
  });
});

describe('C-100: replacing them', () => {
  it('answers what is now stored, the same an artist then reads', () => {
    expect(flow.put.status).toBe(200);
    expect(read('put')).toEqual(read('read_by_artist'));
  });

  it('refuses an artist, an outsider and a second rule for one type, by row index', () => {
    expect(flow.artist_put_403.status).toBe(403);
    expect(flow.outsider_put_400.status).toBe(400);
    expect(Object.keys(refusal('outsider_put_400').rules as object)).toEqual(['0']);
    expect(refusal('duplicate_put_400').rules).toEqual({ 1: ['A second rule for the same task type.'] });
  });
});

describe('C-101: filling empty reviewers', () => {
  it('counts first, then fills, per reviewer', () => {
    expect(keys(applied('apply_dry_run'))).toEqual(keys(DEFAULTREVIEWERSAPPLIED_KEYS));
    expect(applied('apply_nothing_dry_run')).toEqual({ dry_run: true, updated: 0, left_empty: 2, by_reviewer: [] });
    expect(applied('apply_dry_run')).toMatchObject({ dry_run: true, updated: 2, left_empty: 0 });
    expect(applied('apply')).toMatchObject({ dry_run: false, updated: 2, left_empty: 0 });
    for (const row of applied('apply').by_reviewer) expect(keys(row.reviewer)).toEqual(keys(REVIEWERREF_KEYS));
  });

  it('a task created after the rules carries its default reviewer', () => {
    const task = flow.task_comp_after.body as { reviewer: string };
    const compRule = read('put').rules.find((r) => r.task_type_id !== null);
    expect(task.reviewer).toBe(compRule?.reviewer.id);
  });
});

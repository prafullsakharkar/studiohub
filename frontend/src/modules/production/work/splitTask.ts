import type { BulkBatchResponse, BulkCreateRow } from '@/api/production/bulkRoutes';
import type { Task } from '@/api/production/work';

export interface SplitPart {
  name: string;
  assignee: string;
  /** What was typed; `undefined` follows the even share. */
  hours?: string;
}

/** The most characters a task code may have. */
const CODE_MAX = 50;
/** Part names offered for an asset; a shot offers the assets linked to it. */
export const ASSET_PARTS = ['Body', 'Face', 'Hair', 'Wings', 'Armour'] as const;

/** `Dragon (hero)` → `DRAGON-HERO`: what a task code may hold. */
const slug = (name: string) => name.trim().toUpperCase().replace(/[^A-Z0-9]+/g, '-').replace(/^-+|-+$/g, '');

/** `<task code>_<PART>`; empty when the name has nothing a code can hold. */
export const partCode = (task: Pick<Task, 'code'>, name: string) => (slug(name) ? `${task.code}_${slug(name)}` : '');

const toNumber = (text: string | number | null | undefined) => Number(text) || 0;
const round = (hours: number) => Math.round(hours * 100) / 100;

/** The estimate shared out: each untouched part gets an even share, and the main task keeps what is left (never below 0). */
export function shareHours(task: Pick<Task, 'estimated_hours'>, parts: ReadonlyArray<SplitPart>): { main: number; parts: number[] } {
  const total = toNumber(task.estimated_hours);
  const share = Math.floor((total / (parts.length + 1)) * 100) / 100;
  const hours = parts.map((p) => (p.hours === undefined ? share : toNumber(p.hours)));
  return { main: Math.max(0, round(total - hours.reduce((sum, h) => sum + h, 0))), parts: hours };
}

/** Why the parts cannot be created yet, or null. */
export function splitProblem(task: Pick<Task, 'code'>, parts: ReadonlyArray<SplitPart>): string | null {
  const codes = parts.map((p) => partCode(task, p.name));
  if (codes.some((code) => !code)) return 'Give every part a name.';
  if (new Set(codes).size !== codes.length) return 'Two parts have the same name.';
  const long = codes.find((code) => code.length > CODE_MAX);
  if (long) return `${long} is longer than ${CODE_MAX} characters. Use a shorter part name.`;
  if (parts.some((p) => p.hours !== undefined && !(Number(p.hours) >= 0))) return 'Hours cannot be below zero.';
  return null;
}

/** The parts as `bulk-create` rows: what the task has, with their own name, artist and hours, linked to it (CR-78). They start at Not Started. */
export function splitRows(task: Task, parts: ReadonlyArray<SplitPart>): BulkCreateRow[] {
  const { parts: hours } = shareHours(task, parts);
  return parts.map((part, i) => ({
    code: partCode(task, part.name),
    data: {
      title: `${task.title} · ${part.name.trim()}`.slice(0, 255),
      entity_type: task.entity_type,
      ...(task.entity_type === 'General' ? {} : { entity_id: task.entity_id }),
      task_type_id: task.task_type_id,
      // CR-78: each part points to the task it was split from.
      split_from: task.id,
      department: task.department,
      department_id: task.department_id,
      team: task.team_id,
      assignee: part.assignee || null,
      reviewer: task.reviewer_id,
      vendor_id: task.vendor_id,
      priority: task.priority,
      due_date: task.due_date,
      software: task.software,
      estimated_hours: hours[i],
    },
  }));
}

/** Why an all-or-nothing batch stored nothing, or null when it was stored. */
export function batchProblem(answer: BulkBatchResponse, rows: ReadonlyArray<BulkCreateRow>): string | null {
  if (answer.committed) return null;
  return answer.errors.map((e) => `${rows[e.row]?.code ?? 'A part'}: ${e.message}`).join(' ') || 'The parts were not created.';
}

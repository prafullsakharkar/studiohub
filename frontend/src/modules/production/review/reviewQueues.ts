import type { Version } from '@/api/production/review';
import type { ListParams } from '@/shared/data/listing';

/**
 * The queues of My Reviews (CR-93), each one list request on `versions/`. Dailies plays the same queue when it is
 * opened from My Reviews (`/dailies?queue=…`), so a decision moves on to the next version of that queue.
 */
export type ReviewQueue = 'assigned' | 'passed' | 'department' | 'none';

export interface QueueScope {
  queue: ReviewQueue;
  /** The toolbar's project; nothing is asked for without one. */
  project: string | null;
  /** The task's department, for `department` only. */
  department: string;
}

const QUEUES: readonly ReviewQueue[] = ['assigned', 'passed', 'department', 'none'];

/** A row waiting longer than this is marked, as on Needs attention (CR-89). */
export const LONG_WAIT_DAYS = 3;

/** The request for a queue, oldest first; `null` for the department queue without a department. */
export function queueParams({ queue, project, department }: QueueScope): ListParams | null {
  if (!project) return null;
  const where: ListParams = { ordering: 'created_at', project };
  switch (queue) {
    case 'assigned':
      return { ...where, to_review: 'mine', checked: false };
    case 'passed':
      return { ...where, to_review: 'mine', checked: true };
    case 'none':
      return { ...where, to_review: 'none' };
    case 'department':
      return department.trim() ? { ...where, status: 'Pending Review', task_department: department.trim() } : null;
  }
}

/**
 * The queue Dailies was opened on, on the toolbar's project, or null for its own (everything waiting for the caller's
 * review on that project).
 */
export function queueFromSearch(params: URLSearchParams, project: string | null): QueueScope | null {
  const queue = params.get('queue') as ReviewQueue | null;
  if (!queue || !QUEUES.includes(queue)) return null;
  const scope: QueueScope = { queue, project, department: params.get('department') ?? '' };
  return queueParams(scope) ? scope : null;
}

/**
 * Dailies on this queue, starting at one version; Dailies reads the project from the toolbar, as My Reviews does.
 * With `ticked`, only those versions of the queue are played (`?only=`, ids joined by commas), in the queue's order.
 */
export function dailiesLink(scope: QueueScope, versionId?: string, ticked?: readonly string[]): string {
  const query = new URLSearchParams({ queue: scope.queue });
  if (scope.queue === 'department' && scope.department) query.set('department', scope.department);
  if (versionId) query.set('start', versionId);
  if (ticked && ticked.length > 0) query.set('only', ticked.join(','));
  return `/dailies?${query.toString()}`;
}

/** The versions ticked on My Reviews that Dailies plays (`?only=`), or null for the whole queue. */
export function tickedFromSearch(params: URLSearchParams): ReadonlySet<string> | null {
  const ids = (params.get('only') ?? '').split(',').filter(Boolean);
  return ids.length > 0 ? new Set(ids) : null;
}

/** What Dailies says it is playing; `ticked` when only the versions ticked on My Reviews are. */
export function queueTitle(scope: QueueScope | null, ticked = false): string {
  if (scope && ticked) return 'The versions you ticked in My Reviews, oldest first.';
  switch (scope?.queue) {
    case 'assigned':
      return 'Assigned to you and not passed on yet, oldest first.';
    case 'passed':
      return 'Passed to you by a lead, oldest first.';
    case 'none':
      return 'Waiting with no reviewer, oldest first.';
    case 'department':
      return `Waiting in ${scope.department}, oldest first.`;
    default:
      return 'Versions waiting for your review, oldest first.';
  }
}

/** Whole days since the version was made (Submit for review makes it). */
export function waitingDays(createdAt: string, now: Date): number {
  return Math.max(0, Math.floor((now.getTime() - new Date(createdAt).getTime()) / 86_400_000));
}

/**
 * The departments a lead of the whole project may choose (Q-93-3 = A): the members' and those of the work waiting on
 * the project, so a project whose members have no department yet still offers its tasks' departments. Each name once,
 * case ignored, sorted.
 */
export function departmentChoices(memberDepartments: readonly string[], waiting: readonly Pick<Version, 'task_department'>[]): string[] {
  const names = new Map<string, string>();
  for (const name of [...memberDepartments, ...waiting.map((v) => v.task_department)]) {
    const trimmed = (name ?? '').trim();
    if (trimmed && !names.has(trimmed.toLowerCase())) names.set(trimmed.toLowerCase(), trimmed);
  }
  return [...names.values()].sort((a, b) => a.localeCompare(b));
}

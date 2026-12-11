import type { Shot, Task } from '@/api/production/work';

/**
 * The shot sign-off page's rules (S3), the same the server applies (CR-87, D-63): a shot is approved only once every
 * live task of it is approved; an archived task does not count, and a shot without live tasks may be approved. The
 * server moves a shot to Approved only from Pending Review, so a ready shot elsewhere is moved there first.
 */

/** The task's column: its type, else its title (a task without a type). */
export function columnOf(task: Pick<Task, 'task_type_name' | 'title'>): string {
  return task.task_type_name || task.title || 'Task';
}

export function liveTasks<T extends Pick<Task, 'status'>>(tasks: readonly T[]): T[] {
  return tasks.filter((t) => t.status !== 'Archived');
}

/** The columns of a sequence, every live task's type or title once, in order. */
export function columnsOf(tasksByShot: ReadonlyArray<readonly Task[]>): string[] {
  const names = new Set<string>();
  for (const tasks of tasksByShot) for (const t of liveTasks(tasks)) names.add(columnOf(t));
  return [...names].sort((a, b) => a.localeCompare(b));
}

export interface Readiness {
  /** Every live task approved (or none). */
  ready: boolean;
  /** The live tasks not approved yet, by code. */
  open: Task[];
}

export function readiness(tasks: readonly Task[]): Readiness {
  const open = liveTasks(tasks)
    .filter((t) => t.status !== 'Approved')
    .sort((a, b) => a.code.localeCompare(b.code));
  return { ready: open.length === 0, open };
}

export type SignOffState = 'approved' | 'ready' | 'waiting';

export function signOffState(shot: Pick<Shot, 'status'>, tasks: readonly Task[]): SignOffState {
  if (shot.status === 'Approved') return 'approved';
  return readiness(tasks).ready ? 'ready' : 'waiting';
}

/** Ready shots moving to Approved go through Pending Review. */
export function needsPendingReview(shot: Pick<Shot, 'status'>): boolean {
  return shot.status !== 'Pending Review';
}

/** An archived shot cannot be approved (the server answers 400): it is not offered even when its tasks are. */
export function mayOffer(shot: Pick<Shot, 'status'>): boolean {
  return shot.status !== 'Archived';
}

import { useQueries } from '@tanstack/react-query';
import type { Task } from '@/api/production/work';
import { tasksApi } from '@/api/production/work';
import type { Booking, ResourceRow } from '@/api/scheduling/scheduling';
import { bookingsApi, resourcesApi } from '@/api/scheduling/scheduling';
import { useCan } from '@/core/permissions/useCan';
import { formatNumber } from '@/core/locale/studioLocale';
import { fetchAllRows } from '@/shared/data/listing';

/**
 * Who has room for a task (L4): beside each person in the assignee picker, their open tasks on the project and the
 * hours booked for them this week in the resource planner, out of their weekly capacity. Read from the tasks list and
 * scheduling's resources and bookings; no backend change. Hours need `schedule.view`.
 */

/** In the person's hands: not waiting for review, not approved. */
export const OPEN_STATUSES = ['Not Started', 'In Progress', 'Retake'] as const;
/** A booking that takes time: Available books nothing. */
const TAKES_TIME: ReadonlySet<string> = new Set(['Booked', 'Blocked', 'Overbooked']);

export interface WeekWindow {
  start: Date;
  end: Date;
}

/** Monday 00:00 to the next Monday, in the browser's time. */
export function weekWindow(now: Date): WeekWindow {
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
  const end = new Date(start);
  end.setDate(end.getDate() + 7);
  return { start, end };
}

/** Hours each resource is booked inside the window: overlaps are cut to it. */
export function bookedHours(bookings: readonly Booking[], window: WeekWindow): Map<string, number> {
  const hours = new Map<string, number>();
  for (const b of bookings) {
    if (!TAKES_TIME.has(b.status)) continue;
    const from = Math.max(Date.parse(b.start_time), window.start.getTime());
    const to = Math.min(Date.parse(b.end_time), window.end.getTime());
    if (!(to > from)) continue;
    hours.set(b.resource, (hours.get(b.resource) ?? 0) + (to - from) / 3_600_000);
  }
  return hours;
}

export interface Load {
  open: number;
  /** Null: the person has no resource in the planner, or the caller may not read it. */
  hours: number | null;
  capacity: number | null;
}

export function workloadOf(openTasks: readonly Pick<Task, 'assignee_id'>[], resources: readonly ResourceRow[] | null, bookings: readonly Booking[], window: WeekWindow): Map<string, Load> {
  const load = new Map<string, Load>();
  const of = (user: string): Load => {
    const known = load.get(user);
    if (known) return known;
    const fresh: Load = { open: 0, hours: null, capacity: null };
    load.set(user, fresh);
    return fresh;
  };
  for (const t of openTasks) if (t.assignee_id) of(t.assignee_id).open += 1;
  const booked = bookedHours(bookings, window);
  for (const r of resources ?? []) {
    if (!r.user) continue;
    const person = of(r.user);
    person.hours = (person.hours ?? 0) + (booked.get(r.id) ?? 0);
    person.capacity = (person.capacity ?? 0) + (r.capacity_hours_per_week || 0);
  }
  return load;
}

const hoursText = (n: number) => formatNumber(Math.round(n * 10) / 10);

/** "3 open · 12 h of 40 h" (shortened beside a name). */
export function loadLabel(load: Load | undefined): string {
  const open = `${load?.open ?? 0} open`;
  if (!load || load.hours === null) return open;
  return `${open} · ${hoursText(load.hours)} h of ${hoursText(load.capacity ?? 0)} h`;
}

/** The line under the picker for the chosen person. */
export function loadSentence(name: string, load: Load | undefined): string {
  const open = load?.open ?? 0;
  const tasks = `${open} open task${open === 1 ? '' : 's'} on this project`;
  if (!load || load.hours === null) return `${name} has ${tasks}.`;
  return `${name} has ${tasks} and ${hoursText(load.hours)} h booked this week, of ${hoursText(load.capacity ?? 0)} h.`;
}

/** The project's people and their load this week; empty until read, and when `enabled` is false. */
export function useWorkload(projectId: string | undefined, enabled: boolean): Map<string, Load> | null {
  const mayPlan = useCan('schedule.view');
  const on = enabled && Boolean(projectId);
  const window = weekWindow(new Date());
  const startIso = window.start.toISOString();
  const endIso = window.end.toISOString();
  const [notStarted, inProgress, retake, resources, bookings] = useQueries({
    queries: [
      ...OPEN_STATUSES.map((status) => ({
        queryKey: [...tasksApi.keys.lists(), 'workload', projectId, status],
        queryFn: ({ signal }: { signal: AbortSignal }) => fetchAllRows(tasksApi.list, { project: projectId as string, status }, { signal }),
        enabled: on,
        staleTime: 60_000,
      })),
      { queryKey: [...resourcesApi.keys.lists(), 'workload'], queryFn: ({ signal }: { signal: AbortSignal }) => fetchAllRows(resourcesApi.list, {}, { signal }), enabled: on && mayPlan, staleTime: 60_000 },
      { queryKey: [...bookingsApi.keys.lists(), 'workload', startIso], queryFn: ({ signal }: { signal: AbortSignal }) => fetchAllRows(bookingsApi.list, { start: startIso, end: endIso }, { signal }), enabled: on && mayPlan, staleTime: 60_000 },
    ],
  });
  if (!on || !notStarted.data || !inProgress.data || !retake.data) return null;
  const planned = mayPlan && resources.data && bookings.data;
  return workloadOf(
    [...notStarted.data, ...inProgress.data, ...retake.data] as Task[],
    planned ? (resources.data as ResourceRow[]) : null,
    planned ? (bookings.data as Booking[]) : [],
    window
  );
}

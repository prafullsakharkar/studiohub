import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { TYPE_STATUS_MAX_IDS, tasksApi } from '@/api/production/work';
import type { TaskTypeStatus } from '@/api/production/work';
import { useCan } from '@/core/permissions/useCan';

type EntityType = 'Shot' | 'Asset';
interface Waiting {
  resolve: (types: TaskTypeStatus[]) => void;
  reject: (reason: unknown) => void;
}

const queues: Record<EntityType, Map<string, Waiting[]>> = { Shot: new Map(), Asset: new Map() };

async function flush(type: EntityType) {
  const asked = [...queues[type]];
  queues[type].clear();
  for (let start = 0; start < asked.length; start += TYPE_STATUS_MAX_IDS) {
    const chunk = asked.slice(start, start + TYPE_STATUS_MAX_IDS);
    try {
      const { results } = await tasksApi.typeStatus(type, chunk.map(([id]) => id));
      const byId = new Map(results.map((row) => [row.entity_id, row.types]));
      for (const [id, waiting] of chunk) for (const w of waiting) w.resolve(byId.get(id) ?? []);
    } catch (error) {
      for (const [, waiting] of chunk) for (const w of waiting) w.reject(error);
    }
  }
}

/** One shot's or asset's task types. The rows of a list all ask at once, and share one request (100 ids each). */
export function loadTypeStatus(type: EntityType, id: string): Promise<TaskTypeStatus[]> {
  return new Promise((resolve, reject) => {
    const queue = queues[type];
    if (queue.size === 0) queueMicrotask(() => queueMicrotask(() => void flush(type)));
    queue.set(id, [...(queue.get(id) ?? []), { resolve, reject }]);
  });
}

const TONE: Record<string, string> = {
  Retake: 'border-rose-500/40 bg-rose-500/10 text-rose-300',
  Approved: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300',
  'Pending Review': 'border-amber-500/40 bg-amber-500/10 text-amber-300',
  'In Progress': 'border-cyan-500/40 bg-cyan-500/10 text-cyan-300',
};

/**
 * One badge per task type on a shot or asset (CR-71): several Animation tasks show as one Animation status, worked
 * out by the server from the tasks the caller can open. A task without a type and its parts share a badge named after
 * it (CR-78). Nothing without `task.view`.
 */
export const TypeStatusBadges: React.FC<{ type: EntityType; id: string; empty?: React.ReactNode }> = ({ type, id, empty = null }) => {
  const canView = useCan('task.view');
  const query = useQuery({ queryKey: [...tasksApi.keys.all, 'type-status', type, id], queryFn: () => loadTypeStatus(type, id), enabled: canView });
  if (!query.data || query.data.length === 0) return <>{empty}</>;
  return (
    <ul aria-label="Status by task type" className="flex flex-wrap gap-1">
      {query.data.map((t) => {
        const name = t.task_type_name ?? t.group_name ?? 'No type';
        return (
          <li key={t.task_type_id ?? t.group_task_id ?? 'none'} title={`${name}: ${t.status}, ${t.approved} of ${t.total} approved`} className={`whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px] ${TONE[t.status] ?? 'border-slate-700 bg-slate-900 text-slate-400'}`}>
            {name}: {t.status}
            {t.total > 1 && ` ${t.approved}/${t.total}`}
          </li>
        );
      })}
    </ul>
  );
};

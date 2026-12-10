import { useQuery } from '@tanstack/react-query';
import { Film, Image, Layers } from 'lucide-react';
import type React from 'react';
import { tasksApi } from '@/api/production/work';
import type { TaskRender } from '@/api/production/work';
import { formatDateTime, formatNumber } from '@/core/locale/studioLocale';

/** The renders in a task's folder, asked once per dialog (CR-84). */
export const taskRendersQuery = (taskId: string) => ({
  queryKey: [...tasksApi.keys.all, 'renders', taskId] as const,
  queryFn: ({ signal }: { signal?: AbortSignal }) => tasksApi.renders(taskId, signal),
  retry: false,
  staleTime: 0,
});

const ICONS = { movie: Film, still: Image, sequence: Layers } as const;

/** What a render is, in words: a sequence's range and frames, a movie or a still. */
export function renderSummary(render: TaskRender): string {
  if (render.kind !== 'sequence' || render.first_frame === null || render.last_frame === null) return render.kind === 'movie' ? 'Movie' : 'Still';
  const range = `Frames ${formatNumber(render.first_frame)}–${formatNumber(render.last_frame)}`;
  return render.missing ? `${range}, ${formatNumber(render.missing)} missing` : range;
}

/**
 * The task's renders on studio storage, the newest first (`GET tasks/{id}/renders/`, CR-84): picking one fills in the
 * path and range. Says nothing when the project has no render folder, so the path is typed as before.
 */
export const TaskRenderList: React.FC<{ taskId: string; chosen: string; disabled: boolean; onPick: (render: TaskRender) => void }> = ({ taskId, chosen, disabled, onPick }) => {
  const query = useQuery(taskRendersQuery(taskId));
  if (query.isPending) return <p>Looking for your renders…</p>;
  if (query.isError) return <p>Your renders could not be listed. Type the path instead.</p>;
  const { available, truncated, renders } = query.data;
  if (!available) return null;
  if (renders.length === 0) return <p>No render in this task's folder yet. Type the path, or render first.</p>;
  return (
    <div className="space-y-1">
      <p>Your renders, the newest first</p>
      <ul className="space-y-1">
        {renders.map((render) => {
          const Icon = ICONS[render.kind];
          const picked = render.path === chosen;
          return (
            <li key={render.path}>
              <button
                type="button"
                aria-pressed={picked}
                disabled={disabled}
                onClick={() => onPick(render)}
                className={`flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left ${picked ? 'border-blue-500 bg-blue-500/10 text-slate-100' : 'border-slate-800 text-slate-300 hover:border-slate-600'}`}
              >
                <Icon size={14} aria-hidden="true" />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{render.name}</span>
                  <span className={`block ${render.missing ? 'text-amber-300' : 'text-slate-500'}`}>
                    {renderSummary(render)} · {formatDateTime(render.modified_at)}
                  </span>
                </span>
              </button>
            </li>
          );
        })}
      </ul>
      {truncated && <p className="text-amber-300">The folder holds more than the server reads; a render deeper in it is not listed.</p>}
    </div>
  );
};

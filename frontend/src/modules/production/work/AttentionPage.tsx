import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import type { Attention, AttentionList } from '@/api/production/structure';
import { projectsApi } from '@/api/production/structure';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { formatDate, formatDateTime } from '@/core/locale/studioLocale';
import { useProductionStore } from '@/core/production/useProductionStore';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ProjectPicker } from './pickers';

/** The limits offered (the server takes 1 to 30). */
const DAYS = [1, 2, 3, 5, 7, 14];
const RETAKES = [2, 3, 4, 5];

/** A calendar day (`YYYY-MM-DD`) read as that day wherever the browser is. */
function day(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return formatDate(new Date(y, m - 1, d));
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** "Turnover in 4 days", "Turnover today". */
export function milestoneLine(next: Attention['next_milestone'], today: Date): string {
  if (!next) return 'No milestone ahead.';
  const [y, m, d] = next.due_date.split('-').map(Number);
  const days = Math.round((new Date(y, m - 1, d).getTime() - new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime()) / 86_400_000);
  return `${next.name} ${days === 0 ? 'today' : `in ${plural(days, 'day')}`} (${day(next.due_date)}).`;
}

/**
 * Needs attention (S1, CR-89): a project's work at risk, in three lists: versions waiting for review longer than a few
 * days, tasks sent back again and again, and overdue tasks, with the next milestone. Only what the caller may open, so
 * a lead of one department sees that department's.
 */
export const AttentionPage: React.FC = () => {
  const active = useProductionStore((s) => s.activeProjectId) || null;
  // My Team links here with its project (`?project=`); otherwise the header's active project
  const [params] = useSearchParams();
  const [picked, setPicked] = useState<string | null>(params.get('project'));
  const project = picked ?? active;
  const [waitingDays, setWaitingDays] = useState(3);
  const [retakes, setRetakes] = useState(3);
  const query = useQuery({
    queryKey: ['projects', 'attention', project, waitingDays, retakes],
    queryFn: ({ signal }) => projectsApi.attention(project as string, { waiting_days: waitingDays, retakes }, signal),
    enabled: Boolean(project),
  });
  const data = query.data;

  return (
    <div className="w-full space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-white">Needs attention</h1>
          <p className="mt-1 text-xs text-slate-400">Work waiting too long, sent back again and again, or late.</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div className="w-64">
            <ProjectPicker value={project} onChange={setPicked} />
          </div>
          <Limit id="attention-days" label="Waiting more than" value={waitingDays} onChange={setWaitingDays} options={DAYS.map((n) => ({ value: n, label: plural(n, 'day') }))} />
          <Limit id="attention-retakes" label="Sent back at least" value={retakes} onChange={setRetakes} options={RETAKES.map((n) => ({ value: n, label: plural(n, 'time') }))} />
        </div>
      </div>
      {!project ? (
        <p className="text-sm text-slate-400">Choose a project.</p>
      ) : (
        <QueryBoundary isLoading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} entityName="work that needs attention">
          {data && (
            <div className="space-y-6">
              <p className="text-xs text-slate-400" aria-label="Next milestone">
                {milestoneLine(data.next_milestone, new Date())}
              </p>
              <Section title={`Waiting for review more than ${plural(data.waiting_days, 'day')}`} list={data.waiting} empty="Nothing has waited that long.">
                {data.waiting.results.map((row) => (
                  <tr key={row.id} aria-label={row.code}>
                    <td className="px-3 py-2 font-semibold">
                      <Link to={`/versions/${row.id}`} className="hover:text-cyan-300">
                        {row.code}
                      </Link>
                    </td>
                    <td className="px-3 py-2">{row.task_id ? <Link to={`/tasks/${row.task_id}`} className="hover:text-cyan-300">{row.task_code}</Link> : '—'}</td>
                    <td className="px-3 py-2">{row.artist_name || '—'}</td>
                    <td className="px-3 py-2">{row.reviewer_name || 'No reviewer'}</td>
                    <td className="px-3 py-2" title={formatDateTime(row.waiting_since)}>
                      {plural(row.days, 'day')}
                    </td>
                  </tr>
                ))}
              </Section>
              <Section title={`Sent back ${plural(data.retakes_at_least, 'time')} or more`} list={data.retakes} empty="No task was sent back that often.">
                {data.retakes.results.map((row) => (
                  <tr key={row.id} aria-label={row.code}>
                    <td className="px-3 py-2 font-semibold">
                      <Link to={`/tasks/${row.id}`} className="hover:text-cyan-300">
                        {row.code}
                      </Link>
                    </td>
                    <td className="px-3 py-2">{row.link_code || '—'}</td>
                    <td className="px-3 py-2">{row.assignee_name || 'Unassigned'}</td>
                    <td className="px-3 py-2">
                      <StatusBadge status={row.status} size="xs" />
                    </td>
                    <td className="px-3 py-2" title={`Last on ${formatDateTime(row.last_retake)}`}>
                      {plural(row.count, 'retake')}
                    </td>
                  </tr>
                ))}
              </Section>
              <Section title="Overdue" list={data.overdue} empty="Nothing is overdue.">
                {data.overdue.results.map((row) => (
                  <tr key={row.id} aria-label={row.code}>
                    <td className="px-3 py-2 font-semibold">
                      <Link to={`/tasks/${row.id}`} className="hover:text-cyan-300">
                        {row.code}
                      </Link>
                    </td>
                    <td className="px-3 py-2">{row.link_code || '—'}</td>
                    <td className="px-3 py-2">{row.assignee_name || 'Unassigned'}</td>
                    <td className="px-3 py-2">
                      <StatusBadge status={row.status} size="xs" />
                    </td>
                    <td className="px-3 py-2" title={`Due ${day(row.due_date)}`}>
                      {plural(row.days_late, 'day')} late
                    </td>
                  </tr>
                ))}
              </Section>
            </div>
          )}
        </QueryBoundary>
      )}
    </div>
  );
};

const Limit: React.FC<{ id: string; label: string; value: number; onChange: (n: number) => void; options: Array<{ value: number; label: string }> }> = ({ id, label, value, onChange, options }) => (
  <div className="w-40 space-y-1">
    <label htmlFor={id} className="block text-xs font-mono text-slate-400">
      {label}
    </label>
    <SearchableSelect
      id={id}
      value={String(value)}
      onChange={(v) => onChange(Number(v))}
      className="flex w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-200"
      options={options.map((o) => ({ value: String(o.value), label: o.label }))}
    />
  </div>
);

const Section: React.FC<{ title: string; list: AttentionList<unknown>; empty: string; children: React.ReactNode }> = ({ title, list, empty, children }) => (
  <section aria-label={title} className="space-y-2">
    <h2 className="text-sm font-semibold text-slate-100">
      {title} <span className="font-normal text-slate-400">({list.total})</span>
    </h2>
    {list.total === 0 ? (
      <p className="text-xs text-slate-400">{empty}</p>
    ) : (
      <>
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="w-full text-left text-xs text-slate-200">
            <tbody className="divide-y divide-slate-800">{children}</tbody>
          </table>
        </div>
        {list.total > list.results.length && <p className="text-xs text-slate-400">The first {list.results.length} of {list.total}.</p>}
      </>
    )}
  </section>
);

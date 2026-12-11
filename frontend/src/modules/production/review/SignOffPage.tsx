import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check } from 'lucide-react';
import type React from 'react';
import { useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { sequencesApi } from '@/api/production/structure';
import type { Shot, Task } from '@/api/production/work';
import { shotsApi, tasksApi } from '@/api/production/work';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { useProductionStore } from '@/core/production/useProductionStore';
import { ProjectPicker } from '@/modules/production/work/pickers';
import { Button } from '@/shared/components/Button';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { fetchAllRows } from '@/shared/data/listing';
import { columnOf, columnsOf, liveTasks, mayOffer, needsPendingReview, readiness, signOffState } from './signOff';

const WAITING_NAMED = 3;

/**
 * Shot sign-off (S3): one sequence at a time, each shot's tasks by type, its newest version and Approve shot, for the
 * supervisor (`shot.approve`). A shot is offered once every live task of it is approved, as the server requires
 * (CR-87); approving a ready shot that is not in Pending Review moves it there first, as the server approves only from
 * Pending Review.
 */
export const SignOffPage: React.FC = () => {
  const active = useProductionStore((s) => s.activeProjectId) || null;
  const [picked, setPicked] = useState<string | null>(null);
  const project = picked ?? active;
  const [chosenSequence, setSequence] = useState<string | null>(null);
  const [onlyReady, setOnlyReady] = useState(false);

  const sequences = useQuery({
    queryKey: [...sequencesApi.keys.lists(), 'sign-off', project],
    queryFn: ({ signal }) => fetchAllRows(sequencesApi.list, { project: project as string, ordering: 'code' }, { signal }),
    enabled: Boolean(project),
  });
  const sequence = chosenSequence && sequences.data?.some((s) => s.id === chosenSequence) ? chosenSequence : (sequences.data?.[0]?.id ?? null);

  return (
    <div className="w-full space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-white">Shot sign-off</h1>
          <p className="mt-1 text-xs text-slate-400">A sequence's shots and their tasks. A shot is approved once all its tasks are.</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div className="w-64">
            <ProjectPicker
              value={project}
              onChange={(id) => {
                setPicked(id);
                setSequence(null);
              }}
            />
          </div>
          {project && (
            <div className="w-64 space-y-1">
              <label htmlFor="sign-off-sequence" className="block text-xs font-mono text-slate-400">
                Sequence
              </label>
              <SearchableSelect
                id="sign-off-sequence"
                value={sequence ?? ''}
                onChange={(id) => setSequence(id || null)}
                className="flex w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-200"
                options={(sequences.data ?? []).map((s) => ({ value: s.id, label: `${s.code}${s.name ? ` · ${s.name}` : ''}` }))}
              />
            </div>
          )}
          <label className="flex items-center gap-1.5 pb-2 text-xs text-slate-300">
            <input type="checkbox" checked={onlyReady} onChange={(e) => setOnlyReady(e.target.checked)} /> Only ready to approve
          </label>
        </div>
      </div>
      {!project ? (
        <p className="text-sm text-slate-400">Choose a project.</p>
      ) : (
        <QueryBoundary isLoading={sequences.isLoading} error={sequences.error} onRetry={() => void sequences.refetch()} entityName="sequences">
          {sequence ? <Sequence projectId={project} sequenceId={sequence} onlyReady={onlyReady} /> : <p className="text-sm text-slate-400">This project has no sequences.</p>}
        </QueryBoundary>
      )}
    </div>
  );
};

const Sequence: React.FC<{ projectId: string; sequenceId: string; onlyReady: boolean }> = ({ projectId, sequenceId, onlyReady }) => {
  const queryClient = useQueryClient();
  const canApprove = useCan('shot.approve', { projectId });
  const [busy, setBusy] = useState<string | null>(null);
  const shots = useQuery({
    queryKey: [...shotsApi.keys.lists(), 'sign-off', projectId, sequenceId],
    queryFn: ({ signal }) => fetchAllRows(shotsApi.list, { project: projectId, sequence_id: sequenceId, ordering: 'code' }, { signal }),
  });
  const rows = shots.data ?? [];
  const lists = useQueries({
    queries: rows.map((shot) => ({
      queryKey: [...tasksApi.keys.lists(), 'sign-off', shot.id],
      queryFn: ({ signal }: { signal: AbortSignal }) => fetchAllRows(tasksApi.list, { shot_id: shot.id, ordering: 'code' }, { signal }),
    })),
  });
  const tasksOf = (index: number): Task[] => lists[index]?.data ?? [];
  const loaded = lists.every((q) => q.data !== undefined);
  const columns = useMemo(() => columnsOf(lists.map((q) => q.data ?? [])), [lists]);
  const states = rows.map((shot, i) => signOffState(shot, tasksOf(i)));
  const count = (state: string) => (loaded ? states.filter((s) => s === state).length : null);

  const approve = async (shot: Shot) => {
    setBusy(shot.id);
    try {
      if (needsPendingReview(shot)) await shotsApi.update(shot.id, { status: 'Pending Review' });
      await shotsApi.approve(shot.id);
      notify.success(`${shot.code} approved.`);
    } catch (error) {
      notify.fromError(error);
    } finally {
      setBusy(null);
      for (const queryKey of [shotsApi.keys.all, tasksApi.keys.all]) void queryClient.invalidateQueries({ queryKey });
    }
  };

  return (
    <QueryBoundary isLoading={shots.isLoading} error={shots.error} onRetry={() => void shots.refetch()} entityName="shots">
      <p className="text-xs text-slate-400" aria-label="Sign-off summary">
        {rows.length} shot{rows.length === 1 ? '' : 's'}
        {loaded && ` · ${count('ready')} ready to approve · ${count('approved')} approved · ${count('waiting')} waiting for tasks`}
      </p>
      {rows.length === 0 ? (
        <p className="text-sm text-slate-400">This sequence has no shots.</p>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-800">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-900/80 text-slate-400">
              <tr>
                <th className="px-3 py-2">Shot</th>
                <th className="px-3 py-2">Status</th>
                {columns.map((c) => (
                  <th key={c} className="px-3 py-2">
                    {c}
                  </th>
                ))}
                <th className="px-3 py-2">Newest version</th>
                <th className="px-3 py-2">Sign-off</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {rows.map((shot, i) => {
                const tasks = liveTasks(tasksOf(i));
                const state = states[i];
                if (onlyReady && !(state === 'ready' && mayOffer(shot))) return null;
                const { open } = readiness(tasks);
                return (
                  <tr key={shot.id} aria-label={shot.code} className="align-top text-slate-200">
                    <td className="px-3 py-2 font-semibold">
                      <Link to={`/shots/${shot.id}`} className="hover:text-cyan-300">
                        {shot.code}
                      </Link>
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge status={shot.status} size="xs" />
                    </td>
                    {columns.map((c) => (
                      <td key={c} className="px-3 py-2">
                        <span className="flex flex-col gap-1">
                          {tasks
                            .filter((t) => columnOf(t) === c)
                            .map((t) => (
                              <Link key={t.id} to={`/tasks/${t.id}`} title={[t.code, t.assignee_name].filter(Boolean).join(' · ')}>
                                <StatusBadge status={t.status} size="xs" />
                              </Link>
                            ))}
                        </span>
                      </td>
                    ))}
                    <td className="px-3 py-2">
                      {shot.current_version_id ? (
                        <Link to={`/versions/${shot.current_version_id}`} className="text-cyan-300 hover:underline">
                          {shot.current_version || 'Open'}
                        </Link>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="px-3 py-2">
                      {lists[i]?.data === undefined ? (
                        <span className="text-slate-500">…</span>
                      ) : state === 'approved' ? (
                        <span className="text-emerald-300">Approved</span>
                      ) : state === 'waiting' ? (
                        <span className="text-slate-400">
                          Waiting for {open.slice(0, WAITING_NAMED).map((t) => t.code).join(', ')}
                          {open.length > WAITING_NAMED ? ` and ${open.length - WAITING_NAMED} more` : ''}
                        </span>
                      ) : canApprove && mayOffer(shot) ? (
                        <Button size="sm" variant="primary" disabled={busy !== null} leftIcon={<Check className="h-3.5 w-3.5" aria-hidden />} onClick={() => void approve(shot)}>
                          Approve
                        </Button>
                      ) : (
                        <span className="text-emerald-300">Ready</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </QueryBoundary>
  );
};

import { useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { versionThumbnail, versionsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { projectScopedApi } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { formatDateTime } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { findActiveMembership } from '@/core/permissions/access';
import { useCan } from '@/core/permissions/useCan';
import { useToolbarProject } from '@/core/production/useActiveProjectScope';
import { MemberSelect } from '@/modules/production/work/pickers';
import { Button } from '@/shared/components/Button';
import { cn } from '@/shared/utils/cn';
import { AddToPlaylistDialog } from './AddToPlaylist';
import { checkedLine } from './VersionDecision';
import { LONG_WAIT_DAYS, dailiesLink, departmentChoices, queueParams, waitingDays } from './reviewQueues';
import type { QueueScope, ReviewQueue } from './reviewQueues';

/** One page of a queue; a longer queue says how many more wait (Dailies plays them all). */
const PAGE_SIZE = 200;

interface Tab {
  queue: ReviewQueue;
  label: string;
  empty: string;
}

const TABS: readonly Tab[] = [
  { queue: 'assigned', label: 'Assigned to me', empty: 'Nothing assigned to you waits for review.' },
  { queue: 'passed', label: 'Passed to me', empty: 'No lead has passed anything to you.' },
  { queue: 'department', label: 'My department', empty: 'Nothing in this department waits for review.' },
  { queue: 'none', label: 'No reviewer', empty: 'Every version waiting for review has a reviewer.' },
];

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/**
 * My Reviews (CR-93): everything waiting for review that is the caller's to see to, in four queues. What is assigned
 * to them, what a lead passed to them, their department's work (leads: `task.create`) and work nobody reviews
 * (supervisors and producers: `task.approve` or `project.update`, Q-93-2). A row opens Dailies on the same queue.
 * Ticked rows play by themselves in Dailies, or go into a playlist of the project (`playlist.create`/`.update`).
 */
export const MyReviewsPage: React.FC = () => {
  const { user } = useCurrentUser();
  // The toolbar's project, as on every production page.
  const project = useToolbarProject();
  const [params, setParams] = useSearchParams();
  const canLead = useCan('task.create');
  const canRoute = useCan(['task.approve', 'project.update'], { mode: 'any' });
  const canSetReviewer = useCan('task.update');
  const canCreatePlaylist = useCan('playlist.create');
  const canUpdatePlaylist = useCan('playlist.update');
  const tabs = TABS.filter((t) => (t.queue === 'department' ? canLead : t.queue === 'none' ? canRoute : true));
  const wanted = params.get('tab') as ReviewQueue | null;
  const tab = tabs.find((t) => t.queue === wanted) ?? tabs[0];
  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes)) {
      if (value === null) next.delete(key);
      else next.set(key, value);
    }
    setParams(next, { replace: true });
  };

  // The department: the caller's membership's, else one they pick (a lead of the whole project).
  const membership = user && project ? findActiveMembership(user, project) : undefined;
  const fixed = (membership?.department ?? '').trim();
  const choosing = tab.queue === 'department' && Boolean(project) && !fixed;
  const members = useQuery({
    queryKey: ['project-members', project],
    queryFn: ({ signal }) => projectScopedApi.members(project as string, signal),
    enabled: choosing,
    staleTime: 60_000,
  });
  const waiting = useQuery({
    queryKey: [...versionsApi.keys.lists(), 'my-reviews', 'departments', project],
    queryFn: ({ signal }) => versionsApi.list({ project: project as string, status: 'Pending Review', page_size: PAGE_SIZE }, signal),
    enabled: choosing,
  });
  const choices = choosing ? departmentChoices((members.data?.results ?? []).map((m) => m.department), waiting.data?.results ?? []) : [];
  const requested = params.get('department') ?? '';
  const department = fixed || (choices.find((c) => c.toLowerCase() === requested.toLowerCase()) ?? (choices.length === 1 ? choices[0] : ''));

  const scopeOf = (queue: ReviewQueue): QueueScope => ({ queue, project, department });
  const scope = scopeOf(tab.queue);
  const request = queueParams(scope);
  // Each tab's count, one row each.
  const counts = useQueries({
    queries: tabs.map((t) => {
      const asked = queueParams(scopeOf(t.queue));
      return {
        queryKey: [...versionsApi.keys.lists(), 'my-reviews', 'count', asked],
        queryFn: ({ signal }: { signal?: AbortSignal }) => versionsApi.list({ ...asked, page_size: 1 }, signal),
        enabled: Boolean(asked) && t.queue !== tab.queue,
      };
    }),
  });
  const list = useQuery({
    queryKey: [...versionsApi.keys.lists(), 'my-reviews', request],
    queryFn: ({ signal }) => versionsApi.list({ ...request, page_size: PAGE_SIZE }, signal),
    enabled: Boolean(request),
  });
  const countOf = (i: number) => (tabs[i].queue === tab.queue ? list.data?.count : counts[i]?.data?.count);
  const rows = list.data?.results ?? [];
  const now = new Date();
  // The ticks belong to one queue as asked: another tab, department or project starts with none.
  const asking = JSON.stringify(request);
  const [ticks, setTicks] = useState<{ asking: string; ids: ReadonlySet<string> }>({ asking, ids: new Set() });
  // Dropped when the queue changes, so coming back to it does not bring them back.
  if (ticks.asking !== asking) setTicks({ asking, ids: new Set() });
  const tickedIds = ticks.asking === asking ? ticks.ids : new Set<string>();
  // In the queue's order, and only rows still on the page.
  const ticked = rows.filter((v) => tickedIds.has(v.id));
  const setTicked = (ids: Iterable<string>) => setTicks({ asking, ids: new Set(ids) });
  const toggle = (id: string) => setTicked(tickedIds.has(id) ? [...tickedIds].filter((t) => t !== id) : [...tickedIds, id]);
  const allTicked = rows.length > 0 && ticked.length === rows.length;
  const [adding, setAdding] = useState(false);

  return (
    <div className="w-full space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-white">My Reviews</h1>
          <p className="mt-1 text-xs text-slate-400">Everything waiting for review that is yours to see to.</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {choosing && choices.length > 0 && (
            <div className="w-56 space-y-1">
              <label htmlFor="my-reviews-department" className="block text-xs font-mono text-slate-400">
                Department
              </label>
              <SearchableSelect id="my-reviews-department" aria-label="Department" value={department} onChange={(d) => set({ department: d })} placeholder="Choose a department" options={choices.map((d) => ({ value: d, label: d }))} />
            </div>
          )}
          <Link to={dailiesLink(scope)} aria-disabled={!request || rows.length === 0} className={cn('rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-200 hover:border-cyan-500/60', (!request || rows.length === 0) && 'pointer-events-none opacity-50')}>
            Play in Dailies
          </Link>
        </div>
      </div>
      <div role="tablist" aria-label="Queues" className="flex flex-wrap gap-2">
        {tabs.map((t, i) => {
          const count = countOf(i);
          return (
            <button key={t.queue} type="button" role="tab" aria-selected={t.queue === tab.queue} onClick={() => set({ tab: t.queue })} className={cn('rounded-lg border px-3 py-1.5 text-xs', t.queue === tab.queue ? 'border-cyan-500/60 bg-cyan-500/10 text-cyan-200' : 'border-slate-800 text-slate-300 hover:border-slate-700')}>
              {t.label}
              {count !== undefined && <span className="ml-1.5 text-slate-400">({count})</span>}
            </button>
          );
        })}
      </div>
      {!request ? (
        <p className="text-sm text-slate-400">
          {!project ? 'Choose a project in the toolbar.' : choosing && (members.isLoading || waiting.isLoading) ? 'Loading…' : choices.length === 0 ? 'Nothing on this project names a department yet.' : 'Choose your department.'}
        </p>
      ) : (
        <QueryBoundary isLoading={list.isLoading} error={list.error} onRetry={() => void list.refetch()} entityName="versions" isEmpty={rows.length === 0} empty={{ title: 'Nothing waits here', description: tab.empty }}>
          <div role="toolbar" aria-label="Ticked versions" className="mb-2 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-400">{ticked.length === 0 ? 'Tick versions to play them by themselves or keep them in a playlist.' : `${plural(ticked.length, 'version')} ticked`}</span>
            <Link to={dailiesLink(scope, undefined, ticked.map((v) => v.id))} aria-disabled={ticked.length === 0} className={cn('rounded-lg border border-slate-700 px-3 py-1.5 text-slate-200 hover:border-cyan-500/60', ticked.length === 0 && 'pointer-events-none opacity-50')}>
              Play ticked
            </Link>
            {(canCreatePlaylist || canUpdatePlaylist) && (
              <Button size="sm" variant="outline" disabled={ticked.length === 0} onClick={() => setAdding(true)}>
                Add to playlist
              </Button>
            )}
            {ticked.length > 0 && (
              <Button size="sm" variant="ghost" onClick={() => setTicked([])}>
                Clear ticks
              </Button>
            )}
          </div>
          <div className="overflow-x-auto rounded-xl border border-slate-800">
            <table className="w-full text-left text-xs text-slate-200">
              <thead className="text-slate-400">
                <tr>
                  <th className="w-8 px-3 py-2">
                    <input type="checkbox" aria-label="Tick every version shown" checked={allTicked} onChange={() => setTicked(allTicked ? [] : rows.map((v) => v.id))} />
                  </th>
                  <th className="px-3 py-2 font-medium">Version</th>
                  <th className="px-3 py-2 font-medium">Task</th>
                  <th className="px-3 py-2 font-medium">Artist</th>
                  <th className="px-3 py-2 font-medium">Reviewer</th>
                  <th className="px-3 py-2 font-medium">Waiting</th>
                  <th className="px-3 py-2 font-medium">
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800">
                {rows.map((v) => (
                  <Row key={v.id} version={v} link={dailiesLink(scope, v.id)} now={now} canSetReviewer={tab.queue === 'none' && canSetReviewer} ticked={tickedIds.has(v.id)} onTick={() => toggle(v.id)} />
                ))}
              </tbody>
            </table>
          </div>
          {(list.data?.count ?? 0) > rows.length && <p className="mt-2 text-xs text-slate-400">The first {rows.length} of {list.data?.count}; Dailies plays them all.</p>}
        </QueryBoundary>
      )}
      {adding && project && (
        <AddToPlaylistDialog
          isOpen
          project={project}
          versions={ticked}
          canCreate={canCreatePlaylist}
          canUpdate={canUpdatePlaylist}
          onClose={(added) => {
            setAdding(false);
            if (added) setTicked([]);
          }}
        />
      )}
    </div>
  );
};

const Row: React.FC<{ version: Version; link: string; now: Date; canSetReviewer: boolean; ticked: boolean; onTick: () => void }> = ({ version: v, link, now, canSetReviewer, ticked, onTick }) => {
  const days = waitingDays(v.created_at, now);
  const thumbnail = versionThumbnail(v);
  const [setting, setSetting] = useState(false);
  return (
    <tr aria-label={v.code}>
      <td className="px-3 py-2">
        <input type="checkbox" aria-label={`Tick ${v.code}`} checked={ticked} onChange={onTick} />
      </td>
      <td className="px-3 py-2">
        <div className="flex items-center gap-2">
          {thumbnail ? <img src={thumbnail} alt="" className="h-9 w-16 rounded object-cover" /> : <div className="h-9 w-16 rounded bg-slate-800" />}
          <div>
            <Link to={`/versions/${v.id}`} className="font-semibold hover:text-cyan-300">
              {v.code}
            </Link>
            <span className="block text-slate-400">{[v.project_code, v.version_number].filter(Boolean).join(' · ')}</span>
          </div>
        </div>
      </td>
      <td className="px-3 py-2">
        {v.task_id && v.task_code ? (
          <Link to={`/tasks/${v.task_id}`} className="hover:text-cyan-300">
            {v.task_title || v.task_code}
          </Link>
        ) : (
          '—'
        )}
        {v.task_department && <span className="block text-slate-400">{v.task_department}</span>}
      </td>
      <td className="px-3 py-2">{v.artist_name || '—'}</td>
      <td className="px-3 py-2">
        {setting && v.task_id ? <ReviewerForm taskId={v.task_id} projectId={v.project_id} onDone={() => setSetting(false)} /> : <span className={cn(!v.task_reviewer_id && 'text-amber-300')}>{v.task_reviewer_name || 'No reviewer'}</span>}
        {v.checked_at && <span className="block text-emerald-300">{checkedLine(v)}</span>}
      </td>
      <td className={cn('px-3 py-2', days > LONG_WAIT_DAYS && 'text-amber-300')} title={`Submitted ${formatDateTime(v.created_at)}`}>
        {days === 0 ? 'Today' : plural(days, 'day')}
      </td>
      <td className="px-3 py-2 text-right">
        <div className="flex justify-end gap-2">
          {canSetReviewer && v.task_id && !setting && (
            <Button size="sm" variant="outline" onClick={() => setSetting(true)}>
              Set reviewer
            </Button>
          )}
          <Link to={link} className="rounded-lg border border-cyan-500/50 px-3 py-1.5 text-cyan-200 hover:bg-cyan-500/10">
            Review
          </Link>
        </div>
      </td>
    </tr>
  );
};

/** Names the task's reviewer (`PATCH tasks/{id}/`, `task.update`); the row then leaves No reviewer. */
const ReviewerForm: React.FC<{ taskId: string; projectId: string | undefined; onDone: () => void }> = ({ taskId, projectId, onDone }) => {
  const queryClient = useQueryClient();
  const [reviewer, setReviewer] = useState('');
  const [saving, setSaving] = useState(false);
  const save = async () => {
    setSaving(true);
    try {
      await tasksApi.update(taskId, { reviewer });
      notify.success('Reviewer set.');
      onDone();
      await queryClient.invalidateQueries({ queryKey: versionsApi.keys.lists() });
    } catch (error) {
      notify.fromError(error);
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flex items-end gap-2">
      <div className="w-56">
        <MemberSelect projectId={projectId} value={reviewer} onChange={setReviewer} label="Reviewer" emptyLabel="— Choose —" />
      </div>
      <Button size="sm" variant="primary" disabled={!reviewer || saving} onClick={() => void save()}>
        Save
      </Button>
      <Button size="sm" variant="ghost" onClick={onDone}>
        Cancel
      </Button>
    </div>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { auditKeys } from '@/api/audit/audit';
import { mapHttpError } from '@/api/errors/errorMapper';
import { reviewMediaRefetchInterval, reviewsApi, versionsApi } from '@/api/production/review';
import { tasksApi } from '@/api/production/work';
import type { Version } from '@/api/production/review';
import { RecordAttachments } from '@/components/attachments/RecordAttachments';
import { EntityHistory } from '@/components/history/EntityHistory';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Button } from '@/shared/components/Button';
import { fetchAllRows } from '@/shared/data/listing';
import { EntityNotesTab } from '@/modules/production/work/EntityNotes';
import { StatusHistory } from '@/modules/production/work/StatusHistory';
import { StatusMenu } from '@/modules/production/work/StatusMenu';
import { PlaylistPicker } from './pickers';
import { VersionCompareTab, VersionPlaylistsTab, VersionPublishingTab } from './VersionExtras';
import { VersionDecision } from './VersionDecision';
import { VersionMediaTab } from './VersionMedia';
import { versionActions, versionBadges } from './versions';
import { formatDateTime } from '@/core/locale/studioLocale';

/** A whole frame number from the address, or `null` (missing, not a number, negative). */
export function frameParam(value: string | null): number | null {
  if (value === null || !/^\d+$/.test(value)) return null;
  const n = Number(value);
  return Number.isSafeInteger(n) ? n : null;
}

type TabId = 'overview' | 'media' | 'reviews' | 'playlists' | 'notes' | 'attachments' | 'publishing' | 'compare' | 'status' | 'changes';
const TABS: ReadonlyArray<{ id: TabId; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'media', label: 'Media' },
  { id: 'compare', label: 'Compare' },
  { id: 'reviews', label: 'Reviews' },
  { id: 'playlists', label: 'Playlists' },
  { id: 'notes', label: 'Notes' },
  { id: 'attachments', label: 'Attachments' },
  { id: 'publishing', label: 'Publishing' },
  { id: 'status', label: 'Status history' },
  { id: 'changes', label: 'Changes' },
];

const Fact: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <div>
    <dt className="text-[11px] uppercase tracking-wide text-slate-500">{label}</dt>
    <dd className="mt-0.5 text-sm text-slate-200">{children || '—'}</dd>
  </div>
);

/**
 * The version's task, who it is assigned to and who reviews it (RP-21), read from the task itself. Whoever may not read the
 * task sees none of the three: a client member is answered 404 (the external scope), a role without `task.view` 403, and
 * without `task.view` it is not asked for. Any other failure shows them empty.
 */
const VersionTaskFacts: React.FC<{ version: Version }> = ({ version }) => {
  const taskId = version.task_id;
  const canView = useCan('task.view', { projectId: version.project_id });
  const { user } = useCurrentUser();
  const query = useQuery({ queryKey: tasksApi.keys.detail(taskId ?? ''), queryFn: ({ signal }) => tasksApi.get(taskId as string, signal), enabled: Boolean(taskId) && canView });
  if (!taskId || !canView || query.isLoading) return null;
  const status = query.error ? mapHttpError(query.error).status : null;
  if (status === 403 || status === 404) return null;
  const task = query.data;
  return (
    <>
      <Fact label="Task">
        {task && (
          <Link to={`/tasks/${task.id}`} className="text-cyan-300 hover:underline">
            {task.code} · {task.title}
          </Link>
        )}
      </Fact>
      <Fact label="Assignee">{task?.assignee_name}</Fact>
      <Fact label="Reviewer">{task?.reviewer_id && task.reviewer_id === user?.id ? 'You' : task?.reviewer_name}</Fact>
    </>
  );
};

/** The reviews showing this version, every page of them (`version_id`, C-RP-03). */
const VersionReviews: React.FC<{ version: Version }> = ({ version }) => {
  const canCreate = useCan('review.create');
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const reviews = useQuery({
    queryKey: [...reviewsApi.keys.lists(), 'of-version', version.id],
    queryFn: ({ signal }) => fetchAllRows(reviewsApi.list, { version_id: version.id }, { signal }),
  });
  const [starting, setStarting] = useState(false);
  const [title, setTitle] = useState(`${version.entity_code} ${version.version_number} review`);
  const [code, setCode] = useState(`${version.code}_REVIEW`.toUpperCase());
  return (
    <div className="space-y-3">
      {canCreate && (
        <Button size="sm" variant="primary" onClick={() => setStarting(true)}>
          Start a review
        </Button>
      )}
      <QueryBoundary isLoading={reviews.isLoading} error={reviews.error} onRetry={() => void reviews.refetch()} entityName="reviews" isEmpty={(reviews.data ?? []).length === 0} empty={{ title: 'Not in any review', description: 'Start a review to put this version in front of the supervisor.' }}>
        <ul aria-label="Reviews of this version" className="space-y-2">
          {(reviews.data ?? []).map((r) => (
            <li key={r.id} className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/60 px-3 py-2 text-xs">
              <Link to={`/reviews/${r.id}`} className="font-semibold text-cyan-300 hover:underline">
                {r.code} · {r.title}
              </Link>
              <StatusBadge status={r.status} />
            </li>
          ))}
        </ul>
      </QueryBoundary>
      <ConfirmDialog
        isOpen={starting}
        title={`Start a review of ${version.version_number}`}
        confirmLabel="Start review"
        onClose={() => setStarting(false)}
        message={
          <div className="space-y-3">
            <label className="block text-xs text-slate-400">
              Title
              <input aria-label="Review title" value={title} onChange={(e) => setTitle(e.target.value)} className="mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200" />
            </label>
            <label className="block text-xs text-slate-400">
              Code
              <input aria-label="Review code" value={code} onChange={(e) => setCode(e.target.value)} className="mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200" />
            </label>
          </div>
        }
        onConfirm={async () => {
          const created = await reviewsApi.create({ project: version.project_id, title: title.trim(), code: code.trim(), entity_type: version.entity_type, entity_id: version.entity_id, entity_code: version.entity_code });
          await reviewsApi.addVersion(created.id, version.id);
          await queryClient.invalidateQueries({ queryKey: reviewsApi.keys.all });
          navigate(`/reviews/${created.id}`);
        }}
      />
    </div>
  );
};

const AddToPlaylist: React.FC<{ version: Version }> = ({ version }) => {
  const [open, setOpen] = useState(false);
  const [playlist, setPlaylist] = useState<string | null>(null);
  const [name, setName] = useState('');
  return (
    <>
      <Button size="sm" variant="outline" onClick={() => setOpen(true)}>
        Add to playlist
      </Button>
      <ConfirmDialog
        isOpen={open}
        title={`Add ${version.version_number} to a playlist`}
        confirmLabel="Add"
        onClose={() => setOpen(false)}
        message={
          <div className="space-y-3">
            <PlaylistPicker label="Existing playlist" value={playlist} onChange={setPlaylist} filters={{ project_id: version.project_id }} />
            <label className="block text-xs text-slate-400">
              …or a new playlist
              <input aria-label="New playlist name" value={name} onChange={(e) => setName(e.target.value)} className="mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200" />
            </label>
          </div>
        }
        onConfirm={async () => {
          if (!playlist && !name.trim()) throw new Error('Choose a playlist or name a new one.');
          await versionsApi.addToPlaylist(version.id, playlist ? { playlist_id: playlist } : { playlist_name: name.trim() });
          notify.success('Added to the playlist.');
        }}
      />
    </>
  );
};

export const VersionWorkspace: React.FC = () => {
  const { versionId = '' } = useParams();
  const queryClient = useQueryClient();
  const canUpdate = useCan('version.update');
  const canPublish = useCan('version.publish');
  // `?tab=` opens a tab, as a notification's link does (RP-6: `?tab=notes`, `?tab=media`).
  const [params] = useSearchParams();
  const requested = params.get('tab');
  const asked = TABS.some((t) => t.id === requested) ? (requested as TabId) : null;
  // `?frame=` opens the player of the Media or Compare tab at that frame (A4: a note's link from My Work).
  const frame = frameParam(params.get('frame'));
  const [tab, setTab] = useState<TabId>(asked ?? 'overview');
  useEffect(() => {
    if (asked) setTab(asked);
  }, [asked]);
  const [action, setAction] = useState<ReturnType<typeof versionActions>[number] | null>(null);
  // While the media worker runs a job the version is refetched every 5 seconds; its signed links are fetched again before they expire (RP-5).
  const query = useQuery({ queryKey: versionsApi.keys.detail(versionId), queryFn: ({ signal }) => versionsApi.get(versionId, signal), enabled: Boolean(versionId), refetchInterval: (q) => reviewMediaRefetchInterval([q.state.data]) });
  const v = query.data;
  // Approving a version may approve its task on the server (RP-3, C-RP-15), so the task queries are refetched too.
  const refresh = () => Promise.all([versionsApi.keys.all, tasksApi.keys.all, auditKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey })));
  return (
    <div className="p-4 sm:p-6 space-y-5 w-full">
      <QueryBoundary isLoading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} entityName="version">
        {v && (
          <>
            <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 pb-4 border-b border-slate-800">
              <div>
                <Link to="/versions" className="text-[11px] text-slate-500 hover:text-slate-300">
                  ← Versions
                </Link>
                <h1 className="text-xl font-bold text-white tracking-tight">
                  {v.code} · {v.version_number}
                </h1>
                <p className="text-xs text-slate-400 mt-1">
                  {v.entity_type} {v.entity_code} · {v.project_code}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {versionBadges(v)}
                <StatusMenu entity="version" status={v.status} name={v.code} canChange={canUpdate && !v.is_published} change={(next) => versionsApi.update(v.id, { status: next })} invalidate={[versionsApi.keys.all, tasksApi.keys.all]} />
                {versionActions(v, canPublish).map((a) => (
                  <Button key={a.label} size="sm" variant="outline" onClick={() => setAction(a)}>
                    {a.label}
                  </Button>
                ))}
                <AddToPlaylist version={v} />
                {canUpdate && (
                  <Link to={`/versions/${v.id}/edit`}>
                    <Button size="sm" variant="outline">
                      Edit
                    </Button>
                  </Link>
                )}
              </div>
            </div>

            <VersionDecision key={v.id} version={v} />

            <div role="tablist" aria-label="Version sections" className="flex gap-1 border-b border-slate-800">
              {TABS.map((t) => (
                <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => setTab(t.id)} className={`px-3 py-2 text-xs font-semibold ${tab === t.id ? 'text-cyan-300 border-b-2 border-cyan-400' : 'text-slate-400 hover:text-slate-200'}`}>
                  {t.label}
                </button>
              ))}
            </div>
            {tab === 'overview' && (
              <>
                <dl className="grid grid-cols-2 md:grid-cols-4 gap-4">
                  <Fact label="Department">{v.department}</Fact>
                  <Fact label="Artist">{v.artist_name}</Fact>
                  <Fact label="Checked by">{v.checked_at ? `${v.checked_by_name}, ${formatDateTime(v.checked_at, '')}` : ''}</Fact>
                  <VersionTaskFacts version={v} />
                  <Fact label="Frames">{v.frame_range}</Fact>
                  <Fact label="Resolution">{v.resolution}</Fact>
                  <Fact label="Frame rate">{v.fps}</Fact>
                  <Fact label="Colour space">{v.color_space}</Fact>
                  <Fact label="Published">{formatDateTime(v.published_at, '')}</Fact>
                  <Fact label="Created">{formatDateTime(v.created_at, '')}</Fact>
                </dl>
                {v.notes && <p className="text-sm text-slate-300 whitespace-pre-wrap">{v.notes}</p>}
                {v.changelog && <p className="text-xs text-slate-400 whitespace-pre-wrap">{v.changelog}</p>}
              </>
            )}
            {tab === 'media' && <VersionMediaTab version={v} initialFrame={frame} />}
            {tab === 'compare' && <VersionCompareTab version={v} initialFrame={frame} />}
            {tab === 'reviews' && <VersionReviews version={v} />}
            {tab === 'playlists' && <VersionPlaylistsTab version={v} />}
            {tab === 'notes' && <EntityNotesTab target={{ type: 'Version', id: v.id, code: v.code, name: '', projectId: v.project_id }} />}
            {tab === 'attachments' && <RecordAttachments target={{ type: 'Version', id: v.id }} />}
            {tab === 'publishing' && <VersionPublishingTab version={v} />}
            {tab === 'status' && <StatusHistory queryKey={[...versionsApi.keys.detail(v.id), 'status-history']} fetch={(signal) => versionsApi.statusHistory(v.id, signal)} />}
            {tab === 'changes' && <EntityHistory targetType="Version" targetId={v.id} />}

            <ConfirmDialog
              isOpen={action !== null}
              title={action ? `${action.label}: ${v.code}` : ''}
              message={action?.confirm ?? ''}
              confirmLabel={action?.label ?? 'Confirm'}
              destructive={action?.destructive}
              onClose={() => setAction(null)}
              onConfirm={async () => {
                if (!action) return;
                await action.run(); // a refusal (not approved, separation of duties…) stays in the dialog with the server's reason
                await refresh();
              }}
            />
          </>
        )}
      </QueryBoundary>
    </div>
  );
};

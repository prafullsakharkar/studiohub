import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, AlertCircle, Archive, CheckSquare, ChevronLeft, Clapperboard, Copy, Edit, FileText, Film, GitBranch, HardDrive, LayoutGrid, ListVideo, Plus, Tv } from 'lucide-react';
import type React from 'react';
import { useMemo } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { auditKeys } from '@/api/audit/audit';
import { episodesApi, sequencesApi } from '@/api/production/structure';
import type { Episode, Sequence } from '@/api/production/structure';
import { shotsApi } from '@/api/production/work';
import type { Shot } from '@/api/production/work';
import { formatDate } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { DetailGrid } from '@/modules/directory/workspace/DetailGrid';
import { Table } from '@/modules/identity/components/ui';
import { ScopeMediaTab, ScopeReviewsTab, ScopeVersionsTab } from '@/modules/production/review/EntityRecords';
import type { ScopeRef } from '@/modules/production/review/EntityRecords';
import { EntityNotesTab } from '@/modules/production/work/EntityNotes';
import { EntityTasksPanel, WorkHistoryPanel } from '@/modules/production/work/panels';
import { Button } from '@/shared/components/Button';
import { LoadingSpinner } from '@/shared/components/LoadingSpinner';
import { Pagination } from '@/shared/components/Pagination';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { ScrollableTabs, type TabItem } from '@/shared/components/tabs/ScrollableTabs';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { type BreadcrumbItem, CanonicalWorkspaceHeader, WorkspaceShell, type WorkspaceAction } from '@/shared/workspace/canonical';

/**
 * The episode's and the sequence's pages, laid out like the shot's: the record's own fields
 * (`GET /episodes/{id}/`, `GET /sequences/{id}/`), what is filed under it (an episode's sequences and
 * shots, a sequence's shots, read with `episode_id` / `sequence_id`), and the shot page's tabs over
 * everything under it. Tasks are the sequence's own (`sequence_id`); the server has no episode tasks.
 */

const frames = (row: { frame_in: number; frame_out: number }) => `${row.frame_in}–${row.frame_out}`;
const linkClass = 'font-semibold text-cyan-300 hover:underline';

// ---------------------------------------------------------------- what is filed under the record

/** The shots of an episode (`episode_id`) or of a sequence (`sequence_id`). */
export const ScopeShotsPanel: React.FC<{ scope: ScopeRef; code: string }> = ({ scope, code }) => {
  const canCreate = useCan('shot.create');
  const link = scope.type === 'Episode' ? { episode_id: scope.id } : { sequence_id: scope.id };
  const list = usePaginatedList<Shot>({ queryKey: [...shotsApi.keys.lists(), 'in', scope.type, scope.id], fetchPage: shotsApi.list, filters: { project_id: scope.projectId, ...link }, ordering: 'code' });
  const createTo = `/shots/new?project=${scope.projectId}${scope.type === 'Sequence' ? `&sequence_id=${scope.id}` : ''}`;
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-white">Shots in {code}</h2>
        {canCreate && (
          <Link to={createTo}>
            <Button size="sm" variant="primary" leftIcon={<Plus className="w-3.5 h-3.5" />}>
              New shot
            </Button>
          </Link>
        )}
      </div>
      <QueryBoundary isLoading={list.isLoading} error={list.rows.length === 0 ? list.error : null} onRetry={() => void list.refetch()} entityName="shots" isEmpty={list.rows.length === 0} empty={{ title: 'No shots yet', description: `Shots filed under ${code} appear here.` }}>
        <Table label={`Shots in ${code}`} columns={[...['Shot', 'Name'], ...(scope.type === 'Episode' ? ['Sequence'] : []), 'Frames', 'Artist', 'Status']}>
          {list.rows.map((shot) => (
            <tr key={shot.id} className="hover:bg-slate-900/60">
              <td className="px-4 py-2">
                <Link to={`/shots/${shot.id}`} className={linkClass}>
                  {shot.code}
                </Link>
              </td>
              <td className="px-4 py-2 text-slate-300">{shot.name || '—'}</td>
              {scope.type === 'Episode' && <td className="px-4 py-2 text-slate-300">{shot.sequence_id ? <Link to={`/sequences/${shot.sequence_id}`} className="text-cyan-300 hover:underline">{shot.sequence_code}</Link> : '—'}</td>}
              <td className="px-4 py-2 text-slate-300">{`${frames(shot)} (${shot.frame_count}f)`}</td>
              <td className="px-4 py-2 text-slate-300">{shot.assigned_artist_name || '—'}</td>
              <td className="px-4 py-2">
                <StatusBadge status={shot.status} />
              </td>
            </tr>
          ))}
        </Table>
        <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} totalPages={list.pageCount} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel="shots" />
      </QueryBoundary>
    </div>
  );
};

/** An episode's sequences (`episode_id`). */
export const EpisodeSequencesPanel: React.FC<{ episode: Episode }> = ({ episode }) => {
  const canCreate = useCan('sequence.create');
  const list = usePaginatedList<Sequence>({ queryKey: [...sequencesApi.keys.lists(), 'in', 'Episode', episode.id], fetchPage: sequencesApi.list, filters: { project_id: episode.project_id, episode_id: episode.id }, ordering: 'code' });
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-sm font-semibold text-white">Sequences in {episode.code}</h2>
        {canCreate && (
          <Link to={`/sequences/new?project=${episode.project_id}&episode_id=${episode.id}`}>
            <Button size="sm" variant="primary" leftIcon={<Plus className="w-3.5 h-3.5" />}>
              New sequence
            </Button>
          </Link>
        )}
      </div>
      <QueryBoundary isLoading={list.isLoading} error={list.rows.length === 0 ? list.error : null} onRetry={() => void list.refetch()} entityName="sequences" isEmpty={list.rows.length === 0} empty={{ title: 'No sequences yet', description: `Sequences filed under ${episode.code} appear here.` }}>
        <Table label={`Sequences in ${episode.code}`} columns={['Sequence', 'Name', 'Frames', 'Shots', 'Lead', 'Status']}>
          {list.rows.map((sequence) => (
            <tr key={sequence.id} className="hover:bg-slate-900/60">
              <td className="px-4 py-2">
                <Link to={`/sequences/${sequence.id}`} className={linkClass}>
                  {sequence.code}
                </Link>
              </td>
              <td className="px-4 py-2 text-slate-300">{sequence.name || '—'}</td>
              <td className="px-4 py-2 text-slate-300">{frames(sequence)}</td>
              <td className="px-4 py-2 text-slate-300">{sequence.shots_count}</td>
              <td className="px-4 py-2 text-slate-300">{sequence.lead_artist_name || '—'}</td>
              <td className="px-4 py-2">
                <StatusBadge status={sequence.status} />
              </td>
            </tr>
          ))}
        </Table>
        <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} totalPages={list.pageCount} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel="sequences" />
      </QueryBoundary>
    </div>
  );
};

// ---------------------------------------------------------------- the shared page frame

interface Frame {
  noun: 'episode' | 'sequence';
  listPath: string;
  listLabel: string;
  isLoading: boolean;
  error: unknown;
  id: string;
}

const Loading: React.FC<{ noun: string }> = ({ noun }) => (
  <div className="flex flex-col items-center justify-center min-h-[60vh]">
    <LoadingSpinner size="lg" />
    <span className="text-xs text-slate-400 mt-3 font-mono">Loading the {noun}…</span>
  </div>
);

const NotFound: React.FC<Frame> = ({ noun, id, listPath, listLabel }) => (
  <div className="p-12 text-center space-y-4 max-w-md mx-auto">
    <div className="w-12 h-12 rounded-2xl bg-rose-500/10 text-rose-400 flex items-center justify-center mx-auto border border-rose-500/20">
      <AlertCircle className="w-6 h-6" />
    </div>
    <h2 className="text-lg font-bold text-white">{noun === 'episode' ? 'Episode' : 'Sequence'} not found</h2>
    <p className="text-xs text-slate-400 leading-relaxed">
      The {noun} <span className="font-mono text-slate-300">{id}</span> does not exist, was archived, or you cannot see its project.
    </p>
    <Link to={listPath}>
      <Button variant="outline" size="sm" leftIcon={<ChevronLeft className="w-4 h-4" />}>
        Back to {listLabel}
      </Button>
    </Link>
  </div>
);

function useRecordPage(base: string) {
  const params = useParams<{ id?: string; tab?: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const id = params.id ?? '';
  return {
    id,
    tab: params.tab || 'overview',
    navigate,
    changeTab: (tabId: string) => navigate(`${base}/${id}/${tabId}`),
    invalidate: (keys: readonly unknown[]) => Promise.all([queryClient.invalidateQueries({ queryKey: keys }), queryClient.invalidateQueries({ queryKey: auditKeys.all })]),
  };
}

const attempt = async (action: () => Promise<unknown>) => {
  try {
    await action();
  } catch (error) {
    notify.fromError(error);
  }
};

const copyAction = (code: string, noun: string): WorkspaceAction => ({
  id: `copy-${noun}-code`,
  label: `Copy ${noun === 'episode' ? 'Episode' : 'Sequence'} Code`,
  icon: <Copy className="w-3.5 h-3.5" />,
  onClick: () => {
    void navigator.clipboard.writeText(code);
    notify.info(`${noun === 'episode' ? 'Episode' : 'Sequence'} code ${code} copied.`);
  },
});

// ---------------------------------------------------------------- episode

const EPISODE_TABS: TabItem[] = [
  { id: 'overview', label: 'Overview', icon: LayoutGrid },
  { id: 'sequences', label: 'Sequences', icon: ListVideo },
  { id: 'shots', label: 'Shots', icon: Clapperboard },
  { id: 'versions', label: 'Versions', icon: GitBranch },
  { id: 'reviews', label: 'Reviews', icon: Film },
  { id: 'notes', label: 'Notes', icon: FileText },
  { id: 'media', label: 'Media & Files', icon: HardDrive },
  { id: 'history', label: 'History', icon: Activity },
];

export const EpisodeWorkspacePage: React.FC = () => {
  const page = useRecordPage('/episodes');
  const query = useQuery({ queryKey: episodesApi.keys.detail(page.id), queryFn: ({ signal }) => episodesApi.get(page.id, signal), enabled: page.id !== '' });
  const episode = query.data;

  const actions: WorkspaceAction[] = useMemo(() => {
    if (!episode) return [];
    return [
      { id: 'edit-episode', label: 'Edit Episode', icon: <Edit className="w-3.5 h-3.5" />, variant: 'primary', permission: 'episode.update', onClick: () => page.navigate(`/episodes/${episode.id}/edit`) },
      { id: 'add-sequence', label: 'Add Sequence', icon: <Plus className="w-3.5 h-3.5" />, variant: 'outline', permission: 'sequence.create', onClick: () => page.navigate(`/sequences/new?project=${episode.project_id}&episode_id=${episode.id}`) },
      { id: 'add-note', label: 'Add Note', icon: <FileText className="w-3.5 h-3.5" />, permission: 'note.create', onClick: () => page.changeTab('notes') },
      copyAction(episode.code, 'episode'),
      {
        id: 'archive-episode',
        label: 'Archive Episode',
        icon: <Archive className="w-3.5 h-3.5 text-amber-400" />,
        dividerBefore: true,
        danger: true,
        permission: 'episode.delete',
        confirm: { title: `Archive ${episode.code}?`, message: `${episode.code} is hidden from the lists and can be restored from the archived view. Everything inside (sequences, shots, tasks, versions, time logs) is archived too and comes back on restore.`, confirmText: 'Archive Episode', variant: 'warning' },
        onClick: () => attempt(async () => { await episodesApi.archive(episode.id); await page.invalidate(episodesApi.keys.all); notify.success(`${episode.code} archived.`); page.navigate('/episodes'); }),
      },
    ];
    // biome-ignore lint/correctness/useExhaustiveDependencies: the handlers close over stable helpers
  }, [episode]);

  const frame: Frame = { noun: 'episode', listPath: '/episodes', listLabel: 'Episodes', isLoading: query.isLoading, error: query.error, id: page.id };
  if (query.isLoading) return <Loading noun="episode" />;
  if (query.error || !episode) return <NotFound {...frame} />;

  const scope: ScopeRef = { type: 'Episode', id: episode.id, projectId: episode.project_id };
  const breadcrumbs: BreadcrumbItem[] = [
    { label: 'StudioHub', href: '/' },
    { label: episode.project_code || 'Project', href: `/projects/${episode.project_id}` },
    { label: 'Episodes', href: '/episodes' },
    { label: episode.code },
  ];
  return (
    <WorkspaceShell
      activeTabKey={page.tab}
      header={
        <CanonicalWorkspaceHeader
          breadcrumbs={breadcrumbs}
          backTo="/episodes"
          backLabel="Back to Episodes"
          avatar={
            <div className="w-20 h-20 rounded-2xl bg-slate-950 flex items-center justify-center border border-slate-800">
              <Tv className="w-8 h-8 text-indigo-400" />
            </div>
          }
          title={episode.name || episode.code}
          code={episode.code}
          status={episode.status}
          metadata={[
            { label: 'Season', value: episode.season_number ?? '—' },
            { label: 'Episode', value: episode.episode_number ?? '—' },
            { label: 'Air date', value: formatDate(episode.air_date) },
            { label: 'Delivery', value: formatDate(episode.delivery_date) },
          ]}
          actions={actions}
        />
      }
      tabs={
        <div className="px-1">
          <ScrollableTabs tabs={EPISODE_TABS} activeTab={page.tab} onTabChange={page.changeTab} variant="pills" size="sm" />
        </div>
      }
    >
      {page.tab === 'overview' && (
        <DetailGrid
          title="Episode"
          description={episode.description}
          items={[
            { label: 'Code', value: episode.code },
            { label: 'Name', value: episode.name },
            { label: 'Status', value: episode.status },
            { label: 'Project', value: episode.project_code },
            { label: 'Season', value: episode.season_number },
            { label: 'Episode number', value: episode.episode_number },
            { label: 'Air date', value: episode.air_date ? formatDate(episode.air_date) : null },
            { label: 'Delivery date', value: episode.delivery_date ? formatDate(episode.delivery_date) : null },
            { label: 'Frame range', value: frames(episode) },
            { label: 'Duration', value: episode.duration_frames === null ? null : `${episode.duration_frames} frames` },
          ]}
        />
      )}
      {page.tab === 'sequences' && <EpisodeSequencesPanel episode={episode} />}
      {page.tab === 'shots' && <ScopeShotsPanel scope={scope} code={episode.code} />}
      {page.tab === 'versions' && <ScopeVersionsTab scope={scope} />}
      {page.tab === 'reviews' && <ScopeReviewsTab scope={scope} />}
      {page.tab === 'notes' && <EntityNotesTab target={{ type: 'Episode', id: episode.id, code: episode.code, name: episode.name, projectId: episode.project_id }} />}
      {page.tab === 'media' && <ScopeMediaTab scope={scope} />}
      {page.tab === 'history' && <WorkHistoryPanel targetType="Episode" id={episode.id} />}
    </WorkspaceShell>
  );
};

// ---------------------------------------------------------------- sequence

const SEQUENCE_TABS: TabItem[] = [
  { id: 'overview', label: 'Overview', icon: LayoutGrid },
  { id: 'shots', label: 'Shots', icon: Clapperboard },
  { id: 'tasks', label: 'Tasks', icon: CheckSquare },
  { id: 'versions', label: 'Versions', icon: GitBranch },
  { id: 'reviews', label: 'Reviews', icon: Film },
  { id: 'notes', label: 'Notes', icon: FileText },
  { id: 'media', label: 'Media & Files', icon: HardDrive },
  { id: 'history', label: 'History', icon: Activity },
];

export const SequenceWorkspacePage: React.FC = () => {
  const page = useRecordPage('/sequences');
  const query = useQuery({ queryKey: sequencesApi.keys.detail(page.id), queryFn: ({ signal }) => sequencesApi.get(page.id, signal), enabled: page.id !== '' });
  const sequence = query.data;
  // The sequence names its episode by id only; the episode's code comes from the episode.
  const episodeId = sequence?.episode_id ?? '';
  const episode = useQuery({ queryKey: episodesApi.keys.detail(episodeId), queryFn: ({ signal }) => episodesApi.get(episodeId, signal), enabled: episodeId !== '' });
  const episodeCode = episode.data?.code;

  const actions: WorkspaceAction[] = useMemo(() => {
    if (!sequence) return [];
    return [
      { id: 'edit-sequence', label: 'Edit Sequence', icon: <Edit className="w-3.5 h-3.5" />, variant: 'primary', permission: 'sequence.update', onClick: () => page.navigate(`/sequences/${sequence.id}/edit`) },
      { id: 'add-shot', label: 'Add Shot', icon: <Plus className="w-3.5 h-3.5" />, variant: 'outline', permission: 'shot.create', onClick: () => page.navigate(`/shots/new?project=${sequence.project_id}&sequence_id=${sequence.id}`) },
      { id: 'add-task', label: 'Add Task', icon: <Plus className="w-3.5 h-3.5" />, permission: 'task.create', onClick: () => page.navigate(`/tasks/new?project=${sequence.project_id}&entity_type=Sequence&entity_id=${sequence.id}`) },
      { id: 'add-note', label: 'Add Note', icon: <FileText className="w-3.5 h-3.5" />, permission: 'note.create', onClick: () => page.changeTab('notes') },
      copyAction(sequence.code, 'sequence'),
      {
        id: 'archive-sequence',
        label: 'Archive Sequence',
        icon: <Archive className="w-3.5 h-3.5 text-amber-400" />,
        dividerBefore: true,
        danger: true,
        permission: 'sequence.delete',
        confirm: { title: `Archive ${sequence.code}?`, message: `${sequence.code} is hidden from the lists and can be restored from the archived view. Everything inside (shots, tasks, versions, time logs) is archived too and comes back on restore.`, confirmText: 'Archive Sequence', variant: 'warning' },
        onClick: () => attempt(async () => { await sequencesApi.archive(sequence.id); await page.invalidate(sequencesApi.keys.all); notify.success(`${sequence.code} archived.`); page.navigate('/sequences'); }),
      },
    ];
    // biome-ignore lint/correctness/useExhaustiveDependencies: the handlers close over stable helpers
  }, [sequence]);

  const frame: Frame = { noun: 'sequence', listPath: '/sequences', listLabel: 'Sequences', isLoading: query.isLoading, error: query.error, id: page.id };
  if (query.isLoading) return <Loading noun="sequence" />;
  if (query.error || !sequence) return <NotFound {...frame} />;

  const scope: ScopeRef = { type: 'Sequence', id: sequence.id, projectId: sequence.project_id };
  const breadcrumbs: BreadcrumbItem[] = [
    { label: 'StudioHub', href: '/' },
    { label: sequence.project_code || 'Project', href: `/projects/${sequence.project_id}` },
    sequence.episode_id ? { label: episodeCode || 'Episode', href: `/episodes/${sequence.episode_id}` } : { label: 'Sequences', href: '/sequences' },
    { label: sequence.code },
  ];
  const episodeLink = sequence.episode_id ? (
    <Link to={`/episodes/${sequence.episode_id}`} className="text-cyan-300 hover:underline">
      {episodeCode || 'Episode'}
    </Link>
  ) : null;
  return (
    <WorkspaceShell
      activeTabKey={page.tab}
      header={
        <CanonicalWorkspaceHeader
          breadcrumbs={breadcrumbs}
          backTo="/sequences"
          backLabel="Back to Sequences"
          avatar={
            <div className="w-20 h-20 rounded-2xl bg-slate-950 flex items-center justify-center border border-slate-800">
              <ListVideo className="w-8 h-8 text-indigo-400" />
            </div>
          }
          title={sequence.name || sequence.code}
          code={sequence.code}
          status={sequence.status}
          metadata={[
            ...(episodeLink ? [{ label: 'Episode', value: episodeLink }] : []),
            { label: 'Frames', value: frames(sequence) },
            { label: 'Shots', value: sequence.shots_count },
            { label: 'Lead', value: sequence.lead_artist_name || 'Unassigned' },
          ]}
          actions={actions}
        />
      }
      tabs={
        <div className="px-1">
          <ScrollableTabs tabs={SEQUENCE_TABS} activeTab={page.tab} onTabChange={page.changeTab} variant="pills" size="sm" />
        </div>
      }
    >
      {page.tab === 'overview' && (
        <DetailGrid
          title="Sequence"
          description={sequence.description}
          items={[
            { label: 'Code', value: sequence.code },
            { label: 'Name', value: sequence.name },
            { label: 'Status', value: sequence.status },
            { label: 'Project', value: sequence.project_code },
            { label: 'Episode', value: episodeLink },
            { label: 'Department', value: sequence.department },
            { label: 'Frame range', value: frames(sequence) },
            { label: 'Shots', value: sequence.shots_count },
            { label: 'Lead artist', value: sequence.lead_artist_name },
            { label: 'Tags', value: sequence.tags.length > 0 ? sequence.tags.join(', ') : null },
          ]}
        />
      )}
      {page.tab === 'shots' && <ScopeShotsPanel scope={scope} code={sequence.code} />}
      {page.tab === 'tasks' && <EntityTasksPanel target={{ type: 'Sequence', id: sequence.id, code: sequence.code, projectId: sequence.project_id }} />}
      {page.tab === 'versions' && <ScopeVersionsTab scope={scope} />}
      {page.tab === 'reviews' && <ScopeReviewsTab scope={scope} />}
      {page.tab === 'notes' && <EntityNotesTab target={{ type: 'Sequence', id: sequence.id, code: sequence.code, name: sequence.name, projectId: sequence.project_id }} />}
      {page.tab === 'media' && <ScopeMediaTab scope={scope} />}
      {page.tab === 'history' && <WorkHistoryPanel targetType="Sequence" id={sequence.id} />}
    </WorkspaceShell>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { InputError } from '@/api/errors/serverMessage';
import { ARCHIVE_TYPES, archiveApi, archiveKeys, purgeLabel } from '@/api/production/archive';
import type { ArchivedRow, ArchiveType } from '@/api/production/archive';
import { projectsApi } from '@/api/production/structure';
import type { Project } from '@/api/production/structure';
import { EntityPicker } from '@/components/forms/EntityPicker';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { notify } from '@/core/notifications/notify';
import { PageShell, Table, formatDate, inputClass } from '@/modules/identity/components/ui';
import { Pagination } from '@/shared/components/Pagination';
import { RowActionButton, RowActions } from '@/shared/components/RowActionButton';
import { SearchInput } from '@/shared/components/SearchInput';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { SystemNav } from '../SystemNav';

const TYPE_LABELS: Record<ArchiveType, string> = {
  project: 'Project',
  episode: 'Episode',
  sequence: 'Sequence',
  shot: 'Shot',
  asset: 'Asset',
  task: 'Task',
};

const TYPE_OPTIONS = [{ value: '', label: 'All types' }, ...ARCHIVE_TYPES.map((type) => ({ value: type, label: TYPE_LABELS[type] }))];

/** What a permanent delete would remove, from the backend's dry run; asks for the code before it runs. */
const PurgeDialog: React.FC<{ row: ArchivedRow | null; onClose: () => void; onDone: () => Promise<unknown> }> = ({ row, onClose, onDone }) => {
  const [typed, setTyped] = useState('');
  const target = row ? { type: row.type, id: row.id } : null;
  const dryRun = useQuery({
    queryKey: [...archiveKeys.details(), 'dry-run', target],
    queryFn: () => archiveApi.purge(target as NonNullable<typeof target>, true),
    enabled: target !== null,
    staleTime: 0,
    gcTime: 0,
    retry: false,
  });
  const close = () => {
    setTyped('');
    onClose();
  };
  const counts = Object.entries(dryRun.data?.counts ?? {});

  return (
    <ConfirmDialog
      isOpen={row !== null}
      title="Delete permanently"
      destructive
      confirmLabel="Delete permanently"
      onClose={close}
      onConfirm={async () => {
        if (!row) return;
        if (typed.trim() !== row.code) throw new InputError(`Type ${row.code} to confirm.`);
        const result = await archiveApi.purge({ type: row.type, id: row.id });
        notify.success(`${row.code} and ${result.total - 1} rows under it were deleted for good.`);
        setTyped('');
        await onDone();
      }}
      message={
        <div className="space-y-3">
          <p>
            This deletes {TYPE_LABELS[row?.type ?? 'project'].toLowerCase()} <span className="font-mono text-slate-100">{row?.code}</span> and everything under it, delivered and published work and time logs included. It cannot be undone.
          </p>
          {dryRun.isLoading && <p className="text-xs text-slate-400">Counting what would be deleted…</p>}
          {dryRun.error && <p className="text-xs text-rose-300">Could not count what would be deleted.</p>}
          {counts.length > 0 && (
            <ul aria-label="What will be deleted" className="grid grid-cols-2 gap-x-4 gap-y-1 rounded-lg border border-slate-800 bg-slate-950/60 p-3 text-xs">
              {counts.map(([label, count]) => (
                <li key={label} className="flex justify-between gap-2">
                  <span className="text-slate-400">{purgeLabel(label)}</span>
                  <span className="font-mono text-slate-200">{count}</span>
                </li>
              ))}
            </ul>
          )}
          <label htmlFor="purge-confirm-code" className="block text-xs text-slate-400">
            Type <span className="font-mono text-slate-200">{row?.code}</span> to confirm
          </label>
          <input id="purge-confirm-code" className={inputClass()} value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} />
        </div>
      }
    />
  );
};

/**
 * Settings → Archived items (CR-68): every project's archived records for platform admins
 * (`production.purge`). Restore brings back what was archived with a record; Delete permanently removes
 * it and everything under it.
 */
export const ArchivedItemsPage: React.FC = () => {
  const queryClient = useQueryClient();
  const list = usePaginatedList<ArchivedRow>({ queryKey: archiveKeys.lists(), fetchPage: archiveApi.list, staleTime: 0 });
  const [restoring, setRestoring] = useState<ArchivedRow | null>(null);
  const [purging, setPurging] = useState<ArchivedRow | null>(null);
  // Lists only: the open dialog's dry run must not run again for a record just deleted.
  const refresh = () => queryClient.invalidateQueries({ queryKey: archiveKeys.lists() });
  const withParent = list.filters.archived_with === 'any';

  return (
    <>
      <SystemNav />
      <PageShell title="Archived items" subtitle="Archived projects, episodes, sequences, shots, assets and tasks of every project. Restore one, or delete it and everything under it for good.">
        <div className="flex flex-wrap items-end gap-3">
          <SearchInput placeholder="Search code or name…" value={list.search} onChange={(e) => list.setSearch(e.target.value)} onClear={() => list.setSearch('')} aria-label="Search archived items" className="w-56" />
          <div className="w-44">
            <SearchableSelect aria-label="Type" value={String(list.filters.type ?? '')} onChange={(value) => list.setFilter('type', value || undefined)} options={TYPE_OPTIONS} />
          </div>
          <div className="w-64">
            <EntityPicker<Project>
              label="Project"
              queryKey={projectsApi.keys.all}
              fetchPage={projectsApi.list}
              fetchOne={projectsApi.get}
              getLabel={(p) => `${p.code} · ${p.name}`}
              value={(list.filters.project_id as string | undefined) ?? null}
              onChange={(id) => list.setFilter('project_id', id ?? undefined)}
              placeholder="All projects"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300 pb-2">
            <input type="checkbox" checked={withParent} onChange={(e) => list.setFilter('archived_with', e.target.checked ? 'any' : undefined)} />
            Also show rows archived with a parent
          </label>
        </div>

        <QueryBoundary
          isLoading={list.isLoading}
          error={list.error}
          onRetry={() => void list.refetch()}
          entityName="archived items"
          isEmpty={list.count === 0}
          empty={{ title: 'Nothing archived', description: 'Records archived anywhere in the studio appear here.' }}
        >
          <Table label="Archived items" columns={['Type', 'Code', 'Name', 'Project', 'Archived', 'By', 'Archived with', '']}>
            {list.rows.map((row) => (
              <tr key={`${row.type}-${row.id}`}>
                <td className="px-4 py-2 text-slate-300">{TYPE_LABELS[row.type]}</td>
                <td className="px-4 py-2 font-mono text-slate-200">{row.code}</td>
                <td className="px-4 py-2 text-slate-300">{row.name || '—'}</td>
                <td className="px-4 py-2 text-slate-400">{row.project_code || '—'}</td>
                <td className="px-4 py-2 text-slate-400">{formatDate(row.deleted_at)}</td>
                <td className="px-4 py-2 text-slate-400">{row.deleted_by_name || '—'}</td>
                <td className="px-4 py-2 text-slate-400">{row.archived_with ? `${TYPE_LABELS[row.archived_with.type]} ${row.archived_with.code}` : '—'}</td>
                <td className="px-4 py-2 text-right whitespace-nowrap">
                  <RowActions>
                    <RowActionButton label="Restore" aria-label={`Restore ${row.code}`} onClick={() => setRestoring(row)} />
                    <RowActionButton label="Delete permanently" aria-label={`Delete ${row.code} permanently`} tone="danger" onClick={() => setPurging(row)} />
                  </RowActions>
                </td>
              </tr>
            ))}
          </Table>
          <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} totalPages={list.pageCount} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel="items" />
        </QueryBoundary>

        <ConfirmDialog
          isOpen={restoring !== null}
          title="Restore"
          confirmLabel="Restore"
          message={`Restore ${restoring?.code ?? ''}? Everything archived with it comes back too.`}
          onClose={() => setRestoring(null)}
          onConfirm={async () => {
            if (!restoring) return;
            await archiveApi.restore({ type: restoring.type, id: restoring.id });
            notify.success(`${restoring.code} was restored.`);
            await refresh();
          }}
        />
        <PurgeDialog row={purging} onClose={() => setPurging(null)} onDone={refresh} />
      </PageShell>
    </>
  );
};

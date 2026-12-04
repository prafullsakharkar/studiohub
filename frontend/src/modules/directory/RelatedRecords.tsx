import { zodResolver } from '@hookform/resolvers/zod';
import { useQueryClient } from '@tanstack/react-query';
import { Plus } from 'lucide-react';
import type React from 'react';
import { useContext, useMemo, useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { InputError } from '@/api/errors/serverMessage';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { AuthContext } from '@/core/auth/AuthContext';
import { notify } from '@/core/notifications/notify';
import { evaluateAccess } from '@/core/permissions/access';
import { useCan } from '@/core/permissions/useCan';
import { Table } from '@/modules/identity/components/ui';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { FormDialog, formDialogCopy } from '@/shared/forms/FormDialog';
import { useServerForm } from '@/shared/forms/useServerForm';
import { Button } from '@/shared/components/Button';
import { Pagination } from '@/shared/components/Pagination';
import { RowActionButton, RowActions } from '@/shared/components/RowActionButton';
import { useProjectCode } from '@/modules/production/hooks/useProjectCode';
import { withProjectPrefix } from '@/modules/production/codePrefix';
import { withCodePrefix } from '@/shared/utils/codePrefix';
import { FieldInputs } from './FieldInputs';
import { type Values, blank, buildSchema, fromRow, wireValue } from './formModel';
import type { RelatedRecordsConfig, RowAction } from './types';
import { SearchableSelect } from '@/components/forms/SearchableSelect';

function RecordDialog<T extends { id: string }>({ config, parentId, row, onClose }: { config: RelatedRecordsConfig<T>; parentId: string; row: T | null; onClose: () => void }) {
  const queryClient = useQueryClient();
  const user = useContext(AuthContext)?.user ?? null;
  const editing = row !== null;
  const copy = formDialogCopy(config.noun, editing);
  const fields = useMemo(() => config.fields.filter((f) => !f.permission || evaluateAccess(user, f.permission, {})), [config.fields, user]);
  const schema = useMemo(() => buildSchema(fields, editing), [fields, editing]);
  // The code of a new episode or sequence on a project's tab starts with the project's.
  const { projectCode, code: codeOfProject } = useProjectCode(parentId, !editing && config.parentField === 'project' && fields.some((f) => f.kind === 'text' && f.projectPrefix));
  const {
    register,
    control,
    submit,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting, isDirty, dirtyFields },
  } = useServerForm<Values>({ resolver: zodResolver(schema) as never, defaultValues: row ? fromRow(fields, row as unknown as Record<string, unknown>) : Object.fromEntries(fields.map((f) => [f.name, blank(f)])) });

  const onSubmit = submit(async (values) => {
    const payload: Record<string, unknown> = editing ? {} : { [config.parentField]: parentId };
    for (const field of fields) {
      if (editing && (!(dirtyFields as Record<string, unknown>)[field.name] || config.immutableOnEdit?.includes(field.name))) continue;
      if (!editing && values[field.name] === '' && field.kind !== 'checkbox') continue;
      const wire = wireValue(field, values[field.name]);
      payload[field.name] = editing || field.kind !== 'text' ? wire : field.projectPrefix ? withProjectPrefix(await codeOfProject(), wire) : field.codePrefix ? withCodePrefix(field.codePrefix, wire) : wire;
    }
    if (editing) await config.update((row as T).id, payload);
    else await config.create(payload);
    await Promise.all([queryClient.invalidateQueries({ queryKey: config.queryKey }), queryClient.invalidateQueries({ queryKey: auditKeys.all })]); // a write adds a history entry
    notify.success(copy.saved);
    onClose();
  });

  return (
    <FormDialog title={copy.title} onClose={onClose} onSubmit={onSubmit} isSubmitting={isSubmitting} isDirty={isDirty} serverError={serverError} submitLabel={copy.submitLabel}>
      <FieldInputs fields={fields} projectCode={projectCode} parentId={parentId} editing={editing} immutableOnEdit={config.immutableOnEdit} register={register} control={control} errors={errors} clearServerError={clearServerError} />
    </FormDialog>
  );
}

/**
 * The records that belong to one parent (contacts, contracts), listed server-side with the parent as a
 * filter, with add / edit / delete and per-row lifecycle actions behind the manage permission.
 */
export function RelatedRecords<T extends { id: string }>({ config, parentId }: { config: RelatedRecordsConfig<T>; parentId: string }): React.ReactElement {
  const queryClient = useQueryClient();
  const canManage = useCan(config.managePermission);
  const [view, setView] = useState<'active' | 'archived'>('active');
  const inArchive = view === 'archived' && Boolean(config.archived);
  const fetchPage = inArchive ? (config.archived as NonNullable<typeof config.archived>).fetchPage : config.fetchPage;
  const list = usePaginatedList<T>({ queryKey: [...config.queryKey, parentId, view], fetchPage, ordering: config.defaultOrdering, filters: { [config.filterField ?? config.parentField]: parentId } });
  const [dialog, setDialog] = useState<{ row: T | null } | null>(null);
  const [toDelete, setToDelete] = useState<T | null>(null);
  const [action, setAction] = useState<(RowAction & { rowName: string }) | null>(null);
  const [date, setDate] = useState('');

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-bold text-white">{config.title}</h3>
        {config.archived && (
          <SearchableSelect
            aria-label="Show"
            value={view}
            onChange={(value) => setView(value as 'active' | 'archived')}
            options={[
              { value: 'active', label: 'Active' },
              { value: 'archived', label: 'Archived' },
            ]}
          />
        )}
        {canManage && !inArchive && (
          <Button size="sm" variant="primary" leftIcon={<Plus className="w-3.5 h-3.5" />} onClick={() => setDialog({ row: null })}>
            Add {config.noun}
          </Button>
        )}
      </div>

      <QueryBoundary
        isLoading={list.isLoading}
        error={list.rows.length === 0 ? list.error : null}
        onRetry={() => void list.refetch()}
        entityName={config.title.toLowerCase()}
        isEmpty={list.rows.length === 0}
        empty={{ title: `No ${config.title.toLowerCase()}`, description: `Nothing has been recorded yet.` }}
      >
        <Table label={config.title} columns={[...config.columns.map((c) => c.header), '']}>
          {list.rows.map((row) => (
            <tr key={row.id}>
              {config.columns.map((c) => (
                <td key={c.header} className="px-4 py-2 text-slate-300">
                  {c.cell(row)}
                </td>
              ))}
              <td className="px-4 py-2 text-right whitespace-nowrap">
                <RowActions>
                  {canManage && inArchive && (
                    <RowActionButton label="Restore" aria-label={`Restore ${config.rowName(row)}`} onClick={() => setAction({ label: 'Restore', confirm: `Restore ${config.rowName(row)}?`, rowName: config.rowName(row), run: () => (config.archived as NonNullable<typeof config.archived>).restore(row.id) })} />
                  )}
                  {canManage &&
                    !inArchive &&
                    config.rowActions?.(row).map((a) => (
                      <RowActionButton
                        key={a.label}
                        label={a.label}
                        icon={a.icon}
                        tone={a.destructive ? 'warning' : 'default'}
                        aria-label={`${a.label} ${config.rowName(row)}`}
                        onClick={() => {
                          setDate(a.askDate?.initial ?? '');
                          setAction({ ...a, rowName: config.rowName(row) });
                        }}
                      />
                    ))}
                  {canManage && !inArchive && (
                    <>
                      <RowActionButton label="Edit" aria-label={`Edit ${config.rowName(row)}`} onClick={() => setDialog({ row })} />
                      <RowActionButton label={config.deleteLabel ?? 'Delete'} tone="danger" aria-label={`${config.deleteLabel ?? 'Delete'} ${config.rowName(row)}`} onClick={() => setToDelete(row)} />
                    </>
                  )}
                </RowActions>
              </td>
            </tr>
          ))}
        </Table>
        <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} totalPages={list.pageCount} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel={config.title.toLowerCase()} />
      </QueryBoundary>

      {dialog && <RecordDialog config={config} parentId={parentId} row={dialog.row} onClose={() => setDialog(null)} />}

      <ConfirmDialog
        isOpen={action !== null}
        title={action ? `${action.label} ${action.rowName}` : ''}
        message={
          <div className="space-y-2">
            <p>{action?.confirm}</p>
            {action?.askDate && (
              <label className="block text-xs text-slate-300">
                {action.askDate.label}
                <input type="date" aria-label={action.askDate.label} value={date} onChange={(e) => setDate(e.target.value)} className="mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs" />
              </label>
            )}
          </div>
        }
        confirmLabel={action?.label ?? 'Confirm'}
        destructive={action?.destructive}
        onClose={() => setAction(null)}
        onConfirm={async () => {
          if (!action) return;
          if (action.askDate && !date) throw new InputError(`Choose ${action.askDate.label.toLowerCase()}.`);
          await action.run(date || undefined);
          await Promise.all([queryClient.invalidateQueries({ queryKey: config.queryKey }), queryClient.invalidateQueries({ queryKey: auditKeys.all })]); // a write adds a history entry
        }}
      />
      <ConfirmDialog
        isOpen={toDelete !== null}
        title={`${config.deleteLabel ?? 'Delete'} ${config.noun}`}
        message={config.deleteLabel ? `${config.deleteLabel} "${toDelete ? config.rowName(toDelete) : ''}"? It moves to the Archived view and can be restored.` : `Delete "${toDelete ? config.rowName(toDelete) : ''}"? This cannot be undone.`}
        confirmLabel={config.deleteLabel ?? 'Delete'}
        destructive
        onClose={() => setToDelete(null)}
        onConfirm={async () => {
          if (!toDelete) return;
          await config.remove(toDelete.id);
          await Promise.all([queryClient.invalidateQueries({ queryKey: config.queryKey }), queryClient.invalidateQueries({ queryKey: auditKeys.all })]); // a write adds a history entry
        }}
      />
    </div>
  );
}

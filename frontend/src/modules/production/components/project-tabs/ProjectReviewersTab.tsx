import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useEffect, useMemo, useState } from 'react';
import { mapHttpError } from '@/api/errors/errorMapper';
import { serverMessage } from '@/api/errors/serverMessage';
import { catalogApi } from '@/api/masterdata/catalog';
import { projectScopedApi, projectsApi } from '@/api/production/structure';
import type { DefaultReviewerRuleInput, DefaultReviewersApplied, Project } from '@/api/production/structure';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import type { SelectOption } from '@/components/forms/SearchableSelect';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { FormBanner, Table } from '@/modules/identity/components/ui';
import { Button } from '@/shared/components/Button';
import { RowActionButton } from '@/shared/components/RowActionButton';
import type { ServerFormError } from '@/shared/forms/serverErrors';

/** The rule for every task type without its own: no task type. */
const REST = '';
type Row = { key: string; taskType: string; reviewer: string };

const key = (projectId: string) => ['production', 'default-reviewers', projectId] as const;

/** `rules.N` field errors (C-100) as "Row N+1: message" lines; anything else as the server's sentence. */
export function ruleErrors(error: unknown): ServerFormError {
  const mapped = mapHttpError(error);
  const rows = Object.entries(mapped.fieldErrors)
    .filter(([field]) => field.startsWith('rules.'))
    .map(([field, messages]) => `Row ${Number(field.split('.')[1]) + 1}: ${messages.join(' ')}`);
  return rows.length ? { status: mapped.status, details: rows, requestId: mapped.requestId } : { status: mapped.status, banner: serverMessage(error), details: [], requestId: mapped.requestId };
}

/**
 * A project's default reviewers (CR-75): who reviews each task type's work. A new task without a reviewer gets the rule
 * for its type, then the rule for every other type, then the project's supervisor. Members read it; `project.update`
 * edits it and fills the empty reviewers of open tasks after a count.
 */
export const ProjectReviewersTab: React.FC<{ project: Project }> = ({ project }) => {
  const canEdit = useCan('project.update');
  const queryClient = useQueryClient();
  const current = useQuery({ queryKey: key(project.id), queryFn: ({ signal }) => projectsApi.defaultReviewers(project.id, signal) });
  const members = useQuery({ queryKey: ['production', 'scoped', project.id, 'members'], queryFn: ({ signal }) => projectScopedApi.members(project.id, signal), enabled: canEdit });
  const types = useQuery({ queryKey: ['masterdata', 'task-types', 'active'], queryFn: ({ signal }) => catalogApi('task-types').list({ status: 'active' }, signal), enabled: canEdit });

  const [rows, setRows] = useState<Row[]>([]);
  const [errors, setErrors] = useState<ServerFormError | null>(null);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<DefaultReviewersApplied | null>(null);

  useEffect(() => {
    if (!current.data) return;
    setRows(current.data.rules.map((r) => ({ key: r.id, taskType: r.task_type_id ?? REST, reviewer: r.reviewer.id })));
  }, [current.data]);

  const memberOptions = useMemo<SelectOption[]>(() => {
    // vendor, client and show-bound members can never be default reviewers; the server says why for the rest
    const internal = (members.data?.results ?? []).filter((m) => !m.vendor_id && !m.client_id && !m.show_id && m.status.toLowerCase() === 'active');
    const seen = new Set<string>();
    return internal
      .filter((m) => !seen.has(m.user_id) && seen.add(m.user_id))
      .map((m) => ({ value: m.user_id, label: m.department ? `${m.name || m.email} (${m.department})` : m.name || m.email }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [members.data]);
  const typeOptions = useMemo<SelectOption[]>(
    () => [{ value: REST, label: 'Every other task type' }, ...(types.data ?? []).map((t) => ({ value: String(t.id), label: t.name }))],
    [types.data],
  );

  const rulesOf = (list: Row[]): DefaultReviewerRuleInput[] => list.filter((r) => r.reviewer).map((r) => ({ task_type_id: r.taskType || null, reviewer_id: r.reviewer }));
  const dirty = JSON.stringify(rulesOf(rows)) !== JSON.stringify((current.data?.rules ?? []).map((r) => ({ task_type_id: r.task_type_id, reviewer_id: r.reviewer.id })));

  const save = async () => {
    setSaving(true);
    setErrors(null);
    try {
      const saved = await projectsApi.setDefaultReviewers(project.id, rulesOf(rows));
      queryClient.setQueryData(key(project.id), saved);
      notify.success('Default reviewers saved.');
    } catch (error) {
      setErrors(ruleErrors(error));
    } finally {
      setSaving(false);
    }
  };

  const count = async () => {
    try {
      setPreview(await projectsApi.applyDefaultReviewers(project.id, true));
    } catch (error) {
      notify.error(serverMessage(error));
    }
  };

  const apply = async () => {
    const done = await projectsApi.applyDefaultReviewers(project.id, false);
    notify.success(`${done.updated} task${done.updated === 1 ? '' : 's'} now have a reviewer.`);
    await queryClient.invalidateQueries({ queryKey: ['production', 'tasks'] });
  };

  const supervisor = current.data?.supervisor;
  return (
    <section aria-label="Default reviewers" className="space-y-4">
      <div>
        <h2 className="text-sm font-semibold text-slate-200">Default reviewers</h2>
        <p className="text-xs text-slate-400">
          A new task without a reviewer gets the reviewer of its task type, then the one for every other task type, then the project supervisor. Nobody reviews a task they are assigned to.
        </p>
      </div>
      <QueryBoundary isLoading={current.isLoading} error={current.error} onRetry={() => void current.refetch()} entityName="default reviewers">
        <>
            <FormBanner error={errors} />
            {canEdit ? (
              <Table columns={['Task type', 'Reviewer', '']} label="Default reviewers">
                {rows.map((row, index) => (
                  <tr key={row.key} className="border-t border-slate-800">
                    <td className="px-4 py-2">
                      <SearchableSelect aria-label={`Task type, row ${index + 1}`} value={row.taskType} options={typeOptions} onChange={(value) => setRows(rows.map((r) => (r.key === row.key ? { ...r, taskType: value } : r)))} />
                    </td>
                    <td className="px-4 py-2">
                      <SearchableSelect aria-label={`Reviewer, row ${index + 1}`} value={row.reviewer} options={memberOptions} placeholder="Choose a member" onChange={(value) => setRows(rows.map((r) => (r.key === row.key ? { ...r, reviewer: value } : r)))} />
                    </td>
                    <td className="px-4 py-2 text-right">
                      <RowActionButton label="Remove" aria-label={`Remove row ${index + 1}`} tone="danger" onClick={() => setRows(rows.filter((r) => r.key !== row.key))} />
                    </td>
                  </tr>
                ))}
              </Table>
            ) : (
              <Table columns={['Task type', 'Reviewer']} label="Default reviewers">
                {(current.data?.rules ?? []).map((rule) => (
                  <tr key={rule.id} className="border-t border-slate-800">
                    <td className="px-4 py-2">{rule.task_type_name ?? 'Every other task type'}</td>
                    <td className="px-4 py-2">{rule.reviewer.name}</td>
                  </tr>
                ))}
              </Table>
            )}
            {!current.data?.rules.length && !canEdit && <p className="text-xs text-slate-400">No default reviewers yet.</p>}
            <p className="text-xs text-slate-400">
              {supervisor ? `With no rule that fits, ${supervisor.name} (project supervisor) reviews.` : 'With no rule that fits, the task stays without a reviewer: this project has no supervisor who can stand in.'}
            </p>
            {canEdit && (
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" onClick={() => setRows([...rows, { key: crypto.randomUUID(), taskType: REST, reviewer: '' }])}>
                  Add a rule
                </Button>
                <Button size="sm" onClick={save} disabled={!dirty || saving}>
                  {saving ? 'Saving…' : 'Save'}
                </Button>
                <Button variant="outline" size="sm" onClick={count} disabled={dirty}>
                  Fill empty reviewers…
                </Button>
              </div>
            )}
        </>
      </QueryBoundary>
      <ConfirmDialog
        isOpen={preview !== null}
        title="Fill empty reviewers"
        confirmLabel={preview?.updated ? `Fill ${preview.updated}` : 'Close'}
        message={
          preview && (
            <div className="space-y-2 text-sm">
              <p>
                {preview.updated} open task{preview.updated === 1 ? '' : 's'} without a reviewer would get one. Approved and archived tasks are left alone.
              </p>
              {preview.by_reviewer.length > 0 && (
                <ul className="list-disc pl-5">
                  {preview.by_reviewer.map((row) => (
                    <li key={row.reviewer.id}>
                      {row.reviewer.name}: {row.tasks}
                    </li>
                  ))}
                </ul>
              )}
              {preview.left_empty > 0 && <p>{preview.left_empty} stay empty: no rule fits them.</p>}
            </div>
          )
        }
        onConfirm={preview?.updated ? apply : () => undefined}
        onClose={() => setPreview(null)}
      />
    </section>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useEffect, useMemo, useState } from 'react';
import { mapHttpError } from '@/api/errors/errorMapper';
import { serverMessage } from '@/api/errors/serverMessage';
import { catalogApi } from '@/api/masterdata/catalog';
import type { CatalogRowBase } from '@/api/masterdata/catalog';
import { projectScopedApi, projectsApi } from '@/api/production/structure';
import type { DefaultReviewerRule, DefaultReviewerRuleInput, DefaultReviewers, DefaultReviewersApplied, Project } from '@/api/production/structure';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import type { SelectOption } from '@/components/forms/SearchableSelect';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { FormBanner, Table } from '@/modules/identity/components/ui';
import { departmentChoices } from '@/modules/production/review/reviewQueues';
import { MemberSelect } from '@/modules/production/work/pickers';
import { Button } from '@/shared/components/Button';
import { RowActionButton } from '@/shared/components/RowActionButton';
import type { ServerFormError } from '@/shared/forms/serverErrors';

/** The rule for every task without its own: no task type and no department. */
const REST = '';
/** What a row applies to: `REST`, `type:<task type id>` or `dept:<department>` (CR-94). */
type Row = { key: string; scope: string; reviewer: string };
type TaskTypeRow = CatalogRowBase & { department_name?: string };

export const scopeOf = (rule: Pick<DefaultReviewerRule, 'task_type_id' | 'department'>): string =>
  rule.task_type_id ? `type:${rule.task_type_id}` : rule.department ? `dept:${rule.department}` : REST;

/** A row as the server takes it: a task type, or a department, or neither (C-100, C-126). */
export function ruleOf(scope: string, reviewer: string): DefaultReviewerRuleInput {
  if (scope.startsWith('type:')) return { task_type_id: scope.slice(5), reviewer_id: reviewer };
  if (scope.startsWith('dept:')) return { task_type_id: null, department: scope.slice(5), reviewer_id: reviewer };
  return { task_type_id: null, reviewer_id: reviewer };
}

/** Who reviews a task no rule fits (CR-94): the CG supervisor an asset's task, the VFX supervisor the rest. */
export function standInSentence(current: Pick<DefaultReviewers, 'supervisor' | 'cg_supervisor'> | undefined): string {
  const vfx = current?.supervisor;
  const cg = current?.cg_supervisor;
  if (cg && vfx) return `With no rule that fits, ${cg.name} (CG supervisor) reviews an asset's task and ${vfx.name} (VFX supervisor) every other task.`;
  if (vfx) return `With no rule that fits, ${vfx.name} (VFX supervisor) reviews, assets too.`;
  if (cg) return `With no rule that fits, ${cg.name} (CG supervisor) reviews an asset's task; any other task stays without a reviewer: this project has no VFX supervisor who can stand in.`;
  return 'With no rule that fits, the task stays without a reviewer: this project has no supervisor who can stand in.';
}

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
 * A project's review routing (CR-75, CR-94): its VFX supervisor, CG supervisor and coordinator, and who reviews each task
 * type's or department's work. A new task without a reviewer gets the rule for its type, then for its department, then
 * the rule for every other task, then for an asset's task the CG supervisor, then the VFX supervisor. Members read it;
 * `project.update` edits it and fills the empty reviewers of open tasks after a count.
 */
export const ProjectReviewersTab: React.FC<{ project: Project }> = ({ project }) => {
  const canEdit = useCan('project.update');
  const queryClient = useQueryClient();
  const current = useQuery({ queryKey: key(project.id), queryFn: ({ signal }) => projectsApi.defaultReviewers(project.id, signal) });
  const members = useQuery({ queryKey: ['production', 'scoped', project.id, 'members'], queryFn: ({ signal }) => projectScopedApi.members(project.id, signal), enabled: canEdit });
  const types = useQuery({ queryKey: ['masterdata', 'task-types', 'active'], queryFn: ({ signal }) => catalogApi<TaskTypeRow>('task-types').list({ status: 'active' }, signal), enabled: canEdit });

  const [rows, setRows] = useState<Row[]>([]);
  const [errors, setErrors] = useState<ServerFormError | null>(null);
  const [saving, setSaving] = useState(false);
  const [preview, setPreview] = useState<DefaultReviewersApplied | null>(null);

  useEffect(() => {
    if (!current.data) return;
    setRows(current.data.rules.map((r) => ({ key: r.id, scope: scopeOf(r), reviewer: r.reviewer.id })));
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
  const scopeOptions = useMemo<SelectOption[]>(() => {
    // a department's rule (CR-94): the task types' departments, the members' and those already in a rule
    const departments = departmentChoices(
      [...(types.data ?? []).map((t) => t.department_name ?? ''), ...(members.data?.results ?? []).map((m) => m.department ?? ''), ...(current.data?.rules ?? []).map((r) => r.department ?? '')],
      [],
    );
    return [
      { value: REST, label: 'Every other task' },
      ...departments.map((name) => ({ value: `dept:${name}`, label: `Department: ${name}` })),
      ...(types.data ?? []).map((t) => ({ value: `type:${t.id}`, label: `Task type: ${t.name}` })),
    ];
  }, [types.data, members.data, current.data]);

  const rulesOf = (list: Row[]): DefaultReviewerRuleInput[] => list.filter((r) => r.reviewer).map((r) => ruleOf(r.scope, r.reviewer));
  const dirty = JSON.stringify(rulesOf(rows)) !== JSON.stringify((current.data?.rules ?? []).map((r) => ruleOf(scopeOf(r), r.reviewer.id)));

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

  return (
    <section aria-label="Default reviewers" className="space-y-4">
      <ReviewPeople project={project} canEdit={canEdit} current={current.data} />
      <div>
        <h2 className="text-sm font-semibold text-slate-200">Default reviewers</h2>
        <p className="text-xs text-slate-400">
          A new task without a reviewer gets the reviewer of its task type, then of its department, then the one for every other task, then for an asset's task the CG supervisor, then the VFX supervisor. Nobody reviews a task they are assigned to. When a submit finds nobody, the coordinator and the supervisors are told.
        </p>
      </div>
      <QueryBoundary isLoading={current.isLoading} error={current.error} onRetry={() => void current.refetch()} entityName="default reviewers">
        <>
            <FormBanner error={errors} />
            {canEdit ? (
              <Table columns={['Applies to', 'Reviewer', '']} label="Default reviewers">
                {rows.map((row, index) => (
                  <tr key={row.key} className="border-t border-slate-800">
                    <td className="px-4 py-2">
                      <SearchableSelect aria-label={`Applies to, row ${index + 1}`} value={row.scope} options={scopeOptions} onChange={(value) => setRows(rows.map((r) => (r.key === row.key ? { ...r, scope: value } : r)))} />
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
              <Table columns={['Applies to', 'Reviewer']} label="Default reviewers">
                {(current.data?.rules ?? []).map((rule) => (
                  <tr key={rule.id} className="border-t border-slate-800">
                    <td className="px-4 py-2">{rule.task_type_name ?? (rule.department ? `Department: ${rule.department}` : 'Every other task')}</td>
                    <td className="px-4 py-2">{rule.reviewer.name}</td>
                  </tr>
                ))}
              </Table>
            )}
            {!current.data?.rules.length && !canEdit && <p className="text-xs text-slate-400">No default reviewers yet.</p>}
            <p className="text-xs text-slate-400">{standInSentence(current.data)}</p>
            {canEdit && (
              <div className="flex flex-wrap gap-2">
                <Button variant="secondary" size="sm" onClick={() => setRows([...rows, { key: crypto.randomUUID(), scope: REST, reviewer: '' }])}>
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

const PEOPLE = [
  { field: 'supervisor', label: 'VFX supervisor', hint: "Reviews shots and sequences, and assets while there is no CG supervisor. Pass to supervisor sends them a shot's task." },
  { field: 'cg_supervisor', label: 'CG supervisor', hint: "Reviews assets. Pass to supervisor sends them an asset's task." },
  { field: 'coordinator', label: 'Coordinator', hint: 'Told, with the supervisors, when a submit finds no reviewer.' },
] as const;
type PersonField = (typeof PEOPLE)[number]['field'];

/**
 * Who approves on the project (CR-94): its VFX supervisor, CG supervisor and coordinator, picked from its members and
 * written with `PATCH projects/{id}/`. A supervisor stands in only with an active membership covering the whole
 * project; the tab says so when one cannot.
 */
const ReviewPeople: React.FC<{ project: Project; canEdit: boolean; current: DefaultReviewers | undefined }> = ({ project, canEdit, current }) => {
  const queryClient = useQueryClient();
  const saved: Record<PersonField, string> = { supervisor: project.supervisor_id ?? '', cg_supervisor: project.cg_supervisor_id ?? '', coordinator: project.coordinator_id ?? '' };
  const [chosen, setChosen] = useState(saved);
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    setChosen({ supervisor: project.supervisor_id ?? '', cg_supervisor: project.cg_supervisor_id ?? '', coordinator: project.coordinator_id ?? '' });
  }, [project.supervisor_id, project.cg_supervisor_id, project.coordinator_id]);
  const dirty = PEOPLE.some(({ field }) => chosen[field] !== saved[field]);
  const names: Record<PersonField, string> = { supervisor: project.supervisor_name, cg_supervisor: project.cg_supervisor_name, coordinator: project.coordinator_name };
  // named on the project, but the routes leave them out: they could not stand in
  const cannot = (['supervisor', 'cg_supervisor'] as const).filter((field) => current && saved[field] && !current[field]);

  const save = async () => {
    setSaving(true);
    try {
      await projectsApi.update(project.id, { supervisor: chosen.supervisor || null, cg_supervisor: chosen.cg_supervisor || null, coordinator: chosen.coordinator || null });
      await Promise.all([queryClient.invalidateQueries({ queryKey: projectsApi.keys.all }), queryClient.invalidateQueries({ queryKey: key(project.id) })]);
      notify.success('Saved who approves.');
    } catch (error) {
      notify.error(serverMessage(error));
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-2" aria-label="Who approves" role="group">
      <h2 className="text-sm font-semibold text-slate-200">Who approves</h2>
      {canEdit ? (
        <div className="grid gap-3 md:grid-cols-3">
          {PEOPLE.map(({ field, label, hint }) => (
            <MemberSelect key={field} projectId={project.id} label={label} value={chosen[field]} emptyLabel="— Nobody —" hint={hint} onChange={(value) => setChosen({ ...chosen, [field]: value })} />
          ))}
        </div>
      ) : (
        <ul className="text-xs text-slate-300">
          {PEOPLE.map(({ field, label }) => (
            <li key={field}>
              {label}: {names[field] || 'nobody'}
            </li>
          ))}
        </ul>
      )}
      {cannot.map((field) => (
        <p key={field} role="status" className="text-xs text-amber-300">
          {names[field] || 'The person named'} is the {field === 'supervisor' ? 'VFX' : 'CG'} supervisor but cannot stand in as a reviewer: they need an active membership covering the whole project.
        </p>
      ))}
      {canEdit && (
        <Button size="sm" variant="secondary" onClick={save} disabled={!dirty || saving}>
          {saving ? 'Saving…' : 'Save who approves'}
        </Button>
      )}
    </div>
  );
};

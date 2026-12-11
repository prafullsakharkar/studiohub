import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Trash2 } from 'lucide-react';
import type React from 'react';
import { useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { serverMessage } from '@/api/errors/serverMessage';
import { taskBatch } from '@/api/production/bulkRoutes';
import { shotsApi, tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { Button } from '@/shared/components/Button';
import { FormDialog } from '@/shared/forms/FormDialog';
import { MemberSelect } from './pickers';
import { ASSET_PARTS, batchProblem, partCode, shareHours, splitProblem, splitRows } from './splitTask';
import type { SplitPart } from './splitTask';

const FIELD = 'mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200';

function useRefreshTasks() {
  const queryClient = useQueryClient();
  return () => Promise.all([tasksApi.keys.all, auditKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey })));
}

const Problem: React.FC<{ text: string | null }> = ({ text }) =>
  text ? (
    <p role="alert" className="text-xs text-rose-300">
      {text}
    </p>
  ) : null;

/** Sends an approved task back to Retake with a reason (`POST tasks/{id}/reopen/`, `task.approve`, CR-71). */
export const ReopenTaskDialog: React.FC<{ task: Pick<Task, 'id' | 'code'>; onClose: () => void }> = ({ task, onClose }) => {
  const refresh = useRefreshTasks();
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const onSubmit = async () => {
    if (!reason.trim() || saving) return;
    setSaving(true);
    try {
      await tasksApi.reopen(task.id, reason.trim());
      await refresh();
      notify.success(`${task.code} is back in Retake.`);
      onClose();
    } catch (e) {
      setError(serverMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <FormDialog title={`Reopen ${task.code}`} size="md" onClose={onClose} onSubmit={onSubmit} isSubmitting={saving} isDirty={reason !== ''} submitLabel="Reopen task" submitDisabled={!reason.trim()} intro={<p className="mb-3 text-xs text-slate-400">The task goes back to Retake and its artist is told. Its approved versions stay approved.</p>}>
      <label className="block text-xs text-slate-400">
        Reason *
        <textarea rows={3} maxLength={500} value={reason} onChange={(e) => { setReason(e.target.value); setError(null); }} className={FIELD} />
      </label>
      <Problem text={error} />
    </FormDialog>
  );
};

/**
 * Splits a task between artists (CR-71): it stays as the main part, with its versions, notes and time, and every other
 * part becomes a task of the same type on the same record. All parts are created, or none (`bulk-create`, `atomic`).
 */
export const SplitTaskDialog: React.FC<{ task: Task; onClose: () => void }> = ({ task, onClose }) => {
  const refresh = useRefreshTasks();
  const canViewShot = useCan('shot.view');
  const [parts, setParts] = useState<SplitPart[]>([{ name: '', assignee: '' }]);
  const [dirty, setDirty] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const onShot = task.entity_type === 'Shot' && Boolean(task.shot_id);
  const links = useQuery({ queryKey: [...shotsApi.keys.detail(task.shot_id ?? ''), 'assets'], queryFn: ({ signal }) => shotsApi.assets(task.shot_id as string, signal), enabled: onShot && canViewShot });
  // Characters first: animation is split by character.
  const linked = [...(links.data ?? [])].sort((a, b) => Number(b.asset_category === 'Character') - Number(a.asset_category === 'Character')).map((a) => a.asset_name || a.asset_code);
  const offered = (onShot ? linked : task.entity_type === 'Asset' ? [...ASSET_PARTS] : []).filter((name) => !parts.some((p) => p.name === name));
  const hours = shareHours(task, parts);
  const problem = splitProblem(task, parts);

  const change = (next: SplitPart[]) => {
    setParts(next);
    setDirty(true);
    setError(null);
  };
  const edit = (index: number, patch: Partial<SplitPart>) => change(parts.map((p, i) => (i === index ? { ...p, ...patch } : p)));
  /** A suggestion fills the first part without a name, else adds one. */
  const suggest = (name: string) => {
    const blank = parts.findIndex((p) => !p.name.trim());
    if (blank >= 0) edit(blank, { name });
    else change([...parts, { name, assignee: '' }]);
  };

  const onSubmit = async () => {
    if (problem || saving) return;
    setSaving(true);
    try {
      const rows = splitRows(task, parts);
      const refused = batchProblem(await taskBatch.create(task.project_id, rows, { dry_run: false, atomic: true }), rows);
      if (refused) {
        setError(refused);
        return;
      }
      if (hours.main !== Number(task.estimated_hours)) {
        try {
          await tasksApi.update(task.id, { estimated_hours: hours.main });
        } catch (e) {
          notify.error(`The parts were created, but the estimate of ${task.code} was not changed: ${serverMessage(e)}`);
        }
      }
      await refresh();
      notify.success(`${task.code} split: ${rows.length} task${rows.length === 1 ? '' : 's'} created.`);
      onClose();
    } catch (e) {
      setError(serverMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <FormDialog title={`Split ${task.code}`} onClose={onClose} onSubmit={onSubmit} isSubmitting={saving} isDirty={dirty} submitLabel="Split task" submitDisabled={problem !== null} intro={<p className="mb-3 text-xs text-slate-400">{`${task.code} stays as the main part${task.assignee_name ? ` with ${task.assignee_name}` : ''}. Each part below becomes a task of the same type.`}</p>}>
      {offered.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
          {onShot ? 'On this shot:' : 'Parts:'}
          {offered.map((name) => (
            <button key={name} type="button" onClick={() => suggest(name)} className="rounded border border-slate-700 bg-slate-900 px-2 py-0.5 text-slate-200 hover:border-cyan-500/60">
              {name}
            </button>
          ))}
        </div>
      )}
      {parts.map((part, i) => (
        // biome-ignore lint/suspicious/noArrayIndexKey: the parts have no id, and only change from this form
        <fieldset key={i} aria-label={`Part ${i + 1}`} className="grid grid-cols-1 gap-3 rounded-lg border border-slate-800 p-3 sm:grid-cols-[1fr_1fr_6rem_auto] sm:items-start">
          <label className="block text-xs text-slate-400">
            Part *
            <input type="text" value={part.name} maxLength={100} onChange={(e) => edit(i, { name: e.target.value })} className={FIELD} />
            <span className="mt-1 block font-mono text-[10px] text-slate-500">{partCode(task, part.name)}</span>
          </label>
          <MemberSelect projectId={task.project_id} value={part.assignee} onChange={(assignee) => edit(i, { assignee })} label="Assignee" workload />
          <label className="block text-xs text-slate-400">
            Hours
            <input type="number" min={0} step="any" value={part.hours ?? String(hours.parts[i])} onChange={(e) => edit(i, { hours: e.target.value })} className={FIELD} />
          </label>
          {parts.length > 1 && (
            <button type="button" aria-label={`Remove part ${i + 1}`} onClick={() => change(parts.filter((_, at) => at !== i))} className="mt-5 rounded p-2 text-slate-400 hover:text-rose-300">
              <Trash2 className="h-3.5 w-3.5" aria-hidden />
            </button>
          )}
        </fieldset>
      ))}
      <div className="flex items-center justify-between gap-3 text-xs text-slate-400">
        <Button type="button" size="sm" variant="outline" leftIcon={<Plus className="h-3.5 w-3.5" />} disabled={parts.length >= 20} onClick={() => change([...parts, { name: '', assignee: '' }])}>
          Add part
        </Button>
        <span>
          {task.code} keeps {hours.main} of {Number(task.estimated_hours) || 0} hours
        </span>
      </div>
      <Problem text={error ?? (dirty ? problem : null)} />
    </FormDialog>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Play, RotateCcw, Send } from 'lucide-react';
import type React from 'react';
import { useEffect, useRef, useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { mapHttpError } from '@/api/errors/errorMapper';
import { serverMessage } from '@/api/errors/serverMessage';
import { versionsApi } from '@/api/production/review';
import type { Decision, Version } from '@/api/production/review';
import { projectsApi } from '@/api/production/structure';
import type { Project } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { noteKeys } from '@/modules/production/notes/NoteBoard';
import { newestVersionQuery } from '@/modules/production/work/newestVersion';
import { formatDateTime } from '@/core/locale/studioLocale';
import { Button } from '@/shared/components/Button';
import { decisionKey } from './decisionKeys';

const DONE: Record<Decision, string> = { approve: 'approved', retake: 'sent back for a retake', keep_going: 'sent back to keep going' };

/** What happened to a version here: a decision, or passed on for approval by a lead (CR-86). */
export type Outcome = Decision | 'check';

/** "Checked by Lena, 11 Dec 2026 10:00" once a lead passed the version on (CR-86); nothing before. */
export function checkedLine(version: Pick<Version, 'checked_by_name' | 'checked_at'>): string {
  if (!version.checked_at) return '';
  return `Checked by ${version.checked_by_name || 'a lead'}, ${formatDateTime(version.checked_at, '')}`;
}

interface Props {
  version: Version;
  /** The frame on screen, for the note; null without a movie. */
  frame?: number | null;
  /** A, R and K decide while nothing is being typed (the Dailies screen). */
  keys?: boolean;
  onNoteFocus?: () => void;
  onDecided?: (outcome: Outcome) => void;
  /** CR-90: decided in this playlist's Dailies session, so the artist hears of it once, with the session's notes. */
  playlistId?: string | null;
}

/**
 * Who Pass to supervisor hands the version to (CR-94, Q-94-1): an asset's work to the project's CG supervisor when it has
 * one, everything else to its VFX supervisor; `null` when the project names neither, so the button keeps its plain label.
 */
export function passReceiver(version: Pick<Version, 'asset_id' | 'shot_id'>, project: Pick<Project, 'supervisor_name' | 'cg_supervisor_name'> | undefined): { name: string; role: string } | null {
  if (!project) return null;
  if (version.asset_id && !version.shot_id && project.cg_supervisor_name) return { name: project.cg_supervisor_name, role: 'CG supervisor' };
  return project.supervisor_name ? { name: project.supervisor_name, role: 'VFX supervisor' } : null;
}

/**
 * Approve, Retake or Keep going on a submitted version (`POST versions/{id}/decision/`, CR-72): the server moves the
 * version and its task together and keeps the note. Nothing once the version is decided. Key it by the version's id.
 *
 * Someone who may decide but not approve (a lead) gets Pass to supervisor instead of Approve (`POST versions/{id}/check/`,
 * CR-86): the check is recorded on the version and its task goes to the project's supervisor, with the note if one is
 * typed; the button names them, the CG supervisor for an asset's work (CR-94). Once passed on, everyone sees who checked it.
 */
export const VersionDecision: React.FC<Props> = (props) => {
  const { version } = props;
  const about = { projectId: version.project_id };
  const canDecide = useCan(version.task_id ? ['version.update', 'task.update'] : 'version.update', about);
  if (!canDecide || version.status !== 'Pending Review' || version.is_archived) return null;
  return <DecisionForm {...props} />;
};

const DecisionForm: React.FC<Props> = ({ version, frame = null, keys = false, onNoteFocus, onDecided, playlistId = null }) => {
  const queryClient = useQueryClient();
  const { user } = useCurrentUser();
  const about = { projectId: version.project_id };
  const mayApprove = useCan(version.task_id ? ['version.publish', 'task.approve'] : 'version.publish', about);
  const canReopen = useCan('task.approve', about);
  const canNote = useCan('note.create', about);
  const canTasks = useCan('task.view', about);
  const own = Boolean(user) && version.artist_id === user?.id;
  const canApprove = mayApprove && !own;
  // A lead passes the task's newest version on, once, and never their own (the server also refuses the assignee: 403).
  const checked = checkedLine(version);
  const canPass = Boolean(version.task_id) && !mayApprove && !own && !checked;
  const box = useRef<HTMLTextAreaElement>(null);
  const busy = useRef(false);
  const [note, setNote] = useState('');
  const [withFrame, setWithFrame] = useState(true);
  const [parts, setParts] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);

  const newest = useQuery({ ...newestVersionQuery(version.task_id ?? ''), enabled: Boolean(version.task_id) });
  const newer = newest.data && newest.data.version_index > version.version_index ? newest.data : null;
  const offerPass = canPass && !newer;
  const project = useQuery({ queryKey: projectsApi.keys.detail(version.project_id), queryFn: ({ signal }) => projectsApi.get(version.project_id, signal), enabled: offerPass, staleTime: 60_000 });
  const receiver = passReceiver(version, project.data);
  // The other parts of a split task: same shot or asset, same task type (CR-71).
  const record = version.shot_id ? { shot_id: version.shot_id } : version.asset_id ? { asset_id: version.asset_id } : null;
  const siblings = useQuery({
    queryKey: [...tasksApi.keys.lists(), 'parts-of', version.task_id],
    queryFn: async ({ signal }) => {
      const { results } = await tasksApi.list({ ...record, page_size: 100 }, signal);
      const main = results.find((t) => t.id === version.task_id);
      return main ? results.filter((t) => t.id !== main.id && t.task_type_id === main.task_type_id && t.status !== 'Archived') : [];
    },
    enabled: Boolean(version.task_id && record) && canTasks && canNote,
  });
  const offered = newer ? [] : (siblings.data ?? []);

  const decide = async (decision: Decision) => {
    if (busy.current || (decision === 'approve' && !canApprove)) return;
    const text = note.trim();
    if (decision === 'retake' && !text) {
      if (canNote) setError('Say what to fix.');
      box.current?.focus();
      return;
    }
    busy.current = true;
    setSending(true);
    setError(null);
    try {
      const chosen = decision === 'retake' ? parts.filter((id) => offered.some((t) => t.id === id)) : [];
      await versionsApi.decide(version.id, { decision, note: text, ...(text && withFrame && frame !== null ? { frame_number: frame } : {}), ...(chosen.length > 0 ? { parts: chosen } : {}), ...(playlistId ? { playlist_id: playlistId } : {}) });
      notify.success(`${version.code} ${version.version_number} ${DONE[decision]}.`);
      onDecided?.(decision);
    } catch (e) {
      setError(serverMessage(e));
      // Someone else decided first: the form goes away with the reloaded version, so its message cannot hold this.
      if (mapHttpError(e).status === 409) notify.error(serverMessage(e));
    } finally {
      busy.current = false;
      setSending(false);
      // Approving the task also closes its open notes (CR-79).
      for (const queryKey of [versionsApi.keys.all, tasksApi.keys.all, auditKeys.all, noteKeys.project(version.project_id)]) void queryClient.invalidateQueries({ queryKey });
    }
  };

  const pass = async () => {
    if (busy.current || !offerPass) return;
    const text = note.trim();
    busy.current = true;
    setSending(true);
    setError(null);
    try {
      await versionsApi.check(version.id, { ...(text ? { note: text } : {}), ...(text && withFrame && frame !== null ? { frame_number: frame } : {}) });
      notify.success(`${version.code} ${version.version_number} passed to ${receiver ? receiver.name : 'the supervisor'}.`);
      onDecided?.('check');
    } catch (e) {
      setError(serverMessage(e));
      if (mapHttpError(e).status === 409) notify.error(serverMessage(e));
    } finally {
      busy.current = false;
      setSending(false);
      for (const queryKey of [versionsApi.keys.all, tasksApi.keys.all, noteKeys.project(version.project_id)]) void queryClient.invalidateQueries({ queryKey });
    }
  };

  const latest = useRef(decide);
  latest.current = decide;
  useEffect(() => {
    if (!keys) return;
    const listen = decisionKey((decision) => void latest.current(decision));
    window.addEventListener('keydown', listen);
    return () => window.removeEventListener('keydown', listen);
  }, [keys]);

  const hint = (key: string) => (keys ? <kbd className="ml-1 rounded border border-current px-1 text-[10px] opacity-60">{key}</kbd> : null);
  return (
    <section aria-label={`Decide on ${version.code} ${version.version_number}`} className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/60 p-3">
      {canNote && (
        <label className="block text-xs text-slate-400">
          Note
          <textarea
            ref={box}
            rows={2}
            maxLength={5000}
            value={note}
            disabled={sending}
            placeholder={offerPass ? 'What to fix, or what the supervisor should look at. A retake needs a note.' : 'What to fix. A retake needs a note.'}
            onFocus={onNoteFocus}
            onChange={(e) => {
              setNote(e.target.value);
              setError(null);
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                e.preventDefault();
                void decide('retake');
              }
            }}
            className="mt-1 block w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-sm text-slate-200"
          />
        </label>
      )}
      {offered.length > 0 && (
        <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-slate-300">
          <legend className="mb-1 text-slate-400">A retake also sends back</legend>
          {offered.map((t) => (
            <label key={t.id} className="flex items-center gap-1.5">
              <input type="checkbox" disabled={t.status === 'Approved' && !canReopen} checked={parts.includes(t.id)} onChange={(e) => setParts(e.target.checked ? [...parts, t.id] : parts.filter((id) => id !== t.id))} />
              {t.title} ({[t.assignee_name, t.status].filter(Boolean).join(', ')})
            </label>
          ))}
        </fieldset>
      )}
      {newer && <p className="text-xs text-amber-300">{newer.version_number} is newer. A retake or keep going here leaves the task as it is.</p>}
      <div className="flex flex-wrap items-center gap-2">
        {canApprove && (
          <Button size="sm" variant="primary" disabled={sending} leftIcon={<Check className="h-3.5 w-3.5" aria-hidden />} onClick={() => void decide('approve')}>
            Approve{hint('A')}
          </Button>
        )}
        {offerPass && (
          <Button size="sm" variant="primary" disabled={sending} leftIcon={<Send className="h-3.5 w-3.5" aria-hidden />} onClick={() => void pass()}>
            {receiver ? `Pass to ${receiver.name} (${receiver.role})` : 'Pass to supervisor'}
          </Button>
        )}
        {canNote && (
          <Button size="sm" variant="danger" disabled={sending} leftIcon={<RotateCcw className="h-3.5 w-3.5" aria-hidden />} onClick={() => void decide('retake')}>
            Retake{hint('R')}
          </Button>
        )}
        <Button size="sm" variant="outline" disabled={sending} leftIcon={<Play className="h-3.5 w-3.5" aria-hidden />} onClick={() => void decide('keep_going')}>
          Keep going{hint('K')}
        </Button>
        {canNote && frame !== null && (
          <label className="flex items-center gap-1.5 text-xs text-slate-400">
            <input type="checkbox" checked={withFrame} onChange={(e) => setWithFrame(e.target.checked)} /> Note is on frame {frame}
          </label>
        )}
        {keys && canNote && <span className="text-[11px] text-slate-500">Ctrl+Enter in the note sends a retake</span>}
        {mayApprove && own && <span className="text-xs text-slate-500">You made this version, so someone else approves it.</span>}
        {canApprove && version.task_id && <span className="text-xs text-slate-500">Approving closes the task's open notes.</span>}
        {offerPass && <span className="text-xs text-slate-500">You checked it: {receiver ? receiver.name : 'the supervisor'} approves it.</span>}
      </div>
      {checked && <p className="text-xs text-emerald-300">{checked}</p>}
      {error && (
        <p role="alert" className="text-xs text-rose-300">
          {error}
        </p>
      )}
    </section>
  );
};

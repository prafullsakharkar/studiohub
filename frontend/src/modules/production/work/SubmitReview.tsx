import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Send, UploadCloud } from 'lucide-react';
import type React from 'react';
import { useEffect, useRef, useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { serverMessage } from '@/api/errors/serverMessage';
import { REVIEW_MEDIA_ACCEPT, reviewMediaApi, versionsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { tasksApi, timelogsApi } from '@/api/production/work';
import type { SubmitSource, Task, TaskRender } from '@/api/production/work';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { formatNumber } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { isFramePattern, storageBody } from '@/modules/production/review/ReviewFromStorage';
import { partsOf, planSequence, SEQUENCE_EXTENSIONS } from '@/modules/production/review/sequenceFrames';
import type { SequencePlan } from '@/modules/production/review/sequenceFrames';
import { Button } from '@/shared/components/Button';
import { FormDialog } from '@/shared/forms/FormDialog';
import { formatTimer, ownTimerTaskId, timerHours, useTimerSeconds, useTimerStore } from '@/shared/stores/useTimerStore';
import { todayIso } from './format';
import { isUnfinished, newestVersionQuery } from './newestVersion';
import { TaskRenderList, taskRendersQuery } from './TaskRenders';

const accepted = (file: File) => REVIEW_MEDIA_ACCEPT.split(',').some((extension) => file.name.toLowerCase().endsWith(extension));
/** A folder picker: not in React's input attributes, so it is passed as a plain attribute. */
const FOLDER_PICKER = { webkitdirectory: '', directory: '' } as Record<string, string>;
const FRAMES_ACCEPT = SEQUENCE_EXTENSIONS.map((e) => `.${e}`).join(',');

type Kind = 'file' | 'sequence' | 'storage';
const KINDS: ReadonlyArray<[Kind, string]> = [
  ['file', 'File'],
  ['sequence', 'Image sequence'],
  ['storage', 'On studio storage'],
];
const inputClass = 'mt-1 block w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-200';

/**
 * One step from a task to its reviewer (`POST tasks/{id}/submit/`, CR-72, CR-77): the version, its review copy's
 * source and the task's move, or nothing. The source is a movie or still, an image sequence whose frames follow in
 * parts, or a render in the project's review folder. A version whose copy never arrived is finished on the same version.
 *
 * With `timelog.create` the same dialog logs the time: the stopwatch's, when it runs on this task (ticked, and the
 * stopwatch stops once the log is saved), or hours typed in. The log is made only after the whole submit worked; a
 * refused log leaves the version submitted and the stopwatch running, so no time is lost.
 */
export const SubmitReviewDialog: React.FC<{ task: Task; onClose: () => void }> = ({ task, onClose }) => {
  const queryClient = useQueryClient();
  const { user } = useCurrentUser();
  const newest = useQuery(newestVersionQuery(task.id));
  const [kind, setKind] = useState<Kind>('file');
  const [file, setFile] = useState<File | null>(null);
  const [plan, setPlan] = useState<SequencePlan | null>(null);
  const [path, setPath] = useState('');
  const [first, setFirst] = useState('');
  const [last, setLast] = useState('');
  const [notes, setNotes] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [progress, setProgress] = useState<string | null>(null);
  const unfinished = newest.data && isUnfinished(newest.data, user?.id) ? newest.data : null;
  const canLog = useCan('timelog.create');
  const timed = useTimerStore((state) => ownTimerTaskId(state, user?.id) === task.id);
  const seconds = useTimerSeconds();
  const [logTime, setLogTime] = useState(timed);
  // null while the hours follow the stopwatch
  const [typedHours, setTypedHours] = useState<string | null>(null);
  const hours = typedHours ?? (timed ? String(timerHours(seconds)) : '');
  const logging = canLog && logTime;

  // CR-84: the storage tab opens with the newest render in the task's folder, once, unless a path was typed first
  const renders = useQuery({ ...taskRendersQuery(task.id), enabled: kind === 'storage' });
  const prefilled = useRef(false);
  const pick = (render: TaskRender) => {
    setPath(render.path);
    setFirst(render.first_frame === null ? '' : String(render.first_frame));
    setLast(render.last_frame === null ? '' : String(render.last_frame));
  };
  const newestRender = renders.data?.renders[0];
  useEffect(() => {
    if (!newestRender || prefilled.current) return;
    prefilled.current = true;
    if (!path) pick(newestRender);
  }, [newestRender, path]);

  const choose = (chosen: File | undefined) => {
    if (!chosen || sending) return;
    const fits = accepted(chosen);
    setFile(fits ? chosen : null);
    setError(fits ? null : `${chosen.name} is not a movie or an image. Use ${REVIEW_MEDIA_ACCEPT.replaceAll('.', '').replaceAll(',', ', ')}.`);
  };

  const chooseFrames = (files: FileList | null) => {
    if (!files || sending) return;
    const planned = planSequence(Array.from(files));
    setPlan('plan' in planned ? planned.plan : null);
    setError('message' in planned ? planned.message : null);
  };

  /** What is sent, or why nothing can be. */
  const source = (): SubmitSource | { message: string } | null => {
    if (kind === 'file') return file ? { file } : null;
    if (kind === 'sequence') return plan ? { sequence: { name: plan.name, extension: plan.extension, first_frame: plan.first, last_frame: plan.last } } : null;
    if (!path.trim()) return null;
    const body = storageBody(path, first, last, '');
    return 'message' in body ? body : { storage: body };
  };

  /** A sequence's frames in parts, then the copy is queued (C-RP-31). */
  const sendFrames = async (rowId: string, frames: SequencePlan) => {
    let sent = 0;
    for (const part of partsOf(frames.frames)) {
      setProgress(`Sending frames ${formatNumber(sent + 1)}–${formatNumber(sent + part.length)} of ${formatNumber(frames.frames.length)}…`);
      await reviewMediaApi.sendFrames(rowId, part.map((f) => f.file));
      sent += part.length;
    }
    await reviewMediaApi.complete(rowId);
  };

  /** Puts the source on a version whose copy never arrived; a sequence still arriving is cancelled first. */
  const finish = async (version: Version, chosen: SubmitSource) => {
    const job = version.review_media_job;
    if (job?.status === 'uploading') await reviewMediaApi.remove(job.id);
    if ('file' in chosen) await reviewMediaApi.upload(version.id, chosen.file);
    else if ('storage' in chosen) await reviewMediaApi.fromStorage(version.id, chosen.storage);
    else if (plan) await sendFrames((await reviewMediaApi.openSequence(version.id, chosen.sequence)).id, plan);
  };

  /** The time on the task, once the submit worked; says so and keeps the stopwatch when the log is refused. */
  const logHours = async (version: Version): Promise<boolean> => {
    const timer = useTimerStore.getState();
    const fromTimer = ownTimerTaskId(timer, user?.id) === task.id;
    try {
      await timelogsApi.create({
        task_id: task.id,
        duration_hours: hours,
        date: todayIso(),
        notes: notes.trim() || `${version.version_number} submitted for review`,
        billable: fromTimer ? timer.isBillable : true,
      });
      if (fromTimer && ownTimerTaskId(useTimerStore.getState(), user?.id) === task.id) useTimerStore.getState().stopTimer();
      void queryClient.invalidateQueries({ queryKey: timelogsApi.keys.all });
      return true;
    } catch (e) {
      notify.error(`${version.version_number} was submitted, but the time was not logged: ${serverMessage(e)}${fromTimer ? ' The timer is still running.' : ''}`);
      return false;
    }
  };

  const onSubmit = async () => {
    const chosen = source();
    if (!chosen || !user || sending || newest.isLoading) return;
    if ('message' in chosen) {
      setError(chosen.message);
      return;
    }
    if (logging && !(Number(hours) > 0)) {
      setError('Hours must be greater than zero.');
      return;
    }
    setSending(true);
    setError(null);
    let made: Version | null = null;
    try {
      if (unfinished) {
        await finish(unfinished, chosen);
        made = unfinished;
      } else {
        made = await tasksApi.submit(task.id, chosen, notes.trim());
        const row = made.review_media_job;
        if ('sequence' in chosen && plan && row) await sendFrames(row.id, plan);
      }
      if (unfinished && task.status !== 'Pending Review') {
        try {
          await tasksApi.update(task.id, { status: 'Pending Review' });
        } catch (e) {
          notify.error(`${made.version_number} was submitted, but ${task.code} is still ${task.status}: ${serverMessage(e)}`);
        }
      }
      const logged = logging ? await logHours(made) : false;
      notify.success(`${made.version_number} of ${task.code} submitted${task.reviewer_name ? ` to ${task.reviewer_name}` : ''}${logged ? `, ${hours} h logged` : ''}.`);
      onClose();
    } catch (e) {
      // A sequence's version is made before its frames: say so, the next submit finishes it
      setError(made && !unfinished ? `${made.version_number} was made, but not every frame arrived: ${serverMessage(e)} Submit again to send them.` : serverMessage(e));
    } finally {
      setSending(false);
      setProgress(null);
      for (const queryKey of [versionsApi.keys.all, tasksApi.keys.all, auditKeys.all]) void queryClient.invalidateQueries({ queryKey });
    }
  };

  const ready = source() !== null;
  return (
    <FormDialog
      title={`Submit ${task.code} for review`}
      size="md"
      onClose={onClose}
      onSubmit={onSubmit}
      isSubmitting={sending}
      isDirty={file !== null || plan !== null || path !== '' || notes !== ''}
      submitLabel="Submit for review"
      submitDisabled={!ready || newest.isLoading}
      intro={
        <p className="text-xs text-slate-400">
          {task.reviewer_name ? `${task.reviewer_name} is told when the movie is ready to watch.` : 'This task has no reviewer, so nobody is told. Ask your lead or coordinator to set one.'}
        </p>
      }
    >
      <div role="tablist" aria-label="What to submit" className="flex gap-1 rounded-lg border border-slate-800 bg-slate-950 p-1">
        {KINDS.map(([value, label]) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={kind === value}
            disabled={sending}
            onClick={() => {
              setKind(value);
              setError(null);
            }}
            className={`flex-1 rounded-md px-2 py-1 text-xs ${kind === value ? 'bg-slate-800 text-slate-100' : 'text-slate-400 hover:text-slate-200'}`}
          >
            {label}
          </button>
        ))}
      </div>
      {kind === 'file' && (
        /* biome-ignore lint/a11y/noNoninteractiveElementInteractions: the drop target; the input inside is the keyboard way in */
        <label
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            choose(e.dataTransfer.files[0]);
          }}
          className="flex cursor-pointer flex-col items-center gap-2 rounded-lg border border-dashed border-slate-700 bg-slate-950 px-4 py-8 text-center text-xs text-slate-400 focus-within:border-cyan-500 hover:border-cyan-500/60"
        >
          <UploadCloud className="h-6 w-6 text-slate-500" aria-hidden />
          <span className="break-all text-sm text-slate-200">{file ? file.name : 'Drop a movie or image here, or click to choose'}</span>
          <input type="file" accept={REVIEW_MEDIA_ACCEPT} aria-label="Movie or image" disabled={sending} className="sr-only" onChange={(e) => choose(e.target.files?.[0])} />
        </label>
      )}
      {kind === 'sequence' && (
        <div className="space-y-2 rounded-lg border border-dashed border-slate-700 bg-slate-950 px-4 py-4 text-xs text-slate-400">
          <p>EXR, DPX, TIFF, PNG or JPEG frames named like sh010_comp.1001.exr, every frame from the first to the last.</p>
          <div className="flex flex-wrap gap-2">
            <label className="cursor-pointer rounded-md border border-slate-700 px-2 py-1 text-slate-200 hover:border-cyan-500/60">
              Choose a folder
              <input type="file" multiple {...FOLDER_PICKER} aria-label="Folder of frames" disabled={sending} className="sr-only" onChange={(e) => chooseFrames(e.target.files)} />
            </label>
            <label className="cursor-pointer rounded-md border border-slate-700 px-2 py-1 text-slate-200 hover:border-cyan-500/60">
              Choose frames
              <input type="file" multiple accept={FRAMES_ACCEPT} aria-label="Frames" disabled={sending} className="sr-only" onChange={(e) => chooseFrames(e.target.files)} />
            </label>
          </div>
          {plan && (
            <p className="break-all text-slate-200">
              {plan.name}.####.{plan.extension} · frames {plan.first}–{plan.last} · {formatNumber(plan.frames.length)} frames
            </p>
          )}
        </div>
      )}
      {kind === 'storage' && (
        <div className="space-y-2 text-xs text-slate-400">
          <TaskRenderList taskId={task.id} chosen={path} disabled={sending} onPick={pick} />
          <label className="block">
            Path in the project's review folder
            <input value={path} disabled={sending} placeholder="sh010/comp/v003/sh010_comp_v003.%04d.exr" onChange={(e) => setPath(e.target.value)} className={inputClass} />
          </label>
          <p>Nothing is uploaded: the server reads the render where it is. A sequence names its frames with a pattern (%04d or ####) and its range.</p>
          {isFramePattern(path) && (
            <div className="flex gap-2">
              <label className="block flex-1">
                First frame
                <input inputMode="numeric" value={first} disabled={sending} onChange={(e) => setFirst(e.target.value)} className={inputClass} />
              </label>
              <label className="block flex-1">
                Last frame
                <input inputMode="numeric" value={last} disabled={sending} onChange={(e) => setLast(e.target.value)} className={inputClass} />
              </label>
            </div>
          )}
        </div>
      )}
      {unfinished ? (
        <p className="text-xs text-amber-300">{unfinished.version_number} has no movie yet. Submitting adds what you choose to it.</p>
      ) : (
        <label className="block text-xs text-slate-400">
          Note
          <textarea rows={3} value={notes} disabled={sending} placeholder="What changed, or what to look at" onChange={(e) => setNotes(e.target.value)} className={inputClass} />
        </label>
      )}
      {canLog && (
        <fieldset className="space-y-2 rounded-lg border border-slate-800 p-3 text-xs text-slate-400">
          <legend className="px-1 text-slate-300">Time</legend>
          <label className="flex items-center gap-2 text-slate-200">
            <input type="checkbox" checked={logTime} disabled={sending} onChange={(e) => setLogTime(e.target.checked)} />
            {timed ? (
              <span>
                Log the timer's time and stop it <span className="font-mono text-slate-400">{formatTimer(seconds)}</span>
              </span>
            ) : (
              'Also log time on this task'
            )}
          </label>
          {logTime && (
            <label className="block">
              Hours
              <input type="number" step="0.25" min="0" inputMode="decimal" value={hours} disabled={sending} onChange={(e) => setTypedHours(e.target.value)} className={inputClass} />
            </label>
          )}
          {logTime && <p>Logged for today as Submitted; your lead approves it.</p>}
        </fieldset>
      )}
      {sending && (
        <p role="status" className="text-xs text-cyan-300">
          {progress ?? (kind === 'storage' ? 'Sending.' : 'Uploading. Keep this page open until it is done.')}
        </p>
      )}
      {error && (
        <p role="alert" className="text-xs text-rose-300">
          {error}
        </p>
      )}
    </FormDialog>
  );
};

/** Shown to the task's assignee until the task is approved. */
export const SubmitReviewButton: React.FC<{ task: Task; size?: 'xs' | 'sm' }> = ({ task, size = 'sm' }) => {
  const { user } = useCurrentUser();
  const canCreate = useCan('version.create');
  const canMove = useCan('task.update');
  const [open, setOpen] = useState(false);
  if (!canCreate || !canMove || !user || task.assignee_id !== user.id || task.is_archived || task.status === 'Approved' || task.status === 'Archived') return null;
  return (
    <>
      <Button size={size} variant="primary" leftIcon={<Send className="h-3.5 w-3.5" aria-hidden />} aria-label={`Submit ${task.code} for review`} onClick={() => setOpen(true)}>
        Submit for review
      </Button>
      {open && <SubmitReviewDialog task={task} onClose={() => setOpen(false)} />}
    </>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Send, UploadCloud } from 'lucide-react';
import type React from 'react';
import { useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { serverMessage } from '@/api/errors/serverMessage';
import { REVIEW_MEDIA_ACCEPT, reviewMediaApi, versionsApi } from '@/api/production/review';
import { tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { Button } from '@/shared/components/Button';
import { FormDialog } from '@/shared/forms/FormDialog';
import { isUnfinished, newestVersionQuery } from './newestVersion';

const accepted = (file: File) => REVIEW_MEDIA_ACCEPT.split(',').some((extension) => file.name.toLowerCase().endsWith(extension));

/**
 * One step from a task to its reviewer: a version of the caller's own that starts in Pending Review, its movie or still,
 * then the task to Pending Review. The version has to exist before its movie can be sent, so a failed upload leaves it
 * without one; trying again, now or later, finishes that version.
 */
const SubmitReviewDialog: React.FC<{ task: Task; onClose: () => void }> = ({ task, onClose }) => {
  const queryClient = useQueryClient();
  const { user } = useCurrentUser();
  const newest = useQuery(newestVersionQuery(task.id));
  const [file, setFile] = useState<File | null>(null);
  const [notes, setNotes] = useState('');
  const [made, setMade] = useState<{ id: string; version_number: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const unfinished = made ?? (isUnfinished(newest.data, user?.id) ? newest.data : null);

  const choose = (chosen: File | undefined) => {
    if (!chosen || sending) return;
    const fits = accepted(chosen);
    setFile(fits ? chosen : null);
    setError(fits ? null : `${chosen.name} is not a movie or an image. Use ${REVIEW_MEDIA_ACCEPT.replaceAll('.', '').replaceAll(',', ', ')}.`);
  };

  const onSubmit = async () => {
    if (!file || !user || sending || newest.isLoading) return;
    setSending(true);
    setError(null);
    try {
      const version = unfinished ?? (await versionsApi.create({ project: task.project_id, task: task.id, artist: user.id, status: 'Pending Review', notes: notes.trim() }));
      setMade(version);
      await reviewMediaApi.upload(version.id, file);
      if (task.status !== 'Pending Review') {
        try {
          await tasksApi.update(task.id, { status: 'Pending Review' });
        } catch (e) {
          notify.error(`${version.version_number} was submitted, but ${task.code} is still ${task.status}: ${serverMessage(e)}`);
        }
      }
      notify.success(`${version.version_number} of ${task.code} submitted${task.reviewer_name ? ` to ${task.reviewer_name}` : ''}.`);
      onClose();
    } catch (e) {
      setError(serverMessage(e));
    } finally {
      setSending(false);
      for (const queryKey of [versionsApi.keys.all, tasksApi.keys.all, auditKeys.all]) void queryClient.invalidateQueries({ queryKey });
    }
  };

  return (
    <FormDialog
      title={`Submit ${task.code} for review`}
      size="md"
      onClose={onClose}
      onSubmit={onSubmit}
      isSubmitting={sending}
      isDirty={file !== null || notes !== ''}
      submitLabel="Submit for review"
      submitDisabled={!file || newest.isLoading}
      intro={
        <p className="text-xs text-slate-400">
          {task.reviewer_name ? `${task.reviewer_name} is told when the movie is ready to watch.` : 'This task has no reviewer, so nobody is told. Ask your lead or coordinator to set one.'}
        </p>
      }
    >
      {/* biome-ignore lint/a11y/noNoninteractiveElementInteractions: the drop target; the input inside is the keyboard way in */}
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
      {unfinished ? (
        <p className="text-xs text-amber-300">{unfinished.version_number} has no movie yet. Submitting adds this file to it.</p>
      ) : (
        <label className="block text-xs text-slate-400">
          Note
          <textarea rows={3} value={notes} disabled={sending} placeholder="What changed, or what to look at" onChange={(e) => setNotes(e.target.value)} className="mt-1 block w-full rounded-lg border border-slate-800 bg-slate-950 px-3 py-2 text-xs text-slate-200" />
        </label>
      )}
      {sending && (
        <p role="status" className="text-xs text-cyan-300">
          Uploading. Keep this page open until it is done.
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

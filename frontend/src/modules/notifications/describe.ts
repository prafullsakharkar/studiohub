import { formatDate, formatNumber } from '@/core/locale/studioLocale';
import type { DailiesNoteItem, Notification } from '@/api/notifications/notifications';

/** The words for a review movie's failure codes (C-RP-20); the server's own message is on the version's Media tab. */
const MEDIA_FAILURES: Record<string, string> = {
  probe_failed: 'the file could not be read',
  unsupported_stream: 'its picture is not supported',
  transcode_failed: 'the proxy could not be made',
  timeout: 'it took too long',
  source_missing: 'the upload is missing',
};

/** A calendar day (`YYYY-MM-DD`) in the studio's date format, read as that day wherever the browser is (not UTC midnight). */
function day(iso: string | null | undefined): string {
  const [y, m, d] = (iso ?? '').slice(0, 10).split('-').map(Number);
  return y && m && d ? formatDate(new Date(y, m - 1, d)) : '—';
}

/** A Dailies decision in words (CR-90). */
export const DECISION_WORDS: Record<DailiesNoteItem['decision'], string> = { approve: 'Approved', retake: 'Retake', keep_going: 'Keep going' };

/** "2 Retake, 1 Approved": a session's decisions counted, in the decisions' order. */
export function decisionsCounted(items: readonly DailiesNoteItem[]): string {
  const counts = new Map<string, number>();
  for (const item of items) counts.set(DECISION_WORDS[item.decision], (counts.get(DECISION_WORDS[item.decision]) ?? 0) + 1);
  return [...counts].map(([word, n]) => `${n} ${word}`).join(', ');
}

/** What a row says, in one line: who did what to which record. */
export function describeNotification(n: Notification): string {
  const who = n.actor?.name || 'Someone';
  const target = n.target.code || n.target.name || 'a record';
  const subject = n.target.name ? `“${n.target.name}”` : 'a note';
  const moved = `${n.data.from_status ?? '—'} → ${n.data.to_status ?? '—'}`;
  switch (n.kind) {
    case 'note_created':
      return `${who} wrote a note on your work: ${subject}`;
    case 'note_mention':
      return `${who} mentioned you in ${subject}`;
    case 'note_reply':
      return `${who} replied in ${subject}`;
    case 'note_status':
      return `${who} moved ${subject} ${moved}`;
    case 'task_assigned':
      return `${who} assigned you ${target}`;
    case 'task_status':
      return `${who} moved your task ${target} ${moved}`;
    case 'version_status':
      return `${who} moved your version ${target} ${moved}`;
    case 'review_media_ready':
      return `The review movie of ${target} is ready`;
    case 'review_media_to_review':
      // RP-19 (C-RP-50): the reviewer of the version's task; nobody acted, the worker finished the copy
      return `${target} is ready for you to review`;
    case 'version_checked':
      // CR-86: a lead checked the work and passed its task to you
      return `${who} checked ${target} and passed it to you for approval`;
    case 'review_unrouted':
      // CR-94: nobody's queue lists it until its task has a reviewer
      return `${who} submitted ${target}, and its task has no reviewer: set one so it is reviewed`;
    case 'time_approved': {
      // CR-88: some of your time approved in one action
      const count = n.data.count ?? 0;
      return `${who} approved ${count} of your time log${count === 1 ? '' : 's'} (${formatNumber(Number(n.data.hours ?? 0))} h)`;
    }
    case 'dailies_notes':
      // CR-90: one row per Dailies session, listing every decision on your work
      return `${who}'s notes from Dailies “${n.data.playlist_name || 'a playlist'}”: ${decisionsCounted(n.data.items ?? [])}`;
    case 'review_media_failed':
      return `The review movie of ${target} failed: ${MEDIA_FAILURES[n.data.error_code ?? ''] ?? 'it could not be processed'}`;
    case 'review_decision':
      return `${who} decided ${target}: ${n.data.to_status ?? '—'}`;
    case 'review_invited':
      return `${who} asked for your verdict on ${target}`;
    case 'review_verdict':
      return `${who} gave a verdict on ${target}: ${n.data.verdict ?? '—'}`;
    case 'review_comment':
      return `${who} commented on your work in ${target}`;
    case 'delivery_status':
      return n.actor ? `${who} moved the delivery ${target} ${moved}` : `The delivery ${target} moved ${moved}: a file in it was revoked`;
    case 'delivery_client_answer':
      return `The client's answer on ${target} was recorded: ${n.data.client_status ?? '—'}`;
    case 'publish_finished':
      return n.data.status === 'Failed' ? `The publish job ${target} failed` : `The publish job ${target} was exported`;
    case 'published_file_revoked':
      return `${who} revoked ${n.target.name || 'a file'}${n.target.code ? ` of ${n.target.code}` : ''}`;
    case 'milestone_due':
      return n.data.stage === 'overdue'
        ? `The milestone “${n.target.name}” is overdue (due ${day(n.data.due_date)})`
        : `The milestone “${n.target.name}” is due ${day(n.data.due_date)}`;
    case 'milestone_completed':
      return `${who} completed the milestone “${n.target.name}”`;
    default:
      return `${who} changed ${target}`;
  }
}

/**
 * Where a row leads. A note opens the Notes tab of the record it is about (its first link), or the project's;
 * a task its page; a version its page (the Media tab for a review copy, RP-19 included); a review its page (RP-11, C-RP-28);
 * a delivery, a publish job and a published file their pages, a milestone its project's Schedule tab (RP-13, C-RP-34).
 */
/** The kinds about a version's review copy, which open its Media tab (RP-6; RP-19). */
const MEDIA_KINDS: ReadonlySet<string> = new Set(['review_media_ready', 'review_media_failed', 'review_media_to_review']);

export function notificationPath(n: Notification): string {
  const { target, record, project } = n;
  if (target.type === 'review') return `/reviews/${target.id}`;
  if (target.type === 'delivery') return `/deliveries/${target.id}`;
  if (target.type === 'publish_job') return `/publishing/${target.id}`;
  if (target.type === 'published_file') return `/publishing/files/${target.id}`;
  if (target.type === 'milestone') return `/projects/${project.id}/schedule`;
  if (n.kind === 'time_approved') return '/timelogs';
  if (target.type === 'task') return `/tasks/${target.id}`;
  if (target.type === 'version') {
    return MEDIA_KINDS.has(n.kind) ? `/versions/${target.id}?tab=media` : `/versions/${target.id}`;
  }
  switch (record?.type) {
    case 'Shot':
      return `/projects/${project.id}/shots/${record.id}/notes`;
    case 'Asset':
      return `/projects/${project.id}/assets/${record.id}/notes`;
    case 'Version':
      return `/versions/${record.id}?tab=notes`;
    default:
      return `/projects/${project.id}/notes`;
  }
}

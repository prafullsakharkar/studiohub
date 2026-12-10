import { reviewsApi } from '@/api/production/review';
import type { Review, Version } from '@/api/production/review';
import { projectScopedApi } from '@/api/production/structure';
import type { ProjectNote } from '@/api/production/structure';
import { tasksApi } from '@/api/production/work';
import type { StatusHistoryRow, Task } from '@/api/production/work';

export interface FeedbackItem {
  id: string;
  who: string;
  text: string;
  frame: number | null;
  at: string;
}

/** Why the task last went to Retake; nothing once it moved on, or when no reason was given. */
export function fromHistory(rows: StatusHistoryRow[], me: string): FeedbackItem[] {
  const last = rows[0];
  if (!last || last.to_status !== 'Retake' || !last.reason || last.actor_id === me) return [];
  return [{ id: last.id, who: last.actor_name, text: last.reason, frame: null, at: last.changed_at }];
}

/**
 * What reviewers said about this version: its open comments and its annotations. One made for the whole review counts,
 * and so do the decision's notes, when the review shows only this version; otherwise they may be about other work.
 */
export function fromReviews(reviews: Review[], versionId: string, me: string): FeedbackItem[] {
  return reviews.flatMap((review) => {
    const alone = review.versions.length === 1;
    const about = (id: string | null) => id === versionId || (id === null && alone);
    return [
      ...review.comments.filter((c) => about(c.version_id) && !c.is_resolved && c.author_id !== me).map((c) => ({ id: c.id, who: c.author, text: c.text, frame: c.frame_number, at: c.created_at })),
      ...review.annotations.filter((a) => about(a.version_id) && a.comment && a.author_id !== me).map((a) => ({ id: a.id, who: a.author_name, text: a.comment, frame: a.frame_number, at: a.created_at })),
      ...(alone ? review.notes.filter((n) => n.author_id !== me).map((n) => ({ id: n.id, who: n.author_name, text: n.content, frame: null, at: n.created_at })) : []),
      ...(alone ? review.activity.filter((a) => a.notes).map((a) => ({ id: a.id, who: a.user, text: a.notes, frame: null, at: a.timestamp })) : []),
    ];
  });
}

export function fromNotes(notes: ProjectNote[], me: string): FeedbackItem[] {
  return notes.filter((n) => n.author_id !== me).map((n) => ({ id: n.id, who: n.author_name, text: [n.subject, n.body].filter(Boolean).join(': '), frame: n.frame_number, at: n.created_at }));
}

/**
 * A decision's note is also the reason in the task's history, and is copied to every part it sends back (CR-72): each
 * text is shown once, with its frame.
 */
export function distinct(items: FeedbackItem[]): FeedbackItem[] {
  const kept = new Map<string, FeedbackItem>();
  for (const item of items) kept.set(`${item.who}|${item.frame}|${item.text}`, item);
  const rows = [...kept.values()];
  return rows.filter((item) => !rows.some((other) => other !== item && other.who === item.who && other.text.endsWith(`: ${item.text}`)));
}

export interface FeedbackSources {
  me: string;
  version: Pick<Version, 'id'> | null;
  /** `review.view` */
  reviews: boolean;
  /** Project notes answer 404 to a member of only part of the project. */
  notes: boolean;
}

/** Everything other people said about a task and its newest version, newest first. A source that fails is left out and reported. */
export async function loadFeedback(task: Pick<Task, 'id' | 'project_id'>, { me, version, reviews, notes }: FeedbackSources, signal?: AbortSignal): Promise<{ items: FeedbackItem[]; incomplete: boolean }> {
  const notesPage = projectScopedApi.notesPage(task.project_id);
  const parts = await Promise.allSettled([
    tasksApi.statusHistory(task.id, signal).then((rows) => fromHistory(rows, me)),
    version && reviews ? reviewsApi.list({ version_id: version.id }, signal).then((page) => fromReviews(page.results, version.id, me)) : [],
    notes ? notesPage({ task_id: task.id, status: 'Open' }, signal).then((page) => fromNotes(page.results, me)) : [],
    version && notes ? notesPage({ entity_type: 'Version', entity_id: version.id, status: 'Open' }, signal).then((page) => fromNotes(page.results, me)) : [],
  ]);
  return {
    items: distinct(parts.flatMap((p) => (p.status === 'fulfilled' ? p.value : []))).sort((a, b) => Date.parse(b.at) - Date.parse(a.at)),
    incomplete: parts.some((p) => p.status === 'rejected'),
  };
}

/**
 * Where a note's frame is watched (A4): the version's Compare tab at that frame, beside the version before it (or the
 * version alone when it is the first).
 */
export function frameHref(versionId: string, frame: number): string {
  return `/versions/${versionId}?tab=compare&frame=${frame}`;
}

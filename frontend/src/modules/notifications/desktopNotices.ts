import type { Notification } from '@/api/notifications/notifications';
import { describeNotification } from './describe';

/**
 * Desktop notices (artist workflow B6a, frontend only): when the person's work is sent back or approved, the browser
 * says so even while StudioHub is behind other windows. Made from the inbox's own rows (C-RP-23): a task's or a
 * version's move to Retake or Approved. A Dailies decision tells the artist once, by the version's row (CR-72), and a
 * task moved on its own page by the task's row, so neither doubles up.
 *
 * Reviewers (R1, frontend only): RP-19's row telling the reviewer of a version's task that its review copy is ready
 * makes a notice too, so a lead or supervisor hears of new work without watching Dailies; so does CR-86's row telling
 * the supervisor that a lead passed checked work on.
 *
 * Turned on per person in this browser (the browser's permission is per site); nothing is sent to the server.
 */

/** The moves that bring work back to its artist. */
export const COME_BACK = new Set(['Retake', 'Approved']);
/** At most this many notices at once; the rest are counted in one more. */
export const MAX_AT_ONCE = 3;

export function cameBack(n: Notification): boolean {
  // CR-90: a Dailies session's decisions arrive in one row, once the session's notes are sent
  if (n.kind === 'dailies_notes') return true;
  return (n.kind === 'task_status' || n.kind === 'version_status') && COME_BACK.has(n.data.to_status ?? '');
}

/**
 * Work for the person to review (R1): RP-19's row (C-RP-50) when a review copy is ready for the reviewer of the
 * version's task, and CR-86's when a lead passes checked work on to them (C-118).
 */
export function toReview(n: Notification): boolean {
  return n.kind === 'review_media_to_review' || n.kind === 'version_checked';
}

/** The rows that make a desktop notice. */
export function announced(n: Notification): boolean {
  return cameBack(n) || toReview(n);
}

export interface DesktopNotice {
  title: string;
  body: string;
  /** One per row: a second tab showing the same row replaces the first's notice instead of adding one. */
  tag: string;
}

export function noticeOf(n: Notification): DesktopNotice {
  if (n.kind === 'dailies_notes') return { title: `Notes from Dailies: ${n.data.playlist_name || n.project.code}`, body: `${describeNotification(n)} (${n.project.code})`, tag: `studiohub-notice-${n.id}` };
  const what = n.target.code || n.target.name;
  const to = toReview(n) ? 'To review' : n.data.to_status === 'Approved' ? 'Approved' : 'Sent back';
  return { title: `${to}: ${what}`, body: `${describeNotification(n)} (${n.project.code})`, tag: `studiohub-notice-${n.id}` };
}

/** The rows written after `seen`, oldest first. */
export function newSince(rows: Notification[], seen: string): Notification[] {
  return rows.filter((n) => n.created_at > seen).sort((a, b) => a.created_at.localeCompare(b.created_at));
}

/** The newest `created_at` of `rows`, or `seen` when none is newer (server times compare as text). */
export function newestOf(rows: Notification[], seen: string): string {
  return rows.reduce((newest, n) => (n.created_at > newest ? n.created_at : newest), seen);
}

// --- the person's choice in this browser -------------------------------------------------------------------------

const ON = 'studiohub_desktop_notices_on';
const SEEN = 'studiohub_desktop_notices_seen';
const CHANGED = 'studiohub-desktop-notices-changed';

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string | null) {
  try {
    if (value === null) localStorage.removeItem(key);
    else localStorage.setItem(key, value);
  } catch {
    // storage unavailable: the choice lasts as long as the page
  }
}

export const desktopNotices = {
  isOn: (userId: string) => read(`${ON}:${userId}`) === '1',
  /**
   * Turning on forgets what was seen, so the first answer after it only marks where to start: rows that were already
   * waiting are not announced.
   */
  setOn(userId: string, on: boolean) {
    write(`${ON}:${userId}`, on ? '1' : null);
    write(`${SEEN}:${userId}`, null);
    window.dispatchEvent(new Event(CHANGED));
  },
  /** The newest row already handled, `''` when there was none, `null` before the first answer. */
  seen: (userId: string) => read(`${SEEN}:${userId}`),
  setSeen: (userId: string, value: string) => write(`${SEEN}:${userId}`, value),
  /** Called when the choice changes here or in another tab. */
  subscribe(listener: () => void) {
    window.addEventListener(CHANGED, listener);
    window.addEventListener('storage', listener);
    return () => {
      window.removeEventListener(CHANGED, listener);
      window.removeEventListener('storage', listener);
    };
  },
};

/** What the browser allows: `unsupported` without the Notification API. */
export type NoticePermission = NotificationPermission | 'unsupported';
export function noticePermission(): NoticePermission {
  return typeof window !== 'undefined' && 'Notification' in window ? window.Notification.permission : 'unsupported';
}

/**
 * Compile-time key lists for the notification shapes (C-RP-23), checked against the captured responses in
 * `__tests__/notificationsContracts.test.ts`: a key added on either side fails the build or the test.
 */
import type { DailiesNoteItem, Notification, NotificationActor, NotificationPreferences, NotificationProject, NotificationRecord, NotificationSummary, NotificationTarget, SummaryCameBack, SummaryDue, SummaryTeamTask } from './notifications';

export const NOTIFICATION_KEYS: Record<keyof Notification, true> = { id: true, kind: true, created_at: true, read_at: true, actor: true, project: true, target: true, record: true, data: true };
export const NOTIFICATIONACTOR_KEYS: Record<keyof NotificationActor, true> = { id: true, name: true };
export const NOTIFICATIONPROJECT_KEYS: Record<keyof NotificationProject, true> = { id: true, code: true, name: true };
export const NOTIFICATIONTARGET_KEYS: Record<keyof NotificationTarget, true> = { type: true, id: true, code: true, name: true };
export const NOTIFICATIONRECORD_KEYS: Record<keyof NotificationRecord, true> = { type: true, id: true, code: true };
export const NOTIFICATIONPREFERENCES_KEYS: Record<keyof NotificationPreferences, true> = { muted_kinds: true, mutable_kinds: true, daily_summary: true };
export const NOTIFICATIONSUMMARY_KEYS: Record<keyof NotificationSummary, true> = { date: true, came_back: true, notes: true, due: true, to_review: true, team_overdue: true, review_waiting: true };
export const SUMMARYTEAMTASK_KEYS: Record<keyof SummaryTeamTask, true> = { id: true, code: true, project_code: true, due_date: true, status: true, assignee_id: true, assignee_name: true };
export const DAILIESNOTEITEM_KEYS: Record<keyof DailiesNoteItem, true> = { version_id: true, version_code: true, task_id: true, task_code: true, decision: true, note: true, frame_number: true };
export const SUMMARYCAMEBACK_KEYS: Record<keyof SummaryCameBack, true> = { type: true, id: true, code: true, project_code: true, status: true, at: true };
export const SUMMARYDUE_KEYS: Record<keyof SummaryDue, true> = { id: true, code: true, project_code: true, due_date: true, status: true };

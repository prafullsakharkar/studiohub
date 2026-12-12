import type React from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { NOTIFICATION_KINDS, notificationsApi } from '@/api/notifications/notifications';
import type { Notification, NotificationKind } from '@/api/notifications/notifications';
import { Pagination } from '@/shared/components/Pagination';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { describeNotification, notificationPath } from './describe';
import { newestSeen, useNotificationActions, useUnreadCount } from './hooks';
import { NotificationRow } from './NotificationBell';
import { DailySummarySwitch } from './DailySummarySwitch';
import { DesktopNoticesSwitch } from './DesktopNotices';
import { NotificationPreferencesPanel } from './NotificationPreferencesPanel';
import { SearchableSelect } from '@/components/forms/SearchableSelect';

const KIND_LABELS: Record<NotificationKind, string> = {
  note_created: 'Notes on my work',
  note_mention: 'Mentions',
  note_reply: 'Replies',
  note_status: 'Note status',
  task_assigned: 'Tasks assigned',
  task_status: 'Task status',
  version_status: 'Version status',
  review_media_ready: 'Review movie ready',
  review_media_failed: 'Review movie failed',
  review_decision: 'Review decisions',
  review_invited: 'Verdicts asked of me',
  review_verdict: 'Verdicts given',
  review_comment: 'Review comments on my work',
  delivery_status: 'Delivery steps',
  delivery_client_answer: 'Client answers on deliveries',
  publish_finished: 'Publish jobs ended',
  published_file_revoked: 'Revoked files',
  milestone_due: 'Milestones due',
  milestone_completed: 'My milestones completed',
  review_media_to_review: 'Copies to review',
  version_checked: 'Checked work passed to me',
  time_approved: 'My time approved',
  dailies_notes: 'Notes from Dailies',
  review_unrouted: 'Work with no reviewer',
};

/** The Versions list filtered to what waits for the signed-in person's review (RP-24). */
const TO_REVIEW_PATH = '/versions?to_review=mine';

/**
 * Every notification of the signed-in person (review pipeline RP-6, C-RP-23), newest first, with the unread and kind
 * filters. Rows the server no longer shows (the record was deleted, or the person lost access to it) are simply
 * not in the list. Kept 90 days. Below the list, which kinds to be told about (RP-11, C-RP-30).
 */
export const NotificationsPage: React.FC = () => {
  const navigate = useNavigate();
  const list = usePaginatedList<Notification>({
    queryKey: [...notificationsApi.keys.lists()],
    fetchPage: notificationsApi.list,
    pageSize: 25,
    staleTime: 0,
  });
  const count = useUnreadCount().data?.count ?? 0;
  const { read, unread, readAll } = useNotificationActions();

  const openRow = (n: Notification) => {
    if (!n.read_at) read.mutate(n);
    navigate(notificationPath(n));
  };

  return (
    <div className="max-w-3xl mx-auto p-4 sm:p-6 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Notifications</h1>
          <p className="text-xs text-slate-400">{count > 0 ? `${count} unread` : 'Nothing unread'} · kept 90 days</p>
        </div>
        <div className="flex items-center gap-2">
          <label htmlFor="notifications-unread" className="sr-only">
            Show
          </label>
          <SearchableSelect
            id="notifications-unread"
            value={String(list.filters.unread ?? '')}
            onChange={(value) => list.setFilter('unread', value || undefined)}
            options={[
              { value: '', label: 'All' },
              { value: 'true', label: 'Unread' },
              { value: 'false', label: 'Read' },
            ]}
          />
          <label htmlFor="notifications-kind" className="sr-only">
            Kind
          </label>
          <SearchableSelect
            id="notifications-kind"
            value={String(list.filters.kind ?? '')}
            onChange={(value) => list.setFilter('kind', value || undefined)}
            options={[{ value: '', label: 'Every kind' }, ...NOTIFICATION_KINDS.map((k) => ({ value: k, label: KIND_LABELS[k] }))]}
          />
          <button
            type="button"
            disabled={count === 0 || readAll.isPending}
            // On the first page the newest row shown is the cutoff, so one that arrived since stays unread.
            onClick={() => readAll.mutate(list.page === 1 ? newestSeen(list.rows) : undefined)}
            className="px-3 py-1.5 rounded-lg text-xs font-medium bg-cyan-600 text-white hover:bg-cyan-500 disabled:opacity-40 cursor-pointer"
          >
            Mark all read
          </button>
        </div>
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900 divide-y divide-slate-800/60 overflow-hidden">
        {list.isLoading ? (
          <div className="p-6 text-center text-xs text-slate-400">Loading…</div>
        ) : list.error ? (
          <div className="p-6 text-center text-xs text-rose-400">The notifications could not be loaded.</div>
        ) : list.rows.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">No notifications</div>
        ) : (
          list.rows.map((n) => (
            <div key={n.id} className="flex items-stretch">
              <div className="flex-1 min-w-0">
                <NotificationRow n={n} onOpen={openRow} />
              </div>
              {n.kind === 'review_media_to_review' && (
                // RP-24 (C-RP-58): every version waiting for this person's review, not only this one
                <Link to={TO_REVIEW_PATH} className="self-center px-3 text-[11px] text-cyan-400 hover:text-cyan-300 shrink-0">
                  All waiting for my review
                </Link>
              )}
              <button
                type="button"
                onClick={() => (n.read_at ? unread : read).mutate(n)}
                className="px-3 text-[11px] text-slate-400 hover:text-cyan-300 cursor-pointer shrink-0"
                aria-label={`${n.read_at ? 'Mark unread' : 'Mark read'}: ${describeNotification(n)}`}
              >
                {n.read_at ? 'Mark unread' : 'Mark read'}
              </button>
            </div>
          ))
        )}
      </div>

      <Pagination currentPage={list.page} totalCount={list.count} pageSize={list.pageSize} onPageChange={list.setPage} onPageSizeChange={list.setPageSize} itemLabel="notifications" />

      <DesktopNoticesSwitch />

      <DailySummarySwitch />

      <NotificationPreferencesPanel labels={KIND_LABELS} />
    </div>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useEffect, useState, useSyncExternalStore } from 'react';
import { useNavigate } from 'react-router-dom';
import { notificationsApi, UNREAD_POLL_MS } from '@/api/notifications/notifications';
import type { Notification } from '@/api/notifications/notifications';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { notificationPath } from './describe';
import { announced, desktopNotices, MAX_AT_ONCE, newestOf, newSince, noticeOf, noticePermission } from './desktopNotices';
import type { NoticePermission } from './desktopNotices';

function useNoticesOn(userId: string | undefined): boolean {
  return useSyncExternalStore(desktopNotices.subscribe, () => (userId ? desktopNotices.isOn(userId) : false));
}

/**
 * Watches the inbox for work sent back or approved (B6a), and work ready for the person to review (R1), and shows a
 * desktop notice for each. Mounted once, in the
 * header; renders nothing. Unlike the bell's count, it keeps asking while the tab is hidden (every `UNREAD_POLL_MS`),
 * and only for a person who turned notices on and whose browser allows them.
 */
export const DesktopNotices: React.FC = () => {
  const { user } = useCurrentUser();
  const userId = user?.id;
  const on = useNoticesOn(userId);
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const watching = Boolean(userId) && on && noticePermission() === 'granted';
  const unread = useQuery({
    queryKey: [...notificationsApi.keys.lists(), 'desktop', userId] as const,
    queryFn: ({ signal }) => notificationsApi.list({ unread: true, page_size: 20 }, signal),
    enabled: watching,
    refetchInterval: UNREAD_POLL_MS,
    refetchIntervalInBackground: true,
    staleTime: 0,
  });

  useEffect(() => {
    const rows = unread.data?.results;
    if (!watching || !userId || !rows) return;
    const seen = desktopNotices.seen(userId);
    desktopNotices.setSeen(userId, newestOf(rows, seen ?? ''));
    if (seen === null) return; // the first answer after turning on only marks where to start
    const fresh = newSince(rows, seen ?? '');
    if (fresh.length === 0) return;
    void queryClient.invalidateQueries({ queryKey: notificationsApi.keys.unreadCount() });
    const back = fresh.filter(announced);
    const open = (n: Notification, notice: globalThis.Notification) => {
      window.focus();
      navigate(notificationPath(n));
      void notificationsApi.read(n.id).then(() => queryClient.invalidateQueries({ queryKey: notificationsApi.keys.all }));
      notice.close();
    };
    for (const n of back.slice(-MAX_AT_ONCE)) {
      const { title, body, tag } = noticeOf(n);
      const notice = new window.Notification(title, { body, tag });
      notice.onclick = () => open(n, notice);
    }
    if (back.length > MAX_AT_ONCE) {
      const notice = new window.Notification(`${back.length - MAX_AT_ONCE} more for you`, { body: 'Open your notifications to see them all.', tag: 'studiohub-notice-more' });
      notice.onclick = () => {
        window.focus();
        navigate('/notifications');
        notice.close();
      };
    }
  }, [unread.data, watching, userId, navigate, queryClient]);

  return null;
};

const REFUSED: Partial<Record<NoticePermission, string>> = {
  unsupported: 'This browser cannot show desktop notices.',
  denied: 'The browser blocks notices from StudioHub. Allow them in the site settings of the address bar, then turn this on again.',
};

/** The switch on the notifications page: asks the browser's permission the first time (it must follow a click). */
export const DesktopNoticesSwitch: React.FC = () => {
  const { user } = useCurrentUser();
  const userId = user?.id;
  const on = useNoticesOn(userId);
  const [permission, setPermission] = useState<NoticePermission>(noticePermission);
  const [asking, setAsking] = useState(false);
  const shown = on && permission === 'granted';

  const change = async (wanted: boolean) => {
    if (!userId) return;
    if (!wanted) {
      desktopNotices.setOn(userId, false);
      return;
    }
    let allowed = noticePermission();
    if (allowed === 'default') {
      setAsking(true);
      try {
        allowed = await window.Notification.requestPermission();
      } finally {
        setAsking(false);
      }
    }
    setPermission(allowed);
    desktopNotices.setOn(userId, allowed === 'granted');
  };

  return (
    <section aria-labelledby="desktop-notices" className="rounded-2xl border border-slate-800 bg-slate-900 p-4 space-y-2">
      <h2 id="desktop-notices" className="text-sm font-semibold text-white">
        On this computer
      </h2>
      <label className="flex items-center gap-2 text-xs text-slate-300">
        <input type="checkbox" checked={shown} disabled={asking || permission === 'unsupported'} onChange={(e) => void change(e.target.checked)} />
        Tell me on the desktop when my work is sent back or approved, or work is ready for me to review
      </label>
      <p className="text-xs text-slate-400">Shown while StudioHub is open in a tab, even behind other windows. Only this browser is affected.</p>
      {REFUSED[permission] ? (
        <p role="status" className="text-xs text-amber-300">
          {REFUSED[permission]}
        </p>
      ) : null}
    </section>
  );
};

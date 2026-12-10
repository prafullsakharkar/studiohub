import type React from 'react';
import { useNotificationPreferences, useSaveDailySummary } from './hooks';

/**
 * The daily summary e-mail (CR-85, C-117): off until the person turns it on. On the studio's working days from 08:00 in
 * its time zone, at most once, and nothing when there is nothing to say. It names codes, statuses, dates and counts,
 * never note text or people's names. Each change saves at once and shows the server's answer.
 */
export const DailySummarySwitch: React.FC = () => {
  const prefs = useNotificationPreferences();
  const save = useSaveDailySummary();
  return (
    <section aria-labelledby="daily-summary" className="rounded-2xl border border-slate-800 bg-slate-900 p-4 space-y-2">
      <h2 id="daily-summary" className="text-sm font-semibold text-white">
        Every morning
      </h2>
      <label className="flex items-center gap-2 text-xs text-slate-300">
        <input type="checkbox" checked={prefs.data?.daily_summary ?? false} disabled={!prefs.data || save.isPending} onChange={(e) => save.mutate(e.target.checked)} />
        E-mail me a summary on working days
      </label>
      <p className="text-xs text-slate-400">
        From 08:00 in the studio's time zone: what came back, what is due or overdue, unread notes and versions waiting for your review. Codes, statuses and dates only; nothing is sent when there is nothing to say.
      </p>
      {save.error ? (
        <p role="alert" className="text-xs text-rose-400">
          The change could not be saved.
        </p>
      ) : null}
    </section>
  );
};

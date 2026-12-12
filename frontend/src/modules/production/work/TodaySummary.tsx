import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { Link } from 'react-router-dom';
import { notificationsApi } from '@/api/notifications/notifications';
import type { NotificationSummary } from '@/api/notifications/notifications';
import { formatDate, formatDateTime, formatNumber } from '@/core/locale/studioLocale';

/** A `YYYY-MM-DD` date as the studio writes dates, read as a calendar day (not midnight UTC). */
function day(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return y && m && d ? formatDate(new Date(y, m - 1, d)) : iso;
}

const plural = (count: number, one: string, many: string) => `${formatNumber(count)} ${count === 1 ? one : many}`;

export function isQuiet(summary: NotificationSummary): boolean {
  return summary.came_back.length === 0 && summary.due.length === 0 && summary.notes === 0 && summary.to_review === 0 && summary.team_overdue.total === 0;
}

/**
 * Today, at the top of My Work (CR-85, `GET notifications/summary/`): what came back (unread moves to Retake or
 * Approved), what is due today or overdue, unread notes and versions waiting for the person's review; for a lead, the
 * team's late tasks, and for a reviewer how long the queue has waited (CR-91); the same as the morning e-mail. Hidden when there is nothing to say or it cannot be read: the lists below still hold the work.
 * Of the toolbar's project only, as the lists below (CR-95); the morning e-mail covers every project.
 */
export const TodaySummary: React.FC<{ project: string }> = ({ project }) => {
  const query = useQuery({ queryKey: notificationsApi.keys.summary(project), queryFn: ({ signal }) => notificationsApi.summary(project, signal), staleTime: 60_000 });
  const summary = query.data;
  if (!summary || isQuiet(summary)) return null;
  const dueToday = summary.due.filter((task) => task.due_date === summary.date);
  const overdue = summary.due.filter((task) => task.due_date < summary.date);
  const counts: Array<[number, string, string?]> = [
    [summary.came_back.length, `${formatNumber(summary.came_back.length)} came back`],
    [dueToday.length, `${formatNumber(dueToday.length)} due today`],
    [overdue.length, `${formatNumber(overdue.length)} overdue`],
    [summary.notes, plural(summary.notes, 'unread note', 'unread notes'), '/notifications'],
    [summary.to_review, `${formatNumber(summary.to_review)} to review`, '/dailies'],
    [summary.team_overdue.total, `${formatNumber(summary.team_overdue.total)} late in your team`],
  ];
  const { oldest_since: oldest, over_days: over } = summary.review_waiting;
  return (
    <section aria-labelledby="today-summary" className="space-y-3 rounded-2xl border border-slate-800 bg-slate-900 p-4 text-xs">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="today-summary" className="mr-2 text-sm font-semibold text-white">
          Today
        </h2>
        {counts
          .filter(([count]) => count > 0)
          .map(([, label, to]) =>
            to ? (
              <Link key={label} to={to} className="rounded-full border border-slate-700 px-2 py-0.5 text-cyan-300 hover:border-cyan-500">
                {label}
              </Link>
            ) : (
              <span key={label} className="rounded-full border border-slate-700 px-2 py-0.5 text-slate-300">
                {label}
              </span>
            ),
          )}
      </div>
      {summary.came_back.length > 0 && (
        <ul aria-label="Came back" className="space-y-1">
          {summary.came_back.map((row) => (
            <li key={`${row.type}-${row.id}-${row.at}`}>
              <Link to={row.type === 'task' ? `/tasks/${row.id}` : `/versions/${row.id}`} className="text-cyan-300 hover:underline">
                {row.code}
              </Link>{' '}
              <span className="text-slate-500">({row.project_code})</span> <span className={row.status === 'Approved' ? 'text-emerald-300' : 'text-rose-300'}>{row.status === 'Approved' ? 'Approved' : 'Sent back'}</span>
            </li>
          ))}
        </ul>
      )}
      {summary.to_review > 0 && oldest && (
        <p aria-label="Review queue" className="text-slate-300">
          {`Waiting for your review since ${formatDateTime(oldest)}`}
          {over > 0 && <span className="text-amber-300">{`, ${plural(over, 'version', 'versions')} for more than 2 days`}</span>}
        </p>
      )}
      {summary.team_overdue.total > 0 && (
        <ul aria-label="Late in your team" className="space-y-1">
          {summary.team_overdue.results.map((task) => (
            <li key={task.id}>
              <Link to={`/tasks/${task.id}`} className="text-cyan-300 hover:underline">
                {task.code}
              </Link>{' '}
              <span className="text-slate-500">({task.project_code})</span> {task.assignee_name} <span className="text-amber-300">due {day(task.due_date)}</span>
            </li>
          ))}
          {summary.team_overdue.total > summary.team_overdue.results.length && <li className="text-slate-400">{`and ${formatNumber(summary.team_overdue.total - summary.team_overdue.results.length)} more`}</li>}
        </ul>
      )}
      {overdue.length > 0 && (
        <ul aria-label="Overdue" className="space-y-1">
          {overdue.map((task) => (
            <li key={task.id}>
              <Link to={`/tasks/${task.id}`} className="text-cyan-300 hover:underline">
                {task.code}
              </Link>{' '}
              <span className="text-slate-500">({task.project_code})</span> <span className="text-amber-300">due {day(task.due_date)}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
};

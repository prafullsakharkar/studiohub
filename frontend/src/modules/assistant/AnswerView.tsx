import { ArrowRight } from 'lucide-react';
import type React from 'react';
import { Link } from 'react-router-dom';
import type { Answer, AnswerTable, Value, ValueKind } from '@/api/assistant/assistant';
import { formatDate, formatDateTime, formatNumber } from '@/core/locale/studioLocale';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { AnswerChart } from './AnswerChart';

const EMPTY = '—';

/** A page of this application; anything else in a link's place is shown as text. */
const isPage = (link: unknown): link is string => typeof link === 'string' && /^\/[A-Za-z]/.test(link);

function written(value: Value | undefined, kind: ValueKind): string {
  if (value === null || value === undefined || value === '') return EMPTY;
  if (kind === 'date') return formatDate(value, EMPTY);
  if (kind === 'datetime') return formatDateTime(value, EMPTY);
  if (kind === 'number') return Number.isFinite(Number(value)) ? formatNumber(Number(value)) : String(value);
  return String(value);
}

const isFigure = (kind: ValueKind) => kind === 'number' || kind === 'frame';

const Cell: React.FC<{ name: string; kind: ValueKind; row: Record<string, Value> }> = ({ name, kind, row }) => {
  const text = written(row[name], kind);
  if (kind === 'link' && isPage(row.link)) {
    return (
      <Link to={row.link} className="font-mono text-cyan-700 dark:text-cyan-300 hover:underline">
        {text}
      </Link>
    );
  }
  if (name === 'status' && text !== EMPTY) return <StatusBadge status={text} size="xs" />;
  return <>{text}</>;
};

const ResultTable: React.FC<{ table: AnswerTable }> = ({ table }) => (
  <div className="rounded-lg border border-slate-200 dark:border-slate-800">
    <div className="max-h-80 overflow-auto custom-scrollbar">
      <table className="w-full text-xs">
        <thead className="sticky top-0 bg-slate-100 dark:bg-slate-900">
          <tr>
            {table.columns.map(([key, heading, kind]) => (
              <th key={key} scope="col" className={`px-2.5 py-1.5 font-semibold text-slate-600 dark:text-slate-400 whitespace-nowrap ${isFigure(kind) ? 'text-right' : 'text-left'}`}>
                {heading}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
          {table.rows.map((row, index) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: an answer's rows never change order
            <tr key={index}>
              {table.columns.map(([key, , kind]) => (
                <td key={key} className={`px-2.5 py-1.5 text-slate-800 dark:text-slate-200 whitespace-nowrap ${isFigure(kind) ? 'text-right tabular-nums' : ''}`}>
                  <Cell name={key} kind={kind} row={row} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
    {table.total > table.rows.length && (
      <p className="px-2.5 py-1.5 border-t border-slate-200 dark:border-slate-800 text-[11px] text-slate-500 dark:text-slate-400">
        Showing {formatNumber(table.rows.length)} of {formatNumber(table.total)}
      </p>
    )}
  </div>
);

/** One answer: its sentence, then a record's fields or the table behind the figure. Text is shown as text, never as markup. */
export const AnswerView: React.FC<{ answer: Answer }> = ({ answer }) => (
  <div className="space-y-2">
    <p className="text-sm text-slate-900 dark:text-slate-100 whitespace-pre-wrap break-words">{answer.text}</p>
    {answer.fields.length > 0 && (
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 rounded-lg border border-slate-200 dark:border-slate-800 p-2.5 text-xs">
        {answer.fields.map(([label, value, kind]) => (
          <div key={label} className="contents">
            <dt className="text-slate-500 dark:text-slate-400">{label}</dt>
            <dd className="text-slate-800 dark:text-slate-200 break-words min-w-0">{label === 'Status' && value ? <StatusBadge status={String(value)} size="xs" /> : written(value, kind)}</dd>
          </div>
        ))}
      </dl>
    )}
    {answer.chart && answer.table && answer.table.rows.length > 1 && answer.table.columns.length > 1 && <AnswerChart table={answer.table} chart={answer.chart} />}
    {answer.table && answer.table.rows.length > 0 && <ResultTable table={answer.table} />}
    {isPage(answer.link) && (
      <Link to={answer.link} className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-700 dark:text-cyan-300 hover:underline">
        Open the page <ArrowRight className="w-3 h-3" aria-hidden="true" />
      </Link>
    )}
  </div>
);

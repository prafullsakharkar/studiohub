import { ArrowRight } from 'lucide-react';
import type React from 'react';
import { Fragment } from 'react';
import { Link } from 'react-router-dom';
import type { Answer, AnswerTable, Card, CardState, GuideBlock, Value, ValueKind } from '@/api/assistant/assistant';
import { Button } from '@/shared/components/Button';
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
                <td key={key} className={`px-2.5 py-1.5 text-slate-800 dark:text-slate-200 ${key === 'why' ? 'min-w-56' : 'whitespace-nowrap'} ${isFigure(kind) ? 'text-right tabular-nums' : ''}`}>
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

/** Where a card ended, in the colour of how it ended. */
const ENDED: Record<Exclude<CardState, 'offered'>, string> = {
  done: 'text-emerald-700 dark:text-emerald-300',
  partly: 'text-amber-700 dark:text-amber-300',
  refused: 'text-rose-700 dark:text-rose-300',
  changed: 'text-amber-700 dark:text-amber-300',
  unknown: 'text-amber-700 dark:text-amber-300',
  cancelled: 'text-slate-600 dark:text-slate-400',
  expired: 'text-slate-600 dark:text-slate-400',
};

export interface CardActions {
  /** The id that confirms the card: only on the page that asked, never on a conversation opened again. */
  proposalId?: string;
  /** While Confirm or Cancel is on its way. */
  deciding?: boolean;
  onDecide?: (choice: 'confirm' | 'cancel') => void;
}

/** A change waiting for Confirm: each value as it is and as it would be. Nothing is written until Confirm is pressed. */
const ChangeCard: React.FC<{ card: Card } & CardActions> = ({ card, proposalId, deciding, onDecide }) => {
  const leftOut = card.left_out ?? [];
  const notes = card.state === 'offered' ? (card.notes ?? []) : [];
  const headings = new Map(card.headings ?? []);
  const anyNow = card.rows.some(([, now]) => now !== null && now !== '');
  return (
    <div className="rounded-lg border border-cyan-600/40 dark:border-sky-500/40 p-2.5 space-y-2" role="group" aria-label={card.title}>
      <p className="text-xs font-semibold text-slate-900 dark:text-slate-100">{card.title}</p>
      <div className="max-h-64 overflow-auto custom-scrollbar">
        <table className="w-full text-xs">
          <thead className="sr-only">
            <tr>
              <th scope="col">What</th>
              {anyNow && <th scope="col">Now</th>}
              <th scope="col">After</th>
            </tr>
          </thead>
          <tbody>
            {card.rows.map(([label, now, after], index) => (
              // biome-ignore lint/suspicious/noArrayIndexKey: a card's rows never change, and two steps can name one record
              <Fragment key={index}>
                {headings.has(index) && (
                  <tr>
                    <th scope="rowgroup" colSpan={anyNow ? 3 : 2} className="pt-2 pb-0.5 text-left font-semibold text-slate-900 dark:text-slate-100">
                      {headings.get(index)}
                    </th>
                  </tr>
                )}
                <tr className="align-top">
                  <th scope="row" className="py-0.5 pr-3 text-left font-normal text-slate-500 dark:text-slate-400 whitespace-nowrap">
                    {label}
                  </th>
                  {anyNow && <td className="py-0.5 pr-2 text-slate-500 dark:text-slate-400 line-through decoration-slate-400/60">{written(now, 'text')}</td>}
                  <td className="py-0.5 text-slate-900 dark:text-slate-100 font-medium break-words whitespace-pre-wrap">{written(after, 'text')}</td>
                </tr>
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {leftOut.length > 0 && (
        <div className="text-xs text-amber-800 dark:text-amber-300">
          <p className="font-semibold">Left out</p>
          <ul className="max-h-32 overflow-auto custom-scrollbar">
            {leftOut.map(([code, reason]) => (
              <li key={code} className="break-words">
                {code}: {reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      {notes.length > 0 && (
        <div className="text-xs text-amber-800 dark:text-amber-300">
          <p className="font-semibold">Before you confirm</p>
          <ul className="list-disc pl-4 space-y-0.5">
            {notes.map((note) => (
              <li key={note} className="break-words">
                {note}
              </li>
            ))}
          </ul>
        </div>
      )}
      {card.state === 'offered' && proposalId && onDecide ? (
        <div className="flex items-center gap-2">
          <Button size="xs" variant="primary" disabled={deciding} onClick={() => onDecide('confirm')}>
            Confirm
          </Button>
          <Button size="xs" variant="outline" disabled={deciding} onClick={() => onDecide('cancel')}>
            Cancel
          </Button>
        </div>
      ) : card.state === 'offered' ? (
        <p className="text-xs text-slate-600 dark:text-slate-400">This card can no longer be confirmed. Ask again to make the change.</p>
      ) : (
        <p role="status" className={`text-xs ${ENDED[card.state]}`}>
          {card.result}
        </p>
      )}
    </div>
  );
};

/** A line of the guide: what stands between `**` is a name on screen. Nothing else in it is markup. */
const GuideLine: React.FC<{ line: string }> = ({ line }) => (
  <>
    {line.split('**').map((part, index) =>
      index % 2 === 1 ? (
        // biome-ignore lint/suspicious/noArrayIndexKey: a line's parts never change order
        <strong key={index} className="font-semibold text-slate-900 dark:text-white">
          {part}
        </strong>
      ) : (
        part
      ),
    )}
  </>
);

const Guide: React.FC<{ blocks: GuideBlock[] }> = ({ blocks }) => (
  <div className="space-y-2 text-sm text-slate-700 dark:text-slate-300 break-words">
    {blocks.map(([kind, lines]) => {
      if (kind === 'text') {
        return (
          <p key={lines[0]}>
            <GuideLine line={lines[0]} />
          </p>
        );
      }
      const List = kind === 'steps' ? 'ol' : 'ul';
      return (
        <List key={lines[0]} className={`${kind === 'steps' ? 'list-decimal' : 'list-disc'} pl-5 space-y-1`}>
          {lines.map((line) => (
            <li key={line}>
              <GuideLine line={line} />
            </li>
          ))}
        </List>
      );
    })}
  </div>
);

/** One answer: its sentence, then a record's fields or the table behind the figure. Text is shown as text, never as markup. */
export const AnswerView: React.FC<{ answer: Answer } & CardActions> = ({ answer, ...actions }) => (
  <div className="space-y-2">
    <p className={`text-sm text-slate-900 dark:text-slate-100 whitespace-pre-wrap break-words${answer.guide?.length && !answer.guide_title ? ' font-semibold' : ''}`}>{answer.text}</p>
    {answer.guide && answer.guide.length > 0 && !answer.guide_title && <Guide blocks={answer.guide} />}
    {answer.guide && answer.guide.length > 0 && answer.guide_title && (
      <details className="rounded-lg border border-slate-200 dark:border-slate-800 p-2.5">
        <summary className="cursor-pointer text-xs font-semibold text-cyan-700 dark:text-cyan-300">From the guide: {answer.guide_title}</summary>
        <div className="mt-2">
          <Guide blocks={answer.guide} />
        </div>
      </details>
    )}
    {answer.card && <ChangeCard card={answer.card} {...actions} />}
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
    {answer.looked_up && answer.looked_up.length > 0 && (
      <details className="text-xs text-slate-600 dark:text-slate-400">
        <summary className="cursor-pointer font-semibold text-cyan-700 dark:text-cyan-300">How I looked this up</summary>
        <ul className="mt-1 space-y-0.5 break-words">
          {answer.looked_up.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>
      </details>
    )}
    {isPage(answer.link) && (
      <Link to={answer.link} className="inline-flex items-center gap-1 text-xs font-semibold text-cyan-700 dark:text-cyan-300 hover:underline">
        {answer.link_name ? `Open ${answer.link_name}` : 'Open the page'} <ArrowRight className="w-3 h-3" aria-hidden="true" />
      </Link>
    )}
  </div>
);

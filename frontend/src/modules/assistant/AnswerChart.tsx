import type React from 'react';
import { Bar, BarChart, CartesianGrid, LabelList, Line, LineChart, Tooltip, XAxis, YAxis } from 'recharts';
import type { AnswerTable, Chart, Value, ValueKind } from '@/api/assistant/assistant';
import { formatDate, formatNumber } from '@/core/locale/studioLocale';

/** Axis and label text: a text colour, never the bars'. Readable on the panel in both modes. */
const INK = '#64748b';
const NAME_LENGTH = 18;

const label = (value: Value | undefined, kind: ValueKind): string =>
  value === null || value === undefined || value === '' ? '—' : kind === 'date' ? formatDate(String(value), String(value)) : String(value);

const short = (text: string) => (text.length > NAME_LENGTH ? `${text.slice(0, NAME_LENGTH - 1)}…` : text);

interface Point {
  name: string;
  value: number;
}

const Tip: React.FC<{ active?: boolean; payload?: { payload: Point }[]; heading: string }> = ({ active, payload, heading }) => {
  const point = payload?.[0]?.payload;
  if (!active || !point) return null;
  return (
    <div className="rounded-md border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 py-1 text-xs shadow">
      <p className="text-slate-500 dark:text-slate-400">{point.name}</p>
      <p className="font-semibold text-slate-900 dark:text-slate-100 tabular-nums">
        {heading}: {formatNumber(point.value)}
      </p>
    </div>
  );
};

/**
 * The answer's table drawn: its first column names the bars (or the weeks along a line), its second is the figure.
 * One series, so one colour and no legend; the table under it holds every figure.
 */
export const AnswerChart: React.FC<{ table: AnswerTable; chart: Chart }> = ({ table, chart }) => {
  const [[nameKey, nameHeading, nameKind], [valueKey, valueHeading]] = table.columns;
  const points: Point[] = table.rows.map((row) => ({ name: label(row[nameKey], nameKind), value: Number(row[valueKey]) || 0 }));
  const tip = <Tooltip content={<Tip heading={valueHeading} />} cursor={chart === 'line' ? { stroke: INK, strokeWidth: 1 } : { fill: INK, fillOpacity: 0.08 }} />;
  return (
    <figure
      className="rounded-lg border border-slate-200 dark:border-slate-800 p-2 text-cyan-600 dark:text-sky-500"
      aria-label={`${valueHeading} by ${nameHeading.toLowerCase()}, drawn as a chart; the figures are in the table below.`}
      data-chart={chart}
    >
      {chart === 'bar' ? (
        <BarChart data={points} layout="vertical" responsive style={{ width: '100%', height: points.length * 28 + 12 }} margin={{ top: 4, right: 48, bottom: 4, left: 4 }}>
          <XAxis type="number" hide />
          <YAxis type="category" dataKey="name" width="auto" tickFormatter={short} tick={{ fill: INK, fontSize: 11 }} tickLine={false} axisLine={false} interval={0} />
          {tip}
          <Bar dataKey="value" fill="currentColor" maxBarSize={20} radius={[0, 4, 4, 0]} isAnimationActive={false}>
            <LabelList dataKey="value" position="right" formatter={(value: unknown) => formatNumber(Number(value))} fill={INK} fontSize={11} />
          </Bar>
        </BarChart>
      ) : (
        <LineChart data={points} responsive style={{ width: '100%', height: 180 }} margin={{ top: 8, right: 12, bottom: 4, left: 0 }}>
          <CartesianGrid vertical={false} stroke={INK} strokeOpacity={0.2} />
          <XAxis dataKey="name" tick={{ fill: INK, fontSize: 11 }} tickLine={false} minTickGap={24} interval="preserveStartEnd" />
          <YAxis width="auto" tick={{ fill: INK, fontSize: 11 }} tickLine={false} axisLine={false} tickFormatter={(value: number) => formatNumber(value)} />
          {tip}
          <Line
            dataKey="value"
            stroke="currentColor"
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
            dot={points.length <= 12 ? { r: 4, fill: 'currentColor', strokeWidth: 0 } : false}
            activeDot={{ r: 5, fill: 'currentColor', stroke: 'var(--chart-surface, #fff)', strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </LineChart>
      )}
    </figure>
  );
};

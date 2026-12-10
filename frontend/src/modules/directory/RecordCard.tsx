import type React from 'react';

/** One labelled value on a card. */
export type CardField = { label: string; value: React.ReactNode };

/**
 * The card of a list's Card view: the record's title, its other values as label and value, then anything else
 * (`children`) and the controls (`footer`). `DirectoryListPage` and My Work draw the same card.
 */
export const RecordCard: React.FC<{ title: React.ReactNode; fields: CardField[]; leading?: React.ReactNode; footer?: React.ReactNode; children?: React.ReactNode; 'aria-label'?: string }> = ({ title, fields, leading, footer, children, 'aria-label': label }) => (
  <li aria-label={label} className="flex flex-col rounded-xl border border-slate-800 bg-slate-900/50 p-4 hover:border-slate-700">
    <div className="flex items-start gap-2">
      {leading}
      <h3 className="min-w-0 flex-1 truncate text-sm">{title}</h3>
    </div>
    <dl className="mt-3 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1.5 text-xs">
      {fields.map((field) => (
        <div key={field.label} className="contents">
          <dt className="text-slate-500">{field.label}</dt>
          <dd className="min-w-0 break-words text-slate-300">{field.value}</dd>
        </div>
      ))}
    </dl>
    {children}
    {footer && <div className="mt-auto flex flex-wrap items-center justify-end gap-3 border-t border-slate-800 pt-3 text-xs">{footer}</div>}
  </li>
);

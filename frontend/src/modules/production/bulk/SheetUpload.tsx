import { Download, Upload } from 'lucide-react';
import type React from 'react';
import { useRef, useState } from 'react';
import { downloadCsv } from '@/shared/data/exportAll';
import { Button } from '@/shared/components/Button';
import { readSheet, SHEET_TYPES, SheetProblem } from '@/shared/utils/sheet';
import { readFileRows } from './rows';
import type { SheetRow } from './rows';
import type { BulkColumn } from './specs';

/**
 * The rows of a CSV or Excel file, for every Bulk add: chosen here, checked for its columns, and given to the grid. A file
 * that can't be used is answered with what to correct, and the same button takes it again.
 */
export const SheetUpload: React.FC<{
  columns: readonly BulkColumn[];
  onRows: (rows: SheetRow[]) => void;
  /** "Upload file", or "Upload again" beside the errors of the last one. */
  label?: string;
}> = ({ columns, onRows, label = 'Upload file' }) => {
  const input = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState(false);
  const [problems, setProblems] = useState<string[]>([]);
  const [note, setNote] = useState<string | null>(null);

  const take = async (file: File) => {
    setReading(true);
    setProblems([]);
    setNote(null);
    try {
      const { lines, sheet, unread } = await readSheet(file);
      const read = readFileRows(lines, columns);
      if (read.problems.length === 0 && read.rows.length === 0) read.problems.push('The file has a header row and no rows below it.');
      if (read.problems.length > 0) {
        setProblems(read.problems);
        return;
      }
      if (unread.length > 0) setNote(`Only the first sheet, “${sheet}”, was read; not ${unread.map((name) => `“${name}”`).join(', ')}.`);
      onRows(read.rows);
    } catch (error) {
      setProblems([error instanceof SheetProblem ? error.message : 'The file could not be read. Try again.']);
    } finally {
      setReading(false);
    }
  };

  return (
    <div className="space-y-2">
      <Button type="button" size="sm" variant="secondary" disabled={reading} onClick={() => input.current?.click()} leftIcon={<Upload className="w-3.5 h-3.5" aria-hidden="true" />}>
        {reading ? 'Reading…' : label}
      </Button>
      <input
        ref={input}
        type="file"
        accept={SHEET_TYPES}
        aria-label="CSV or Excel file"
        className="sr-only"
        tabIndex={-1}
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = ''; // the same file, corrected, can be chosen again
          if (file) void take(file);
        }}
      />
      {note && (
        <p role="status" className="text-xs text-amber-300">
          {note}
        </p>
      )}
      {problems.length > 0 && (
        <div role="alert" className="text-xs text-rose-300">
          <p>Correct this in the file and upload it again:</p>
          <ul className="list-disc pl-5">
            {problems.map((problem) => (
              <li key={problem}>{problem}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};

const cell = (value: unknown) => {
  const text = String(value ?? '');
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
};

/** The columns and a few example rows as a CSV file, to fill in and upload. */
export const TemplateDownload: React.FC<{ noun: string; columns: readonly BulkColumn[]; rows: readonly SheetRow[] }> = ({ noun, columns, rows }) => (
  <Button
    type="button"
    size="sm"
    variant="ghost"
    leftIcon={<Download className="w-3.5 h-3.5" aria-hidden="true" />}
    onClick={() => downloadCsv(`${noun}-template.csv`, [columns.map((c) => c.header), ...rows.map((row) => columns.map((c) => row[c.header]))].map((line) => line.map(cell).join(',')).join('\r\n'))}
  >
    Download template
  </Button>
);

/** Above the breakdown of an uploaded file with rows that can't be used: correct and upload again, or go on without them. */
export const UploadAgain: React.FC<{ refused: number; total: number; columns: readonly BulkColumn[]; onRows: (rows: SheetRow[]) => void }> = ({ refused, total, columns, onRows }) => (
  <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-950/20 p-3">
    <p role="alert" className="text-xs text-rose-300">
      {refused} of {total} {total === 1 ? 'row' : 'rows'} can’t be used as {refused === 1 ? 'it is' : 'they are'}; the reason stands beside {refused === 1 ? 'it' : 'each'}. Correct {refused === 1 ? 'it' : 'them'} in the file and upload it again
      {refused < total ? `, or go on without ${refused === 1 ? 'it' : 'them'}` : ''}.
    </p>
    <SheetUpload columns={columns} onRows={onRows} label="Upload again" />
  </div>
);

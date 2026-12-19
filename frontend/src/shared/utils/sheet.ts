import { parseLines } from './csv';

/** A line of a spreadsheet: its number as the spreadsheet shows it, so that a problem can be found again, and its cells. */
export interface SheetLine {
  row: number;
  cells: string[];
}

export interface Sheet {
  lines: SheetLine[];
  /** Sheets of the workbook that hold something and were not read; only the first is. */
  unread: string[];
  /** The sheet that was read; empty for a text file. */
  sheet: string;
}

/** Why a file can't be read, in words for the person who chose it. */
export class SheetProblem extends Error {}

/** Largest file read (the backend refuses a body above 2.5 MB). */
export const MAX_SHEET_BYTES = 2 * 1024 * 1024;
export const SHEET_TYPES = '.xlsx,.csv,.tsv,.txt,text/csv,text/tab-separated-values,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

const starts = (bytes: Uint8Array, ...with_: number[]) => with_.every((value, index) => bytes[index] === value);

/** Text as Excel saves it: "CSV UTF-8", "Unicode text" (UTF-16), or plain "CSV" in the Windows alphabet. */
function decode(bytes: Uint8Array): string {
  if (starts(bytes, 0xff, 0xfe)) return new TextDecoder('utf-16le').decode(bytes);
  if (starts(bytes, 0xfe, 0xff)) return new TextDecoder('utf-16be').decode(bytes);
  try {
    return new TextDecoder('utf-8', { fatal: true }).decode(bytes);
  } catch {
    return new TextDecoder('windows-1252').decode(bytes);
  }
}

/** The lines of a CSV, TSV or Excel (.xlsx) file, told apart by what is in it. Rejects with a `SheetProblem`. */
export async function readSheet(file: File): Promise<Sheet> {
  if (file.size > MAX_SHEET_BYTES) throw new SheetProblem(`The file is larger than ${MAX_SHEET_BYTES / 1024 / 1024} MB. Split it into several files.`);
  const bytes = new Uint8Array(await file.arrayBuffer());
  let sheet: Sheet;
  if (starts(bytes, 0x50, 0x4b, 0x03, 0x04)) {
    // Loaded only when needed: most files are CSV.
    sheet = await (await import('./xlsx')).readXlsx(bytes);
  } else if (starts(bytes, 0xd0, 0xcf, 0x11, 0xe0)) {
    throw new SheetProblem('This is an old Excel file (.xls) or one with a password. Save it as .xlsx or CSV without a password, and upload that.');
  } else {
    const text = decode(bytes);
    if (text.includes('\0')) throw new SheetProblem('This is not a spreadsheet. Upload a CSV or Excel (.xlsx) file.');
    sheet = { lines: parseLines(text), sheet: '', unread: [] };
  }
  if (sheet.lines.length === 0) throw new SheetProblem('The file is empty.');
  return sheet;
}

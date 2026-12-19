/**
 * Delimited text as a spreadsheet writes it (RFC 4180): fields may be quoted, a quote inside a quoted field is doubled,
 * and a quoted field may hold the delimiter or a line break. Rows end with LF or CRLF. Rows with no text at all are
 * dropped; every field is returned as it was written, apart from the quotes.
 */
export type Delimiter = ',' | '\t' | ';';

/**
 * Tab when the first line has one outside quotes (a paste from a spreadsheet); a semicolon when it has those and no comma,
 * as Excel saves CSV where the comma is the decimal sign; else comma.
 */
export function detectDelimiter(text: string): Delimiter {
  let quoted = false;
  let comma = false;
  let semicolon = false;
  for (const char of text) {
    if (char === '"') quoted = !quoted;
    else if (!quoted && (char === '\n' || char === '\r')) break;
    else if (!quoted && char === '\t') return '\t';
    else if (!quoted && char === ',') comma = true;
    else if (!quoted && char === ';') semicolon = true;
  }
  return semicolon && !comma ? ';' : ',';
}

export const parseDelimited = (input: string, delimiter?: Delimiter): string[][] => parseLines(input, delimiter).map((line) => line.cells);

/** The same with each row's number as a spreadsheet shows it: a blank row is dropped, and counted. */
export function parseLines(input: string, delimiter: Delimiter = detectDelimiter(input)): { row: number; cells: string[] }[] {
  const text = input.charCodeAt(0) === 0xfeff ? input.slice(1) : input;
  const rows: { row: number; cells: string[] }[] = [];
  let number = 0;
  let row: string[] = [];
  let field = '';
  let quoted = false;
  let i = 0;
  const endRow = () => {
    row.push(field);
    number += 1;
    if (row.some((value) => value.trim() !== '')) rows.push({ row: number, cells: row });
    row = [];
    field = '';
  };
  while (i < text.length) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') {
        field += '"';
        i += 2;
        continue;
      }
      if (char === '"') quoted = false;
      else field += char;
      i += 1;
      continue;
    }
    if (char === '"' && field.trim() === '') {
      quoted = true;
      field = '';
    } else if (char === delimiter) {
      row.push(field);
      field = '';
    } else if (char === '\r' && text[i + 1] === '\n') {
      endRow();
      i += 1;
    } else if (char === '\n' || char === '\r') {
      endRow();
    } else {
      field += char;
    }
    i += 1;
  }
  if (field !== '' || row.length > 0) endRow();
  return rows;
}

/** A header cell as a key: trimmed, lower case, runs of spaces and dashes as one underscore ("Frame In" → "frame_in"). */
export const headerKey = (header: string): string => header.trim().toLowerCase().replace(/[\s-]+/g, '_');

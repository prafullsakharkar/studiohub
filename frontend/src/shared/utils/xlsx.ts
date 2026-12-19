import { type SheetLine, SheetProblem } from './sheet';

/**
 * The first visible sheet of an Excel workbook (.xlsx, ECMA-376) as lines of text: what a CSV saved from it would hold,
 * with dates as YYYY-MM-DD whatever the cell shows. Only values are read: no formula is worked out, and nothing in the
 * file can run. The browser itself unpacks the file and reads its XML, so no library is needed.
 */

/** Unpacked, a 2 MB file can be far larger; above this it is not a list of records. */
const MOST_UNPACKED = 40 * 1024 * 1024;
const UNREADABLE = 'This Excel file can’t be read. Open it in Excel, save it again as .xlsx or CSV, and upload that.';

type Parts = Map<string, () => Promise<Uint8Array>>;

/** The files inside the .zip that an .xlsx is, by name. */
function partsOf(bytes: Uint8Array): Parts {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  let end = bytes.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end -= 1;
  if (end < 0) throw new SheetProblem(UNREADABLE);
  const parts: Parts = new Map();
  let at = view.getUint32(end + 16, true);
  for (let left = view.getUint16(end + 10, true); left > 0; left -= 1) {
    if (view.getUint32(at, true) !== 0x02014b50) throw new SheetProblem(UNREADABLE);
    const method = view.getUint16(at + 10, true);
    const size = view.getUint32(at + 20, true);
    const nameLength = view.getUint16(at + 28, true);
    const local = view.getUint32(at + 42, true);
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength));
    parts.set(name.replace(/^\//, '').toLowerCase(), async () => {
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
      const packed = bytes.subarray(start, start + size);
      return method === 0 ? packed : unpack(packed);
    });
    at += 46 + nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }
  return parts;
}

async function unpack(packed: Uint8Array): Promise<Uint8Array> {
  const stream = new DecompressionStream('deflate-raw');
  const writer = stream.writable.getWriter();
  // Its failure is the reader's too, and is handled there.
  writer.write(packed as BufferSource).then(() => writer.close()).catch(() => undefined);
  const reader = stream.readable.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.length;
    if (size > MOST_UNPACKED) {
      void reader.cancel().catch(() => undefined);
      throw new SheetProblem('This Excel file holds too much to read here. Keep only the rows and columns you need, and upload it again.');
    }
    chunks.push(value);
  }
  const whole = new Uint8Array(size);
  let at = 0;
  for (const chunk of chunks) {
    whole.set(chunk, at);
    at += chunk.length;
  }
  return whole;
}

async function xmlOf(parts: Parts, name: string): Promise<Document | null> {
  const part = parts.get(name.toLowerCase());
  if (!part) return null;
  const document = new DOMParser().parseFromString(new TextDecoder().decode(await part()), 'application/xml');
  if (document.getElementsByTagName('parsererror').length > 0) throw new SheetProblem(UNREADABLE);
  return document;
}

const all = (root: Document | Element, name: string): Element[] => Array.from(root.getElementsByTagNameNS('*', name));
/** The text of a cell's or a shared string's runs, without its reading aid (`rPh`, written above Japanese text). */
const runs = (root: Element): string =>
  all(root, 't')
    .filter((t) => (t.parentNode as Element).localName !== 'rPh')
    .map((t) => t.textContent ?? '')
    .join('');

/** The cell styles that show a number as a date: Excel's own (18.8.30), or a pattern with a year, month or day in it. */
function dateStyles(styles: Document | null): boolean[] {
  if (!styles) return [];
  const own = new Map(all(styles, 'numFmt').map((f) => [f.getAttribute('numFmtId'), f.getAttribute('formatCode') ?? '']));
  const formats = all(styles, 'cellXfs')[0];
  return formats
    ? all(formats, 'xf').map((xf) => {
        const id = xf.getAttribute('numFmtId') ?? '0';
        const pattern = own.get(id);
        if (pattern !== undefined) return /[ymd]/i.test(pattern.replace(/"[^"]*"|\\.|\[[^\]]*\]|_./g, ''));
        const n = Number(id);
        return (n >= 14 && n <= 17) || n === 22 || (n >= 27 && n <= 36) || (n >= 50 && n <= 58);
      })
    : [];
}

/** Excel counts days from 1900 (with a 29 February 1900 that never was) or, in old Mac files, from 1904. */
function dayOf(serial: number, from1904: boolean): string {
  const days = from1904 ? serial + 1462 : serial < 60 ? serial + 1 : serial;
  const at = new Date(Date.UTC(1899, 11, 30) + Math.round(days * 86_400) * 1000).toISOString();
  return at.endsWith('T00:00:00.000Z') ? at.slice(0, 10) : at.slice(0, 16).replace('T', ' ');
}

const columnOf = (reference: string | null): number | null => {
  const letters = /^[A-Z]+/.exec(reference ?? '')?.[0];
  return letters ? [...letters].reduce((n, letter) => n * 26 + letter.charCodeAt(0) - 64, 0) - 1 : null;
};

function textOf(cell: Element, strings: string[], isDate: boolean[], from1904: boolean): string {
  const type = cell.getAttribute('t') ?? 'n';
  if (type === 'inlineStr') return runs(cell);
  const value = all(cell, 'v')[0]?.textContent ?? '';
  if (value === '') {
    // A formula whose result was never stored is shown as one: an empty cell would mean "not given".
    const formula = all(cell, 'f')[0]?.textContent;
    return formula ? `=${formula}` : '';
  }
  if (type === 's') return strings[Number(value)] ?? '';
  if (type === 'b') return value === '1' ? 'TRUE' : 'FALSE';
  if (type === 'd') return value.replace(/T00:00(:00(\.0+)?)?Z?$/, '');
  if (type !== 'n') return value;
  const number = Number(value);
  if (!Number.isFinite(number)) return value;
  if (isDate[Number(cell.getAttribute('s') ?? 0)] && number >= 1) return dayOf(number, from1904);
  return String(Number(number.toPrecision(15))); // 0.1 + 0.2 is kept as 0.30000000000000004
}

export async function readXlsx(bytes: Uint8Array): Promise<{ lines: SheetLine[]; sheet: string; unread: string[] }> {
  try {
    const parts = partsOf(bytes);
    const book = await xmlOf(parts, 'xl/workbook.xml');
    const links = await xmlOf(parts, 'xl/_rels/workbook.xml.rels');
    if (!book || !links) throw new SheetProblem(UNREADABLE);
    const targets = new Map(all(links, 'Relationship').map((one) => [one.getAttribute('Id'), one.getAttribute('Target') ?? '']));
    const strings = all((await xmlOf(parts, 'xl/sharedStrings.xml')) ?? book, 'si').map(runs);
    const isDate = dateStyles(await xmlOf(parts, 'xl/styles.xml'));
    const from1904 = /^(1|true)$/.test(all(book, 'workbookPr')[0]?.getAttribute('date1904') ?? '');

    let read: { lines: SheetLine[]; sheet: string } | null = null;
    const unread: string[] = [];
    for (const one of all(book, 'sheet')) {
      if (/hidden/i.test(one.getAttribute('state') ?? '')) continue;
      const link = Array.from(one.attributes).find((a) => a.localName === 'id' && a.name !== 'sheetId');
      const target = targets.get(link?.value ?? '') ?? '';
      const page = await xmlOf(parts, target.startsWith('/') ? target.slice(1) : `xl/${target}`);
      if (!page) continue;
      const lines = linesOf(page, (cell) => textOf(cell, strings, isDate, from1904));
      const name = one.getAttribute('name') ?? '';
      if (lines.length === 0) continue;
      if (read) unread.push(name);
      else read = { lines, sheet: name };
    }
    return { lines: [], sheet: '', ...read, unread };
  } catch (error) {
    if (error instanceof SheetProblem) throw error;
    throw new SheetProblem(UNREADABLE);
  }
}

function linesOf(page: Document, text: (cell: Element) => string): SheetLine[] {
  const lines: SheetLine[] = [];
  let row = 0;
  for (const line of all(page, 'row')) {
    row = Number(line.getAttribute('r')) || row + 1;
    const cells: string[] = [];
    let at = 0;
    for (const cell of all(line, 'c')) {
      at = columnOf(cell.getAttribute('r')) ?? at;
      const value = text(cell).trim();
      if (value) {
        while (cells.length < at) cells.push('');
        cells[at] = value;
      }
      at += 1;
    }
    if (cells.length > 0) lines.push({ row, cells });
  }
  return lines;
}

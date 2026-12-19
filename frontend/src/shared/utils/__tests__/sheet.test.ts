import fs from 'node:fs';
import { describe, expect, it } from 'vitest';
import { MAX_SHEET_BYTES, readSheet, SheetProblem } from '../sheet';

/** The .xlsx files were made with openpyxl: a hidden sheet, an empty one, a date cell in another format, a formula. */
const excel = (name: string) => new File([new Uint8Array(fs.readFileSync(`src/test/files/${name}`))], name);
const file = (...bytes: (string | number[])[]) => new File(bytes.map((part) => (typeof part === 'string' ? part : new Uint8Array(part))), 'rows.csv');

describe('readSheet: Excel', () => {
  it('reads the first visible sheet that holds something, and names the ones it did not read', async () => {
    expect(await readSheet(excel('tasks.xlsx'))).toEqual({
      sheet: 'Tasks',
      unread: ['Other'],
      lines: [
        { row: 1, cells: ['code', 'title', 'due_date', 'estimated_hours', 'done', 'note'] },
        // A date is written as StudioHub takes it, whatever format the cell shows; a formula with no stored result is shown.
        { row: 2, cells: ['SH010_COMP', 'Comp & grade “v2”', '2027-01-05', '7.5', 'TRUE', '=1+1'] },
        // Row 3 is blank, and counted. "days" in a number's format makes it no date.
        { row: 4, cells: ['SH020_COMP', '', '2027-01-06 14:30', '1001', 'FALSE', '0.3'] },
      ],
    });
  });

  it('counts the days of an old Mac workbook from 1904', async () => {
    expect((await readSheet(excel('mac1904.xlsx'))).lines[1].cells).toEqual(['A1', '2027-01-05']);
  });

  it('says what to do with an old .xls, a broken file and one that is no spreadsheet', async () => {
    await expect(readSheet(file([0xd0, 0xcf, 0x11, 0xe0, 0xa1]))).rejects.toThrow(/old Excel file \(\.xls\) or one with a password/);
    await expect(readSheet(file([0x50, 0x4b, 0x03, 0x04, 1, 2, 3]))).rejects.toThrow(/can’t be read/);
    const whole = fs.readFileSync('src/test/files/tasks.xlsx');
    whole.fill(0xff, 60, whole.length - 1000); // its list of contents is whole, the contents are not
    await expect(readSheet(new File([new Uint8Array(whole)], 'x.xlsx'))).rejects.toBeInstanceOf(SheetProblem);
    await expect(readSheet(file([0x89, 0x50, 0x4e, 0x47, 0, 0, 0]))).rejects.toThrow(/not a spreadsheet/);
  });
});

describe('readSheet: text', () => {
  it('keeps the number of each row as the spreadsheet shows it', async () => {
    expect((await readSheet(file('code,name\r\n\r\nSQ010,"two\nlines"\r\nSQ020,x\r\n'))).lines).toEqual([
      { row: 1, cells: ['code', 'name'] },
      { row: 3, cells: ['SQ010', 'two\nlines'] },
      { row: 4, cells: ['SQ020', 'x'] },
    ]);
  });

  it('reads the semicolons, the Windows letters and the UTF-16 that Excel saves', async () => {
    expect((await readSheet(file('code;name\nSQ010;Chase, night\n'))).lines[1].cells).toEqual(['SQ010', 'Chase, night']);
    expect((await readSheet(file('code,name\nSQ010,Caf', [0xe9]))).lines[1].cells).toEqual(['SQ010', 'Café']);
    const wide = [...'code\tname\nSQ010\tCafé'].flatMap((c) => [c.charCodeAt(0), 0]);
    expect((await readSheet(file([0xff, 0xfe, ...wide]))).lines[1].cells).toEqual(['SQ010', 'Café']);
  });

  it('refuses an empty file and one that is too large', async () => {
    await expect(readSheet(file(' \n\n'))).rejects.toThrow('The file is empty.');
    await expect(readSheet(new File([new Uint8Array(MAX_SHEET_BYTES + 1)], 'big.csv'))).rejects.toThrow(/larger than 2 MB/);
  });
});

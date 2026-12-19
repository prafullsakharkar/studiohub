import { spawn } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import type { Page } from '@playwright/test';
import { freshTotp } from '../../src/test/live/liveBackend';
import { chooseToolbarProject, expect, live, open, signIn, test, watch } from './fixtures';

/**
 * A spreadsheet in the assistant's chat, through the browser, the real assistant service (started here, on a local port)
 * and the real backend: an Excel file with a wrong row, the corrected file, Confirm, and what StudioHub then holds.
 * No model runs: a file needs none. Screenshots go to test-results/assistant-file-smoke.
 */
const SHOTS = 'test-results/assistant-file-smoke';
const CODE = 'SMKAF';
const PORT = 3911;

const api = async (token: string | null, method: string, route: string, body?: unknown) => {
  const res = await fetch(`${live.url}${route}`, {
    method,
    headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return { status: res.status, body: JSON.parse((await res.text()) || 'null') };
};
const snap = async (page: Page, name: string) => {
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: `${SHOTS}/${name}.png` });
};

test.use({ actionTimeout: 30_000 });

test('a spreadsheet in the chat: errors to correct, the corrected file, Confirm', async ({ page, context }) => {
  test.setTimeout(300_000);
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'assistant-'));
  const service = spawn('.venv/bin/uvicorn', ['studiohub_assistant.app:create_app', '--factory', '--host', '127.0.0.1', '--port', String(PORT)], {
    cwd: path.resolve('../assistant'),
    env: { PATH: process.env.PATH, ASSISTANT_API_URL: live.url.replace('localhost', '127.0.0.1'), ASSISTANT_DATA_FILE: path.join(home, 'chats.sqlite3'), ASSISTANT_PEOPLE: 'everyone', ASSISTANT_WARM_UP: 'false' },
    stdio: 'inherit',
  });
  try {
    await expect.poll(() => fetch(`http://127.0.0.1:${PORT}/assistant/v1/health/live`).then((r) => r.status).catch(() => 0), { timeout: 30_000 }).toBe(200);
    await context.route((url) => url.pathname.startsWith('/assistant/v1/'), async (route) => {
      await route.fulfill({ response: await route.fetch({ url: `http://127.0.0.1:${PORT}${new URL(route.request().url()).pathname}`, timeout: 60_000 }) });
    });
    const seen = watch(page);
    const first = await api(null, 'POST', '/api/v1/auth/login/', { email: live.users.manager.email, password: live.users.manager.password });
    const login = await api(null, 'POST', '/api/v1/auth/mfa/challenge/', { challenge: first.body.challenge, code: await freshTotp(live.manager.secret) });
    const admin: string = login.body.tokens.access;
    const project = await api(admin, 'POST', '/api/v1/projects/', { code: CODE, name: 'Smoke Chat File', workflow_type: 'standard' });
    expect(project.status, JSON.stringify(project.body)).toBe(201);
    const pid: string = project.body.id;
    const sequence = await api(admin, 'POST', '/api/v1/sequences/', { project: pid, code: `${CODE}_SQ0010`, name: 'Opening' });
    expect(sequence.status, JSON.stringify(sequence.body)).toBe(201);
    const shot = await api(admin, 'POST', '/api/v1/shots/', { project: pid, code: `${CODE}_SH010`, name: 'Old name', sequence_id: sequence.body.id });
    expect(shot.status, JSON.stringify(shot.body)).toBe(201);

    await signIn(page, 'manager');
    await page.getByRole('button', { name: 'Maybe later' }).click({ timeout: 10_000 }).catch(() => undefined);
    await open(page, '/shots', 'journey');
    await chooseToolbarProject(page, CODE);
    await page.getByRole('button', { name: 'Assistant', exact: true }).click();
    const panel = page.getByRole('region', { name: 'Assistant' });
    await snap(page, '01-empty');

    // The fixture: SH010 exists, SH0300 is new, SH0400 (row 4) has a status that is none.
    await panel.getByLabel('CSV or Excel file', { exact: true }).setInputFiles('src/test/files/shots.xlsx');
    await expect(panel.getByText('shots.xlsx')).toBeVisible();
    await panel.getByLabel('Your question').fill('create or update these shots');
    await snap(page, '02-attached');
    await panel.getByRole('button', { name: 'Send' }).click();
    await expect(panel.getByText(/^1 of the 3 rows in shots.xlsx needs correcting, so I prepared nothing/)).toBeVisible({ timeout: 60_000 });
    await expect(panel.getByText(/“Nearly done” is not one of/)).toBeVisible();
    await snap(page, '03-to-correct');

    const corrected = 'code,name,sequence,frame_in,frame_out,status\nSH010,"Opening, re-cut",,1001,1080,In Progress\nSH0300,Rooftop,SQ0010,1001,1001,\nSH0400,Alley,SQ0010,1001,1100,In Progress\n';
    await panel.getByLabel('CSV or Excel file', { exact: true }).setInputFiles({ name: 'shots.csv', mimeType: 'text/csv', buffer: Buffer.from(corrected) });
    await panel.getByLabel('Your question').fill('create or update these shots');
    await panel.getByRole('button', { name: 'Send' }).click();
    await expect(panel.getByText('Shall I create 2 shots and change 1 from shots.csv?')).toBeVisible({ timeout: 60_000 });
    await snap(page, '04-card');
    await panel.getByRole('button', { name: 'Confirm' }).click();
    await expect(panel.getByText('Created 2 shots. Changed 1 shot.')).toBeVisible({ timeout: 60_000 });
    // The list beside the chat shows them without a reload.
    await expect(page.getByRole('main').getByText(`${CODE}_SH0400`).first()).toBeVisible();
    await snap(page, '05-done');

    const rows = (await api(admin, 'GET', `/api/v1/shots/?project_id=${pid}&ordering=code&page_size=100`)).body.results;
    expect(rows).toMatchObject([
      { code: `${CODE}_SH010`, name: 'Opening, re-cut', status: 'In Progress', frame_out: 1080, sequence_code: `${CODE}_SQ0010` },
      { code: `${CODE}_SH0300`, name: 'Rooftop', frame_in: 1001, frame_out: 1001 },
      { code: `${CODE}_SH0400`, name: 'Alley', status: 'In Progress' },
    ]);
    expect(seen.serverErrors, seen.serverErrors.join('\n')).toEqual([]);
    expect(seen.pageErrors, seen.pageErrors.join('\n')).toEqual([]);
  } finally {
    service.kill();
    fs.rmSync(home, { recursive: true, force: true });
  }
});

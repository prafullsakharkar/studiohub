import type { Page } from '@playwright/test';
import { chooseToolbarProject, expect, live, proxyToBackend, signIn, test, watch } from './fixtures';

/**
 * Dailies through the browser, against the real backend with review movies on
 * (`SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "Dailies"`): the artist submits, the supervisor sends it
 * back with a note, the artist reads the note and submits again, the supervisor approves.
 * Screenshots in frontend/test-results/dailies-smoke.
 */
const SHOTS = 'test-results/dailies-smoke';
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');

test('Dailies: submit, retake with a note, submit again, approve', async ({ browser }) => {
  const api = async (token: string | null, method: string, path: string, body?: unknown) => {
    const res = await fetch(`${live.url}${path}`, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
    const text = await res.text();
    expect(res.status, `${method} ${path}: ${text.slice(0, 300)}`).toBeLessThan(300);
    return text ? JSON.parse(text) : null;
  };
  const login = async (role: 'producer' | 'supervisor' | 'artist') => {
    const { email, password } = live.users[role];
    const token: string = (await api(null, 'POST', '/api/v1/auth/login/', { email, password })).tokens.access;
    return { token, id: (await api(token, 'GET', '/api/v1/auth/me/')).id as string };
  };
  const [producer, supervisor, artist] = [await login('producer'), await login('supervisor'), await login('artist')];
  const project = (await api(producer.token, 'POST', '/api/v1/projects/', { code: 'SMKDAY', name: 'Smoke Dailies', workflow_type: 'standard' })).id;
  try {
    for (const [user, role] of [[supervisor, 'Supervisor'], [artist, 'Artist']] as const) await api(producer.token, 'POST', `/api/organizations/projects/${project}/members/`, { user_id: user.id, role });
    const task = (await api(producer.token, 'POST', '/api/v1/tasks/', { project, code: 'SMKDAY_ANIM', title: 'Animation', entity_type: 'General', assignee: artist.id, reviewer: supervisor.id, status: 'In Progress' })).id;
    const open = async (): Promise<Page> => {
      const context = await browser.newContext();
      await proxyToBackend(context);
      return context.newPage();
    };
    const [desk, room] = [await open(), await open()];
    const seen = [watch(desk), watch(room)];
    await signIn(desk, 'artist');
    await signIn(room, 'supervisor');
    // My Work and Dailies show the toolbar's project only; the choice is kept in each browser
    for (const page of [desk, room]) await chooseToolbarProject(page, 'SMKDAY');

    const submit = async (note: string) => {
      await desk.goto('/my-work');
      await desk.getByRole('button', { name: 'Submit SMKDAY_ANIM for review' }).click();
      const dialog = desk.getByRole('dialog');
      await dialog.getByLabel('Movie or image').setInputFiles({ name: 'landing.png', mimeType: 'image/png', buffer: PNG });
      await dialog.getByLabel('Note').fill(note);
      await dialog.getByRole('button', { name: 'Submit for review' }).click();
      await expect(dialog).toBeHidden();
      await expect.poll(async () => (await api(supervisor.token, 'GET', `/api/v1/versions/?task_id=${task}&ordering=-created_at`)).results[0].review_media?.status, { timeout: 60_000 }).toBe('ready');
    };
    const decision = room.getByRole('region', { name: /^Decide on SMKDAY/ });

    await submit('Softer landing');
    await room.goto('/dailies');
    await expect(room.getByText('Softer landing')).toBeVisible();
    await expect(decision).toBeVisible();
    await room.keyboard.press('r');
    await room.keyboard.type('More weight on impact');
    await room.screenshot({ path: `${SHOTS}/retake.png` });
    await room.keyboard.press('Control+Enter');
    await expect(room.getByText('All decided.')).toBeVisible();
    await room.screenshot({ path: `${SHOTS}/decided.png` });

    await desk.goto('/my-work');
    const fix = desk.getByRole('region', { name: 'Fix first' });
    await expect(fix.getByText(/More weight on impact/)).toHaveCount(1);
    await desk.screenshot({ path: `${SHOTS}/fix-first.png` });

    await submit('Heavier');
    await room.getByRole('button', { name: 'Look for new versions' }).click();
    await expect(room.getByText('Heavier')).toBeVisible();
    await expect(room.getByRole('region', { name: 'Open notes' }).getByText(/More weight on impact/)).toHaveCount(1);
    await room.screenshot({ path: `${SHOTS}/second-round.png` });
    await decision.getByRole('button', { name: /Approve/ }).click();
    await expect(room.getByText('All decided.')).toBeVisible();
    expect((await api(supervisor.token, 'GET', `/api/v1/tasks/${task}/`)).status).toBe('Approved');
    const versions = (await api(supervisor.token, 'GET', `/api/v1/versions/?task_id=${task}&ordering=created_at`)).results as Array<{ status: string }>;
    expect(versions.map((v) => v.status)).toEqual(['Retake', 'Approved']);

    for (const one of seen) {
      expect(one.serverErrors, 'no server error while doing this').toEqual([]);
      expect(one.pageErrors, 'no uncaught exception while doing this').toEqual([]);
      expect(one.forbidden, 'nothing either may not ask for').toEqual([]);
    }
  } finally {
    await api(producer.token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

import { chooseToolbarProject, expect, live, signIn, test, watch } from './fixtures';

/**
 * My Work and Submit for review through the browser, against the real backend with review movies on
 * (`SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "My Work"`): the artist starts on My Work, submits an
 * image from a task, the supervisor finds it and sends it back through the API, and the artist reads why.
 * Screenshots in frontend/test-results/my-work-smoke.
 */
const SHOTS = 'test-results/my-work-smoke';
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');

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

test('My Work: an artist submits, a supervisor sends it back, the artist reads why', async ({ page }) => {
  const seen = watch(page);
  const [producer, supervisor, artist] = [await login('producer'), await login('supervisor'), await login('artist')];
  const project = (await api(producer.token, 'POST', '/api/v1/projects/', { code: 'SMKMYW', name: 'Smoke My Work', workflow_type: 'standard' })).id;
  try {
    for (const [user, role] of [[supervisor, 'Supervisor'], [artist, 'Artist']] as const) await api(producer.token, 'POST', `/api/organizations/projects/${project}/members/`, { user_id: user.id, role });
    const task = (code: string, title: string, status: string, due_date: string | null = null) =>
      api(producer.token, 'POST', '/api/v1/tasks/', { project, code, title, entity_type: 'General', assignee: artist.id, reviewer: supervisor.id, status, due_date });
    const { id } = await task('SMKMYW_ANIM', 'Animation', 'In Progress', '2026-12-18');
    await task('SMKMYW_LAYOUT', 'Layout', 'Not Started');

    await signIn(page, 'artist');
    await page.waitForURL(/\/my-work$/);
    // My Work shows the toolbar's project only
    await chooseToolbarProject(page, 'SMKMYW');
    const section = (name: string) => page.getByRole('region', { name }).getByRole('listitem', { name: 'SMKMYW_ANIM' });
    await expect(section('Working on')).toBeVisible();
    await section('Working on').getByRole('button', { name: 'Submit SMKMYW_ANIM for review' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel('Movie or image').setInputFiles({ name: 'landing.png', mimeType: 'image/png', buffer: PNG });
    await dialog.getByLabel('Note').fill('Softer landing');
    await page.screenshot({ path: `${SHOTS}/submit-dialog.png` });
    await dialog.getByRole('button', { name: 'Submit for review' }).click();
    await expect(dialog).toBeHidden();
    await expect(section('Waiting for review')).toBeVisible();
    await expect(section('Waiting for review').getByRole('link', { name: 'v001' })).toBeVisible(); // the version has loaded
    await expect(section('Waiting for review').getByText(/making the review copy/)).toBeHidden({ timeout: 60_000 });
    await page.screenshot({ path: `${SHOTS}/waiting.png` });

    const queue = (await api(supervisor.token, 'GET', `/api/v1/versions/?to_review=mine&project=${project}`)).results as Array<{ id: string; notes: string; artist_id: string; review_media: { status: string } | null }>;
    expect(queue.map((v) => [v.notes, v.artist_id, v.review_media?.status])).toEqual([['Softer landing', artist.id, 'ready']]);
    await api(supervisor.token, 'POST', `/api/organizations/projects/${project}/notes/`, { subject: 'Landing', body: 'More weight on impact', task_id: id });
    // Only the version: its task stays in Pending Review.
    await api(supervisor.token, 'PATCH', `/api/v1/versions/${queue[0].id}/`, { status: 'Retake' });
    await page.reload();
    await expect(section('Fix first').getByText('Landing: More weight on impact')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/fix-first.png` });

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
    expect(seen.forbidden, 'nothing the artist may not ask for').toEqual([]);
  } finally {
    await api(producer.token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

/**
 * Starting the timer starts the task, and Submit for review logs the timer's time
 * (`SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "My Work"`). Screenshots in frontend/test-results/my-work-smoke.
 */
test('My Work: the timer starts the task, and the submit logs its time', async ({ page }) => {
  const seen = watch(page);
  const [producer, supervisor, artist] = [await login('producer'), await login('supervisor'), await login('artist')];
  const project = (await api(producer.token, 'POST', '/api/v1/projects/', { code: 'SMKTIM', name: 'Smoke Timer', workflow_type: 'standard' })).id;
  try {
    for (const [user, role] of [[supervisor, 'Supervisor'], [artist, 'Artist']] as const) await api(producer.token, 'POST', `/api/organizations/projects/${project}/members/`, { user_id: user.id, role });
    const { id } = await api(producer.token, 'POST', '/api/v1/tasks/', { project, code: 'SMKTIM_LAYOUT', title: 'Layout', entity_type: 'General', assignee: artist.id, reviewer: supervisor.id, status: 'Not Started' });

    await signIn(page, 'artist');
    await page.waitForURL(/\/my-work$/);
    await chooseToolbarProject(page, 'SMKTIM');
    const section = (name: string) => page.getByRole('region', { name }).getByRole('listitem', { name: 'SMKTIM_LAYOUT' });
    await section('Up next').getByRole('button', { name: 'Start timer on SMKTIM_LAYOUT' }).click();
    await expect(section('Working on')).toBeVisible();
    await expect(section('Working on').getByText(/Timer running/)).toBeVisible();
    expect((await api(artist.token, 'GET', `/api/v1/tasks/${id}/`)).status).toBe('In Progress');
    await page.screenshot({ path: `${SHOTS}/timer-started.png` });

    await section('Working on').getByRole('button', { name: 'Submit SMKTIM_LAYOUT for review' }).click();
    const dialog = page.getByRole('dialog');
    await expect(dialog.getByRole('checkbox', { name: /Log the timer's time and stop it/ })).toBeChecked();
    await dialog.getByLabel('Hours').fill('1.5');
    await dialog.getByLabel('Movie or image').setInputFiles({ name: 'layout.png', mimeType: 'image/png', buffer: PNG });
    await dialog.getByLabel('Note').fill('Camera locked');
    await page.screenshot({ path: `${SHOTS}/submit-with-time.png` });
    await dialog.getByRole('button', { name: 'Submit for review' }).click();
    await expect(dialog).toBeHidden();
    await expect(section('Waiting for review')).toBeVisible();
    await expect(page.getByRole('timer')).toBeHidden(); // the banner left with the stopwatch

    const logs = (await api(artist.token, 'GET', `/api/v1/timelogs/?project_id=${project}`)).results as Array<{ task_id: string; duration_hours: number; notes: string; status: string }>;
    expect(logs.map((l) => [l.task_id, Number(l.duration_hours), l.notes, l.status])).toEqual([[id, 1.5, 'Camera locked', 'Submitted']]);
    await page.screenshot({ path: `${SHOTS}/waiting-with-time.png` });

    // Search and the views, against the real server: a second task to tell apart.
    // on a shot with a plate, for What you need (A3)
    const sequence = (await api(producer.token, 'POST', '/api/v1/sequences/', { project, code: 'SMKTIM_SQ010', name: 'Opening' })).id;
    const shot = (await api(producer.token, 'POST', '/api/v1/shots/', { project, sequence_id: sequence, code: 'SMKTIM_SH0010', name: 'Hero', frame_in: 1001, frame_out: 1048, handle_frames: 4 })).id;
    await api(producer.token, 'POST', '/api/v1/media/', { project, entity_type: 'Shot', entity_id: shot, category: 'Plate', media_type: 'image_sequence', file_format: 'exr', source_url: 'https://example.test/plates/smktim_sh0010.exr' });
    await api(producer.token, 'POST', '/api/v1/tasks/', { project, code: 'SMKTIM_LIGHT', title: 'Lighting', entity_type: 'Shot', entity_id: shot, assignee: artist.id, reviewer: supervisor.id, status: 'Not Started' });
    await page.reload();
    await expect(page.getByRole('region', { name: 'Up next' }).getByRole('listitem', { name: 'SMKTIM_LIGHT' })).toBeVisible();
    await page.getByLabel('Search my tasks').fill('lighting');
    await expect(page.getByRole('listitem', { name: 'SMKTIM_LIGHT' })).toBeVisible();
    await expect(page.getByRole('listitem', { name: 'SMKTIM_LAYOUT' })).toBeHidden();
    await page.getByLabel('Search my tasks').fill('no-such-task');
    await expect(page.getByText('No tasks match')).toBeVisible();
    await page.getByLabel('Search my tasks').fill('');
    await expect(page.getByRole('region', { name: 'Up next' }).getByRole('listitem', { name: 'SMKTIM_LIGHT' })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/my-work-cards.png` });
    await page.getByRole('button', { name: 'Table view' }).click();
    // sorting by a header asks the server, as on the Tasks table
    const sorted = page.waitForResponse((r) => r.url().includes('/api/v1/tasks/') && r.url().includes('ordering=code') && r.ok());
    await page.getByRole('table', { name: 'Up next' }).getByRole('button', { name: 'Task' }).click();
    await sorted;
    await expect(page.getByRole('table', { name: 'Up next' }).getByRole('columnheader', { name: /^Task/ })).toHaveAttribute('aria-sort', 'ascending');
    await expect(page.getByRole('table', { name: 'Up next' }).getByRole('link', { name: 'SMKTIM_LIGHT · Lighting' })).toBeVisible();
    await expect(page.getByRole('table', { name: 'Waiting for review' }).getByRole('link', { name: 'SMKTIM_LAYOUT · Layout' })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/my-work-table.png` });
    await page.getByRole('button', { name: 'Board view' }).click();
    // the board's lanes are My Work's sections: nothing to approve or send back here
    await expect(page.getByRole('region', { name: 'Up next' }).getByRole('article', { name: 'SMKTIM_LIGHT' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Waiting for review' }).getByRole('article', { name: 'SMKTIM_LAYOUT' })).toBeVisible();
    await expect(page.getByRole('region', { name: 'Approved' })).toHaveCount(0);
    // a card moves by its arrow, and lands in the next section
    await page.getByRole('button', { name: 'Move SMKTIM_LIGHT to In Progress' }).click();
    await expect(page.getByRole('region', { name: 'Working on' }).getByRole('article', { name: 'SMKTIM_LIGHT' })).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/my-work-board.png` });

    // What you need: from My Work to the task page, with the shot's frames and its plate from the server
    await page.getByRole('button', { name: 'Card view' }).click();
    await page.getByRole('link', { name: 'What you need for SMKTIM_LIGHT' }).click();
    await expect(page.getByRole('tab', { name: 'What you need' })).toHaveAttribute('aria-selected', 'true');
    await expect(page.getByRole('region', { name: 'The shot' }).getByText('1001–1048')).toBeVisible();
    await expect(page.getByRole('region', { name: 'Plates and references' }).getByRole('listitem', { name: 'smktim_sh0010.exr' })).toBeVisible();
    await expect(page.getByText('Nothing approved on this shot yet.')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/what-you-need.png` });

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
    expect(seen.forbidden, 'nothing the artist may not ask for').toEqual([]);
  } finally {
    await api(producer.token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

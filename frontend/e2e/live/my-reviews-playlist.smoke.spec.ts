import { chooseToolbarProject, expect, live, proxyToBackend, signIn, test, watch } from './fixtures';

/**
 * My Reviews' ticked rows through the browser, against the real backend
 * (`SYNC_LIVE_MEDIA=1 docs/sync/tools/run_role_smoke.sh --grep "ticked"`): the artist submits three versions for the
 * supervisor; the supervisor plays two of them by themselves in Dailies, makes a playlist of all three, plays it, and
 * adds one again to that playlist, which leaves it out. Screenshots in frontend/test-results/my-reviews-playlist-smoke.
 */
const SHOTS = 'test-results/my-reviews-playlist-smoke';
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');

test('My Reviews: play the ticked versions, make a playlist of them, add again', async ({ browser }) => {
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
  const project = (await api(producer.token, 'POST', '/api/v1/projects/', { code: 'SMKPL', name: 'Smoke ticked', workflow_type: 'standard' })).id;
  try {
    for (const [user, role] of [[supervisor, 'Supervisor'], [artist, 'Artist']] as const) await api(producer.token, 'POST', `/api/organizations/projects/${project}/members/`, { user_id: user.id, role });
    // Three tasks for the supervisor to review, each submitted once by the artist, oldest first
    const codes: string[] = [];
    for (const name of ['SMKPL_ANIM', 'SMKPL_FX', 'SMKPL_LGT']) {
      const task = (await api(producer.token, 'POST', '/api/v1/tasks/', { project, code: name, title: name, entity_type: 'General', assignee: artist.id, reviewer: supervisor.id, status: 'In Progress' })).id;
      const form = new FormData();
      form.append('file', new Blob([PNG], { type: 'image/png' }), `${name.toLowerCase()}.png`);
      const sent = await fetch(`${live.url}/api/v1/tasks/${task}/submit/`, { method: 'POST', headers: { Authorization: `Bearer ${artist.token}` }, body: form });
      expect(sent.status, await sent.clone().text()).toBe(202);
      codes.push((await sent.json()).code);
    }
    const [first, second, third] = codes;

    const context = await browser.newContext();
    await proxyToBackend(context);
    const page = await context.newPage();
    const seen = watch(page);
    await signIn(page, 'supervisor');
    await chooseToolbarProject(page, 'SMKPL');

    // Two ticked, played by themselves in the queue's order
    await page.goto('/my-reviews');
    const bar = page.getByRole('toolbar', { name: 'Ticked versions' });
    await page.getByRole('checkbox', { name: `Tick ${third}` }).check();
    await page.getByRole('checkbox', { name: `Tick ${first}` }).check();
    await expect(bar.getByText('2 versions ticked')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/ticked.png` });
    await bar.getByRole('link', { name: 'Play ticked' }).click();
    await expect(page.getByText('The versions you ticked in My Reviews, oldest first.')).toBeVisible();
    const reel = page.getByRole('list', { name: 'Versions in these dailies' });
    await expect(reel.getByRole('button')).toHaveCount(2);
    await expect(reel.getByRole('button').nth(0)).toContainText(first);
    await expect(reel.getByRole('button').nth(1)).toContainText(third);
    await page.screenshot({ path: `${SHOTS}/play-ticked.png` });

    // All three into a new playlist, then played
    await page.goto('/my-reviews');
    await page.getByRole('checkbox', { name: 'Tick every version shown' }).check();
    await bar.getByRole('button', { name: 'Add to playlist' }).click();
    let dialog = page.getByRole('dialog');
    await dialog.getByLabel('Name').fill('Smoke picks');
    await dialog.getByLabel('Code').fill('SMKPL_PL1');
    await dialog.getByRole('button', { name: 'Make playlist' }).click();
    await expect(dialog.getByRole('status')).toHaveText('Added 3 versions to SMKPL_PL1 · Smoke picks.');
    await page.screenshot({ path: `${SHOTS}/made.png` });
    const playlist = (await api(supervisor.token, 'GET', `/api/v1/playlists/?project=${project}`)).results[0];
    expect(playlist.entries.map((e: { version_number: string }) => e.version_number)).toHaveLength(3);
    const order = (await Promise.all(playlist.entries.map((e: { version_id: string }) => api(supervisor.token, 'GET', `/api/v1/versions/${e.version_id}/`)))).map((v) => v.code);
    expect(order).toEqual([first, second, third]);
    await dialog.getByRole('link', { name: 'Play in Dailies' }).click();
    await expect(page.getByText('A playlist, in order.')).toBeVisible();
    await expect(reel.getByRole('button')).toHaveCount(3);

    // The first again, into the playlist that exists: left out
    await page.goto('/my-reviews');
    await page.getByRole('checkbox', { name: `Tick ${first}` }).check();
    await bar.getByRole('button', { name: 'Add to playlist' }).click();
    dialog = page.getByRole('dialog');
    await dialog.getByRole('radio', { name: 'A playlist that exists' }).check();
    await dialog.getByRole('button', { name: /Playlist/ }).click();
    await page.getByRole('option', { name: 'SMKPL_PL1 · Smoke picks' }).click();
    await dialog.getByRole('button', { name: 'Add', exact: true }).click();
    await expect(dialog.getByRole('status')).toContainText(`Added 0 versions to SMKPL_PL1 · Smoke picks.Already in it: ${first}.`);
    await page.screenshot({ path: `${SHOTS}/already.png` });
    expect((await api(supervisor.token, 'GET', `/api/v1/playlists/${playlist.id}/`)).entries).toHaveLength(3);

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
    expect(seen.forbidden, 'nothing the supervisor may not ask for').toEqual([]);
  } finally {
    await api(producer.token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

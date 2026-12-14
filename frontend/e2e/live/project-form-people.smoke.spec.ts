import { expect, live, signIn, test, watch } from './fixtures';

/**
 * Who approves, on the project edit form, against the real backend
 * (`docs/sync/tools/run_role_smoke.sh --grep "who approves"`): the producer names the VFX supervisor and the
 * coordinator from the project's members, saves, then clears the coordinator. Screenshots in
 * frontend/test-results/project-form-people-smoke.
 */
const SHOTS = 'test-results/project-form-people-smoke';

test('the project edit form: who approves', async ({ page }) => {
  const api = async (token: string | null, method: string, path: string, body?: unknown) => {
    const res = await fetch(`${live.url}${path}`, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
    const text = await res.text();
    expect(res.status, `${method} ${path}: ${text.slice(0, 300)}`).toBeLessThan(300);
    return text ? JSON.parse(text) : null;
  };
  const login = async (role: 'producer' | 'supervisor' | 'artist') => {
    const { email, password } = live.users[role];
    const token: string = (await api(null, 'POST', '/api/v1/auth/login/', { email, password })).tokens.access;
    return { token, id: (await api(token, 'GET', '/api/v1/auth/me/')).id as string, email };
  };
  const [producer, supervisor, artist] = [await login('producer'), await login('supervisor'), await login('artist')];
  const project = (await api(producer.token, 'POST', '/api/v1/projects/', { code: 'SMKPFP', name: 'Smoke who approves', workflow_type: 'standard' })).id;
  try {
    for (const [user, role] of [[supervisor, 'Supervisor'], [artist, 'Artist']] as const) await api(producer.token, 'POST', `/api/organizations/projects/${project}/members/`, { user_id: user.id, role });
    // The pickers label a member "Name (Role)", from the members list
    const listed = (await api(producer.token, 'GET', `/api/organizations/projects/${project}/members/`)).results as Array<{ user_id: string; name: string; email: string }>;
    const labelOf = (id: string) => {
      const m = listed.find((row) => row.user_id === id);
      return `${m?.name || m?.email} (`;
    };
    const seen = watch(page);
    await signIn(page, 'producer');
    await page.goto(`/projects/${project}/edit`);

    const choose = async (label: string, id: string | null) => {
      await page.getByRole('combobox', { name: label }).click({ timeout: 20_000 });
      await page.getByRole('option', { name: id === null ? '— Nobody —' : labelOf(id) }).click({ timeout: 20_000 });
    };
    await choose('VFX supervisor', supervisor.id);
    await choose('Coordinator', artist.id);
    await page.screenshot({ path: `${SHOTS}/chosen.png` });
    await page.getByRole('button', { name: /save changes/i }).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project}$`), { timeout: 20_000 });
    let saved = await api(producer.token, 'GET', `/api/v1/projects/${project}/`);
    expect([saved.supervisor_id, saved.cg_supervisor_id, saved.coordinator_id]).toEqual([supervisor.id, null, artist.id]);

    await page.goto(`/projects/${project}/edit`);
    await expect(page.getByRole('combobox', { name: 'Coordinator' })).toContainText(labelOf(artist.id), { timeout: 20_000 });
    await choose('Coordinator', null);
    await page.getByRole('button', { name: /save changes/i }).click();
    await expect(page).toHaveURL(new RegExp(`/projects/${project}$`), { timeout: 20_000 });
    saved = await api(producer.token, 'GET', `/api/v1/projects/${project}/`);
    expect([saved.supervisor_id, saved.coordinator_id]).toEqual([supervisor.id, null]);
    await page.screenshot({ path: `${SHOTS}/saved.png` });

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
    expect(seen.forbidden, 'nothing the producer may not ask for').toEqual([]);
  } finally {
    await api(producer.token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

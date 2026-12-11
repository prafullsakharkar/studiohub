import { expect, live, signIn, test, watch } from './fixtures';

/**
 * CR-71 through the browser against the real backend, as the production administrator: split a shot's task, see both
 * parts and their one combined status, approve a part, and reopen it with a reason. The setup uses the API as the
 * same person. Screenshots in frontend/test-results/task-split-smoke.
 */
const SHOTS = 'test-results/task-split-smoke';

test('a task: split it, one status per type, approve a part and reopen it', async ({ page }) => {
  const seen = watch(page);
  const api = async (token: string | null, method: string, path: string, body?: unknown) => {
    const res = await fetch(`${live.url}${path}`, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
    const text = await res.text();
    expect(res.status, `${method} ${path}: ${text.slice(0, 300)}`).toBeLessThan(300);
    return text ? JSON.parse(text) : null;
  };
  const { email, password } = live.users.producer;
  const token: string = (await api(null, 'POST', '/api/v1/auth/login/', { email, password })).tokens.access;
  const project = (await api(token, 'POST', '/api/v1/projects/', { code: 'SMKSPL', name: 'Smoke Split', workflow_type: 'standard' })).id;
  try {
    await api(token, 'POST', '/api/v1/sequences/', { project, code: 'SMKSPL_SQ010', name: 'Opening' });
    const sequence = (await api(token, 'GET', `/api/v1/sequences/?project=${project}`)).results[0].id;
    const shot = (await api(token, 'POST', '/api/v1/shots/', { project, code: 'SMKSPL_SH010', name: 'Landing', sequence_id: sequence })).id;
    const task = (await api(token, 'POST', '/api/v1/tasks/', { project, code: 'SMKSPL_SH010_ANIM', title: 'Animation', entity_type: 'Shot', entity_id: shot, estimated_hours: '40', status: 'Pending Review' })).id;

    await signIn(page, 'producer');
    await page.goto(`/tasks/${task}`);
    await page.getByRole('button', { name: 'Split task' }).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByLabel(/^Part \*/).fill('Dragon');
    await dialog.getByRole('button', { name: 'Add part' }).click();
    await dialog.getByLabel(/^Part \*/).nth(1).fill('Crowd');
    await expect(dialog.getByText('SMKSPL_SH010_ANIM_CROWD')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/split-dialog.png` });
    await dialog.getByRole('button', { name: 'Split task' }).click();
    await expect(dialog).toBeHidden();

    const parts = (await api(token, 'GET', `/api/v1/tasks/?shot_id=${shot}&ordering=code`)).results as Array<{ code: string; estimated_hours: string; status: string }>;
    expect(parts.map((p) => [p.code, p.estimated_hours, p.status])).toEqual([
      ['SMKSPL_SH010_ANIM', '13.34', 'Pending Review'],
      ['SMKSPL_SH010_ANIM_CROWD', '13.33', 'Not Started'],
      ['SMKSPL_SH010_ANIM_DRAGON', '13.33', 'Not Started'],
    ]);

    await page.getByRole('combobox', { name: 'Status of SMKSPL_SH010_ANIM' }).or(page.getByLabel('Status of SMKSPL_SH010_ANIM')).first().click();
    await page.getByRole('option', { name: 'Approved' }).click();
    await page.getByRole('button', { name: 'Reopen' }).click();
    await dialog.getByLabel('Reason *').fill('Client: the landing is too soft');
    await page.screenshot({ path: `${SHOTS}/reopen-dialog.png` });
    await dialog.getByRole('button', { name: 'Reopen task' }).click();
    await expect(dialog).toBeHidden();
    await page.getByRole('button', { name: 'Status history' }).or(page.getByRole('tab', { name: 'Status history' })).first().click();
    await expect(page.getByText('Client: the landing is too soft')).toBeVisible();

    await page.goto(`/shots/${shot}?tab=tasks`);
    await expect(page.getByText('Animation: Retake 0/3')).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/shot-tasks.png` });
    await page.goto(`/shots?project=${project}`);
    await expect(page.getByText('Animation: Retake 0/3').first()).toBeVisible();
    await page.screenshot({ path: `${SHOTS}/shots-list.png` });

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
  } finally {
    await api(token, 'DELETE', `/api/v1/projects/${project}/`);
  }
});

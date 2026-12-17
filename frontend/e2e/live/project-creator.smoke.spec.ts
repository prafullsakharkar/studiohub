import { expect, live, open, signIn, test, watch } from './fixtures';

/**
 * A new project can be worked in at once by an administrator by role, who is not a superuser (CR-100), against the
 * real backend (`docs/sync/tools/run_role_smoke.sh --grep "creates a project"`): the toolbar switches to it, its page
 * opens, and a sequence is created in it. Screenshots in frontend/test-results/project-creator-smoke.
 */
const SHOTS = 'test-results/project-creator-smoke';
const CODE = 'SMKNEW';

test('an administrator by role creates a project and works in it', async ({ page }) => {
  const api = async (token: string | null, method: string, path: string, body?: unknown) => {
    const res = await fetch(`${live.url}${path}`, { method, headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) }, body: body === undefined ? undefined : JSON.stringify(body) });
    const text = await res.text();
    expect(res.status, `${method} ${path}: ${text.slice(0, 300)}`).toBeLessThan(300);
    return text ? JSON.parse(text) : null;
  };
  const { email, password } = live.users.studioadmin;
  const token: string = (await api(null, 'POST', '/api/v1/auth/login/', { email, password })).tokens.access;
  expect((await api(token, 'GET', '/api/v1/auth/me/')).is_superuser).toBe(false);

  const seen = watch(page);
  await signIn(page, 'studioadmin');
  // The first-run welcome banner sits bottom-right and covers the submit buttons; a user dismisses it first.
  await page.getByRole('button', { name: 'Maybe later' }).click({ timeout: 10_000 }).catch(() => undefined);
  await open(page, '/projects/new', 'creator');
  await page.getByLabel(/^Name/).fill('Smoke new show');
  await page.getByLabel(/^Code/).fill(CODE);
  await page.getByRole('button', { name: 'Create project' }).click();
  await expect(page).toHaveURL(/\/projects\/[0-9a-f-]{36}$/, { timeout: 20_000 });
  const id = new URL(page.url()).pathname.split('/').pop() as string;
  try {
    await expect(page.getByText('Project Access Denied')).toHaveCount(0);
    const trigger = page.locator('#project-switcher-btn');
    await expect(trigger).toContainText(CODE);
    await trigger.click();
    await page.screenshot({ path: `${SHOTS}/toolbar.png` });
    await page.keyboard.press('Escape');

    // The create form takes its project from the toolbar.
    await open(page, '/sequences/new', 'creator');
    await expect(trigger).toContainText(CODE);
    await page.getByLabel('Code *', { exact: true }).fill('SQ010');
    await page.getByLabel(/^Name/).fill('Opening');
    await page.getByRole('button', { name: 'Create sequence' }).click();
    await expect.poll(async () => (await api(token, 'GET', `/api/v1/sequences/?project=${id}`)).results.map((s: { code: string }) => s.code)).toEqual([`${CODE}_SQ010`]);
    await page.screenshot({ path: `${SHOTS}/sequence.png` });

    expect(seen.serverErrors, 'no server error while doing this').toEqual([]);
    expect(seen.pageErrors, 'no uncaught exception while doing this').toEqual([]);
  } finally {
    await api(token, 'DELETE', `/api/v1/projects/${id}/`);
  }
});

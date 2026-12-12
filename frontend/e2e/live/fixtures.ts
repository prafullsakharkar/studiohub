import { test as base, expect, type BrowserContext, type Page, type Response } from '@playwright/test';
import { freshTotp, live } from '../../src/test/live/liveBackend';

export type RoleKey = keyof typeof live.users;

/** What a page did while it loaded: failures that no role should ever see. */
export interface Observed {
  /** API calls that took more than 5 s to answer, or never did. */
  slow: string[];
  serverErrors: string[];
  unauthorized: string[];
  forbidden: string[];
  pageErrors: string[];
}

/** Forward the app's relative `/api/...` calls to the live backend (the app is served from another origin). */
export async function proxyToBackend(context: BrowserContext) {
  // Only paths that start with /api/ (the dev server also serves /src/api/... modules).
  await context.route((url) => url.pathname.startsWith('/api/') && url.pathname !== '/api/health', async (route) => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: `${live.url}${url.pathname}${url.search}` }) });
  });
}

export function watch(page: Page): Observed {
  const seen: Observed = { slow: [], serverErrors: [], unauthorized: [], forbidden: [], pageErrors: [] };
  const started = new Map<string, number>();
  page.on('pageerror', (error) => seen.pageErrors.push(error.message));
  page.on('request', (request) => {
    if (new URL(request.url()).pathname.startsWith('/api/')) started.set(request.url() + request.method(), Date.now());
  });
  page.on('requestfailed', (request) => {
    const begun = started.get(request.url() + request.method());
    if (begun !== undefined && Date.now() - begun > 5_000) seen.slow.push(`${request.method()} ${new URL(request.url()).pathname} failed after ${Math.round((Date.now() - begun) / 1000)}s: ${request.failure()?.errorText}`);
  });
  page.on('response', (response: Response) => {
    const url = new URL(response.url());
    if (!url.pathname.startsWith('/api/')) return;
    const line = `${response.request().method()} ${url.pathname}${url.search} -> ${response.status()}`;
    const begun = started.get(response.request().url() + response.request().method());
    if (begun !== undefined && Date.now() - begun > 5_000) seen.slow.push(`${line} (${Math.round((Date.now() - begun) / 1000)}s)`);
    if (response.status() >= 500) seen.serverErrors.push(line);
    else if (response.status() === 401 && !url.pathname.includes('/auth/')) seen.unauthorized.push(line);
    else if (response.status() === 403) seen.forbidden.push(line);
  });
  return seen;
}

/** Sign in through the login page (and the MFA step for a user that has one). */
export async function signIn(page: Page, role: RoleKey) {
  const user = live.users[role];
  // Chrome aborts a page's in-flight requests when the host's network changes (net::ERR_NETWORK_CHANGED): some of the
  // app's modules then never load and the login page never appears. Load it again, up to three times, and say so.
  const emailField = page.locator('#login-email-input');
  for (let attempt = 1; ; attempt++) {
    await page.goto('/login');
    try {
      await emailField.waitFor({ timeout: 30_000 });
      break;
    } catch (error) {
      if (attempt === 3) throw new Error(`the login page did not render after ${attempt} loads`, { cause: error });
      console.log(`[${role}:signin-reload] the login page did not render (attempt ${attempt}); loading it again`);
    }
  }
  await emailField.fill(user.email);
  await page.locator('#login-password-input').fill(user.password);
  await page.getByRole('button', { name: /sign in to workspace/i }).click();
  const secret = role === 'manager' ? live.manager.secret : role === 'mfa' ? live.mfa.secret : null;
  if (secret) {
    const code = await freshTotp(secret);
    await page.locator('#mfa-code').fill(code);
    await page.getByRole('button', { name: /verify|sign in|continue/i }).first().click();
  }
  await page.waitForURL((url) => !url.pathname.startsWith('/login'), { timeout: 60_000 });
}

/**
 * Open a page and make sure the app mounted. Chrome can leave a page blank when a request is aborted (the host's network
 * changes, a lazy module fails to load); that says nothing about the page, so it is reloaded up to three times, and every
 * reload is logged so a run that needed one says so.
 */
export async function open(page: Page, path: string, label = 'page') {
  await page.goto(path);
  for (let attempt = 1; ; attempt++) {
    const mounted = await page.waitForFunction(() => document.body.innerText.trim().length > 0, undefined, { timeout: 15_000 }).then(() => true, () => false);
    // A lazy module that failed to load lands on the error boundary: that is the same kind of miss as a blank page.
    const failed = mounted && (await page.getByRole('heading', { name: 'Something went wrong' }).count()) > 0;
    if (mounted && !failed) return;
    if (attempt === 3) throw new Error(`${label} ${path} stayed blank after ${attempt} loads`);
    console.log(`[${label}:blank-reload] ${path} rendered nothing (attempt ${attempt}); loading it again`);
    await page.reload({ waitUntil: 'domcontentloaded' });
  }
}

/**
 * Choose the project in the toolbar's project switcher, as a user does: every production page and list shows that
 * project only (frontend/CLAUDE.md, "The project comes from the toolbar"). Waits for the switcher to show it.
 */
export async function chooseToolbarProject(page: Page, code: string) {
  const trigger = page.locator('#project-switcher-btn');
  const switcher = trigger.locator('xpath=..');
  await trigger.click();
  await switcher.getByPlaceholder('Search show title, code, client...').fill(code);
  await switcher.locator('div.cursor-pointer').filter({ has: page.getByText(code, { exact: true }) }).click();
  await expect(trigger).toContainText(code);
}

export const test = base.extend({
  context: async ({ context }, use) => {
    await proxyToBackend(context);
    await use(context);
  },
});
export { expect, live };

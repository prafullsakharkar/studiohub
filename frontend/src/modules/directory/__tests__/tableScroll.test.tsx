import fs from 'node:fs';
import path from 'node:path';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { PageShell, Table } from '@/modules/identity/components/ui';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { DirectoryListPage } from '../DirectoryListPage';
import { teamsListConfig } from '../entities/teams';

/**
 * A list page keeps its table's header row and its pagination in view; only the rows scroll. The layout
 * is CSS (`table-scroll` on the box around a table, `page-fill` on the page and any block between it and
 * the table, rules in src/index.css), which jsdom does not lay out: these tests pin the classes and the
 * rules. The layout itself was measured in a browser.
 */
type Captured = { status: number; body: any };
const teams = loadSample<Record<string, Captured>>('masterdata/teams.json');
const superuser = loadSample('identity/_auth_flow.json').me_admin.body as unknown as User;
const css = fs.readFileSync(path.resolve(process.cwd(), 'src/index.css'), 'utf8').replace(/\s+/g, ' ');

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('tables keep their header row and pagination in view', () => {
  it('the list pages put their table in the scroll box, directly under a page that fills the screen', async () => {
    mockFetch(() => ({ status: teams.list_admin.status, body: teams.list_admin.body }) as MockReply);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <MemoryRouter initialEntries={['/teams']}>
            <Routes>
              <Route path="/teams" element={<DirectoryListPage config={teamsListConfig} />} />
            </Routes>
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>,
    );

    const box = (await screen.findByRole('table', { name: 'Teams' })).parentElement as HTMLElement;
    expect(box.classList.contains('table-scroll')).toBe(true);
    expect(box.parentElement?.classList.contains('page-fill')).toBe(true);
    expect(screen.getByLabelText('Pagination').parentElement).toBe(box.parentElement);
  });

  it('the shared Table and PageShell do the same for every screen built on them', () => {
    render(
      <MemoryRouter>
        <PageShell title="Roles">
          <Table label="Roles" columns={['Name']}>
            <tr>
              <td>Admin</td>
            </tr>
          </Table>
        </PageShell>
      </MemoryRouter>,
    );
    const box = screen.getByRole('table', { name: 'Roles' }).parentElement as HTMLElement;
    expect(box.classList.contains('table-scroll')).toBe(true);
    expect(box.parentElement?.classList.contains('page-fill')).toBe(true);
  });

  it('the stylesheet holds the header row, scrolls the box, and lets only the box shrink on a page', () => {
    expect(css).toContain('.table-scroll { overflow: auto;');
    expect(css).toContain('.table-scroll > table > thead { position: sticky; top: 0;');
    expect(css).toContain('.page-fill:has(.table-scroll) { display: flex; flex-direction: column; }');
    expect(css).toContain('.page-fill:has(.table-scroll) > * { flex-shrink: 0; }');
    expect(css).toContain('.page-fill:has(.table-scroll) > .table-scroll { max-height: none; }');
  });
});

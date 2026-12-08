import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ATTACHMENT_MAX_BYTES } from '@/api/core/attachments';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { RecordAttachments } from '../RecordAttachments';

type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('core/_attachments_cr52.json');
const admin = loadSample('identity/_auth_flow.json').me_admin.body as unknown as User;
const row = flow.list.body.results[0];
const target = { type: 'Shot' as const, id: row.entity_id as string };

const person = (id: string, ...permissions: string[]): User => ({ ...admin, id, is_superuser: false, is_staff: false, role: '', roles: [], permissions }) as unknown as User;
const uploader = person(row.created_by, 'shot.view');
const colleague = person('00000000-0000-4000-8000-00000000c0de', 'shot.view');
const supervisor = person('00000000-0000-4000-8000-000000000005', 'shot.view', 'file.delete');

const path = (c: MockCall) => new URL(c.url).pathname;
const param = (c: MockCall, name: string) => new URL(c.url).searchParams.get(name);
const reply = (captured: Captured): MockReply => ({ status: captured.status, body: captured.body });

function mount(user: User) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <RecordAttachments target={target} />
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}
const choose = (...files: File[]) => fireEvent.change(screen.getByLabelText('Files to attach'), { target: { files } });

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('RecordAttachments (CR-52)', () => {
  it('lists the files of this record, and says who else sees them', async () => {
    const { calls } = mockFetch(() => reply(flow.list));
    mount(colleague);
    const table = within(await screen.findByRole('table', { name: 'Attachments' }));
    expect(table.getByText('lens_grid.pdf')).toBeTruthy();
    expect(table.getByText('21 B')).toBeTruthy();
    expect(table.getByText(row.created_by_name)).toBeTruthy();
    expect([param(calls[0], 'entity_type'), param(calls[0], 'entity_id')]).toEqual(['Shot', target.id]);
    expect(screen.getByText(/Everyone who can open this shot .* vendors and clients included/)).toBeTruthy();
  });

  it('offers Delete to the uploader and to file.delete holders only', async () => {
    for (const [user, offered] of [[uploader, true], [supervisor, true], [colleague, false]] as const) {
      mockFetch(() => reply(flow.list));
      mount(user);
      await screen.findByRole('button', { name: 'Download lens_grid.pdf' });
      expect(screen.queryByRole('button', { name: 'Delete lens_grid.pdf' }) !== null).toBe(offered);
      cleanup();
    }
  });

  it('deletes after a confirmation and reads the list again', async () => {
    let gone = false;
    const { calls } = mockFetch((c) => {
      if (c.method === 'DELETE') {
        gone = true;
        return { status: 204 };
      }
      return reply(gone ? flow.list_after : flow.list);
    });
    mount(supervisor);
    fireEvent.click(await screen.findByRole('button', { name: 'Delete lens_grid.pdf' }));
    expect(gone).toBe(false);
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: 'Delete' }));
    expect(await screen.findByText('No attachments')).toBeTruthy();
    expect(calls.filter((c) => c.method === 'DELETE').map(path)).toEqual([`/api/v1/core/attachments/${row.id}/`]);
  });

  it('uploads each chosen file to this record; a refused one is named and does not stop the next', async () => {
    const sent: Record<string, unknown>[] = [];
    const { calls } = mockFetch((c) => {
      if (c.method !== 'POST') return reply(flow.list);
      const body = String(c.body);
      sent.push({ shot: body.includes(target.id) && body.includes('Shot'), exe: body.includes('tool.exe') });
      return reply(body.includes('tool.exe') ? flow.upload_refused_type : flow.upload);
    });
    mount(colleague);
    await screen.findByRole('table', { name: 'Attachments' });
    const before = calls.filter((c) => c.method === 'GET').length;
    choose(new File(['x'], 'tool.exe'), new File(['x'], 'lens_grid.pdf'));
    expect((await screen.findByRole('alert')).textContent).toBe("tool.exe: Files of type 'exe' are not accepted.");
    expect(sent).toEqual([{ shot: true, exe: true }, { shot: true, exe: false }]);
    await waitFor(() => expect(calls.filter((c) => c.method === 'GET').length).toBeGreaterThan(before));
  });

  it('does not send a file over the size limit', async () => {
    const { calls } = mockFetch(() => reply(flow.list));
    mount(colleague);
    await screen.findByRole('table', { name: 'Attachments' });
    const big = new File(['x'], 'plate.mov');
    Object.defineProperty(big, 'size', { value: ATTACHMENT_MAX_BYTES + 1 });
    choose(big);
    expect((await screen.findByRole('alert')).textContent).toBe('plate.mov: larger than the 512 MB limit.');
    expect(calls.some((c) => c.method === 'POST')).toBe(false);
  });

  it('downloads through a link asked for at the click, not the one from the list', async () => {
    const fresh = `/api/v1/core/attachments/${row.id}/download/?token=fresh`;
    const followed: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      followed.push(this.href);
    });
    mockFetch((c) => (path(c).endsWith(`${row.id}/`) ? { status: 200, body: { ...row, download_url: fresh } } : reply(flow.list)));
    mount(colleague);
    fireEvent.click(await screen.findByRole('button', { name: 'Download lens_grid.pdf' }));
    await waitFor(() => expect(followed).toHaveLength(1));
    expect(followed[0].endsWith(fresh)).toBe(true);
  });
});

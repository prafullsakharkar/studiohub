import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DefaultReviewers, Project } from '@/api/production/structure';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue, menuValues, openWithOptions, selectedValue } from '@/test/select';
import { useNotificationStore } from '@/shared/stores/useNotificationStore';
import type { User } from '@/types/identity';
import { ProjectReviewersTab } from '../ProjectReviewersTab';

/** CR-75's Reviewers tab, against docs/sync/samples/production/_default_reviewers_flow.json. */
type Captured = { status: number; body: unknown };
type Member = { id: string; user_id: string; name: string; email: string; show_id: string | null; vendor_id: string; client_id: string; status: string; department: string };
const flow = loadSample<Record<string, Captured>>('production/_default_reviewers_flow.json');
const showFlow = loadSample<Record<string, Captured>>('production/_membership_show_flow.json');
const taskTypes = loadSample<Record<string, { status: number; body: { items: Array<{ id: string; name: string }> } }>>('masterdata/platform__master-data__task-types.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;

const stored = flow.put.body as DefaultReviewers;
const typed = stored.rules.find((r) => r.task_type_id !== null);
const rest = stored.rules.find((r) => r.task_type_id === null);
if (!typed || !rest) throw new Error('the capture holds a typed rule and the rule for every other type');
const PID = 'project-1';
const project = { id: PID, code: 'REV', name: 'Reviewers' } as unknown as Project;
// The captured member row, once per reviewer of the capture, plus a vendor member and a show-bound one who never fit.
const row = (showFlow.members_list.body as { results: Member[] }).results[0];
const member = (user: string, name: string, extra: Partial<Member> = {}): Member => ({ ...row, id: `m-${user}`, user_id: user, name, status: 'active', show_id: null, vendor_id: '', client_id: '', department: '', ...extra });
const members = [member(typed.reviewer.id, 'Sam Supervisor'), member(rest.reviewer.id, 'Lee Lead', { department: 'Comp' }), member('vendor-user', 'Vic Vendor', { vendor_id: 'v1' }), member('show-user', 'Shay Show', { show_id: 's1' })];
const types = [{ ...taskTypes.list_admin.body.items[0], id: String(typed.task_type_id), name: 'Compositing' }];

const url = `/api/v1/projects/${PID}/default-reviewers/`;
const path = (c: MockCall) => new URL(c.url).pathname;
let current: DefaultReviewers;
let reply: (c: MockCall) => MockReply | undefined;
const server = (c: MockCall): MockReply => {
  const custom = reply(c);
  if (custom) return custom;
  if (path(c) === url && c.method === 'GET') return { body: current };
  if (path(c) === `/api/organizations/projects/${PID}/members/`) return { body: { count: members.length, results: members } };
  if (path(c) === '/api/v1/platform/master-data/task-types') return { body: types };
  return { status: 404, body: { detail: 'unexpected' } };
};

function mount(user: User) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>
          <ProjectReviewersTab project={project} />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}
const reviewer = async (n: number) => (await screen.findAllByRole('combobox', { name: /^Reviewer, row/ }))[n];
const taskType = async (n: number) => (await screen.findAllByRole('combobox', { name: /^Task type, row/ }))[n];
const bodyOf = (c: MockCall | undefined) => c?.body as Record<string, unknown> | undefined;

beforeEach(() => {
  current = stored;
  reply = () => undefined;
  useNotificationStore.setState({ notifications: [], recentDedupKeys: new Map() } as never);
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('the Reviewers tab (CR-75)', () => {
  it('shows each stored rule; only active internal members of the whole project are offered', async () => {
    mockFetch(server);
    mount(superuser);
    expect(selectedValue(await taskType(0))).toBe(typed.task_type_id);
    expect(selectedValue(await taskType(1))).toBe('');
    expect(selectedValue(await reviewer(0))).toBe(typed.reviewer.id);
    const first = await reviewer(0);
    await openWithOptions(first, 2);
    expect(menuValues(first).sort()).toEqual([typed.reviewer.id, rest.reviewer.id].sort());
  });

  it('saves every rule at once, the rule for every other type with no task type', async () => {
    const { calls } = mockFetch((c) => (path(c) === url && c.method === 'PUT' ? { body: stored } : server(c)));
    current = { rules: [typed], supervisor: null };
    mount(superuser);
    await reviewer(0);
    fireEvent.click(screen.getByRole('button', { name: 'Add a rule' }));
    chooseValue(await reviewer(1), rest.reviewer.id);
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    await waitFor(() => expect(calls.some((c) => c.method === 'PUT')).toBe(true));
    expect(bodyOf(calls.find((c) => c.method === 'PUT'))).toEqual({
      rules: [
        { task_type_id: typed.task_type_id, reviewer_id: typed.reviewer.id },
        { task_type_id: null, reviewer_id: rest.reviewer.id },
      ],
    });
  });

  it('names the row a refused rule is on', async () => {
    const refused = flow.duplicate_put_400;
    mockFetch((c) => (path(c) === url && c.method === 'PUT' ? { status: refused.status, body: refused.body } : server(c)));
    mount(superuser);
    fireEvent.click(await screen.findByRole('button', { name: 'Remove row 2' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Row 2: A second rule for the same task type.');
  });

  it('counts before filling empty reviewers, then fills', async () => {
    const { calls } = mockFetch((c) => {
      if (path(c) !== `${url}apply/`) return server(c);
      return { body: bodyOf(c)?.dry_run ? flow.apply_dry_run.body : flow.apply.body };
    });
    mount(superuser);
    await reviewer(0);
    fireEvent.click(screen.getByRole('button', { name: 'Fill empty reviewers…' }));
    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('2 open tasks without a reviewer would get one.');
    expect(calls.filter((c) => path(c) === `${url}apply/`).map(bodyOf)).toEqual([{ dry_run: true }]);
    fireEvent.click(within(dialog).getByRole('button', { name: 'Fill 2' }));
    await waitFor(() => expect(calls.filter((c) => path(c) === `${url}apply/`).map(bodyOf)).toEqual([{ dry_run: true }, { dry_run: false }]));
  });

  it('names the supervisor who stands in, or says nobody does', async () => {
    mockFetch(server);
    current = { ...stored, supervisor: { id: 'sup', name: 'Pat Supervisor' } };
    mount(superuser);
    expect(await screen.findByText(/Pat Supervisor \(project supervisor\) reviews/)).toBeInTheDocument();
    cleanup();
    current = stored;
    mount(superuser);
    expect(await screen.findByText(/this project has no supervisor who can stand in/)).toBeInTheDocument();
  });

  it('is read only without project.update, and asks for neither members nor task types', async () => {
    const { calls } = mockFetch(server);
    mount(artist);
    expect(await screen.findByText('Compositing')).toBeInTheDocument();
    expect(screen.getByText('Every other task type')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Save' })).toBeNull();
    expect(screen.queryByRole('combobox')).toBeNull();
    expect(calls.map(path)).toEqual([url]);
  });
});

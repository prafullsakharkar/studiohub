import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { NOTIFICATION_KINDS } from '@/api/notifications/notifications';
import type { Notification } from '@/api/notifications/notifications';
import type { Version } from '@/api/production/review';
import type { Project } from '@/api/production/structure';
import { VERSION_KEYS } from '@/api/production/reviewRowKeys';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { describeNotification } from '@/modules/notifications/describe';
import { mockFetch } from '@/test/fetchMock';
import type { MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { DailiesPage } from '../DailiesPage';
import { VersionDecision, checkedLine, passReceiver } from '../VersionDecision';
import { versionBadges } from '../versions';

// docs/sync/tools/test_capture_version_check.py (CR-86)
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_version_check_flow.json');
const [supervisor, lead] = ['me_supervisor', 'me_lead'].map((k) => flow[k].body as User);
const unchecked = flow.lead_reads_version.body as Version;
const checked = flow.lead_checks_version.body as Version;
const other: Version = { ...unchecked, id: 'other', code: 'OTHER', task_id: null, task_title: null };
const reply = (c: Captured): MockReply => ({ status: c.status, body: c.body });
const page = (...results: unknown[]): MockReply => ({ status: 200, body: { count: results.length, next: null, previous: null, results } });
const keys = (o: object) => Object.keys(o).sort();

function show(user: User, element: React.ReactNode) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={['/dailies']}>{element}</MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

function backend({ check = flow.lead_checks_version, queue = [unchecked, other] }: { check?: Captured; queue?: Version[] } = {}) {
  return mockFetch((c) => {
    const { pathname, searchParams } = new URL(c.url);
    if (pathname.endsWith('/check/')) return reply(check);
    if (pathname === '/api/v1/versions/') return searchParams.has('task_id') ? page(unchecked) : page(...queue);
    if (pathname.startsWith('/api/v1/versions/')) {
      const found = queue.find((v) => pathname === `/api/v1/versions/${v.id}/`);
      return found ? { status: 200, body: found } : { status: 404, body: {} };
    }
    if (pathname.endsWith('/status-history/')) return { status: 200, body: [] };
    return page();
  });
}
const posted = (calls: { method: string; url: string; body: unknown }[]) => calls.filter((c) => c.method === 'POST').map((c) => [new URL(c.url).pathname, c.body]);
const panel = (v: Version) => screen.findByRole('region', { name: `Decide on ${v.code} ${v.version_number}` });

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  // The toolbar's project, for Dailies.
  useProductionStore.setState({ activeProjectId: unchecked.project_id });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('the captured check (CR-86)', () => {
  it('a version carries who checked it, and the inbox row is a known kind', () => {
    expect(keys(unchecked)).toEqual(keys(VERSION_KEYS));
    expect(keys(checked)).toEqual(keys(VERSION_KEYS));
    expect([unchecked.checked_by_id, unchecked.checked_by_name, unchecked.checked_at]).toEqual([null, '', null]);
    expect(checked.checked_by_id).toBeTruthy();
    const row = flow.supervisor_inbox.body.results[0] as Notification;
    expect(NOTIFICATION_KINDS).toContain(row.kind);
    expect(describeNotification(row)).toMatch(/checked .* and passed it to you for approval$/);
    expect(flow.lead_checks_to_a_lead_400.body.error.code).toBe('no_approver');
    expect(flow.supervisor_approves_shot_tasks_open_409.body.detail).toMatch(/^Approve these tasks first: LCK_SH010_ANIM, LCK_SH010_COMP\.$/);
  });
});

describe('Pass to supervisor', () => {
  it('is offered to a lead instead of Approve, and sends the note on its frame', async () => {
    const { calls } = backend();
    const done = vi.fn();
    show(lead, <VersionDecision version={unchecked} frame={1012} onDecided={done} />);
    const box = within(await panel(unchecked));
    expect(box.queryByRole('button', { name: /Approve/ })).toBeNull();
    fireEvent.change(box.getByLabelText('Note'), { target: { value: 'Arcs are good' } });
    fireEvent.click(box.getByRole('button', { name: 'Pass to supervisor' }));
    await waitFor(() => expect(done).toHaveBeenCalledWith('check'));
    expect(posted(calls)).toEqual([[`/api/v1/versions/${unchecked.id}/check/`, { note: 'Arcs are good', frame_number: 1012 }]]);
  });

  it('sends nothing but the request without a note, and no frame unless the note is on it', async () => {
    const { calls } = backend();
    show(lead, <VersionDecision version={unchecked} frame={1012} />);
    fireEvent.click(within(await panel(unchecked)).getByRole('button', { name: 'Pass to supervisor' }));
    await waitFor(() => expect(posted(calls)).toHaveLength(1));
    expect(posted(calls)[0][1]).toEqual({});
  });

  it('shows why the server refused', async () => {
    backend({ check: flow.lead_checks_to_a_lead_400 });
    show(lead, <VersionDecision version={unchecked} />);
    fireEvent.click(within(await panel(unchecked)).getByRole('button', { name: 'Pass to supervisor' }));
    expect(await screen.findByRole('alert')).toBeTruthy();
  });

  it('is not offered to who may approve, on one’s own version, or once checked; the check is shown to all', async () => {
    backend();
    show(supervisor, <VersionDecision version={unchecked} />);
    const box = within(await panel(unchecked));
    expect(box.getByRole('button', { name: /Approve/ })).toBeTruthy();
    expect(box.queryByRole('button', { name: 'Pass to supervisor' })).toBeNull();
    cleanup();

    show(lead, <VersionDecision version={{ ...unchecked, artist_id: lead.id }} />);
    expect(within(await panel(unchecked)).queryByRole('button', { name: 'Pass to supervisor' })).toBeNull();
    cleanup();

    show(lead, <VersionDecision version={checked} />);
    const again = within(await panel(checked));
    expect(again.queryByRole('button', { name: 'Pass to supervisor' })).toBeNull();
    expect(again.getByText(checkedLine(checked))).toBeTruthy();
    cleanup();

    show(supervisor, <VersionDecision version={checked} />);
    expect(within(await panel(checked)).getByText(/^Checked by /)).toBeTruthy();
  });

  it('not on a version without a task, even for someone who may not approve it', async () => {
    // Without version.publish nobody approves a version without a task, and there is no task to pass on.
    const noPublish = { ...lead, permissions: lead.permissions.filter((code) => code !== 'version.publish') } as User;
    backend();
    show(noPublish, <VersionDecision version={other} />);
    const box = within(await panel(other));
    expect(box.queryByRole('button', { name: /Approve/ })).toBeNull();
    expect(box.queryByRole('button', { name: 'Pass to supervisor' })).toBeNull();
  });

  it('on Dailies, a passed version counts as done and the next one opens', async () => {
    backend();
    show(lead, <DailiesPage />);
    fireEvent.click(within(await panel(unchecked)).getByRole('button', { name: 'Pass to supervisor' }));
    expect(await panel(other)).toBeTruthy();
    expect(screen.getByText('Passed on')).toBeTruthy();
  });
});

describe('Checked by', () => {
  it('reads who and when, and nothing before the check', () => {
    expect(checkedLine(unchecked)).toBe('');
    expect(checkedLine(checked)).toMatch(/^Checked by .+, .+/);
    expect(checkedLine({ checked_by_name: '', checked_at: checked.checked_at })).toMatch(/^Checked by a lead, /);
  });

  it('the Versions list marks checked versions', () => {
    render(<>{versionBadges(checked)}</>);
    expect(screen.getByText('Checked')).toBeTruthy();
    cleanup();
    render(<>{versionBadges(unchecked)}</>);
    expect(screen.queryByText('Checked')).toBeNull();
  });
});

describe('Pass names who receives it (CR-94)', () => {
  // docs/sync/tools/test_capture_review_routing.py: Sam the VFX supervisor, Mei the CG supervisor
  const routing = loadSample<Record<string, Captured>>('production/_review_routing_flow.json');
  const project = routing.project_read.body as Project;
  const onShot: Version = { ...unchecked, shot_id: 'shot-1', asset_id: null };
  const onAsset: Version = { ...unchecked, shot_id: null, asset_id: 'asset-1' };
  const withProject = (body: Project) =>
    mockFetch((c) => {
      const { pathname } = new URL(c.url);
      if (pathname === `/api/v1/projects/${unchecked.project_id}/`) return { status: 200, body };
      if (pathname.endsWith('/check/')) return reply(flow.lead_checks_version);
      if (pathname === '/api/v1/versions/') return page(unchecked);
      return page();
    });

  it('an asset’s work goes to the CG supervisor, a shot’s to the VFX supervisor', async () => {
    withProject(project);
    show(lead, <VersionDecision version={onAsset} />);
    const box = within(await panel(onAsset));
    expect(await box.findByRole('button', { name: 'Pass to Mei Example (CG supervisor)' })).toBeTruthy();
    expect(box.getByText('You checked it: Mei Example approves it.')).toBeTruthy();
    cleanup();
    show(lead, <VersionDecision version={onShot} />);
    expect(await within(await panel(onShot)).findByRole('button', { name: 'Pass to Sam Example (VFX supervisor)' })).toBeTruthy();
  });

  it('without a CG supervisor an asset’s work goes to the VFX supervisor; with neither, the plain label', () => {
    expect(passReceiver(onAsset, project)).toEqual({ name: 'Mei Example', role: 'CG supervisor' });
    expect(passReceiver(onAsset, { ...project, cg_supervisor_name: '' })).toEqual({ name: 'Sam Example', role: 'VFX supervisor' });
    expect(passReceiver(onShot, project)).toEqual({ name: 'Sam Example', role: 'VFX supervisor' });
    expect(passReceiver(onShot, { ...project, supervisor_name: '' })).toBeNull();
    expect(passReceiver(onAsset, undefined)).toBeNull();
  });

  it('the coordinator is told when a submit found no reviewer, and the artist is not', () => {
    const [row] = routing.cora_inbox.body.results as Notification[];
    expect(row.kind).toBe('review_unrouted');
    expect(describeNotification(row)).toMatch(/^Ben Example submitted .+, and its task has no reviewer: set one so it is reviewed$/);
    expect(routing.ben_inbox_unrouted.body.results).toEqual([]);
  });

  it('the server sent the captured asset’s work to Mei and the shot’s to Sam', () => {
    const [toMei] = routing.mei_passed.body.results as Version[];
    const [toSam] = routing.sam_passed.body.results as Version[];
    expect([toMei.asset_id !== null, toMei.task_reviewer_name, toMei.checked_by_name]).toEqual([true, 'Mei Example', 'Tia Example']);
    expect([toSam.shot_id !== null, toSam.task_reviewer_name, toSam.checked_by_name]).toEqual([true, 'Sam Example', 'Leo Example']);
  });
});


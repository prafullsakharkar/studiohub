import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Media, Version } from '@/api/production/review';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { approvedWork, byCategory, mediaLabel, TaskContextPanel } from '../TaskContext';
import { TaskWorkspace } from '../TaskWorkspace';

// A3: docs/sync/tools/test_capture_task_context.py, read by a seeded artist (the compositor)
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_task_context_flow.json');
const artist = flow.me_artist.body as User;
const lead = { ...artist, permissions: [...artist.permissions, 'task.create'] } as User;
const task = flow.task.body as Task;
const assetTask = flow.asset_task.body as Task;
const shot = flow.shot.body as { id: string; code: string };
const approved = flow.approved_on_shot.body.results as Version[];
const media = flow.media_of_shot.body.items as Media[];
const path = (c: MockCall) => new URL(c.url).pathname;
const query = (c: MockCall) => Object.fromEntries(new URL(c.url).searchParams);
const EMPTY: MockReply = { status: 200, body: { count: 0, next: null, previous: null, results: [] } };

/** The captured answers, by route and record; `media` is a bare array on the server. */
function backend(extra: (c: MockCall) => MockReply | undefined = () => undefined) {
  return mockFetch((c) => {
    const special = extra(c);
    if (special) return special;
    const q = query(c);
    if (path(c) === `/api/v1/tasks/${task.id}/`) return { status: 200, body: task };
    if (path(c) === `/api/v1/tasks/${assetTask.id}/`) return { status: 200, body: assetTask };
    if (path(c) === `/api/v1/shots/${shot.id}/`) return { status: 200, body: flow.shot.body };
    if (path(c) === '/api/v1/versions/' && q.status === 'Approved') return { status: 200, body: q.entity_id === shot.id ? flow.approved_on_shot.body : flow.approved_on_asset.body };
    if (path(c) === '/api/v1/media/') return { status: 200, body: q.entity_id === shot.id ? media : [] };
    if (path(c) === '/api/v1/core/attachments/') return { status: 200, body: q.entity_id === shot.id ? flow.files_of_shot.body : EMPTY.body };
    if (path(c).endsWith('/members/') || path(c).endsWith('/assets/')) return { status: 200, body: [] };
    return EMPTY;
  });
}

function show(user: User, element: React.ReactNode, at = '/', route = '/') {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter initialEntries={[at]}>
          <Routes>
            <Route path={route} element={element} />
          </Routes>
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const without = (code: string) => ({ ...artist, permissions: artist.permissions.filter((p) => p !== code) }) as User;

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('what the panel keeps', () => {
  it('the newest approved version of each other task, never the task itself', () => {
    const [anim] = approved;
    const older = { ...anim, id: 'older', version_number: 'v000' };
    const mine = { ...anim, id: 'mine', task_id: task.id };
    const loose = { ...anim, id: 'loose', task_id: null, code: 'LOOSE' };
    expect(approvedWork([anim, older, mine, loose], task.id).map((v) => v.id)).toEqual([anim.id, 'loose']);
  });

  it('plates, then references, then the rest by name, and a blank category last as Other', () => {
    const [plate, reference] = [media.find((m) => m.category === 'Plate'), media.find((m) => m.category === 'Reference')] as Media[];
    const hdri = { ...reference, id: 'h', category: 'HDRI' };
    const blank = { ...reference, id: 'b', category: ' ' };
    const concept = { ...reference, id: 'c', category: 'Concept' };
    expect(byCategory([blank, hdri, reference, concept, plate]).map(([name]) => name)).toEqual(['Plate', 'Reference', 'Concept', 'HDRI', 'Other']);
  });
});

describe('what a medium is called', () => {
  it('its name when it has one, else the file in its link, else its category and kind', () => {
    const [m] = media;
    expect(mediaLabel({ ...m, name: 'Clean plate' })).toBe('Clean plate');
    expect(mediaLabel({ ...m, source_url: 'https://example.test/a/b/plate%20v2.exr?sig=1', preview_url: '' })).toBe('plate v2.exr');
    expect(mediaLabel({ ...m, source_url: '', preview_url: 'https://example.test/prev/clip.mp4' })).toBe('clip.mp4');
    expect(mediaLabel({ ...m, source_url: '', preview_url: '', category: 'HDRI', media_type: 'image' })).toBe('HDRI image');
  });
});

describe('What you need, for a shot task', () => {
  it('shows the frames with handles, the approved work, the plates and references, and the files', async () => {
    const { calls } = backend();
    show(artist, <TaskContextPanel task={task} />);
    const frames = await screen.findByRole('region', { name: 'The shot' });
    expect(await within(frames).findByText('1001–1096')).toBeTruthy();
    expect(within(frames).getByText('(96 frames)')).toBeTruthy();
    expect(within(frames).getByText('993–1104')).toBeTruthy();

    const work = await screen.findByRole('list', { name: `Approved work on ${task.entity_code}` });
    const anim = within(work).getByRole('listitem', { name: 'CTX_SH0010_ANIM' });
    expect(within(anim).getByRole('link', { name: 'CTX_SH0010_ANIM' }).getAttribute('href')).toBe(`/tasks/${approved[0].task_id}`);
    expect(within(anim).getByRole('link', { name: 'Watch v001' }).getAttribute('href')).toBe(`/versions/${approved[0].id}`);
    const asked = calls.find((c) => path(c) === '/api/v1/versions/') as MockCall;
    expect(query(asked)).toMatchObject({ entity_type: 'Shot', entity_id: shot.id, status: 'Approved', ordering: '-created_at' });

    const plates = screen.getByRole('region', { name: 'Plates and references' });
    expect(within(plates).getAllByRole('heading', { level: 4 }).map((h) => h.textContent)).toEqual(['Plate', 'Reference', 'Files']);
    const plate = within(within(plates).getByRole('list', { name: 'Plate' })).getByRole('listitem', { name: 'ctx_sh0010.exr' });
    expect(within(plate).getByText('exr · 4096x2160')).toBeTruthy();
    expect(within(plate).getByRole('link', { name: 'Open' }).getAttribute('href')).toBe('https://example.test/plates/ctx_sh0010.exr');
    expect(within(plate).getByRole('link', { name: 'Preview' }).getAttribute('target')).toBe('_blank');
    expect(within(within(plates).getByRole('list', { name: 'Files' })).getByRole('listitem', { name: 'lens_grid.pdf' })).toBeTruthy();
    expect(query(calls.find((c) => path(c) === '/api/v1/media/') as MockCall)).toMatchObject({ entity_type: 'Shot', entity_id: shot.id });
  });

  it('without media.view asks for no media, and still lists the files', async () => {
    const { calls } = backend();
    show(without('media.view'), <TaskContextPanel task={task} />);
    expect(await screen.findByRole('listitem', { name: 'lens_grid.pdf' })).toBeTruthy();
    expect(calls.some((c) => path(c) === '/api/v1/media/')).toBe(false);
    expect(screen.queryByRole('list', { name: 'Plate' })).toBeNull();
  });

  it('without version.view there is no approved work, and without shot.view no frames', async () => {
    const { calls } = backend();
    show(without('version.view'), <TaskContextPanel task={task} />);
    await screen.findByRole('region', { name: 'Plates and references' });
    expect(screen.queryByRole('region', { name: 'Approved work on this shot' })).toBeNull();
    expect(calls.some((c) => path(c) === '/api/v1/versions/')).toBe(false);
    cleanup();
    backend();
    show(without('shot.view'), <TaskContextPanel task={task} />);
    await screen.findByRole('region', { name: 'Plates and references' });
    expect(screen.queryByRole('region', { name: 'The shot' })).toBeNull();
  });

  it('a refused read says so in its own block', async () => {
    backend((c) => (path(c) === '/api/v1/versions/' ? { status: 500, body: { detail: 'Server error' } } : undefined));
    show(artist, <TaskContextPanel task={task} />);
    const work = await screen.findByRole('region', { name: 'Approved work on this shot' });
    expect(await within(work).findByText('This could not be loaded.')).toBeTruthy();
    expect(await screen.findByRole('list', { name: 'Plate' })).toBeTruthy();
  });
});

describe('What you need, elsewhere', () => {
  it('an asset task has no frames, and says when nothing is approved or attached, with the way to the asset', async () => {
    backend();
    show(artist, <TaskContextPanel task={assetTask} />);
    expect(await screen.findByText('Nothing approved on this asset yet.')).toBeTruthy();
    expect(await screen.findByText(/No plates or references on this asset yet/)).toBeTruthy();
    expect(screen.getByRole('link', { name: 'asset page' }).getAttribute('href')).toBe(`/assets/${assetTask.entity_id}`);
    expect(screen.queryByRole('region', { name: 'The shot' })).toBeNull();
  });

  it('a task on no shot or asset says there is nothing to gather, and asks nothing', () => {
    const { calls } = backend();
    show(artist, <TaskContextPanel task={{ ...task, entity_type: 'General', entity_id: null } as Task} />);
    expect(screen.getByText(/not on a shot or an asset/)).toBeTruthy();
    expect(calls).toHaveLength(0);
  });
});

describe('the task page', () => {
  const open = (user: User, at = `/tasks/${task.id}`) => show(user, <TaskWorkspace />, at, '/tasks/:taskId');

  it('an artist starts on What you need; someone who plans tasks on Time', async () => {
    backend();
    open(artist);
    expect((await screen.findByRole('tab', { name: 'What you need' })).getAttribute('aria-selected')).toBe('true');
    expect(await screen.findByRole('region', { name: 'Plates and references' })).toBeTruthy();
    cleanup();
    backend();
    open(lead);
    expect((await screen.findByRole('tab', { name: 'Time' })).getAttribute('aria-selected')).toBe('true');
    expect(screen.queryByRole('region', { name: 'Plates and references' })).toBeNull();
  });

  it('?tab= opens that section, for anyone; an unknown one falls back', async () => {
    backend();
    open(lead, `/tasks/${task.id}?tab=context`);
    expect((await screen.findByRole('tab', { name: 'What you need' })).getAttribute('aria-selected')).toBe('true');
    cleanup();
    backend();
    open(artist, `/tasks/${task.id}?tab=nonsense`);
    expect((await screen.findByRole('tab', { name: 'What you need' })).getAttribute('aria-selected')).toBe('true');
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import type React from 'react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Project } from '@/api/production/structure';
import { PROJECT_KEYS } from '@/api/production/structureRowKeys';
import type { TaskDetail } from '@/api/production/work';
import { TASK_KEYS, TASKDETAIL_KEYS, WORKPATH_KEYS } from '@/api/production/workRowKeys';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { notify } from '@/core/notifications/notify';
import { DirectoryFormPage } from '@/modules/directory/DirectoryFormPage';
import { projectsFormConfig } from '@/modules/production/structure/configs';
import { mockFetch } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { chooseValue, optionValues } from '@/test/select';
import type { User } from '@/types/identity';
import { foldersOf, TaskContextPanel, thisSystem } from '../TaskContext';

// CR-82 (C-114): docs/sync/tools/test_capture_work_folder.py, the artist reading tasks of a project with a work folder
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('production/_work_folder_flow.json');
const keys = (o: object) => Object.keys(o).sort();
const detail = (key: string) => flow[key].body as TaskDetail;
const onShot = detail('artist_task_detail');
const general = detail('artist_general_task_detail');
const artist = { id: 'artist', email: 'artist@example.test', permissions: ['task.view', 'shot.view', 'version.view', 'media.view'], is_superuser: false } as unknown as User;

function show(task: TaskDetail) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
      <AuthContext.Provider value={{ user: artist, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>
          <TaskContextPanel task={task} />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}
const empty = () => mockFetch((c) => ({ status: 200, body: new URL(c.url).pathname === '/api/v1/media/' ? [] : { count: 0, next: null, previous: null, results: [] } }));

beforeEach(() => tokenStorage.setTokens({ access: 'a', refresh: 'r' }));
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.restoreAllMocks();
});

describe('C-114: the captured answers', () => {
  it('a task’s detail is its list row and work_path; the list leaves it out', () => {
    expect(keys(onShot)).toEqual(keys(TASKDETAIL_KEYS));
    expect(keys(onShot.work_path as object)).toEqual(keys(WORKPATH_KEYS));
    for (const row of flow.artist_task_list.body.results) expect(keys(row)).toEqual(keys(TASK_KEYS));
  });

  it('the artist reads the project’s work folder, upper-cased and trimmed when set', () => {
    const seen = flow.artist_project_detail.body as Project;
    expect(keys(seen)).toEqual(keys(PROJECT_KEYS).filter((k) => !['budget_usd', 'render_folder', 'review_source_root', 'review_source_folder'].includes(k)));
    expect(seen).toMatchObject({ work_root: 'PROJECTS', work_folder: '{project}/{sequence}/{shot}/{department}' });
    expect(flow.folder_cleared_200.body).toMatchObject({ work_root: '', work_folder: '' });
  });

  it('a bad root or pattern is a 400 on its field; an artist cannot set it', () => {
    for (const [key, field] of [
      ['folder_unknown_token_400', 'work_folder'],
      ['folder_version_token_400', 'work_folder'],
      ['folder_dot_dot_400', 'work_folder'],
      ['folder_no_root_400', 'work_root'],
      ['root_unknown_400', 'work_root'],
      ['root_retired_400', 'work_root'],
    ] as const) {
      expect(flow[key].status, key).toBe(400);
      expect(Object.keys(flow[key].body).filter((k) => k !== 'error'), key).toEqual([field]);
    }
    expect(flow.artist_sets_folder_403.status).toBe(403);
  });

  it('null when a code of the pattern is missing on the task, or the work folder is off', () => {
    expect(detail('artist_asset_task_detail').work_path).toBeNull();
    expect(detail('artist_task_detail_off').work_path).toBeNull();
    expect(general.work_path).toEqual({ linux: '/mnt/linux/WRK/Editorial/WRK_EDIT', windows: '', mac: '' });
  });
});

describe('which folder comes first', () => {
  it('this computer’s system, Linux when it cannot tell', () => {
    expect(thisSystem('Win32')).toBe('windows');
    expect(thisSystem('MacIntel')).toBe('mac');
    expect(thisSystem('Linux x86_64')).toBe('linux');
    expect(thisSystem('')).toBe('linux');
  });

  it('this system’s folder, then the others, leaving out a system the root names none for', () => {
    const path = onShot.work_path as NonNullable<TaskDetail['work_path']>;
    expect(foldersOf(path, 'windows').map(([s]) => s)).toEqual(['windows', 'linux', 'mac']);
    expect(foldersOf(path, 'mac').map(([s]) => s)).toEqual(['mac', 'linux', 'windows']);
    expect(foldersOf(general.work_path as NonNullable<TaskDetail['work_path']>, 'windows')).toEqual([['linux', '/mnt/linux/WRK/Editorial/WRK_EDIT']]);
  });
});

describe('What you need: the work folder', () => {
  it('shows this computer’s folder first with the others, and copies one', async () => {
    empty();
    vi.spyOn(navigator, 'platform', 'get').mockReturnValue('Linux x86_64');
    const writeText = vi.spyOn(navigator.clipboard, 'writeText').mockResolvedValue(undefined);
    const info = vi.spyOn(notify, 'info').mockImplementation(() => undefined);
    show(onShot);

    const block = screen.getByRole('region', { name: 'Work folder' });
    const items = within(block).getAllByRole('listitem');
    expect(items.map((li) => li.textContent)).toEqual([
      'Linux (this computer)/mnt/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing',
      'WindowsP:\\WRK\\WRK_SQ010\\WRK_SH0010\\Compositing',
      'macOS/Volumes/projects/WRK/WRK_SQ010/WRK_SH0010/Compositing',
    ]);
    fireEvent.click(within(block).getByRole('button', { name: 'Copy the Windows folder' }));
    expect(writeText).toHaveBeenCalledWith('P:\\WRK\\WRK_SQ010\\WRK_SH0010\\Compositing');
    await waitFor(() => expect(info).toHaveBeenCalledWith('Windows folder copied.'));
  });

  it('says so when the folder could not be copied', async () => {
    empty();
    vi.spyOn(navigator.clipboard, 'writeText').mockRejectedValue(new Error('denied'));
    const error = vi.spyOn(notify, 'error').mockImplementation(() => undefined);
    show(onShot);

    fireEvent.click(screen.getAllByRole('button', { name: /^Copy the .* folder$/ })[0]);
    await waitFor(() => expect(error).toHaveBeenCalledWith('The folder could not be copied. Select it and copy it.'));
  });

  it('a task on no shot or asset still shows its folder', () => {
    empty();
    show(general);

    const block = screen.getByRole('region', { name: 'Work folder' });
    expect(within(block).getAllByRole('listitem')).toHaveLength(1);
    expect(block.textContent).toContain('/mnt/linux/WRK/Editorial/WRK_EDIT');
    expect(screen.queryByText(/nothing to gather/)).toBeNull();
  });

  it('no block when the project has no work folder', () => {
    empty();
    show(detail('artist_task_detail_off'));

    expect(screen.queryByRole('region', { name: 'Work folder' })).toBeNull();
    expect(screen.getByRole('region', { name: 'Plates and references' })).toBeTruthy();
  });
});

describe('the project form (C-114)', () => {
  const auth = loadSample('identity/_auth_flow.json');
  const admin = auth.me_admin.body as unknown as User;
  const project = flow.admin_project_detail.body as Project;
  const set = flow.folder_set_200.body as Project;
  const page = (at: string, ui: React.ReactElement) =>
    render(
      <MemoryRouter initialEntries={[at]}>
        <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
          <AuthContext.Provider value={{ user: admin, refreshUser: vi.fn() } as unknown as AuthContextValue}>
            <Routes>
              {ui}
              <Route path="/projects/:id" element={<div>opened</div>} />
            </Routes>
          </AuthContext.Provider>
        </QueryClientProvider>
      </MemoryRouter>
    );
  const edit = () => page(`/projects/${project.id}/edit`, <Route path="/projects/:id/edit" element={<DirectoryFormPage config={projectsFormConfig} />} />);
  const serve = (patch: string) =>
    mockFetch((c) => {
      if (c.method === 'PATCH') return { status: flow[patch].status, body: flow[patch].body };
      if (new URL(c.url).pathname === '/api/v1/publishing/storage-roots/') return { status: 200, body: flow.admin_storage_roots.body };
      return { status: 200, body: set };
    });

  it('offers the active storage roots, shows the folder as stored, and sends only the change', async () => {
    const { calls } = serve('folder_by_department_200');
    edit();
    const folder = (await screen.findByLabelText(/^Work folder: folder on the root/)) as HTMLInputElement;
    await waitFor(() => expect(folder.value).toBe('{project}/{sequence}/{shot}/{department}'));
    const root = screen.getByLabelText(/^Work folder: storage root/);
    await waitFor(() => expect((root as HTMLButtonElement).disabled).toBe(false));
    const offered = optionValues(root);
    expect(offered).toEqual(['', 'LINUXONLY', 'PROJECTS']); // as the server lists them; RETIRED is not active
    chooseValue(root, 'LINUXONLY');
    fireEvent.change(folder, { target: { value: '{project}/{department}/{task}' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    expect(await screen.findByText('opened')).toBeTruthy();
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ work_root: 'LINUXONLY', work_folder: '{project}/{department}/{task}' });
  });

  it('a refused pattern shows the server’s sentence under the field', async () => {
    serve('folder_version_token_400');
    edit();
    const folder = (await screen.findByLabelText(/^Work folder: folder on the root/)) as HTMLInputElement;
    await waitFor(() => expect(folder.value).not.toBe(''));
    fireEvent.change(folder, { target: { value: '{project}/{shot}/v{version:03}' } });
    fireEvent.click(screen.getByRole('button', { name: /save changes/i }));
    const sentence = (flow.folder_version_token_400.body as { work_folder: string[] }).work_folder[0];
    expect(await screen.findByText(sentence)).toBeTruthy();
  });

  it('a new project has no work folder fields', () => {
    mockFetch(() => ({ status: 200, body: { count: 0, next: null, previous: null, results: [] } }));
    page('/projects/new', <Route path="/projects/new" element={<DirectoryFormPage config={projectsFormConfig} />} />);
    expect(screen.getByLabelText(/^Name/)).toBeTruthy();
    expect(screen.queryByLabelText(/^Work folder/)).toBeNull();
  });
});

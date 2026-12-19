import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { DirectoryListPage } from '@/modules/directory/DirectoryListPage';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall, MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { useEpisodesListConfig, useSequencesListConfig } from '../../structure/lists';
import { useAssetsListConfig } from '../../work/assets';
import { useTasksListConfig } from '../../work/tasks';
import { chooseValue } from '@/test/select';

/**
 * "Bulk add sequences" in the steps of the shot manager: grid → Validate (batch duplicates, check-existence, a dry run
 * of the new rows) → Resolve (new, soft-deleted, active existing, batch duplicates, errors) → Preview → Execute →
 * Result. Every answer is a captured one.
 */
type Captured = { status: number; body: any; request: { body: any } };
const bulk = loadSample<Record<string, Captured>>('production/_bulk_cr48_flow.json');
const structure = loadSample<Record<string, Captured>>('production/_structure_flow.json');
const work = loadSample<Record<string, Captured>>('production/_work_flow.json');
const auth = loadSample('identity/_auth_flow.json');
const superuser = auth.me_admin.body as unknown as User;
const artist = auth.me_artist.body as unknown as User;
const standard = bulk.projects_detail_standard.body as { id: string; code: string };
const episodic = bulk.projects_detail_episodic.body as { id: string; code: string };

const path = (c: MockCall) => new URL(c.url).pathname;
/**
 * New codes start with the project's (`STD_SQ010`, CR-49), and each capture's codes start with its own project's: STD and
 * EPIC (this flow), ALPHA (_structure_flow.json), WORK (_work_flow.json). An answer from another capture is what the
 * backend would answer in the test's project once its codes carry that project's code instead.
 */
const CAPTURED_PROJECT = /^(STD|EPIC|ALPHA|WORK)_/;
const prefixed = <T,>(value: T, project: { code: string }): T =>
  JSON.parse(JSON.stringify(value), (key, v) => (key === 'code' && typeof v === 'string' ? `${project.code}_${v.replace(CAPTURED_PROJECT, '')}` : v));
const reply = (c: Captured, project?: { code: string }): MockReply => ({ status: c.status, body: project ? prefixed(c.body, project) : c.body });
const projectOf = (c: MockCall) => ((c.body as { project_id?: string }).project_id === episodic.id ? episodic : standard);
const posts = (calls: MockCall[], route: string) => calls.filter((c) => c.method === 'POST' && path(c) === `/api/v1/sequences/${route}/`);

function server({ dryRun, commit, update }: { dryRun: Captured; commit?: Captured; update?: { dryRun: Captured; commit: Captured } }) {
  return (c: MockCall): MockReply => {
    const p = path(c);
    if (c.method === 'POST' && p === '/api/v1/sequences/check-existence/') return reply(structure.sequences_check_existence, projectOf(c));
    if (c.method === 'POST' && p === '/api/v1/sequences/bulk-create/') return reply((c.body as { dry_run?: boolean }).dry_run ? dryRun : (commit ?? dryRun), projectOf(c));
    if (c.method === 'POST' && p === '/api/v1/sequences/bulk-update/' && update) return reply((c.body as { dry_run?: boolean }).dry_run ? update.dryRun : update.commit, projectOf(c));
    if (p === `/api/v1/projects/${standard.id}/`) return reply(bulk.projects_detail_standard);
    if (p === `/api/v1/projects/${episodic.id}/`) return reply(bulk.projects_detail_episodic);
    if (p === '/api/v1/episodes/') return reply(bulk.episodes_of_episodic);
    if (p === '/api/v1/sequences/') return reply(structure.sequences_list_after_bulk);
    return { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
  };
}

function renderList(projectId: string | undefined, user: User = superuser, useConfig: typeof useSequencesListConfig | typeof useEpisodesListConfig = useSequencesListConfig) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  function List() {
    return <DirectoryListPage config={(useConfig as typeof useSequencesListConfig)(projectId ? { projectId } : undefined)} />;
  }
  render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
        <MemoryRouter>
          <List />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>
  );
}

beforeEach(() => {
  localStorage.clear();
  tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  useProductionStore.setState({ activeProjectId: null });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
});

async function openManager() {
  const button = await screen.findByRole('button', { name: 'Bulk add sequences' });
  await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
  fireEvent.click(button);
  return screen.findByRole('dialog');
}
function upload(dialog: HTMLElement, text: string) {
  fireEvent.change(within(dialog).getByLabelText('CSV or Excel file'), { target: { files: [new File([text], 'rows.csv', { type: 'text/csv' })] } });
}
/** Rows pasted as text: no file, so a row that exists starts on Skip. */
async function paste(dialog: HTMLElement, text: string) {
  fireEvent.click(within(dialog).getByRole('button', { name: /Paste TSV/ }));
  fireEvent.change(await screen.findByLabelText('Rows to paste'), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Import Rows' }));
}
const pill = (dialog: HTMLElement, label: RegExp) => within(dialog).getByRole('button', { name: label });

describe('Bulk add sequences', () => {
  it('can be opened to full screen', async () => {
    mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok }));
    renderList(standard.id);
    const dialog = await openManager();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Full screen' }));
    expect(dialog.hasAttribute('data-fullscreen')).toBe(true);
  });

  it('is offered on the project, and on the Sequences page for the active project; not without sequence.create', async () => {
    mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok }));
    renderList(standard.id);
    expect(await screen.findByRole('button', { name: 'Bulk add sequences' })).toBeTruthy();
    expect(screen.queryByRole('button', { name: /^Bulk$/ })).toBeNull();
    cleanup();

    useProductionStore.setState({ activeProjectId: standard.id });
    renderList(undefined);
    expect(await screen.findByRole('button', { name: 'Bulk add sequences' })).toBeTruthy();
    cleanup();

    renderList(standard.id, artist);
    await screen.findByRole('table', { name: 'Sequences' });
    expect(screen.queryByRole('button', { name: 'Bulk add sequences' })).toBeNull();
  });

  it('validate sorts the rows into new, active existing and batch duplicates; execute creates the new and skips the rest', async () => {
    const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok, commit: bulk.sequences_create_commit }));
    renderList(standard.id);
    const dialog = await openManager();
    // SQ010 is in the project already (check-existence); SQ020 twice in the paste.
    await paste(dialog, 'code,name\nSQ010,Opening\nSQ020,Chase\nSQ020,Again\n');
    await within(dialog).findByDisplayValue('Chase');
    fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));

    expect(await within(dialog).findByText('Batch Validation Breakdown')).toBeTruthy();
    expect(posts(calls, 'check-existence')[0].body).toEqual({ project_id: standard.id, codes: ['STD_SQ010', 'STD_SQ020'] });
    // Only the row still new is dry-run.
    expect(posts(calls, 'bulk-create')[0].body).toEqual({ project_id: standard.id, dry_run: true, atomic: false, items: [{ code: 'STD_SQ020', action: 'create', data: { name: 'Chase' } }] });
    expect(pill(dialog, /New \(Create\)\s*1/)).toBeTruthy();
    expect(pill(dialog, /Active Existing\s*1/)).toBeTruthy();
    expect(pill(dialog, /Batch Duplicates\s*1/)).toBeTruthy();
    expect(pill(dialog, /Validation Errors\s*0/)).toBeTruthy();

    fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
    fireEvent.click(await within(dialog).findByRole('button', { name: /Execute Bulk Operation \(1\)/ }));
    await waitFor(() => expect(posts(calls, 'bulk-create')).toHaveLength(2));
    expect(posts(calls, 'bulk-create')[1].body).toEqual({
      project_id: standard.id,
      items: [
        { code: 'STD_SQ010', action: 'skip', data: {} },
        { code: 'STD_SQ020', action: 'create', data: { name: 'Chase' } },
        { code: 'STD_SQ020', action: 'skip', data: {} },
      ],
    });
    expect(await within(dialog).findByText(/2 created/)).toBeTruthy();
  });

  describe('Update Existing Entity', () => {
    const pasteAndUpdate = async (calls: MockCall[]) => {
      const dialog = await openManager();
      // SQ010 is in the project already; SQ020 is new.
      await paste(dialog, 'code,name,description\nSQ010,,Re-cut\nSQ020,Chase,\n');
      await within(dialog).findByDisplayValue('Chase');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      expect(await within(dialog).findByText('Batch Validation Breakdown')).toBeTruthy();
      expect(posts(calls, 'check-existence')).toHaveLength(1);
      chooseValue(within(dialog).getByRole('combobox', { name: /^What to do with/ }), 'update_existing');
      return dialog;
    };

    it('sends the filled-in cells of an existing row to bulk-update, after a dry run, and creates the new row', async () => {
      const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok, commit: bulk.sequences_create_commit, update: { dryRun: bulk.sequences_update_dry_run, commit: bulk.sequences_update_commit } }));
      renderList(standard.id);
      const dialog = await pasteAndUpdate(calls);

      fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
      expect(await within(dialog).findByText('Existing to Update')).toBeTruthy();
      // The dry run asks about the row to update only; its empty cell (name) is left out.
      expect(posts(calls, 'bulk-update')).toHaveLength(1);
      expect(posts(calls, 'bulk-update')[0].body).toEqual({ project_id: standard.id, dry_run: true, atomic: false, items: [{ code: 'STD_SQ010', description: 'Re-cut' }] });

      fireEvent.click(await within(dialog).findByRole('button', { name: /Execute Bulk Operation \(2\)/ }));
      await waitFor(() => expect(posts(calls, 'bulk-update')).toHaveLength(2));
      expect(posts(calls, 'bulk-update')[1].body).toEqual({ project_id: standard.id, dry_run: false, atomic: false, items: [{ code: 'STD_SQ010', description: 'Re-cut' }] });
      // The row set to update is not part of the create call.
      expect((posts(calls, 'bulk-create')[1].body as { items: unknown }).items).toEqual([{ code: 'STD_SQ020', action: 'create', data: { name: 'Chase' } }]);
      expect(await within(dialog).findAllByText('updated')).not.toHaveLength(0);
    });

    it('a row the backend would refuse to update is a validation error before anything is stored', async () => {
      const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok, update: { dryRun: bulk.sequences_update_not_bulk_updatable, commit: bulk.sequences_update_commit } }));
      renderList(standard.id);
      const dialog = await pasteAndUpdate(calls);

      fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
      expect((await within(dialog).findByRole('alert')).textContent).toMatch(/1 row cannot be updated/);
      expect(pill(dialog, /Validation Errors\s*1/)).toBeTruthy();
      expect(within(dialog).getByText('metadata: This field cannot be changed in bulk.')).toBeTruthy();
      expect(within(dialog).queryByText('Existing to Update')).toBeNull(); // still on the resolve step
      expect(posts(calls, 'bulk-update')).toHaveLength(1); // only the dry run
    });

    it('with every existing row left on Skip nothing is sent to bulk-update', async () => {
      const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok, commit: bulk.sequences_create_commit }));
      renderList(standard.id);
      const dialog = await openManager();
      await paste(dialog, 'code,name\nSQ010,Opening\nSQ020,Chase\n');
      await within(dialog).findByDisplayValue('Chase');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      await within(dialog).findByText('Batch Validation Breakdown');
      fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
      fireEvent.click(await within(dialog).findByRole('button', { name: /Execute Bulk Operation \(1\)/ }));
      await waitFor(() => expect(posts(calls, 'bulk-create')).toHaveLength(2));
      expect(posts(calls, 'bulk-update')).toHaveLength(0);
    });
  });

  describe('an uploaded file', () => {
    const both = { dryRun: bulk.sequences_create_dry_run_ok, commit: bulk.sequences_create_commit, update: { dryRun: bulk.sequences_update_dry_run, commit: bulk.sequences_update_commit } };

    it('adds the new codes and updates the ones that exist, each checked before anything is stored', async () => {
      const { calls } = mockFetch(server(both));
      renderList(standard.id);
      const dialog = await openManager();
      upload(dialog, 'code,name,description\nSQ010,,Re-cut\nSQ020,Chase,\n');
      await within(dialog).findByDisplayValue('Chase');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      await within(dialog).findByText('Batch Validation Breakdown');
      expect(posts(calls, 'bulk-update').map((c) => c.body)).toEqual([{ project_id: standard.id, dry_run: true, atomic: false, items: [{ code: 'STD_SQ010', description: 'Re-cut' }] }]);
      expect(within(dialog).queryByRole('button', { name: 'Upload again' })).toBeNull();

      fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
      fireEvent.click(await within(dialog).findByRole('button', { name: /Execute Bulk Operation \(2\)/ }));
      await waitFor(() => expect(posts(calls, 'bulk-update')).toHaveLength(2)); // the check is not repeated for the preview
      expect(posts(calls, 'bulk-update')[1].body).toMatchObject({ dry_run: false, items: [{ code: 'STD_SQ010', description: 'Re-cut' }] });
      expect((posts(calls, 'bulk-create')[1].body as { items: unknown }).items).toEqual([{ code: 'STD_SQ020', action: 'create', data: { name: 'Chase' } }]);
    });

    it('names each row that can’t be used by its number in the file, and takes the corrected file', async () => {
      const { calls } = mockFetch(server({ ...both, update: { dryRun: bulk.sequences_update_not_bulk_updatable, commit: bulk.sequences_update_commit } }));
      renderList(standard.id);
      const dialog = await openManager();
      // Row 3 is blank, row 5 has no code, row 6 repeats a code.
      upload(dialog, 'code,name,description\nSQ010,,Re-cut\n\nSQ020,Chase,\n,Nameless,\nSQ020,Again,\n');
      await within(dialog).findByDisplayValue('Chase');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      expect((await within(dialog).findByRole('alert')).textContent).toMatch(/^3 of 4 rows can’t be used as they are/);
      for (const [row, reason] of [
        ['row 2', 'metadata: This field cannot be changed in bulk.'],
        ['row 5', 'Entity code cannot be empty.'],
        ['row 6', "Duplicate code 'STD_SQ020' in this batch."],
      ]) {
        const line = within(dialog).getByText(row).closest('.grid') as HTMLElement;
        expect(within(line).getByText(reason)).toBeTruthy();
      }
      expect(within(dialog).getByText('row 4')).toBeTruthy();

      upload(dialog, 'code,name\nSQ020,Corrected\n');
      expect(await within(dialog).findByDisplayValue('Corrected')).toBeTruthy();
      expect(within(dialog).queryByDisplayValue('Chase')).toBeNull();
      expect(posts(calls, 'bulk-create').every((c) => (c.body as { dry_run?: boolean }).dry_run)).toBe(true);
    });

    it('a code twice in the file is sent once, also when every existing row is set to update', async () => {
      const { calls } = mockFetch(server({ ...both, dryRun: bulk.sequences_create_dry_run_ok }));
      renderList(standard.id);
      const dialog = await openManager();
      upload(dialog, 'code,description\nSQ010,One\nSQ010,Two\n');
      await within(dialog).findByDisplayValue('Two');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      await within(dialog).findByText('Batch Validation Breakdown');
      chooseValue(within(dialog).getByRole('combobox', { name: /^What to do with/ }), 'skip');
      chooseValue(within(dialog).getByRole('combobox', { name: /^What to do with/ }), 'update_existing');
      fireEvent.click(within(dialog).getByRole('button', { name: /Review Execution Preview/ }));
      expect(await within(dialog).findByRole('button', { name: /Execute Bulk Operation \(1\)/ })).toBeTruthy();
      expect((posts(calls, 'bulk-update')[0].body as { items: unknown }).items).toEqual([{ code: 'STD_SQ010', description: 'One' }]);
    });

    it('without the right to change them, rows that exist are left as they are', async () => {
      const { calls } = mockFetch(server(both));
      renderList(standard.id, { ...superuser, is_superuser: false, all_projects: true, permissions: ['sequence.view', 'sequence.create'] } as User);
      const dialog = await openManager();
      expect(within(dialog).getByText(/codes that exist are left as they are/)).toBeTruthy();
      upload(dialog, 'code,name\nSQ010,Opening\nSQ020,Chase\n');
      await within(dialog).findByDisplayValue('Chase');
      fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));
      await within(dialog).findByText('Batch Validation Breakdown');
      expect(posts(calls, 'bulk-update')).toHaveLength(0);
    });
  });

  it('a row the backend would refuse is a validation error before anything is stored', async () => {
    const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_episodic_dry_run }));
    renderList(episodic.id);
    const dialog = await openManager();
    upload(dialog, 'code,episode\nSQA,EP101\nSQB,\n');
    await within(dialog).findByDisplayValue('SQB');
    fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));

    expect(await within(dialog).findByText('Batch Validation Breakdown')).toBeTruthy();
    expect(posts(calls, 'bulk-create')[0].body.items).toEqual(prefixed(bulk.sequences_create_episodic_dry_run.request.body.items, episodic));
    expect(pill(dialog, /New \(Create\)\s*1/)).toBeTruthy();
    expect(pill(dialog, /Validation Errors\s*1/)).toBeTruthy();
    expect(within(dialog).getByText('episode: An episode is required for sequences on episodic projects.')).toBeTruthy();
    expect(posts(calls, 'bulk-create')).toHaveLength(1);
  });

  it('Load Template fills the grid with the project\'s own episode', async () => {
    mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok }));
    renderList(episodic.id);
    const dialog = await openManager();
    fireEvent.click(await within(dialog).findByRole('button', { name: /Load Template/ }));
    expect(await within(dialog).findByDisplayValue('SQ010')).toBeTruthy();
    expect(within(dialog).getAllByDisplayValue('EP101')).toHaveLength(3);
  });

  it('an unknown column is refused before anything is sent', async () => {
    const { calls } = mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok }));
    renderList(standard.id);
    const dialog = await openManager();
    upload(dialog, 'code,colour\nSQ010,red\n');
    expect(await within(dialog).findByText(/^Unknown column "colour"/)).toBeTruthy();
    expect(posts(calls, 'check-existence')).toHaveLength(0);
  });
});

describe('Bulk add episodes', () => {
  it('is offered on an episodic project only: a standard one has no episodes', async () => {
    mockFetch(server({ dryRun: bulk.sequences_create_dry_run_ok }));
    renderList(episodic.id, superuser, useEpisodesListConfig);
    const button = await screen.findByRole('button', { name: 'Bulk add episodes' });
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(button);
    const dialog = await screen.findByRole('dialog');
    expect(within(dialog).getByText(/Columns: code \(required\), name, description, season_number, episode_number, status, air_date, delivery_date\./)).toBeTruthy();
    fireEvent.click(await within(dialog).findByRole('button', { name: /Load Template/ }));
    expect(await within(dialog).findByDisplayValue('EP101')).toBeTruthy();
    cleanup();

    renderList(standard.id, superuser, useEpisodesListConfig);
    await screen.findByRole('table', { name: 'Episodes' });
    await waitFor(() => expect(screen.queryByRole('button', { name: 'Bulk add episodes' })).toBeNull());
  });
});

describe.each([
  {
    plural: 'assets',
    useConfig: useAssetsListConfig,
    existence: work.assets_check_existence,
    dryRun: bulk.assets_create_dry_run,
    csv: 'code,name,asset_type,category\nHERO,Hero,,Character\nPROP1,Prop,NOPE,\nPROP2,,,\n',
    errors: 2,
  },
  {
    plural: 'tasks',
    useConfig: useTasksListConfig,
    existence: work.tasks_check_existence,
    dryRun: bulk.tasks_create_dry_run,
    csv: 'code,title,entity_type,entity\nCOMP010,Comp,Shot,STD_SH010\nCOMP020,Comp,Shot,STD_SH999\n', // a shot is named by its code, as stored
    errors: 1,
  },
])('Bulk add $plural', ({ plural, useConfig, existence, dryRun, csv, errors }) => {
  it('validates on its own routes and shows the backend\'s refusals as validation errors', async () => {
    const { calls } = mockFetch((c) => {
      const p = path(c);
      if (c.method === 'POST' && p === `/api/v1/${plural}/check-existence/`) return reply(existence, standard);
      if (c.method === 'POST' && p === `/api/v1/${plural}/bulk-create/`) return reply(dryRun, standard);
      if (p === `/api/v1/projects/${standard.id}/`) return reply(bulk.projects_detail_standard);
      return { status: 200, body: { count: 0, next: null, previous: null, results: [] } };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    function List() {
      return <DirectoryListPage config={useConfig({ projectId: standard.id })} />;
    }
    render(
      <QueryClientProvider client={client}>
        <AuthContext.Provider value={{ user: superuser, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <MemoryRouter>
            <List />
          </MemoryRouter>
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    const button = await screen.findByRole('button', { name: `Bulk add ${plural}` });
    await waitFor(() => expect((button as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(button);
    const dialog = await screen.findByRole('dialog');
    upload(dialog, csv);
    await waitFor(() => expect(within(dialog).getAllByRole('row').length).toBeGreaterThan(1));
    fireEvent.click(within(dialog).getByRole('button', { name: /Validate/ }));

    expect(await within(dialog).findByText('Batch Validation Breakdown')).toBeTruthy();
    const dry = calls.find((c) => c.method === 'POST' && path(c) === `/api/v1/${plural}/bulk-create/`);
    expect((dry?.body as { items: unknown } | undefined)?.items).toEqual(prefixed(dryRun.request.body.items, standard));
    expect(pill(dialog, /New \(Create\)\s*1/)).toBeTruthy();
    expect(pill(dialog, new RegExp(`Validation Errors\\s*${errors}`))).toBeTruthy();
  });
});


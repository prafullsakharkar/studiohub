import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import {
  resolveBulkShotEpisode,
  normalizeEpisodeRef,
  buildEpisodeLookup,
  getBulkEpisodicPrompt,
  applyBulkSequenceCreate,
  buildBulkShotItems,
  buildBulkShotUpdates,
  ShotBulkManager,
} from '../ShotBulkManager';

const mockBulk = vi.hoisted(() => ({
  checkExistence: vi.fn(),
  bulkCreate: vi.fn(),
  bulkUpdate: vi.fn(),
  dryCreate: vi.fn(),
  dryUpdate: vi.fn(),
}));

/** What the backend's dry run answers: every row accepted, but for the codes in `refuse`. */
const dryRun = (refuse: Record<string, string> = {}) => async (_project: string, items: Array<{ code?: string }>) => ({
  results: items.map((it, index) => ({ index, id: null, code: it.code, status: refuse[it.code ?? ''] ? 'invalid' : 'created', success: !refuse[it.code ?? ''] })),
  errors: items.flatMap((it, row) => (refuse[it.code ?? ''] ? [{ row, field: 'status', message: refuse[it.code ?? ''] }] : [])),
});
vi.mock('@/api/production/bulkRoutes', async (original) => ({ ...(await original<object>()), shotBatch: { create: mockBulk.dryCreate, update: mockBulk.dryUpdate } }));

vi.mock('../../../hooks/useBulkShots', () => ({
  useBulkShots: () => ({
    checkExistence: mockBulk.checkExistence,
    bulkCreate: mockBulk.bulkCreate,
    bulkUpdate: mockBulk.bulkUpdate,
    isCheckingExistence: false,
    isBulkCreating: false,
  }),
}));

beforeEach(() => {
  mockBulk.checkExistence.mockReset();
  mockBulk.bulkUpdate.mockReset();
  mockBulk.dryCreate.mockReset().mockImplementation(dryRun());
  mockBulk.dryUpdate.mockReset().mockImplementation(dryRun());
  mockBulk.bulkCreate.mockReset();
  mockBulk.checkExistence.mockResolvedValue({ items: [] });
  mockBulk.bulkCreate.mockResolvedValue({
    operation_id: 'op-bulk-1',
    timestamp: new Date().toISOString(),
    summary: {
      total: 0,
      newCount: 0,
      existingCount: 0,
      softDeletedCount: 0,
      duplicateCount: 0,
      invalidCount: 0,
      createdCount: 0,
      recoveredCount: 0,
      skippedCount: 0,
      updatedCount: 0,
      failedCount: 0,
    },
    results: [],
    partial_success: false,
  });
});

describe('bulk shot creation on episodic projects', () => {
  it('resolves episode per row: row value beats bulk default beats sequence episode', async () => {
    const sequenceEpisodeMap = { SEQ_A: 'ep-101' };
    const rows = [{ episode_id: 'ep-102' }, {}, { sequence_code: 'SEQ_A' }];

    // Row value beats the bulk default.
    expect(
      resolveBulkShotEpisode(rows[0], {
        bulkDefaultEpisodeId: 'ep-101',
        sequenceEpisodeMap,
      })
    ).toBe('ep-102');

    // Empty row falls back to the bulk default.
    expect(
      resolveBulkShotEpisode(rows[1], {
        bulkDefaultEpisodeId: 'ep-101',
        sequenceEpisodeMap,
      })
    ).toBe('ep-101');

    // Sequence episode applies when neither row nor default is set.
    expect(resolveBulkShotEpisode(rows[2], { sequenceEpisodeMap })).toBe(
      'ep-101'
    );

    // Combined vector from the brief.
    const resolved = rows.map((row) =>
      resolveBulkShotEpisode(row, {
        bulkDefaultEpisodeId: 'ep-101',
        sequenceEpisodeMap,
      })
    );
    expect(resolved).toEqual(['ep-102', 'ep-101', 'ep-101']);

    // Nothing set anywhere resolves to undefined (router then 400s per item).
    expect(resolveBulkShotEpisode({}, {})).toBeUndefined();
  });

  it('normalizes grid-typed episode codes to ids via the episode lookup', async () => {
    const lookup = buildEpisodeLookup([
      { id: 'ep-101', code: 'EP101', name: 'Pilot' },
    ]);

    // A typed code resolves to the episode id before landing in payloads.
    expect(normalizeEpisodeRef('EP101', lookup)).toBe('ep-101');
    expect(normalizeEpisodeRef('ep-101', lookup)).toBe('ep-101');
    expect(
      resolveBulkShotEpisode(
        { episode_id: 'EP101' },
        { episodeLookup: lookup }
      )
    ).toBe('ep-101');

    // Unresolvable input passes through raw: the router accepts id-or-code
    // on episode fields, so the backend still has a chance to resolve it
    // instead of us dropping user input.
    expect(normalizeEpisodeRef('EP999', lookup)).toBe('EP999');
    expect(normalizeEpisodeRef('  ', lookup)).toBeUndefined();
  });

  it('withholds the sequence prompt while sequences are still unknown', async () => {
    const { rerender } = render(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        isEpisodic
        episodeId="ep-101"
        episodes={[{ id: 'ep-101', code: 'EP101', name: 'Pilot' }]}
        sequences={undefined}
      />
    );

    // Episodes present but sequences unknown: no prompt, no crash, grid intact.
    expect(screen.queryByText(/has no sequences yet/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/no episodes found/i)).not.toBeInTheDocument();
    expect(screen.getByText(/target episode: EP101/i)).toBeInTheDocument();
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();

    // Sequences load as known-empty: the create-sequence prompt now engages.
    rerender(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        isEpisodic
        episodeId="ep-101"
        episodes={[{ id: 'ep-101', code: 'EP101', name: 'Pilot' }]}
        sequences={[]}
      />
    );
    expect(screen.getByText(/has no sequences yet/i)).toBeInTheDocument();
  });

  it('wires the episodeCode prop into the bulk default', async () => {
    render(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        episodeCode="EP101"
        episodes={[{ id: 'ep-101', code: 'EP101', name: 'Pilot' }]}
        sequences={[{ code: 'SOL03_010', episode_id: 'ep-101' }]}
      />
    );

    // episodeCode alone enables episodic mode and resolves the default.
    expect(screen.getByText('Episode')).toBeInTheDocument();
    expect(screen.getByText(/target episode: EP101/i)).toBeInTheDocument();
  });

  it('does not demand sequence creation without linkage data', async () => {
    const episodes = [{ id: 'ep-101', code: 'EP101', name: 'Pilot' }];

    // Unknown sequence list (still loading / unwired): never prompt blind.
    expect(
      getBulkEpisodicPrompt({
        isEpisodic: true,
        episodes,
        sequences: undefined,
        bulkDefaultEpisodeId: 'ep-101',
      })
    ).toEqual({ kind: 'none' });

    // Candidates exist but none carry episode linkage: the data predates the
    // linkage contract, so treat sequences as present.
    expect(
      getBulkEpisodicPrompt({
        isEpisodic: true,
        episodes,
        sequences: [{ code: 'SOL03_010' }, { code: 'SOL03_020' }],
        bulkDefaultEpisodeId: 'ep-101',
      })
    ).toEqual({ kind: 'none' });

    // Some linkage exists but none under the target: prompt with context.
    expect(
      getBulkEpisodicPrompt({
        isEpisodic: true,
        episodes,
        sequences: [{ code: 'SOL03_010', episode_id: 'ep-102' }],
        bulkDefaultEpisodeId: 'ep-101',
      })
    ).toEqual({ kind: 'create-sequence', episodeId: 'ep-101' });
  });

  it('creates the missing episode inline and continues without losing grid rows', async () => {
    // Empty episode list must raise the create-episode prompt.
    expect(
      getBulkEpisodicPrompt({ isEpisodic: true, episodes: [], sequences: [] })
    ).toEqual({ kind: 'create-episode' });
    expect(
      getBulkEpisodicPrompt({
        isEpisodic: false,
        episodes: [],
        sequences: [],
      })
    ).toEqual({ kind: 'none' });

    const onCreateEpisode = vi.fn().mockResolvedValue({
      id: 'ep-201',
      code: 'EP201',
      name: 'New Ep',
    });
    const onCreateSequence = vi.fn().mockResolvedValue({
      id: 'seq-10',
      code: 'SOL03_090',
      episode_id: 'ep-201',
    });

    render(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        isEpisodic
        episodes={[]}
        sequences={[]}
        onCreateEpisode={onCreateEpisode}
        onCreateSequence={onCreateSequence}
      />
    );

    // Episodic grid renders the Episode column; standard grids do not.
    expect(screen.getByText('Episode')).toBeInTheDocument();
    expect(
      screen.getByText(/no episodes found for this project/i)
    ).toBeInTheDocument();
    // Pending grid rows survive underneath the prompt.
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /create episode/i }));
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. EP201/i), {
      target: { value: 'EP201' },
    });
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. The Arrival/i), {
      target: { value: 'New Ep' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save episode/i }));

    await waitFor(() =>
      expect(onCreateEpisode).toHaveBeenCalledWith(
        expect.objectContaining({
          project_id: 'proj-102',
          code: 'EP201',
          name: 'New Ep',
        })
      )
    );

    // Grid + phase intact: prompt dismissed, rows preserved, new default shown.
    await waitFor(() =>
      expect(
        screen.queryByText(/no episodes found for this project/i)
      ).not.toBeInTheDocument()
    );
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();
    expect(screen.getByDisplayValue('NK_010_040')).toBeInTheDocument();
    expect(screen.getByText(/target episode: EP201/i)).toBeInTheDocument();

    // Cascade: the new episode has no sequences, so the sequence prompt
    // takes over — create one under the new episode before executing.
    expect(screen.getByText(/has no sequences yet/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: /create sequence/i }));
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. SOL03_090/i), {
      target: { value: 'SOL03_090' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save sequence/i }));

    await waitFor(() =>
      expect(onCreateSequence).toHaveBeenCalledWith(
        expect.objectContaining({
          project_id: 'proj-102',
          episode_id: 'ep-201',
          code: 'SOL03_090',
        })
      )
    );
    await waitFor(() =>
      expect(screen.queryByText(/has no sequences yet/i)).not.toBeInTheDocument()
    );
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();

    // Execution proceeds with the new episode id on every item.
    fireEvent.click(
      screen.getByRole('button', { name: /validate & resolve cut sheet/i })
    );
    await waitFor(() => expect(mockBulk.checkExistence).toHaveBeenCalled());
    fireEvent.click(
      await screen.findByRole('button', { name: /review execution preview/i })
    );
    fireEvent.click(
      screen.getByRole('button', { name: /execute bulk operation/i })
    );
    await waitFor(() => expect(mockBulk.bulkCreate).toHaveBeenCalled());
    const payload = mockBulk.bulkCreate.mock.calls[0][0];
    expect(payload.project_id).toBe('proj-102');
    expect(payload.items.length).toBeGreaterThan(0);
    for (const item of payload.items) {
      expect(item.data.episode_id).toBe('ep-201');
    }
  });

  it('surfaces creation failures without losing the form or grid', async () => {
    const onCreateEpisode = vi
      .fn()
      .mockRejectedValue(new Error('Episode code already exists.'));

    render(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        isEpisodic
        episodes={[]}
        sequences={[]}
        onCreateEpisode={onCreateEpisode}
      />
    );

    fireEvent.click(screen.getByRole('button', { name: /create episode/i }));
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. EP201/i), {
      target: { value: 'EP201' },
    });
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. The Arrival/i), {
      target: { value: 'New Ep' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save episode/i }));

    await waitFor(() => expect(onCreateEpisode).toHaveBeenCalled());

    // Error surfaced, form kept open, grid intact — no silent dismissal and
    // no synthesized parent.
    expect(await screen.findByRole('alert')).toHaveTextContent(
      /episode code already exists/i
    );
    expect(screen.getByPlaceholderText(/e\.g\. EP201/i)).toBeInTheDocument();
    expect(
      screen.getByText(/no episodes found for this project/i)
    ).toBeInTheDocument();
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();
    expect(mockBulk.bulkCreate).not.toHaveBeenCalled();
  });

  it('prompts to create a sequence when the episode has none, preserving the operation', async () => {
    // Episode with zero sequences must raise the create-sequence prompt,
    // carrying the episode context for the sequence create.
    const prompt = getBulkEpisodicPrompt({
      isEpisodic: true,
      episodes: [{ id: 'ep-101', code: 'EP101', name: 'Pilot' }],
      sequences: [],
      bulkDefaultEpisodeId: 'ep-101',
    });
    expect(prompt).toEqual({ kind: 'create-sequence', episodeId: 'ep-101' });
    expect(
      getBulkEpisodicPrompt({
        isEpisodic: true,
        episodes: [{ id: 'ep-101', code: 'EP101', name: 'Pilot' }],
        sequences: [{ code: 'SOL03_010', episode_id: 'ep-101' }],
        bulkDefaultEpisodeId: 'ep-101',
      })
    ).toEqual({ kind: 'none' });

    const onCreateSequence = vi.fn().mockResolvedValue({
      id: 'seq-9',
      code: 'SOL03_090',
      episode_id: 'ep-101',
    });

    render(
      <ShotBulkManager
        projectId="proj-102"
        projectCode="SOL03"
        isOpen
        isEpisodic
        episodeId="ep-101"
        episodes={[{ id: 'ep-101', code: 'EP101', name: 'Pilot' }]}
        sequences={[]}
        onCreateSequence={onCreateSequence}
      />
    );

    expect(
      screen.getByText(/has no sequences yet/i)
    ).toBeInTheDocument();
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();

    // Blank one row's sequence so the created sequence has somewhere to land.
    const seqInputs = screen.getAllByDisplayValue('NK_010');
    fireEvent.change(seqInputs[0], { target: { value: '' } });

    fireEvent.click(screen.getByRole('button', { name: /create sequence/i }));
    fireEvent.change(screen.getByPlaceholderText(/e\.g\. SOL03_090/i), {
      target: { value: 'SOL03_090' },
    });
    fireEvent.click(screen.getByRole('button', { name: /save sequence/i }));

    // Sequence create carries the episode context into the call.
    await waitFor(() =>
      expect(onCreateSequence).toHaveBeenCalledWith(
        expect.objectContaining({
          project_id: 'proj-102',
          episode_id: 'ep-101',
          code: 'SOL03_090',
        })
      )
    );

    // Operation preserved: prompt dismissed, all rows intact, the blanked
    // row continues with the new sequence_code set.
    await waitFor(() =>
      expect(screen.queryByText(/has no sequences yet/i)).not.toBeInTheDocument()
    );
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();
    expect(screen.getByDisplayValue('SOL03_090')).toBeInTheDocument();

    // Helper keeps every row and fills only empty sequence_code cells.
    const kept = applyBulkSequenceCreate(
      [
        { code: 'A', sequence_code: 'KEEP' },
        { code: 'B', sequence_code: '' },
      ],
      { code: 'SOL03_090', episode_id: 'ep-101' }
    );
    expect(kept).toHaveLength(2);
    expect(kept[0].sequence_code).toBe('KEEP');
    expect(kept[1].sequence_code).toBe('SOL03_090');
  });

  it('keeps standard-project rendering and payloads free of episode keys', async () => {
    render(
      <ShotBulkManager
        projectId="proj-101"
        projectCode="NEB01"
        isOpen
      />
    );

    // No Episode column on standard projects.
    expect(screen.queryByText('Episode')).not.toBeInTheDocument();
    expect(screen.getByDisplayValue('NK_010_030')).toBeInTheDocument();

    // Standard payloads carry no episode keys (byte-identical to before).
    const items = buildBulkShotItems(
      [
        {
          code: 'NK_010_030',
          state: 'NEW',
          userAction: 'create',
          proposedData: { code: 'NK_010_030', sequence_code: 'NK_010' },
        } as any,
      ],
      {
        projectId: 'proj-101',
        projectCode: 'NEB01',
        defaultSequenceCode: 'NK_010',
        isEpisodic: false,
      }
    );
    expect(items).toHaveLength(1);
    expect(items[0].data.episode_id).toBeUndefined();
    expect(items[0].data.episode_code).toBeUndefined();
    expect(items[0].data.episode_name).toBeUndefined();
    expect('episode_id' in items[0].data).toBe(false);
  });
});

describe('bulk shots: the project code in front, and a sequence that exists', () => {
  // The grid starts with four sample shots in sequences NK_010 (three rows) and NK_020 (one).
  it('asks about codes with the project code in front, and a shot whose sequence is not the project\'s is a validation error', async () => {
    render(<ShotBulkManager projectId="proj-101" projectCode="NEB01" sequenceCodes={['NEB01_NK_010']} isOpen onClose={() => undefined} />);
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));

    await waitFor(() => expect(mockBulk.checkExistence).toHaveBeenCalled());
    // NK_010 is found as the project's NEB01_NK_010; the NK_020 shot is refused, so it is not even asked about.
    expect(mockBulk.checkExistence.mock.calls[0][0]).toMatchObject({ project_id: 'proj-101', codes: ['NEB01_NK_010_030', 'NEB01_NK_010_040', 'NEB01_NK_010_099'] });
    const errors = await waitFor(() => {
      const pill = screen.getAllByRole('button').find((b) => /Validation Errors\s*1/.test(b.textContent ?? ''));
      expect(pill).toBeTruthy();
      return pill as HTMLElement;
    });
    fireEvent.click(errors);
    expect(screen.getByText('Sequence NK_020 does not exist in this project. Create it first.')).toBeInTheDocument();
  });

  it('a shot with no sequence is refused too', async () => {
    render(<ShotBulkManager projectId="proj-101" projectCode="NEB01" sequenceCodes={[]} defaultSequenceCode="" isOpen onClose={() => undefined} />);
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    await waitFor(() => expect(screen.getAllByText(/Sequence NK_0\d0 does not exist in this project/).length).toBeGreaterThan(0));
    expect(mockBulk.checkExistence).toHaveBeenCalledWith(expect.objectContaining({ codes: [] }));
  });

  it('without the project\'s sequence list nothing is checked here (the backend still refuses an unknown sequence)', async () => {
    render(<ShotBulkManager projectId="proj-101" projectCode="NEB01" isOpen onClose={() => undefined} />);
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    await waitFor(() => expect(mockBulk.checkExistence).toHaveBeenCalled());
    expect(screen.queryByText(/does not exist in this project/)).not.toBeInTheDocument();
  });
});

describe('bulk shots: the sequence is sent as sequence_id', () => {
  const ctx = { projectId: 'proj-101', projectCode: 'NEB01', defaultSequenceCode: 'NEB01_010', isEpisodic: false };
  const item = (proposedData: Record<string, unknown>) => ({ code: 'NEB01_SH010', state: 'NEW', userAction: 'create', proposedData }) as any;

  it('a typed sequence goes as sequence_id (the backend drops sequence_code, so the shot kept no sequence)', () => {
    const [sent] = buildBulkShotItems([item({ code: 'NEB01_SH010', sequence_code: 'NEB01_SQ010', name: 'Opening' })], ctx);
    expect(sent.data).toMatchObject({ sequence_id: 'NEB01_SQ010', name: 'Opening', project_id: 'proj-101' });
    expect('sequence_code' in sent.data).toBe(false);
  });

  it('a row with no sequence falls back to the default sequence', () => {
    const [sent] = buildBulkShotItems([item({ code: 'NEB01_SH010' })], ctx);
    expect((sent.data as any).sequence_id).toBe('NEB01_010');
  });

  it('episodic payloads carry it too', () => {
    const [sent] = buildBulkShotItems([item({ code: 'NEB01_SH010', sequence_code: 'NEB01_SQ010' })], { ...ctx, isEpisodic: true, bulkDefaultEpisodeId: 'ep-1', episodesById: { 'ep-1': { id: 'ep-1', code: 'EP101' } } });
    expect(sent.data).toMatchObject({ sequence_id: 'NEB01_SQ010', episode_id: 'ep-1' });
    expect('sequence_code' in sent.data).toBe(false);
  });
});

describe('bulk shots: Update Existing Entity', () => {
  const row = (state: string, userAction: string, proposedData: Record<string, unknown>) => ({ code: String(proposedData.code), state, userAction, proposedData }) as any;

  it('sends the code and the cells the row filled in, with the sequence as sequence_id', () => {
    const updates = buildBulkShotUpdates([
      row('EXISTS', 'update_existing', { code: 'NEB01_SH010', name: 'Recut', sequence_code: 'NEB01_SQ010', status: 'In Progress', frame_in: 1001, frame_out: 1100, handle_frames: 8, priority: 'High', notes: 'x', department: 'FX' }),
    ]);
    // Priority, notes and department are not shot fields the backend updates in bulk: they are not sent.
    expect(updates).toEqual([{ code: 'NEB01_SH010', name: 'Recut', status: 'In Progress', frame_in: 1001, frame_out: 1100, handle_frames: 8, sequence_id: 'NEB01_SQ010' }]);
  });

  it('leaves an empty cell as it is: no name, no sequence, no default episode', () => {
    const updates = buildBulkShotUpdates([row('EXISTS', 'update_existing', { code: 'NEB01_SH010', name: '', sequence_code: '', frame_in: '', frame_out: 1100 })]);
    expect(updates).toEqual([{ code: 'NEB01_SH010', frame_out: 1100 }]);
  });

  it('only rows set to update are updated', () => {
    const updates = buildBulkShotUpdates([
      row('EXISTS', 'skip', { code: 'A', name: 'x' }),
      row('NEW', 'create', { code: 'B', name: 'y' }),
      row('SOFT_DELETED', 'recover', { code: 'C', name: 'z' }),
      row('EXISTS', 'update_existing', { code: 'D', name: 'w' }),
    ]);
    expect(updates.map((u) => u.code)).toEqual(['D']);
  });

  it('an episode typed on the row goes as episode_id (a code is looked up)', () => {
    const updates = buildBulkShotUpdates([row('EXISTS', 'update_existing', { code: 'D', episode_id: 'EP101' })], { episodeLookup: { EP101: { id: 'ep-1', code: 'EP101' } } });
    expect(updates).toEqual([{ code: 'D', episode_id: 'ep-1' }]);
  });

  it('the create call does not carry a row set to update', () => {
    const items = buildBulkShotItems([row('EXISTS', 'update_existing', { code: 'D', name: 'w' }), row('NEW', 'create', { code: 'E', name: 'v' })], { projectId: 'p', projectCode: 'NEB01', defaultSequenceCode: 'S', isEpisodic: false });
    expect(items.map((i) => i.code)).toEqual(['E']);
  });
});

describe('bulk shots: an uploaded file', () => {
  const upload = (text: string) => fireEvent.change(screen.getByLabelText('CSV or Excel file'), { target: { files: [new File([text], 'shots.csv', { type: 'text/csv' })] } });
  const existing = (...codes: string[]) => ({ items: codes.map((code) => ({ code, state: 'EXISTS' })) });
  const manager = (props: object = {}) => render(<ShotBulkManager projectId="proj-101" projectCode="NEB01" sequenceCodes={['NEB01_SQ010']} canUpdate isOpen onClose={() => undefined} {...props} />);

  it('takes the place of the sample rows, adds new shots and updates the ones that exist without asking for their sequence', async () => {
    mockBulk.checkExistence.mockResolvedValue(existing('NEB01_SH010'));
    mockBulk.bulkUpdate.mockResolvedValue({ summary: { updatedCount: 1, failedCount: 0 }, results: [] });
    manager();
    upload('code,name,description,sequence,frame_in,frame_out\nSH010,,Re-cut,,,\nSH020,Leap,,SQ010,1001,1001\n');
    expect(await screen.findByDisplayValue('Leap')).toBeInTheDocument();
    expect(screen.queryByDisplayValue('NK_010_030')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    fireEvent.click(await screen.findByRole('button', { name: /review execution preview/i }));
    expect(mockBulk.dryUpdate).toHaveBeenCalledWith('proj-101', [{ code: 'NEB01_SH010', description: 'Re-cut' }], { dry_run: true, atomic: false });
    fireEvent.click(await screen.findByRole('button', { name: /execute bulk operation \(2\)/i }));
    await waitFor(() => expect(mockBulk.bulkUpdate).toHaveBeenCalled());
    expect(mockBulk.bulkUpdate.mock.calls[0][0].items).toEqual([{ code: 'NEB01_SH010', description: 'Re-cut' }]);
    // A shot of one frame is a shot.
    expect(mockBulk.bulkCreate.mock.calls[0][0].items).toMatchObject([{ code: 'NEB01_SH020', action: 'create', data: { name: 'Leap', sequence_id: 'NEB01_SQ010', frame_in: 1001, frame_out: 1001 } }]);
  });

  it('says what is wrong with each row before anything is stored: here, or by the backend’s dry run', async () => {
    mockBulk.checkExistence.mockResolvedValue(existing('NEB01_SH010'));
    mockBulk.dryUpdate.mockImplementation(dryRun({ NEB01_SH010: 'No such status.' }));
    mockBulk.dryCreate.mockImplementation(dryRun({ NEB01_SH040: 'Not a status.' }));
    manager();
    upload('code,name,sequence,status\nSH010,,,Nope\nSH020,Leap,SQ999,\nSH030,,,\nSH040,,SQ010,Nope\n,No code,SQ010,\n');
    await screen.findByDisplayValue('Leap');
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    expect((await screen.findByRole('alert')).textContent).toMatch(/^5 of 5 rows can’t be used as they are.*upload it again\.$/);
    for (const [row, reason] of [
      ['row 2', 'status: No such status.'],
      ['row 3', 'Sequence SQ999 does not exist in this project. Create it first.'],
      ['row 4', 'A shot needs a sequence.'],
      ['row 5', 'status: Not a status.'],
      ['row 6', 'Entity code cannot be empty.'],
    ]) {
      expect(within(screen.getByText(row).closest('.grid') as HTMLElement).getByText(reason)).toBeInTheDocument();
    }
    expect(mockBulk.bulkCreate).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Upload again' })).toBeInTheDocument();
  });

  it('leaves existing shots as they are without the right to change them, and says why a check failed', async () => {
    mockBulk.checkExistence.mockResolvedValue(existing('NEB01_SH010'));
    manager({ canUpdate: false });
    upload('code,name\nSH010,New name\n');
    await screen.findByDisplayValue('New name');
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    await screen.findByText('Batch Validation Breakdown');
    expect(mockBulk.dryUpdate).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole('button', { name: /Back to Grid/ }));
    mockBulk.checkExistence.mockRejectedValue(new Error('down'));
    fireEvent.click(screen.getByRole('button', { name: /Validate/ }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
  });
});

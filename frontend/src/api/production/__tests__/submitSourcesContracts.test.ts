import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import type { ReviewMedia, ReviewMediaFramesResult, Version } from '../review';
import type { Task } from '../work';

/**
 * Submitting from an image sequence or studio storage (CR-77, docs/production/CONTRACTS.md C-106 and C-107), pinned to the
 * capture made on the pytest test database: docs/sync/samples/production/_submit_sources_flow.json.
 */
type Captured = { status: number; body: unknown };
const flow = loadSample<Record<string, Captured>>('production/_submit_sources_flow.json');
const version = (key: string) => flow[key].body as Version;
const row = (key: string) => flow[key].body as ReviewMedia;
const text = (key: string) => JSON.stringify(flow[key].body);

describe('C-106: one source per submit', () => {
  it('refuses none, or two, with one sentence', () => {
    for (const key of ['submit_no_source_400', 'submit_two_sources_400']) {
      expect(flow[key].status).toBe(400);
      expect((flow[key].body as { detail: string[] }).detail).toEqual(["Give a file, a sequence, or a path in the project's review folder."]);
    }
  });

  it('a sequence: the version in Pending Review, with its upload row taking frames', () => {
    expect(flow.submit_sequence_202.status).toBe(202);
    const made = version('submit_sequence_202');
    expect(made).toMatchObject({ status: 'Pending Review', version_number: 'v001' });
    expect(made.review_media_job).toMatchObject({ kind: 'sequence', status: 'uploading' });
    expect(made.review_media).toBeNull();
    expect((flow.task_after_sequence.body as Task).status).toBe('Pending Review');
  });

  it('refuses a bad sequence on its field, and asks for every field of one', () => {
    expect(flow.submit_sequence_bad_extension_400.status).toBe(400);
    expect(Object.keys(flow.submit_sequence_bad_extension_400.body as object)).toContain('extension');
    expect(Object.keys(flow.submit_sequence_missing_fields_400.body as object)).toEqual(expect.arrayContaining(['extension', 'first_frame', 'last_frame']));
  });

  it('the frames follow on the row: counted, refused when sent twice, then completed', () => {
    expect(flow.frames_part.body as ReviewMediaFramesResult).toMatchObject({ frames_received: 1, frames_expected: 3 });
    expect(flow.frames_again_400.status).toBe(400);
    expect(text('frames_again_400')).toContain('frame 1001 was already sent.');
    expect(flow.frames.body as ReviewMediaFramesResult).toMatchObject({ frames_received: 3, frames_expected: 3 });
    expect(flow.complete.status).toBe(202);
    expect(row('complete').status).toBe('queued');
  });

  it('a half-sent upload is cancelled and opened again on the same version', () => {
    const waiting = (flow.newest_while_uploading.body as { results: Version[] }).results[0];
    expect(waiting.review_media_job?.status).toBe('uploading');
    expect(flow.cancel_upload.status).toBe(204);
    expect(flow.open_sequence_on_version.status).toBe(201);
    expect(row('open_sequence_on_version')).toMatchObject({ status: 'uploading', version_id: waiting.id });
  });
});

describe('C-107: a render in the project review folder', () => {
  it('makes the version and queues the copy, naming no directory', () => {
    expect(flow.submit_storage_202.status).toBe(202);
    expect(version('submit_storage_202').review_media_job).toMatchObject({ kind: 'sequence', status: 'queued', source: 'storage_path' });
    expect((flow.task_after_storage.body as Task).status).toBe('Pending Review');
    expect(JSON.stringify(flow)).not.toContain('shows/sub/renders');
  });

  it('refuses a path outside the folder and a pattern without its range, on their field', () => {
    expect(Object.keys(flow.submit_path_outside_folder_400.body as object)).toContain('path');
    expect(Object.keys(flow.submit_pattern_without_range_400.body as object)).toContain('first_frame');
  });
});

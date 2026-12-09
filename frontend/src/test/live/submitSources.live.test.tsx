import fs from 'node:fs';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { reviewMediaApi, versionsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { projectScopedApi, projectsApi, sequencesApi } from '@/api/production/structure';
import { shotsApi, tasksApi } from '@/api/production/work';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { authService } from '@/modules/auth/services/AuthService';
import { SubmitReviewButton } from '@/modules/production/work/SubmitReview';
import { freshTotp, live } from './liveBackend';

/**
 * CR-77 against a REAL backend started with SYNC_LIVE_MEDIA=1 (the harness's thread makes the copies with the host's
 * ffmpeg). The artist submits a render from the project's review folder from the Submit for review dialog, and an
 * image sequence whose frames follow on the row the submit opened. Each time the task waits for review and the
 * copy is made. The sequence's frames go by Node's fetch: jsdom's File loses its bytes in Node's Request (see
 * reviewMedia.live), so the dialog's frame picker is covered by the jsdom tests. Skipped without SYNC_LIVE_MEDIA.
 */
const uid = `${Date.now().toString(36)}`.toUpperCase();
const fixture = {} as { project: string; tasks: string[] };
const studio = live.media?.studio;
const T = { timeout: 20000 };

async function signIn(who: 'manager' | 'artist') {
  tokenStorage.clearTokens();
  const outcome = await authService.login(live.users[who]);
  if (who === 'manager') {
    if (outcome.status !== 'mfa_required') throw new Error('expected an MFA challenge for the manager');
    await authService.completeMfaLogin({ challenge: outcome.challenge, code: await freshTotp(live.manager.secret) });
  } else if (outcome.status === 'mfa_required') throw new Error('the artist unexpectedly needs MFA');
}

/** The frames by Node's fetch, in one part. */
async function sendFrames(mediaId: string) {
  const boundary = `----live-submit-sources-${uid}`;
  const pieces: Buffer[] = [];
  for (let n = 1001; n <= 1008; n += 1) {
    const name = `live_comp.${n}.exr`;
    pieces.push(Buffer.from(`--${boundary}\r\nContent-Disposition: form-data; name="frames"; filename="${name}"\r\nContent-Type: image/x-exr\r\n\r\n`));
    pieces.push(fs.readFileSync(`${live.media?.sequence}/${name}`), Buffer.from('\r\n'));
  }
  pieces.push(Buffer.from(`--${boundary}--\r\n`));
  const response = await fetch(`${live.url}/api/v1/review-media/${mediaId}/frames/`, {
    method: 'POST',
    headers: { Authorization: `Bearer ${tokenStorage.getAccessToken()}`, 'Content-Type': `multipart/form-data; boundary=${boundary}` },
    body: Buffer.concat(pieces),
  });
  return response.status;
}

/** The task's one version, once its copy is ready. */
async function readyVersion(taskId: string): Promise<Version> {
  await waitFor(
    async () => {
      const [version] = (await versionsApi.list({ task_id: taskId, page_size: 5 })).results;
      expect(version?.review_media?.status).toBe('ready');
    },
    { timeout: 90000, interval: 1000 },
  );
  const { results } = await versionsApi.list({ task_id: taskId, page_size: 5 });
  expect(results).toHaveLength(1);
  return results[0];
}

beforeEach(() => localStorage.clear());
afterEach(() => cleanup());
afterAll(() => tokenStorage.clearTokens());

describe.skipIf(!studio)('submitting a sequence or a render on studio storage against a live backend (CR-77)', () => {
  beforeAll(async () => {
    await signIn('manager');
    const project = await projectsApi.create({ code: `SB${uid}`, name: 'Live submit sources', workflow_type: 'standard' });
    const artist = await projectScopedApi.addMember(project.id, { email: live.users.artist.email, role: 'Artist' });
    await projectsApi.update(project.id, { review_source_root: studio?.root, review_source_folder: 'shots/live' });
    const sequence = await sequencesApi.create({ project: project.id, code: `${project.code}_SQ`, name: 'Sequence' });
    const shot = await shotsApi.create({ project: project.id, code: `${project.code}_SH`, sequence_id: sequence.id, name: 'Submit shot' });
    const tasks = [];
    for (const name of ['LIGHT', 'COMP']) {
      const task = await tasksApi.create({ project: project.id, code: `${project.code}_${name}`, title: name, entity_type: 'Shot', entity_id: shot.id, assignee: artist.user_id, status: 'In Progress' });
      tasks.push(task.id);
    }
    Object.assign(fixture, { project: project.id, tasks });
  }, 120000);

  it('the dialog submits a render from the review folder: the task waits for review and the copy is made', async () => {
    await signIn('artist');
    const task = await tasksApi.get(fixture.tasks[0]);
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter>
          <AuthProvider>
            <SubmitReviewButton task={task} />
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(await screen.findByRole('button', { name: `Submit ${task.code} for review` }, T));
    const dialog = within(await screen.findByRole('dialog', {}, T));
    fireEvent.click(dialog.getByRole('tab', { name: 'On studio storage' }));
    fireEvent.change(dialog.getByLabelText("Path in the project's review folder"), { target: { value: 'comp/v001/live_comp.%04d.exr' } });
    fireEvent.change(dialog.getByLabelText('First frame'), { target: { value: '1001' } });
    fireEvent.change(dialog.getByLabelText('Last frame'), { target: { value: '1008' } });
    fireEvent.change(dialog.getByLabelText('Note'), { target: { value: 'Light v1' } });
    const submit = dialog.getByRole('button', { name: 'Submit for review' }) as HTMLButtonElement;
    await waitFor(() => expect(submit.disabled).toBe(false), T);
    fireEvent.click(submit);
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull(), T);

    const version = await readyVersion(task.id);
    expect(version).toMatchObject({ status: 'Pending Review', notes: 'Light v1' });
    expect(version.review_media).toMatchObject({ kind: 'sequence', source: 'storage_path' });
    expect((await tasksApi.get(task.id)).status).toBe('Pending Review');
  }, 150000);

  it('a sequence: the submit opens the row, the frames follow, and the copy is made', async () => {
    await signIn('artist');
    const taskId = fixture.tasks[1];
    const made = await tasksApi.submit(taskId, { sequence: { name: 'live_comp', extension: 'exr', first_frame: 1001, last_frame: 1008 } }, 'Comp v1');
    expect(made.review_media_job).toMatchObject({ kind: 'sequence', status: 'uploading' });
    expect((await tasksApi.get(taskId)).status).toBe('Pending Review');
    expect(await sendFrames(made.review_media_job?.id as string)).toBe(200);
    await reviewMediaApi.complete(made.review_media_job?.id as string);

    const version = await readyVersion(taskId);
    expect(version).toMatchObject({ id: made.id, status: 'Pending Review', notes: 'Comp v1' });
    expect(version.review_media).toMatchObject({ kind: 'sequence', sequence: { name: 'live_comp', extension: 'exr', first_frame: 1001, last_frame: 1008, frames_received: 8 } });
  }, 150000);
});

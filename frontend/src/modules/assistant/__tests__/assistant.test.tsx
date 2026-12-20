import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter, useLocation } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, type MockInstance, vi } from 'vitest';
import type { Answer } from '@/api/assistant/assistant';
import { AuthContext } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { useProductionStore } from '@/core/production/useProductionStore';
import { loadSample } from '@/test/samples';
import { AnswerView } from '../AnswerView';
import { AssistantButton } from '../AssistantButton';

/** The assistant's chat (CR-102), served from docs/sync/samples/assistant/_chat_flow.json. */
type Said = { request: { message: string; project_id: string }; lines: string[] };
const flow = loadSample<{ counts: Said; hours: Said; list: Said; record: Said; not_found: Said; conversations: { results: { id: string; title: string }[] }; conversation: { messages: { question: string }[] }; hidden: { status: number; body: unknown } }>('assistant/_chat_flow.json');
/** Step-by-step answers, recorded the same way. */
const further = loadSample<{ tied: { lines: string[] } }>('assistant/_further_flow.json');
const PROJECT = flow.counts.request.project_id;
const PAST = flow.conversations.results[0];
const answerOf = (said: Said): Answer => JSON.parse(said.lines.at(-1) as string).answer;

interface Asked {
  path: string;
  method: string;
  body: any;
  signal: AbortSignal | null;
  token: string | null;
}
let asked: Asked[];
/** What `POST chat` answers, one per question; a function may hold its answer back. */
let replies: (() => Promise<Response> | Response)[];
let offered: () => Response;
/** What `POST changes/{id}/confirm|cancel` answers, one per press. */
let decisions: (() => Promise<Response> | Response)[];

const lines = (...all: string[]) => () => new Response(`${all.join('\n')}\n`, { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } });
const error = (code: string) => lines('{"step": "choosing"}', JSON.stringify({ error: code }));
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

beforeEach(() => {
  asked = [];
  replies = [];
  decisions = [];
  offered = () => new Response(null, { status: 204 });
  tokenStorage.setAccessToken('first');
  tokenStorage.setRefreshToken('refresh');
  useProductionStore.setState({ activeProjectId: PROJECT });
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const request = input instanceof Request ? input : new Request(input as string, init);
    const text = await request.clone().text();
    const path = new URL(request.url).pathname;
    asked.push({ path, method: request.method, body: text ? JSON.parse(text) : undefined, signal: request.signal, token: request.headers.get('authorization') });
    if (path === '/assistant/v1/me') return offered();
    if (path === '/assistant/v1/conversations') return json(flow.conversations);
    if (path === `/assistant/v1/conversations/${PAST.id}`) return request.method === 'DELETE' ? new Response(null, { status: 204 }) : json(flow.conversation);
    if (path === '/api/v1/auth/refresh/') return json({ access: 'second', refresh: 'refresh2' });
    if (path === '/assistant/v1/chat') return (replies.shift() as () => Response)();
    if (path.startsWith('/assistant/v1/changes/')) return (decisions.shift() as () => Response)();
    throw new Error(`unexpected ${request.method} ${path}`);
  });
});
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

const Where = () => <span data-testid="path">{useLocation().pathname}</span>;

function draw(permissions: string[] = ['assistant.use']) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const auth = { user: { id: 'u1', permissions, is_superuser: false, project_memberships: [{ project_id: PROJECT, status: 'active' }] } } as any;
  return render(
    <QueryClientProvider client={client}>
      <AuthContext.Provider value={auth}>
        <MemoryRouter>
          <AssistantButton />
          <Where />
        </MemoryRouter>
      </AuthContext.Provider>
    </QueryClientProvider>,
  );
}

async function openPanel() {
  const drawn = draw();
  fireEvent.click(await screen.findByRole('button', { name: 'Assistant' }));
  return drawn;
}
function say(text: string) {
  fireEvent.change(screen.getByLabelText('Your question'), { target: { value: text } });
  fireEvent.keyDown(screen.getByLabelText('Your question'), { key: 'Enter' });
}
const chats = () => asked.filter((one) => one.path === '/assistant/v1/chat');

describe('who sees the assistant', () => {
  it('a person without assistant.use: no button, and the service is not even asked', async () => {
    draw(['task.view']);
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole('button', { name: 'Assistant' })).toBeNull();
    expect(asked).toEqual([]);
  });

  it.each([
    ['refuses the person', () => json({ error: 'not_offered' }, 403)],
    ['is not installed (the web server answers with its page)', () => new Response('<!doctype html>', { status: 200, headers: { 'Content-Type': 'text/html' } })],
    ['is not running', () => json({ error: 'unreachable' }, 502)],
  ])('no button when the service %s', async (_, reply) => {
    offered = reply;
    draw();
    await waitFor(() => expect(asked.length).toBeGreaterThan(0));
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole('button', { name: 'Assistant' })).toBeNull();
  });
});

describe('asking', () => {
  it("sends the question with the toolbar's project and the person's token, and shows the counts", async () => {
    replies = [lines(...flow.counts.lines)];
    await openPanel();
    say('How many tasks per department?');
    expect(await screen.findByText('There are 5 tasks in MIRAGE.')).toBeTruthy();
    expect(chats()[0]).toMatchObject({ token: 'Bearer first', body: { message: 'How many tasks per department?', project_id: PROJECT, conversation_id: null } });
    const row = within(screen.getByRole('table')).getByText('Compositing').closest('tr') as HTMLElement;
    expect(within(row).getByText('2')).toBeTruthy();
  });

  it('goes on in the same conversation, and starts another when asked to', async () => {
    replies = [lines(...flow.counts.lines), lines(...flow.list.lines), lines(...flow.not_found.lines)];
    await openPanel();
    say('one');
    await screen.findByText('There are 5 tasks in MIRAGE.');
    say('two');
    await screen.findByText('There are 2 overdue tasks in MIRAGE.');
    expect(chats()[1].body.conversation_id).toBe(PAST.id);
    fireEvent.click(screen.getByRole('button', { name: 'New conversation' }));
    expect(screen.queryByText('There are 5 tasks in MIRAGE.')).toBeNull();
    say('three');
    await screen.findByText("I can't find SH999 in MIRAGE.");
    expect(chats()[2].body.conversation_id).toBeNull();
  });

  it('a record opens its page, and the panel stays with its conversation', async () => {
    replies = [lines(...flow.record.lines)];
    await openPanel();
    say('SH010_COMP');
    fireEvent.click(await screen.findByRole('link', { name: 'Open the page' }));
    expect(screen.getByTestId('path').textContent).toBe(answerOf(flow.record).link);
    expect(screen.getByText(/^Task SH010_COMP/)).toBeTruthy();
  });

  it('Stop ends the request and says so; the next question works', async () => {
    let ended = false;
    replies = [
      () => {
        asked.at(-1)?.signal?.addEventListener('abort', () => {
          ended = true;
        });
        return new Promise((_, reject) => asked.at(-1)?.signal?.addEventListener('abort', () => reject(new DOMException('aborted', 'AbortError'))));
      },
      lines(...flow.counts.lines),
    ];
    await openPanel();
    say('one');
    expect((await screen.findByRole('status')).textContent).toBe('Working out what you need…');
    await waitFor(() => expect(chats()).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: 'Stop' }));
    expect(await screen.findByText('Stopped.')).toBeTruthy();
    expect(ended).toBe(true);
    say('two');
    expect(await screen.findByText('There are 5 tasks in MIRAGE.')).toBeTruthy();
  });

  it('while others are first, says how many questions are ahead, and then what it does as usual', async () => {
    let line: (text: string) => void = () => undefined;
    const stream = new ReadableStream<Uint8Array>({
      start: (controller) => {
        line = (text) => controller.enqueue(new TextEncoder().encode(`${text}\n`));
      },
    });
    replies = [() => new Response(stream, { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } })];
    await openPanel();
    say('one');
    for (const [sent, shown] of [
      ['{"step": "choosing"}', 'Working out what you need…'],
      ['{"step": "choosing", "ahead": 2}', 'Waiting: 2 questions ahead of yours…'],
      ['{"step": "choosing", "ahead": 1}', 'Waiting: 1 question ahead of yours…'],
      ['{"step": "choosing", "ahead": 0}', 'Working out what you need…'],
      ['{"step": "reading"}', 'Reading StudioHub…'],
    ]) {
      line(sent);
      await waitFor(() => expect(screen.getByRole('status').textContent).toBe(shown));
    }
  });

  it('when one action is not enough: says what is being looked up, then shows the answer and how it was found', async () => {
    replies = [lines(...further.tied.lines)];
    await openPanel();
    say('shots that have no lighting task');
    expect(await screen.findByText('These.')).toBeTruthy();
    const answer = answerOf(further.tied as Said);
    expect(answer.looked_up).toHaveLength(2);
    const how = screen.getByText('How I looked this up').closest('details') as HTMLDetailsElement;
    expect(how.open).toBe(false);
    expect(within(how).getAllByRole('listitem', { hidden: true }).map((one) => one.textContent)).toEqual(answer.looked_up);
    expect(screen.getByRole('link', { name: 'SH020' }).getAttribute('href')).toMatch(/^\/shots\//);
  });

  it.each([
    ['{"step": "looking", "what": "tasks"}', 'Looking up tasks…'],
    ['{"step": "looking", "what": "submitted_versions"}', 'Looking up submitted versions…'],
    ['{"step": "looking"}', 'Looking further…'],
    ['{"step": "choosing", "ahead": 1}', 'Waiting: 1 question ahead of yours…'],
  ])('while it works, %s reads "%s"', async (sent, shown) => {
    const stream = new ReadableStream<Uint8Array>({ start: (controller) => controller.enqueue(new TextEncoder().encode(`${sent}\n`)) });
    replies = [() => new Response(stream, { status: 200, headers: { 'Content-Type': 'application/x-ndjson' } })];
    await openPanel();
    say('one');
    await waitFor(() => expect(screen.getByRole('status').textContent).toBe(shown));
  });

  it('an ordinary answer, and one kept from before, say nothing of steps', () => {
    for (const looked_up of [[], undefined]) {
      render(
        <MemoryRouter>
          <AnswerView answer={{ ...answerOf(flow.counts), looked_up }} />
        </MemoryRouter>,
      );
      expect(screen.queryByText('How I looked this up')).toBeNull();
      cleanup();
    }
  });

  it('an answer to a conversation the person has left is not shown in the new one', async () => {
    let answer: (value: Response) => void = () => undefined;
    replies = [() => new Promise((done) => (answer = done))];
    await openPanel();
    say('one');
    await waitFor(() => expect(chats()).toHaveLength(1));
    fireEvent.click(screen.getByRole('button', { name: 'New conversation' }));
    answer(lines(...flow.counts.lines)());
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByText('There are 5 tasks in MIRAGE.')).toBeNull();
    expect(screen.getByRole('list', { name: 'Examples' })).toBeTruthy();
    replies = [lines(...flow.not_found.lines)];
    say('two');
    await screen.findByText("I can't find SH999 in MIRAGE.");
    expect(chats()[1].body.conversation_id).toBeNull();
  });

  it('a token that ran out while the model worked: asked once more with a new one, not again after that', async () => {
    replies = [error('sign_in_needed'), lines(...flow.counts.lines)];
    await openPanel();
    say('one');
    expect(await screen.findByText('There are 5 tasks in MIRAGE.')).toBeTruthy();
    expect(chats().map((one) => one.token)).toEqual(['Bearer first', 'Bearer second']);

    replies = [error('sign_in_needed'), error('sign_in_needed')];
    say('two');
    expect((await screen.findByRole('alert')).textContent).toContain('Your session ended.');
    expect(chats()).toHaveLength(4);
  });

  it.each([
    ['a busy model', error('model_busy'), 'The assistant is answering other people.'],
    ['a code it does not know', error('something_new'), 'Something went wrong'],
    ['an answer cut off half way', lines('{"step": "choosing"}', '{"answer": {"te'), 'Something went wrong'],
    ['no service', () => json({ error: 'unreachable' }, 502), 'The assistant could not be reached.'],
    ['a deleted conversation', () => json(flow.hidden.body, flow.hidden.status), 'This conversation was deleted.'],
  ])('%s is said in words, with the question kept', async (_, reply, words) => {
    replies = [reply];
    await openPanel();
    say('my question');
    expect((await screen.findByRole('alert')).textContent).toContain(words);
    expect(screen.getByText('my question')).toBeTruthy();
  });

  it('closing keeps the conversation, and marks the page for the boxes that float beside the panel', async () => {
    replies = [lines(...flow.counts.lines)];
    await openPanel();
    expect(document.body.dataset.assistant).toBe('open');
    say('one');
    await screen.findByText('There are 5 tasks in MIRAGE.');
    fireEvent.keyDown(screen.getByLabelText('Your question'), { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Assistant' })).toBeNull();
    expect(document.body.dataset.assistant).toBeUndefined();
    fireEvent.click(screen.getByRole('button', { name: 'Assistant' }));
    expect(screen.getByText('There are 5 tasks in MIRAGE.')).toBeTruthy();
  });

  it('Shift+Enter and an empty question send nothing', async () => {
    await openPanel();
    const box = screen.getByLabelText('Your question');
    fireEvent.keyDown(box, { key: 'Enter' });
    fireEvent.change(box, { target: { value: 'one' } });
    fireEvent.keyDown(box, { key: 'Enter', shiftKey: true });
    expect(chats()).toEqual([]);
  });
});

describe('the width of the panel', () => {
  const screenOf = (width: number) => {
    vi.stubGlobal('innerWidth', width);
    fireEvent(window, new Event('resize'));
  };
  const edge = () => screen.getByRole('separator', { name: 'Resize the assistant' });
  const width = () => document.body.style.getPropertyValue('--assistant-width');
  const dragTo = (from: number, to: number) => {
    fireEvent.pointerDown(edge(), { button: 0, clientX: from });
    fireEvent.pointerMove(edge(), { clientX: to });
    fireEvent.pointerUp(edge(), { clientX: to });
  };
  /** A pointer made by a test is not one the browser knows, so capturing it would be refused. */
  let capture: MockInstance<Element['setPointerCapture']>;
  beforeEach(() => {
    localStorage.removeItem('studiohub.assistantWidth');
    screenOf(1600);
    capture = vi.spyOn(Element.prototype, 'setPointerCapture').mockImplementation(() => undefined);
  });
  afterEach(() => capture.mockRestore());

  it('dragging the left edge widens it to half of the screen at most, and narrows it to 340', async () => {
    await openPanel();
    expect(width()).toBe('440px');
    dragTo(1160, 1000);
    expect(width()).toBe('600px');
    // Or the drag would end as soon as the pointer left the narrow edge.
    expect(capture.mock.contexts).toEqual([edge()]);
    fireEvent.pointerMove(edge(), { clientX: 900 });
    expect(width()).toBe('600px');
    dragTo(1000, 100);
    expect(width()).toBe('800px');
    expect(edge().getAttribute('aria-valuemax')).toBe('800');
    dragTo(800, 1590);
    expect(width()).toBe('340px');
  });

  it('the arrow keys move it too', async () => {
    await openPanel();
    fireEvent.keyDown(edge(), { key: 'ArrowLeft' });
    expect(width()).toBe('464px');
    fireEvent.keyDown(edge(), { key: 'ArrowRight' });
    fireEvent.keyDown(edge(), { key: 'ArrowRight' });
    expect(width()).toBe('416px');
    fireEvent.keyDown(edge(), { key: 'End' });
    expect(edge().getAttribute('aria-valuenow')).toBe('800');
  });

  it('is remembered, and never more than half of a smaller window', async () => {
    await openPanel();
    dragTo(1160, 900);
    cleanup();
    expect(width()).toBe('');
    await openPanel();
    expect(width()).toBe('700px');
    act(() => screenOf(1000));
    expect(width()).toBe('500px');
    act(() => screenOf(660));
    expect(width()).toBe('330px');
    act(() => screenOf(1600));
    expect(width()).toBe('700px');
  });
});

describe('earlier conversations', () => {
  it('opens one, and goes on in it', async () => {
    replies = [lines(...flow.not_found.lines)];
    await openPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Conversations' }));
    fireEvent.click(await screen.findByText(PAST.title));
    for (const { question } of flow.conversation.messages) expect((await screen.findAllByText(question)).length).toBeGreaterThan(0);
    say('more');
    await waitFor(() => expect(chats()[0]?.body.conversation_id).toBe(PAST.id));
  });

  it('deletes one after asking; Escape closes the question, not the panel', async () => {
    await openPanel();
    fireEvent.click(screen.getByRole('button', { name: 'Conversations' }));
    fireEvent.click(await screen.findByRole('button', { name: `Delete ${PAST.title}` }));
    fireEvent.keyDown(within(screen.getByRole('dialog')).getByRole('button', { name: 'Cancel' }), { key: 'Escape' });
    await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull());
    expect(screen.getByRole('region', { name: 'Assistant' })).toBeTruthy();
    expect(asked.some((one) => one.method === 'DELETE')).toBe(false);

    fireEvent.click(screen.getByRole('button', { name: `Delete ${PAST.title}` }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(asked.filter((one) => one.method === 'DELETE').map((one) => one.path)).toEqual([`/assistant/v1/conversations/${PAST.id}`]));
  });
});

describe('an answer', () => {
  const show = (answer: Answer) =>
    render(
      <MemoryRouter>
        <AnswerView answer={answer} />
      </MemoryRouter>,
    );
  const plain: Answer = { text: 'x', table: null, link: null, fields: [], answered: true };

  it('record text is shown as text, and only pages of this application are links', () => {
    show({
      ...plain,
      text: '<img src=x onerror=alert(1)> [click](https://evil.test)',
      link: 'https://evil.test',
      table: { columns: [['code', 'Task', 'link']], rows: [{ code: 'A', link: '//evil.test' }, { code: 'B', link: 'javascript:alert(1)' }, { code: 'C', link: '/tasks/1' }], total: 3 },
    });
    expect(document.querySelector('img')).toBeNull();
    expect(screen.getAllByRole('link').map((one) => one.getAttribute('href'))).toEqual(['/tasks/1']);
  });

  it('says when the rows are only the first of them; frames have no thousands separator', () => {
    show({ ...plain, fields: [['First frame', 1001, 'frame'], ['Shots', 1200, 'number'], ['Due', null, 'date']], table: { columns: [['n', 'N', 'number']], rows: [{ n: '2.50' }], total: 40 } });
    expect(screen.getByText('Showing 1 of 40')).toBeTruthy();
    expect(screen.getByText('1001')).toBeTruthy();
    expect(screen.getByText('1,200')).toBeTruthy();
    expect(screen.getByText('2.5')).toBeTruthy();
    expect(screen.getByText('—')).toBeTruthy();
  });

  const byDepartment: Answer['table'] = {
    columns: [['name', 'Department', 'text'], ['value', 'Retakes', 'number']],
    rows: [{ name: 'Compositing', value: 3 }, { name: 'FX', value: 1 }],
    total: 2,
  };

  it('draws the table beside the figures, named for what it shows, and keeps the table', () => {
    show({ ...plain, table: byDepartment, chart: 'bar' });
    const chart = document.querySelector('figure[data-chart="bar"]');
    expect(chart?.getAttribute('aria-label')).toBe('Retakes by department, drawn as a chart; the figures are in the table below.');
    expect(screen.getByRole('table')).toBeTruthy();
    expect(screen.getAllByText('Compositing').length).toBeGreaterThan(0);
  });

  it('hours added up by StudioHub, as recorded: bars by person, with the hours waiting for approval in the table', () => {
    const answer = answerOf(flow.hours);
    show(answer);
    expect(answer.chart).toBe('bar');
    expect(document.querySelector('figure')?.getAttribute('aria-label')).toBe('Approved hours by person, drawn as a chart; the figures are in the table below.');
    expect(screen.getByRole('columnheader', { name: 'Waiting for approval' })).toBeTruthy();
    expect(screen.getByText(answer.text)).toBeTruthy();
  });

  it('weeks are a line; no chart without one asked for, for one row, or in an answer kept from before', () => {
    const weeks: Answer['table'] = { columns: [['name', 'Week of', 'date'], ['value', 'Approved hours', 'number']], rows: [{ name: '2026-12-07', value: 4.5 }, { name: '2026-12-14', value: 2 }], total: 2 };
    const { unmount } = show({ ...plain, table: weeks, chart: 'line' });
    expect(document.querySelector('figure[data-chart="line"]')).toBeTruthy();
    unmount();
    for (const answer of [
      { ...plain, table: byDepartment, chart: null },
      { ...plain, table: byDepartment },
      { ...plain, table: { ...byDepartment, rows: byDepartment.rows.slice(0, 1), total: 1 }, chart: 'bar' as const },
    ]) {
      const one = show(answer);
      expect(document.querySelector('figure')).toBeNull();
      one.unmount();
    }
  });
});

/** Phase 4: a change is a card, made only by Confirm (docs/sync/samples/assistant/_change_flow.json, the real backend). */
describe('a change', () => {
  type Offered = { answer: Answer; conversation_id: string; proposal_id: string };
  const changes = loadSample<{ status: { offered: Offered; confirmed: { answer: Answer } }; time: { offered: Offered; confirmed: { answer: Answer } }; changed: { answer: Answer; proposal_id: string }; cancelled: { answer: Answer }; refused: string }>('assistant/_change_flow.json');
  const offer = (offered: Offered) => lines('{"step": "choosing"}', '{"step": "reading"}', JSON.stringify(offered));
  const card = () => screen.getByRole('group', { name: 'Change the status of SH010_COMP' });
  const decisionsAsked = () => asked.filter((one) => one.path.startsWith('/assistant/v1/changes/'));

  it('shows the values as they are and would be, writes nothing until Confirm, then shows where it ended', async () => {
    await openPanel();
    replies.push(offer(changes.status.offered));
    say('move SH010_COMP to pending review');
    await screen.findByText('Shall I move SH010_COMP from In Progress to Pending Review?');
    expect(within(card()).getByText('In Progress')).toBeTruthy();
    expect(within(card()).getByText('Pending Review')).toBeTruthy();
    expect(decisionsAsked()).toEqual([]);
    decisions.push(() => json(changes.status.confirmed));
    fireEvent.click(within(card()).getByRole('button', { name: 'Confirm' }));
    expect(await within(card()).findByText('SH010_COMP is now Pending Review.')).toBeTruthy();
    expect(within(card()).queryByRole('button', { name: 'Confirm' })).toBeNull();
    expect(decisionsAsked().map(({ path, method, token }) => [path, method, token])).toEqual([[`/assistant/v1/changes/${changes.status.offered.proposal_id}/confirm`, 'POST', 'Bearer first']]);
  });

  it('several records: one card lists each of them and what is left out with the reason, and one Confirm is sent', async () => {
    const bulk = loadSample<{ left_out: Offered; assigned: { offered: Offered; confirmed: { answer: Answer } }; created: { offered: Offered } }>('assistant/_bulk_flow.json');
    await openPanel();
    replies.push(offer(bulk.assigned.offered));
    say('assign all unassigned fx tasks in SQ010 to Artist');
    const group = await screen.findByRole('group', { name: 'Change 2 tasks' });
    expect(within(group).getAllByRole('rowheader').map((one) => one.textContent)).toEqual(['SH010_FX', 'SH020_FX']);
    expect(within(group).getAllByText('Nobody')).toHaveLength(2);
    expect(within(group).queryByText('Left out')).toBeNull();
    decisions.push(() => json(bulk.assigned.confirmed));
    fireEvent.click(within(group).getByRole('button', { name: 'Confirm' }));
    expect(await within(group).findByText('2 tasks are now assigned to Artist Test.')).toBeTruthy();
    expect(decisionsAsked()).toHaveLength(1);

    replies.push(offer(bulk.left_out));
    say('set SH010_COMP, SH010_FX and SH020_FX to pending review');
    const some = await screen.findByRole('group', { name: 'Change SH010_COMP' });
    expect(within(some).getAllByRole('rowheader').map((one) => one.textContent)).toEqual(['SH010_COMP']);
    expect(within(some).getAllByRole('listitem').map((one) => one.textContent)).toEqual(['SH010_FX: You may change only tasks assigned to you.', 'SH020_FX: You may change only tasks assigned to you.']);

    replies.push(offer(bulk.created.offered));
    say('create shots SH040 to SH060 in SQ010, step 10');
    const made = await screen.findByRole('group', { name: 'Create 3 shots in SQ010' });
    expect(within(made).getAllByRole('columnheader').map((one) => one.textContent)).toEqual(['What', 'After']);
  });

  it('logged time is new: no "now" column, only what it will be', async () => {
    await openPanel();
    replies.push(offer(changes.time.offered));
    say('log 2 hours on SH020_COMP');
    const group = await screen.findByRole('group', { name: 'Log time on SH020_COMP' });
    expect(within(group).getAllByRole('columnheader').map((one) => one.textContent)).toEqual(['What', 'After']);
    // One value a row: what it will be. Nothing is crossed out, because nothing is there yet.
    expect(within(group).getAllByRole('cell').map((one) => one.textContent)).toEqual(['2', expect.stringMatching(/\d{4}/)]);
    expect(within(group).getByText('2')).toBeTruthy();
  });

  it('a record that moved on first gets a new card from what it says now; Cancel changes nothing', async () => {
    await openPanel();
    replies.push(offer({ ...changes.status.offered, answer: { ...changes.status.offered.answer, card: { ...(changes.changed.answer.card as NonNullable<Answer['card']>), state: 'offered', rows: [['Status', 'Not Started', 'In Progress']], title: 'Change the status of SH010_FX', result: null } } }));
    say('start SH010_FX');
    const first = await screen.findByRole('group', { name: 'Change the status of SH010_FX' });
    decisions.push(() => json(changes.changed));
    fireEvent.click(within(first).getByRole('button', { name: 'Confirm' }));
    await screen.findByText(changes.changed.answer.text);
    const again = screen.getByRole('group', { name: 'Change the status of SH010_FX' });
    expect(within(again).getByText('Retake')).toBeTruthy();
    decisions.push(() => json(changes.cancelled));
    fireEvent.click(within(again).getByRole('button', { name: 'Cancel' }));
    expect(await screen.findByText('Cancelled: nothing was changed.')).toBeTruthy();
    expect(decisionsAsked().map(({ path }) => path)).toEqual([`/assistant/v1/changes/${changes.status.offered.proposal_id}/confirm`, `/assistant/v1/changes/${changes.changed.proposal_id}/cancel`]);
  });

  it('a card opened again from the conversations cannot be confirmed', () => {
    render(
      <MemoryRouter>
        <AnswerView answer={changes.status.offered.answer} onDecide={() => undefined} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole('button', { name: 'Confirm' })).toBeNull();
    expect(screen.getByText('This card can no longer be confirmed. Ask again to make the change.')).toBeTruthy();
  });

  it('StudioHub refusing is said in its words', () => {
    const answer = { ...changes.status.confirmed.answer, card: { ...(changes.status.confirmed.answer.card as NonNullable<Answer['card']>), state: 'refused' as const, result: changes.refused } };
    render(
      <MemoryRouter>
        <AnswerView answer={answer} />
      </MemoryRouter>,
    );
    expect(screen.getByRole('status').textContent).toBe(changes.refused);
  });

  it('a card older than ten minutes: said, and no Confirm left', async () => {
    await openPanel();
    replies.push(offer(changes.status.offered));
    say('move SH010_COMP to pending review');
    await screen.findByText('Shall I move SH010_COMP from In Progress to Pending Review?');
    decisions.push(() => json({ error: 'expired' }, 410));
    fireEvent.click(within(card()).getByRole('button', { name: 'Confirm' }));
    expect(await within(card()).findByText('This card is more than 10 minutes old, so nothing was changed. Ask again for a new one.')).toBeTruthy();
    expect(within(card()).queryByRole('button', { name: 'Confirm' })).toBeNull();
  });

  it('no answer to Confirm: the card stays, and pressing again shows where it ended without a second change', async () => {
    await openPanel();
    replies.push(offer(changes.status.offered));
    say('move SH010_COMP to pending review');
    await screen.findByText('Shall I move SH010_COMP from In Progress to Pending Review?');
    decisions.push(() => Promise.reject(new TypeError('Failed to fetch')));
    fireEvent.click(within(card()).getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText(/No answer came back, so the change may or may not have been made/)).toBeTruthy();
    decisions.push(() => json(changes.status.confirmed));
    fireEvent.click(within(card()).getByRole('button', { name: 'Confirm' }));
    expect(await within(card()).findByText('SH010_COMP is now Pending Review.')).toBeTruthy();
    expect(new Set(decisionsAsked().map(({ path }) => path)).size).toBe(1);
  });
});

/** Stage 3: several steps in one card, served from docs/sync/samples/assistant/_plan_flow.json. */
describe('a change of several steps', () => {
  const plans = loadSample<{ steps: { lines: string[] }; done: { answer: Answer }; refused_now: { answer: Answer }; partly: { answer: Answer } }>('assistant/_plan_flow.json');
  const card = (title: string) => within(screen.getByRole('group', { name: title }));
  const show = (answer: Answer) =>
    render(
      <MemoryRouter>
        <AnswerView answer={answer} proposalId="one" onDecide={() => undefined} />
      </MemoryRouter>,
    );

  it('lists every record under its step, and after Confirm says what each step did', async () => {
    replies = [lines(...plans.steps.lines)];
    await openPanel();
    say('make a new sequence SQ050 with the same shots as SQ010, each with a roto task for Artist');
    expect(await screen.findByText('Shall I create the sequence MIRAGE_SQ050, then create 2 shots in MIRAGE_SQ050, then create 2 tasks?')).toBeTruthy();
    const steps = card('3 steps in MIRAGE');
    const rows = steps.getAllByRole('row').map((row) => row.textContent);
    expect(rows.slice(1)).toEqual([
      '1. Create the sequence MIRAGE_SQ050',
      'MIRAGE_SQ050Sequence',
      '2. Create 2 shots in MIRAGE_SQ050',
      'MIRAGE_SH010Shot in MIRAGE_SQ050',
      'MIRAGE_SH020Shot in MIRAGE_SQ050',
      '3. Create 2 tasks',
      'MIRAGE_SH010_ROTORoto on MIRAGE_SH010 · Artist Test',
      'MIRAGE_SH020_ROTORoto on MIRAGE_SH020 · Artist Test',
    ]);
    expect(steps.getByText('Before you confirm')).toBeTruthy();
    expect(steps.getByText('The steps run in this order. If StudioHub refuses one, the ones before it stay.')).toBeTruthy();

    decisions.push(() => json(plans.done));
    fireEvent.click(steps.getByRole('button', { name: 'Confirm' }));
    expect(await card('3 steps in MIRAGE').findByText('Created sequence MIRAGE_SQ050. Created 2 shots in MIRAGE_SQ050. Created 2 tasks.')).toBeTruthy();
    expect(screen.queryByText('Before you confirm')).toBeNull();
  });

  it('says before Confirm what StudioHub would refuse as things are', () => {
    show(plans.refused_now.answer);
    expect(screen.getByText('As things are now StudioHub would refuse SH020: Approve these tasks first: SH020_COMP, SH020_FX. The steps before may change that.')).toBeTruthy();
    expect(screen.getByRole('button', { name: 'Confirm' })).toBeTruthy();
  });

  it('a step that failed: what was made, where it stopped and what was not tried', () => {
    show(plans.partly.answer);
    const end = screen.getByRole('status');
    expect(end.textContent).toMatch(/^Created sequence MIRAGE_SQ060\. Then it stopped at “create the shot MIRAGE_SH600 .*Not tried: Move SH010_COMP to In Progress\.$/);
    expect(end.className).toContain('amber');
    expect(screen.queryByRole('button')).toBeNull();
  });

  it('one record in two steps is listed under both', () => {
    const { container } = show({ ...plans.refused_now.answer, card: { ...(plans.refused_now.answer.card as NonNullable<Answer['card']>), rows: [['SH020', 'On Hold', 'Retake'], ['SH020', 'Retake', 'Approved']], headings: [[0, '1. One'], [1, '2. Two']] } });
    expect(container.querySelectorAll('tbody tr')).toHaveLength(4);
  });
});

/** Phase 5: a page of the user guide (docs/sync/samples/assistant/_guide_flow.json, the real backend). */
describe('how something is done', () => {
  const guided = loadSample<{ open: Answer; locked: Answer; nothing: Answer }>('assistant/_guide_flow.json');
  const show = (answer: Answer) =>
    render(
      <MemoryRouter>
        <AnswerView answer={answer} />
      </MemoryRouter>,
    );

  it('shows the steps numbered, the names on screen in bold, and a link to where it starts', () => {
    const { container } = show(guided.open);
    expect(screen.getByText('Submit an image sequence')).toBeTruthy();
    const steps = within(container.querySelector('ol') as HTMLElement).getAllByRole('listitem');
    expect(steps).toHaveLength(4);
    expect(steps[0].textContent).toBe('Press Submit for review on your task in My Work.');
    expect([...steps[0].querySelectorAll('strong')].map((one) => one.textContent)).toEqual(['Submit for review', 'My Work']);
    expect(container.textContent).not.toContain('**');
    expect(screen.getByRole('link', { name: 'Open My Work' }).getAttribute('href')).toBe('/my-work');
  });

  it('a page beyond the person’s roles says so first and opens nothing', () => {
    const { container } = show(guided.locked);
    expect(container.querySelectorAll('p')[1].textContent).toBe("Your roles don't include this, so you may not see these buttons. An administrator can change that.");
    expect(screen.queryByRole('link')).toBeNull();
  });

  it('nothing on it in the guide: one sentence', () => {
    const { container } = show(guided.nothing);
    expect(container.textContent).toBe('The user guide has nothing on that yet. Your lead or coordinator may know.');
  });

  it('a question back keeps its words, with the page folded under it', () => {
    const { container } = show({ ...guided.open, text: 'Which task?', guide_title: 'Submit an image sequence', answered: false });
    expect(screen.getByText('Which task?').className).not.toContain('font-semibold');
    const folded = container.querySelector('details') as HTMLDetailsElement;
    expect(folded.open).toBe(false);
    expect(folded.querySelector('summary')?.textContent).toBe('From the guide: Submit an image sequence');
    expect(folded.querySelectorAll('ol li')).toHaveLength(4);
    expect(container.querySelectorAll('ol')).toHaveLength(1);
  });

  it('points are a list without numbers, and text in a page is never markup', () => {
    const { container } = show({ ...guided.open, guide: [['points', ['**Retake**: <b>fix</b> it', 'plain']]] });
    expect(container.querySelector('ol')).toBeNull();
    expect(container.querySelectorAll('ul li')[0].textContent).toBe('Retake: <b>fix</b> it');
    expect(container.querySelector('b')).toBeNull();
  });
});

/** A file of records (CSV or Excel), served from docs/sync/samples/assistant/_file_flow.json. */
describe('a file in the chat', () => {
  type Offer = { answer: Answer; conversation_id: string; proposal_id?: string };
  const file = loadSample<{ to_correct: Offer; offered: Offer; confirmed: { answer: Answer } }>('assistant/_file_flow.json');
  const reply = (offer: object) => lines('{"step": "reading"}', JSON.stringify(offer));
  const CSV = 'code,name,sequence\nSH300,Rooftop,SQ010\n\nSH310,"Roof, edge",SQ010\n';
  const choose = (text = CSV, name = 'shots.csv') => fireEvent.change(screen.getByLabelText('CSV or Excel file'), { target: { files: [new File([text], name, { type: 'text/csv' })] } });
  const sent = [
    { row: 1, cells: ['code', 'name', 'sequence'] },
    { row: 2, cells: ['SH300', 'Rooftop', 'SQ010'] },
    { row: 4, cells: ['SH310', 'Roof, edge', 'SQ010'] },
  ];

  it('sends its rows with what was written, lists what to correct, and takes the corrected file', async () => {
    replies = [reply(file.to_correct), reply(file.offered)];
    decisions = [() => json(file.confirmed)];
    await openPanel();
    choose();
    expect(await screen.findByRole('button', { name: 'Remove shots.csv' })).toBeTruthy();
    say('create these shots');
    expect(await screen.findByText(/^4 of the 5 rows in shots.xlsx need correcting, so I prepared nothing\./)).toBeTruthy();
    expect(chats()[0].body).toEqual({ message: 'create these shots', project_id: PROJECT, conversation_id: null, file: { name: 'shots.csv', rows: sent } });
    const wrong = screen.getAllByRole('row').map((row) => Array.from(row.children, (cell) => cell.textContent).join('|'));
    expect(wrong).toContain('3|SH300|sequence|MIRAGE has no sequence “SQ999”.');
    expect(screen.queryByRole('button', { name: 'Confirm' })).toBeNull();
    expect(screen.queryByRole('button', { name: 'Remove shots.csv' })).toBeNull(); // the corrected one has to be chosen

    choose(CSV, 'shots.csv');
    await screen.findByRole('button', { name: 'Remove shots.csv' });
    fireEvent.click(screen.getByRole('button', { name: 'Send' })); // nothing needs to be written
    const card = within(await screen.findByRole('group', { name: 'Create 2 shots and change 1 from shots.xlsx' }));
    expect(chats()[1].body).toMatchObject({ message: 'Create or update the records in this file', conversation_id: file.to_correct.conversation_id, file: { name: 'shots.csv' } });
    expect(card.getByText(/^Name: Alley · Last frame: 1080/)).toBeTruthy();
    fireEvent.click(card.getByRole('button', { name: 'Confirm' }));
    expect(await screen.findByText('Created 2 shots. Changed 1 shot.')).toBeTruthy();
  });

  it('keeps the file when only words are missing, and sends it again after a failure', async () => {
    const which: Offer = { ...file.to_correct, answer: { ...file.to_correct.answer, table: null, text: 'What does the file hold?' } };
    replies = [reply(which), error('studiohub_unavailable'), reply(file.offered)];
    await openPanel();
    choose();
    await screen.findByRole('button', { name: 'Remove shots.csv' });
    say('import this');
    await screen.findByText('What does the file hold?');
    say('shots');
    fireEvent.click(await screen.findByRole('button', { name: 'Ask again' }));
    await screen.findByRole('button', { name: 'Confirm' });
    expect(chats().map((one) => [one.body.message, one.body.file?.rows])).toEqual([
      ['import this', sent],
      ['shots', sent],
      ['shots', sent],
    ]);
  });

  it('says at once why a file can’t be used, and sends nothing', async () => {
    await openPanel();
    choose('');
    expect((await screen.findByRole('alert')).textContent).toBe('The file is empty.');
    choose(`code\n${'A\n'.repeat(501)}`, 'big.csv');
    expect(await screen.findByText('big.csv has 501 rows, and I can take 500 at a time. Split it into several files.')).toBeTruthy();
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(true);
    choose();
    fireEvent.click(await screen.findByRole('button', { name: 'Remove shots.csv' }));
    replies = [lines(...flow.counts.lines)];
    say('How many tasks?');
    await screen.findByText('There are 5 tasks in MIRAGE.');
    expect(chats()[0].body).not.toHaveProperty('file');
  });

  it('a file too large for the service is said as that, and a change made in part stands out', async () => {
    replies = [() => json({ error: 'too_long' }, 413)];
    await openPanel();
    choose();
    await screen.findByRole('button', { name: 'Remove shots.csv' });
    say('create these');
    expect(await screen.findByText('That file holds too much for one question. Split it into several files.')).toBeTruthy();
    cleanup();
    const card = { ...(file.confirmed.answer.card as NonNullable<Answer['card']>), state: 'partly' as const, result: 'Created 2 shots. The changes to the others: none was made.' };
    render(<MemoryRouter><AnswerView answer={{ ...file.confirmed.answer, card }} /></MemoryRouter>);
    expect(screen.getByRole('status').className).toContain('amber');
  });
});

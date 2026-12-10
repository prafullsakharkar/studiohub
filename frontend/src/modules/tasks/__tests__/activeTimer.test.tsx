import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import type { AuthContextValue } from '@/core/auth/AuthContext';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { notify } from '@/core/notifications/notify';
import { TaskTimeCell } from '@/modules/production/work/TaskTimeCell';
import { formatTimer, isOwnTimer, timerElapsedSeconds, timerHours, useTimerStore } from '@/shared/stores/useTimerStore';
import { mockFetch } from '@/test/fetchMock';
import type { MockCall } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import type { User } from '@/types/identity';
import { ActiveTimerBanner } from '../components/ActiveTimerBanner';

/**
 * The stopwatch on a task. It used to stay at 00:00:00: the store counted seconds through a `tick()` nobody called.
 * The time now comes from the clock (time before the last pause plus the current stretch), and the banner redraws
 * once a second while it runs.
 */
type Captured = { status: number; body: any };
const admin = loadSample<Record<string, Captured>>('identity/auth__me.json').list_admin.body as User;
const tasks = loadSample<Record<string, Captured>>('production/tasks.json').list_admin.body.results as Task[];
const task = tasks[0];
const other = tasks[1];

const shown = () => screen.getByRole('timer').textContent;
const start = () =>
  useTimerStore.getState().startTimer({ id: task.id, code: task.code, title: task.title, project_id: task.project_id, project_code: task.project_code });

beforeEach(() => {
  vi.useFakeTimers({ now: new Date('2026-11-27T10:00:00Z') });
  useTimerStore.getState().resetTimer();
});

afterEach(() => {
  cleanup();
  useTimerStore.getState().resetTimer();
  vi.useRealTimers();
});

describe('timerElapsedSeconds', () => {
  it('adds the running stretch to the time before the last pause', () => {
    const now = Date.now();
    expect(timerElapsedSeconds({ isRunning: true, startTime: now - 61_500, elapsedSeconds: 30 }, now)).toBe(91);
    expect(timerElapsedSeconds({ isRunning: false, startTime: null, elapsedSeconds: 30 }, now)).toBe(30);
    expect(timerElapsedSeconds({ isRunning: true, startTime: now + 5_000, elapsedSeconds: 0 }, now)).toBe(0);
  });
});

describe('timerHours', () => {
  it('logs two decimals, and at least a quarter of an hour, in the banner and in Submit for review alike', () => {
    expect(timerHours(0)).toBe(0.25);
    expect(timerHours(600)).toBe(0.25);
    expect(timerHours(6_300)).toBe(1.75);
    expect(timerHours(4_000)).toBe(1.11);
  });
});

describe('formatTimer', () => {
  it('writes hours, minutes and seconds with two digits each', () => {
    expect(formatTimer(0)).toBe('00:00:00');
    expect(formatTimer(3_661)).toBe('01:01:01');
    expect(formatTimer(36_000 + 59 * 60 + 59)).toBe('10:59:59');
  });
});

describe('ActiveTimerBanner', () => {
  it('counts up once the timer is started', () => {
    render(<ActiveTimerBanner />);
    act(() => start());
    expect(shown()).toBe('00:00:00');
    act(() => vi.advanceTimersByTime(3_000));
    expect(shown()).toBe('00:00:03');
    act(() => vi.advanceTimersByTime(62_000));
    expect(shown()).toBe('00:01:05');
  });

  it('holds while paused and carries on from there when resumed', () => {
    render(<ActiveTimerBanner />);
    act(() => start());
    act(() => vi.advanceTimersByTime(10_000));
    act(() => fireEvent.click(screen.getByTitle('Pause Timer')));
    act(() => vi.advanceTimersByTime(60_000));
    expect(shown()).toBe('00:00:10');
    act(() => fireEvent.click(screen.getByTitle('Resume Timer')));
    act(() => vi.advanceTimersByTime(5_000));
    expect(shown()).toBe('00:00:15');
  });

  it('keeps the time of a timer started before a reload', () => {
    useTimerStore.setState({ isRunning: true, activeTaskId: task.id, activeTaskCode: task.code, startTime: Date.now() - 90_000, elapsedSeconds: 0 });
    render(<ActiveTimerBanner />);
    expect(shown()).toBe('00:01:30');
  });

  it('stops with the elapsed time, paused or not', () => {
    start();
    vi.advanceTimersByTime(1_800_000);
    useTimerStore.getState().pauseTimer();
    vi.advanceTimersByTime(600_000);
    useTimerStore.getState().resumeTimer();
    vi.advanceTimersByTime(1_800_000);
    const summary = useTimerStore.getState().stopTimer();
    expect(summary.durationMinutes).toBe(60);
    expect(summary.durationHours).toBe(1);
  });
});

describe('TaskTimeCell', () => {
  function renderCell() {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user: admin, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <TaskTimeCell task={task} />
          <ActiveTimerBanner />
        </AuthContext.Provider>
      </QueryClientProvider>
    );
  }

  it('shows Log time and Start timer as buttons with an icon and a name', () => {
    renderCell();
    for (const [label, text] of [
      [`Log time on ${task.code}`, 'Log time'],
      [`Start timer on ${task.code}`, 'Start timer'],
    ]) {
      const button = screen.getByRole('button', { name: label });
      expect(button).toHaveTextContent(text);
      expect(button.querySelector('svg')).not.toBeNull();
    }
  });

  it('starts a running timer on the task', () => {
    renderCell();
    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${task.code}` })));
    expect(useTimerStore.getState().activeTaskId).toBe(task.id);
    expect(screen.getByText('Timer running')).toHaveTextContent('Timer running 00:00:00');
    act(() => vi.advanceTimersByTime(2_000));
    expect(shown()).toBe('00:00:02');
  });

  it('asks before a timer on another task replaces the running one, and keeps it unless told to discard it', () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user: admin, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <TaskTimeCell task={task} />
          <TaskTimeCell task={other} />
          <ActiveTimerBanner />
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${task.code}` })));
    act(() => vi.advanceTimersByTime(90_000));

    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${other.code}` })));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent(`The timer on ${task.code} is at 00:01:30. Starting one on ${other.code} discards that time.`);
    act(() => fireEvent.click(screen.getByRole('button', { name: 'Keep it running' })));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(useTimerStore.getState().activeTaskId).toBe(task.id);
    act(() => vi.advanceTimersByTime(10_000));
    expect(shown()).toBe('00:01:40');

    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${other.code}` })));
    act(() => fireEvent.click(screen.getByRole('button', { name: `Discard and start on ${other.code}` })));
    expect(useTimerStore.getState().activeTaskId).toBe(other.id);
    expect(shown()).toBe('00:00:00');
  });

  it('asks while the running timer is paused too', () => {
    renderCell();
    useTimerStore.setState({ isRunning: false, activeTaskId: other.id, activeTaskCode: other.code, startTime: null, elapsedSeconds: 600 });
    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${task.code}` })));
    expect(screen.getByRole('dialog')).toHaveTextContent(`The timer on ${other.code} is at 00:10:00.`);
    expect(useTimerStore.getState().activeTaskId).toBe(other.id);
  });
});

/**
 * Starting the timer on one's own Not Started task moves it to In Progress, so the artist never sets that status by
 * hand (docs/sync/tools/test_capture_artist_timer.py). The backend would also let an artist move another member's
 * task (`other_task_to_in_progress` is 200), so only the caller's own task moves.
 */
describe('starting the timer starts the task', () => {
  const flow = loadSample<Record<string, Captured>>('production/_artist_timer_flow.json');
  const artist = flow.me_artist.body as User;
  const notStarted = flow.mine_not_started.body.results[0] as Task;
  // a captured refusal (an artist may not edit a version), for the move that fails
  const refused = loadSample<Record<string, Captured>>('production/_submit_review_flow.json').version_update_by_artist_403;
  const patches = (calls: MockCall[]) => calls.filter((c) => c.method === 'PATCH');

  beforeEach(() => {
    vi.useRealTimers();
    tokenStorage.setTokens({ access: 'a', refresh: 'r' });
  });
  afterEach(() => {
    tokenStorage.clearTokens();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  function startOn(row: Task, user: User = artist) {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          <TaskTimeCell task={row} />
        </AuthContext.Provider>
      </QueryClientProvider>
    );
    fireEvent.click(screen.getByRole('button', { name: `Start timer on ${row.code}` }));
  }

  it('moves the caller’s own Not Started task to In Progress', async () => {
    const { calls } = mockFetch((c) => (c.method === 'PATCH' ? flow.task_to_in_progress : { status: 200, body: {} }));
    startOn(notStarted);
    expect(useTimerStore.getState().activeTaskId).toBe(notStarted.id);
    await waitFor(() => expect(patches(calls)).toHaveLength(1));
    expect(new URL(patches(calls)[0].url).pathname).toBe(`/api/v1/tasks/${notStarted.id}/`);
    expect(patches(calls)[0].body).toEqual({ status: 'In Progress' });
  });

  it.each([
    ['a task in Retake', { ...notStarted, status: 'Retake' }, artist],
    ['a task already In Progress', { ...notStarted, status: 'In Progress' }, artist],
    ['a task waiting for review', { ...notStarted, status: 'Pending Review' }, artist],
    ['another person’s task', { ...notStarted, assignee_id: 'someone-else' }, artist],
    ['without task.update', notStarted, { ...artist, permissions: artist.permissions.filter((p) => p !== 'task.update') } as User],
  ])('leaves the status alone on %s', async (_what, row, user) => {
    const { calls } = mockFetch(() => ({ status: 200, body: {} }));
    startOn(row as Task, user);
    expect(useTimerStore.getState().activeTaskId).toBe(notStarted.id);
    await new Promise((r) => setTimeout(r, 20));
    expect(patches(calls)).toHaveLength(0);
  });

  it('keeps the timer running and says so when the move is refused', async () => {
    const error = vi.spyOn(notify, 'error').mockImplementation(() => undefined);
    mockFetch(() => refused);
    startOn(notStarted);
    await waitFor(() => expect(error).toHaveBeenCalledTimes(1));
    expect(error.mock.calls[0][0]).toMatch(new RegExp(`^The timer is running, but ${notStarted.code} is still Not Started: `));
    expect(useTimerStore.getState().isRunning).toBe(true);
    expect(useTimerStore.getState().activeTaskId).toBe(notStarted.id);
  });
});

/**
 * The stopwatch is kept in localStorage and outlives a session, so on a shared machine the next person to sign in
 * would find the last one's running stopwatch and could log those hours as theirs. It now records who started it.
 */
describe('the stopwatch belongs to whoever started it', () => {
  const someoneElse = { ...admin, id: 'someone-else' } as User;
  const theirs = () =>
    useTimerStore.setState({ isRunning: true, ownerId: someoneElse.id, activeTaskId: task.id, activeTaskCode: task.code, activeTaskTitle: task.title, startTime: Date.now() - 60_000, elapsedSeconds: 0 });

  function renderAs(user: User | null, ...rows: Task[]) {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } })}>
        <AuthContext.Provider value={{ user, refreshUser: vi.fn() } as unknown as AuthContextValue}>
          {rows.map((row) => (
            <TaskTimeCell key={row.id} task={row} />
          ))}
          <ActiveTimerBanner />
        </AuthContext.Provider>
      </QueryClientProvider>
    );
  }

  it('isOwnTimer: the person who started it, or anyone when nobody was recorded', () => {
    expect(isOwnTimer({ ownerId: 'a' }, 'a')).toBe(true);
    expect(isOwnTimer({ ownerId: 'a' }, 'b')).toBe(false);
    expect(isOwnTimer({ ownerId: 'a' }, undefined)).toBe(false);
    expect(isOwnTimer({ ownerId: null }, 'b')).toBe(true);
    expect(isOwnTimer({}, 'b')).toBe(true);
  });

  it('records the person who starts it, and shows it to them', () => {
    renderAs(admin, task);
    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${task.code}` })));
    expect(useTimerStore.getState().ownerId).toBe(admin.id);
    expect(screen.getByRole('timer')).toBeInTheDocument();
    expect(screen.getByText('Timer running')).toBeInTheDocument();
  });

  it('hides another person’s stopwatch from the banner and the task’s row', () => {
    theirs();
    renderAs(admin, task);
    expect(screen.queryByRole('timer')).toBeNull();
    expect(screen.queryByText('Timer running')).toBeNull();
    expect(screen.getByRole('button', { name: `Start timer on ${task.code}` })).toBeInTheDocument();
  });

  it('replaces another person’s stopwatch without asking about it', () => {
    theirs();
    renderAs(admin, other);
    act(() => fireEvent.click(screen.getByRole('button', { name: `Start timer on ${other.code}` })));
    expect(screen.queryByRole('dialog')).toBeNull();
    expect(useTimerStore.getState()).toMatchObject({ ownerId: admin.id, activeTaskId: other.id, elapsedSeconds: 0 });
    expect(shown()).toBe('00:00:00');
  });

  it('is shown to nobody once its person has signed out', () => {
    theirs();
    renderAs(null);
    expect(screen.queryByRole('timer')).toBeNull();
  });
});

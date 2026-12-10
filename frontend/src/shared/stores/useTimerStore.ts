import { useEffect, useState } from 'react';
import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export interface ActiveTimerState {
  isRunning: boolean;
  /**
   * Who started the stopwatch. It is kept in localStorage and outlives a session (an expired session must not lose the
   * time), so on a shared machine the next person to sign in would find it: everything that shows or logs it checks
   * `isOwnTimer` first. Unset on a stopwatch started before this was recorded.
   */
  ownerId?: string | null;
  activeTaskId: string | null;
  activeTaskCode: string | null;
  activeTaskTitle: string | null;
  activeProjectId: string | null;
  activeProjectCode: string | null;
  activeProjectName: string | null;
  department?: string;
  /** When the current running stretch began (ms since the epoch); null while paused or idle. */
  startTime: number | null;
  /** Seconds counted before the current running stretch, i.e. up to the last pause. */
  elapsedSeconds: number;
  isBillable: boolean;
  notes: string;
}

interface TimerStoreState extends ActiveTimerState {
  startTimer: (task: {
    id: string;
    code: string;
    title: string;
    project_id: string;
    project_code: string;
    project_name?: string;
    department?: string;
    /** The signed-in person: see `ownerId`. */
    started_by?: string | null;
  }, isBillable?: boolean, notes?: string) => void;
  pauseTimer: () => void;
  resumeTimer: () => void;
  stopTimer: () => {
    taskId: string | null;
    taskCode: string | null;
    taskTitle: string | null;
    projectId: string | null;
    projectCode: string | null;
    projectName: string | null;
    department?: string;
    durationHours: number;
    durationMinutes: number;
    isBillable: boolean;
    notes: string;
  };
  resetTimer: () => void;
  setNotes: (notes: string) => void;
  setIsBillable: (billable: boolean) => void;
}

/**
 * Seconds on the stopwatch at `now`: the time before the last pause plus the current stretch. Worked out from the
 * clock, not counted, so it stays right in a background tab and after a reload.
 */
export function timerElapsedSeconds(state: Pick<ActiveTimerState, 'isRunning' | 'startTime' | 'elapsedSeconds'>, now = Date.now()): number {
  const running = state.isRunning && state.startTime !== null ? Math.max(0, Math.floor((now - state.startTime) / 1000)) : 0;
  return state.elapsedSeconds + running;
}

/** Whether `userId` may see and log the stopwatch: they started it, or nobody was recorded. */
export function isOwnTimer(state: Pick<ActiveTimerState, 'ownerId'>, userId: string | null | undefined): boolean {
  return !state.ownerId || state.ownerId === userId;
}

/** The task the stopwatch runs (or is paused) on, when it is `userId`'s; null otherwise. */
export function ownTimerTaskId(state: Pick<ActiveTimerState, 'ownerId' | 'activeTaskId'>, userId: string | null | undefined): string | null {
  return isOwnTimer(state, userId) ? state.activeTaskId : null;
}

/** Hours to log for the stopwatch's seconds: two decimals, at least a quarter of an hour. */
export function timerHours(totalSeconds: number): number {
  return Math.max(0.25, Number((totalSeconds / 3600).toFixed(2)));
}

/** The stopwatch's time as hh:mm:ss. */
export function formatTimer(totalSeconds: number): string {
  const hours = Math.floor(totalSeconds / 3600);
  const minutes = Math.floor((totalSeconds % 3600) / 60);
  const seconds = totalSeconds % 60;
  return [hours, minutes, seconds].map((part) => String(part).padStart(2, '0')).join(':');
}

export const useTimerStore = create<TimerStoreState>()(
  persist(
    (set, get) => ({
      isRunning: false,
      ownerId: null,
      activeTaskId: null,
      activeTaskCode: null,
      activeTaskTitle: null,
      activeProjectId: null,
      activeProjectCode: null,
      activeProjectName: null,
      department: undefined,
      startTime: null,
      elapsedSeconds: 0,
      isBillable: true,
      notes: '',

      startTimer: (task, isBillable = true, notes = '') => {
        set({
          isRunning: true,
          ownerId: task.started_by ?? null,
          activeTaskId: task.id,
          activeTaskCode: task.code,
          activeTaskTitle: task.title,
          activeProjectId: task.project_id,
          activeProjectCode: task.project_code,
          activeProjectName: task.project_name || task.project_code,
          department: task.department,
          startTime: Date.now(),
          elapsedSeconds: 0,
          isBillable,
          notes,
        });
      },

      pauseTimer: () => {
        const state = get();
        if (!state.isRunning) return;
        set({ isRunning: false, elapsedSeconds: timerElapsedSeconds(state), startTime: null });
      },

      resumeTimer: () => {
        const state = get();
        if (state.isRunning || !state.activeTaskId) return;
        set({ isRunning: true, startTime: Date.now() });
      },

      stopTimer: () => {
        const state = get();
        const elapsed = timerElapsedSeconds(state);
        const durationHours = timerHours(elapsed);
        const durationMinutes = Math.floor(elapsed / 60);

        const summary = {
          taskId: state.activeTaskId,
          taskCode: state.activeTaskCode,
          taskTitle: state.activeTaskTitle,
          projectId: state.activeProjectId,
          projectCode: state.activeProjectCode,
          projectName: state.activeProjectName,
          department: state.department,
          durationHours,
          durationMinutes,
          isBillable: state.isBillable,
          notes: state.notes,
        };

        set({
          isRunning: false,
          ownerId: null,
          activeTaskId: null,
          activeTaskCode: null,
          activeTaskTitle: null,
          activeProjectId: null,
          activeProjectCode: null,
          activeProjectName: null,
          department: undefined,
          startTime: null,
          elapsedSeconds: 0,
          notes: '',
        });

        return summary;
      },

      resetTimer: () => {
        set({
          isRunning: false,
          ownerId: null,
          activeTaskId: null,
          activeTaskCode: null,
          activeTaskTitle: null,
          activeProjectId: null,
          activeProjectCode: null,
          activeProjectName: null,
          department: undefined,
          startTime: null,
          elapsedSeconds: 0,
          notes: '',
        });
      },

      setNotes: (notes: string) => set({ notes }),
      setIsBillable: (isBillable: boolean) => set({ isBillable }),
    }),
    {
      name: 'studiohub-timer-store',
    }
  )
);

/** The stopwatch's seconds, drawn again once a second while it runs; the time itself comes from the clock. */
export function useTimerSeconds(): number {
  const isRunning = useTimerStore((state) => state.isRunning);
  const startTime = useTimerStore((state) => state.startTime);
  const elapsedSeconds = useTimerStore((state) => state.elapsedSeconds);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    setNow(Date.now());
    if (!isRunning) return;
    const handle = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(handle);
  }, [isRunning]);
  return timerElapsedSeconds({ isRunning, startTime, elapsedSeconds }, isRunning ? Math.max(now, startTime ?? now) : now);
}

import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type React from 'react';
import { Clock, Play } from 'lucide-react';
import { auditKeys } from '@/api/audit/audit';
import { serverMessage } from '@/api/errors/serverMessage';
import { tasksApi } from '@/api/production/work';
import type { Task } from '@/api/production/work';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { Badge } from '@/shared/components/Badge';
import { Button } from '@/shared/components/Button';
import { formatTimer, ownTimerTaskId, timerElapsedSeconds, useTimerSeconds, useTimerStore } from '@/shared/stores/useTimerStore';
import { LogTimeDialog } from './LogTimeDialog';

/** The running stopwatch's time, on the row of the task it runs on. */
const RunningTime: React.FC = () => {
  const isRunning = useTimerStore((state) => state.isRunning);
  const seconds = useTimerSeconds();
  return (
    <Badge variant={isRunning ? 'success' : 'warning'}>
      {/* one span: the badge is a flex box, which would drop the space between the words and the time */}
      <span>
        {isRunning ? 'Timer running' : 'Timer paused'} <span className="font-mono">{formatTimer(seconds)}</span>
      </span>
    </Badge>
  );
};

/**
 * Log time on a task, or run the stopwatch. Both need `timelog.create`. There is one stopwatch: starting it on a task
 * while it runs (or is paused) on another asks first, since the other task's time would be lost. Someone else's
 * stopwatch, left in this browser by the person signed in before, is neither shown nor asked about: starting replaces it.
 *
 * Starting it on one's own Not Started task also moves the task to In Progress (`task.update`), so nobody sets that
 * status by hand. Another person's task, or one in Retake or Pending Review, keeps its status: the backend would let
 * an artist move another member's task, so the check is here.
 */
export const TaskTimeCell: React.FC<{ task: Task }> = ({ task }) => {
  const queryClient = useQueryClient();
  const { user } = useCurrentUser();
  const canLog = useCan('timelog.create');
  const canMove = useCan('task.update');
  const [open, setOpen] = useState(false);
  // The running timer's task and time when the switch was asked for; null when nothing is being asked.
  const [switching, setSwitching] = useState<{ code: string; time: string } | null>(null);
  const activeTaskId = useTimerStore((state) => ownTimerTaskId(state, user?.id));
  const startTimer = useTimerStore((state) => state.startTimer);
  if (!canLog || task.is_archived) return <span className="text-slate-600">—</span>;

  const start = () => {
    startTimer({ id: task.id, code: task.code, title: task.title, project_id: task.project_id, project_code: task.project_code, project_name: task.project_name, department: task.department, started_by: user?.id ?? null });
    if (!canMove || !user || task.assignee_id !== user.id || task.status !== 'Not Started') return;
    tasksApi
      .update(task.id, { status: 'In Progress' })
      .then(() => Promise.all([tasksApi.keys.all, auditKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey }))))
      .catch((e: unknown) => notify.error(`The timer is running, but ${task.code} is still Not Started: ${serverMessage(e)}`));
  };
  const askToStart = () => {
    const timer = useTimerStore.getState();
    if (ownTimerTaskId(timer, user?.id) === null) return start();
    setSwitching({ code: timer.activeTaskCode ?? 'another task', time: formatTimer(timerElapsedSeconds(timer)) });
  };

  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <Button
        type="button"
        size="xs"
        variant="outline"
        leftIcon={<Clock className="w-3.5 h-3.5" aria-hidden="true" />}
        aria-label={`Log time on ${task.code}`}
        onClick={() => setOpen(true)}
      >
        Log time
      </Button>
      {activeTaskId === task.id ? (
        <RunningTime />
      ) : (
        <Button
          type="button"
          size="xs"
          variant="outline"
          leftIcon={<Play className="w-3.5 h-3.5" aria-hidden="true" />}
          aria-label={`Start timer on ${task.code}`}
          onClick={askToStart}
        >
          Start timer
        </Button>
      )}
      {open && <LogTimeDialog isOpen onClose={() => setOpen(false)} task={task} />}
      {switching && (
        <ConfirmDialog
          isOpen
          title="Another timer is running"
          message={
            <>
              <p>
                The timer on <strong>{switching.code}</strong> is at <span className="font-mono">{switching.time}</span>. Starting one on{' '}
                <strong>{task.code}</strong> discards that time.
              </p>
              <p className="mt-2 text-slate-400">To keep it, use Stop and log on the timer first.</p>
            </>
          }
          cancelLabel="Keep it running"
          confirmLabel={`Discard and start on ${task.code}`}
          destructive
          onConfirm={start}
          onClose={() => setSwitching(null)}
        />
      )}
    </span>
  );
};

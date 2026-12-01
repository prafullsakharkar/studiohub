import { useState } from 'react';
import type React from 'react';
import { Clock, Play } from 'lucide-react';
import type { Task } from '@/api/production/work';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { useCan } from '@/core/permissions/useCan';
import { Badge } from '@/shared/components/Badge';
import { Button } from '@/shared/components/Button';
import { formatTimer, timerElapsedSeconds, useTimerStore } from '@/shared/stores/useTimerStore';
import { LogTimeDialog } from './LogTimeDialog';

/**
 * Log time on a task, or run the stopwatch. Both need `timelog.create`. There is one stopwatch: starting it on a task
 * while it runs (or is paused) on another asks first, since the other task's time would be lost.
 */
export const TaskTimeCell: React.FC<{ task: Task }> = ({ task }) => {
  const canLog = useCan('timelog.create');
  const [open, setOpen] = useState(false);
  // The running timer's task and time when the switch was asked for; null when nothing is being asked.
  const [switching, setSwitching] = useState<{ code: string; time: string } | null>(null);
  const activeTaskId = useTimerStore((state) => state.activeTaskId);
  const startTimer = useTimerStore((state) => state.startTimer);
  if (!canLog || task.is_archived) return <span className="text-slate-600">—</span>;

  const start = () =>
    startTimer({ id: task.id, code: task.code, title: task.title, project_id: task.project_id, project_code: task.project_code, project_name: task.project_name, department: task.department });
  const askToStart = () => {
    const timer = useTimerStore.getState();
    if (timer.activeTaskId === null) return start();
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
        <Badge variant="success">Timer running</Badge>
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

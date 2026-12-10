import { useContext } from 'react';
import type { Task } from '@/api/production/work';
import { AuthContext } from '@/core/auth/AuthContext';
import { useCan } from '@/core/permissions/useCan';

export interface TaskAccess {
  /** Whoever plans tasks (`task.update` with `task.create`): every task, every field, archive, restore, assign. */
  canPlan: boolean;
  /** Whether the caller may move this task's status: a planner any task, `task.update` alone only their own. */
  canChangeStatus: (task: Pick<Task, 'assignee_id' | 'is_archived'>) => boolean;
  /** Sending a task to Retake is a review decision: `version.update`, like sending its version back. */
  canSendBack: boolean;
}

/**
 * Who may change a task (CR-81, D-57). `task.update` alone, an artist's, covers only the caller's own tasks and only
 * their status; editing other fields, archiving, restoring and assigning need `task.create` too. The server checks
 * every request again; this only keeps the screens from offering what it refuses.
 */
export function useTaskAccess(): TaskAccess {
  const me = useContext(AuthContext)?.user?.id ?? null;
  const canUpdate = useCan('task.update');
  const canCreate = useCan('task.create');
  const canSendBack = useCan('version.update');
  return {
    canPlan: canUpdate && canCreate,
    canChangeStatus: (task) => canUpdate && !task.is_archived && (canCreate || (me !== null && task.assignee_id === me)),
    canSendBack,
  };
}

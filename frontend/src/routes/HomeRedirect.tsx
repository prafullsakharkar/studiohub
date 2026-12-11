import type React from 'react';
import { Navigate } from 'react-router-dom';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { userHasCode } from '@/core/permissions/access';
import type { User } from '@/types/identity';

/**
 * Where a person starts: artists on My Work, leads on My Team (L1, owner's decision of 2026-12-11), everyone else on
 * the dashboard. Told apart by what they may do, so custom roles follow: artists and leads submit versions and move
 * tasks and do not run the project; leads also plan work (`task.create`).
 */
export function homePath(user: User | null): '/my-work' | '/my-team' | '/dashboard' {
  const may = (code: string) => user !== null && userHasCode(user, code);
  if (!(may('task.view') && may('task.update') && may('version.create') && !may('project.update'))) return '/dashboard';
  return may('task.create') ? '/my-team' : '/my-work';
}

export const HomeRedirect: React.FC = () => {
  const { user } = useCurrentUser();
  return <Navigate to={homePath(user)} replace />;
};

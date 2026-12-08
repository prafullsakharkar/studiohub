import type React from 'react';
import { Navigate } from 'react-router-dom';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { userHasCode } from '@/core/permissions/access';
import type { User } from '@/types/identity';

/**
 * Where a person starts: artists and leads on My Work, everyone else on the dashboard. Told apart by what they may do,
 * so custom roles follow: they submit versions and move tasks, and do not run the project.
 */
export function homePath(user: User | null): '/my-work' | '/dashboard' {
  const may = (code: string) => user !== null && userHasCode(user, code);
  return may('task.view') && may('task.update') && may('version.create') && !may('project.update') ? '/my-work' : '/dashboard';
}

export const HomeRedirect: React.FC = () => {
  const { user } = useCurrentUser();
  return <Navigate to={homePath(user)} replace />;
};

import { reachesEveryProject } from '@/core/permissions/access';
import type { User } from '@/types/identity';

/**
 * Whether `user` is a client member of `projectId` (review pipeline RP-11, C-RP-29): an active membership of it that
 * names a client, and not a superuser or an administrator by role. A client member is served only client-visible comments, and whatever they
 * write is stored client-visible, so the composer does not offer them "Internal". The server decides either way.
 */
export function isClientMemberOf(user: User | null | undefined, projectId: string | null | undefined): boolean {
  if (!user || !projectId || reachesEveryProject(user)) return false;
  return (user.project_memberships ?? []).some((pm) => pm.project_id === projectId && Boolean(pm.client_id) && (pm.status ?? '').toLowerCase() === 'active');
}

import { useQueries, useQuery } from '@tanstack/react-query';
import { useMemo } from 'react';
import { groupKeys, groupsApi, roleKeys, rolesApi } from '@/api/identity/rbac';
import type { Group, Role } from '@/api/identity/rbac';
import { fetchAllRows } from '@/shared/data/listing';
import { ASSISTANT_ROLE, opensAssistant, rolesByUser } from '../peopleAccess';
import type { PersonRoles } from '../peopleAccess';
import { useUsersIndex } from './useIdentityData';

/**
 * Everyone with the roles they hold, for the People tab. The user list carries no roles, so they are read from each
 * role's holders (`identity.role.view`) and each group's members and roles (`identity.group.view`; without it the
 * roles that come through groups are left out). Each sub-list shares the role and group pages' query keys, so a change
 * on either refreshes the other.
 */
export function useAccessOverview({ withGroups }: { withGroups: boolean }) {
  const users = useUsersIndex();
  const roles = useQuery({
    queryKey: [...roleKeys.all, 'all'],
    queryFn: ({ signal }) => fetchAllRows(rolesApi.list, { ordering: 'priority' }, { signal }),
    staleTime: 60_000,
  });
  const groups = useQuery({
    queryKey: [...groupKeys.all, 'all'],
    queryFn: ({ signal }) => fetchAllRows(groupsApi.list, {}, { signal }),
    staleTime: 60_000,
    enabled: withGroups,
  });

  const roleRows: Role[] = roles.data ?? [];
  const groupRows: Group[] = withGroups ? (groups.data ?? []) : [];

  const holders = useQueries({
    queries: roleRows.map((role) => ({
      queryKey: [...roleKeys.detail(role.id), 'users'],
      queryFn: ({ signal }: { signal: AbortSignal }) => rolesApi.users(role.id, signal),
    })),
  });
  // Which roles open the assistant, for its check (CR-103). Only asked where the role behind the check exists.
  const assistantRole = roleRows.find((r) => r.code === ASSISTANT_ROLE && r.is_active !== false);
  const grants = useQueries({
    queries: (assistantRole ? roleRows : []).map((role) => ({
      queryKey: [...roleKeys.detail(role.id), 'permissions'],
      queryFn: ({ signal }: { signal: AbortSignal }) => rolesApi.permissions(role.id, signal),
    })),
  });
  const members = useQueries({
    queries: groupRows.map((group) => ({
      queryKey: [...groupKeys.detail(group.id), 'members'],
      queryFn: ({ signal }: { signal: AbortSignal }) => groupsApi.members(group.id, signal),
    })),
  });
  const groupRoles = useQueries({
    queries: groupRows.map((group) => ({
      queryKey: [...groupKeys.detail(group.id), 'roles'],
      queryFn: ({ signal }: { signal: AbortSignal }) => groupsApi.roles(group.id, signal),
    })),
  });

  // A stamp of every sub-list's data: the arrays `useQueries` returns are new on every render.
  const stamp = [roles.dataUpdatedAt, groups.dataUpdatedAt, ...holders.map((q) => q.dataUpdatedAt), ...members.map((q) => q.dataUpdatedAt), ...groupRoles.map((q) => q.dataUpdatedAt)].join('|');

  // biome-ignore lint/correctness/useExhaustiveDependencies: `stamp` changes whenever any of the lists does
  const { byUser, holdersByRole } = useMemo(() => {
    const roleHolders = roleRows.map((role, i) => ({ role: { id: role.id, name: role.name, code: role.code }, userIds: (holders[i]?.data ?? []).map((a) => a.user.id) }));
    return {
      byUser: rolesByUser(
        roleHolders,
        groupRows.map((group, i) => ({
          group: { id: group.id, name: group.name, code: group.code },
          memberIds: (members[i]?.data ?? []).filter((m) => !m.left_at).map((m) => m.user.id),
          roles: (groupRoles[i]?.data ?? []).map((l) => l.role),
        }))
      ) as Map<string, PersonRoles>,
      /** The holders of each role directly, for the give/remove dialog. */
      holdersByRole: new Map(roleHolders.map((h) => [h.role.id, new Set(h.userIds)] as const)),
    };
  }, [stamp, withGroups]);

  const openingRoles = new Set(roleRows.filter((role, i) => role.is_active !== false && opensAssistant(grants[i]?.data ?? [])).map((r) => r.id));

  const all = [users, roles, ...holders, ...grants, ...(withGroups ? [groups, ...members, ...groupRoles] : [])];
  const isLoading = all.some((q) => q.isLoading);
  // A group sub-list the caller may not read only hides the roles that come through groups.
  const error = users.error ?? roles.error ?? holders.find((q) => q.error)?.error ?? grants.find((q) => q.error)?.error ?? null;
  const groupsIncomplete = withGroups && [groups, ...members, ...groupRoles].some((q) => q.error);

  return {
    users: users.users,
    roles: roleRows,
    byUser,
    holdersByRole,
    /** The role behind the AI Assistant check; undefined on a server that has none. */
    assistantRole,
    /** The ids of the active roles that open the assistant. */
    openingRoles,
    isLoading,
    error,
    groupsIncomplete,
    refetch: () => Promise.all([users.refetch(), roles.refetch(), ...holders.map((q) => q.refetch()), ...grants.map((q) => q.refetch())]),
  };
}

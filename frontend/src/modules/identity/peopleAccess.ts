import { serverMessage } from '@/api/errors/serverMessage';
import { rolesApi } from '@/api/identity/rbac';
import type { GroupRef, RolePermissionGrant, RoleRef } from '@/api/identity/rbac';
import type { UserSummary } from '@/api/identity/users';

/** The roles one person holds: given to them, and through the groups they are in. */
export interface PersonRoles {
  direct: RoleRef[];
  viaGroups: Array<{ role: RoleRef; group: GroupRef }>;
}

export const NO_ROLES: PersonRoles = { direct: [], viaGroups: [] };

/** Who holds what, from `GET /roles/{id}/users/`, `GET /groups/{id}/members/` and `GET /groups/{id}/roles/`. */
export function rolesByUser(
  roleHolders: ReadonlyArray<{ role: RoleRef; userIds: readonly string[] }>,
  groups: ReadonlyArray<{ group: GroupRef; memberIds: readonly string[]; roles: readonly RoleRef[] }>
): Map<string, PersonRoles> {
  const byUser = new Map<string, PersonRoles>();
  const entry = (userId: string) => {
    let found = byUser.get(userId);
    if (!found) {
      found = { direct: [], viaGroups: [] };
      byUser.set(userId, found);
    }
    return found;
  };
  for (const { role, userIds } of roleHolders) for (const id of userIds) entry(id).direct.push(role);
  for (const { group, memberIds, roles } of groups) for (const id of memberIds) for (const role of roles) entry(id).viaGroups.push({ role, group });
  return byUser;
}

/** The seeded role behind the AI Assistant check (CR-103): it grants `assistant.use` and nothing else. */
export const ASSISTANT_ROLE = 'ai-assistant';
const ASSISTANT_PERMISSION = 'assistant.use';

/** Whether a role's grants (`GET /roles/{id}/permissions/`) open the assistant now. */
export const opensAssistant = (grants: readonly RolePermissionGrant[], now = Date.now()) =>
  grants.some((g) => g.permission.code === ASSISTANT_PERMISSION && g.granted && (!g.expires_at || Date.parse(g.expires_at) > now));

/** How a person has the assistant: ticked (the role given directly), through something else they hold, or not at all. */
export type AssistantAccess = { kind: 'ticked' } | { kind: 'through'; name: string } | { kind: 'none' };

/** `openingRoles`: the ids of the active roles that open the assistant. What a tick can't take away wins over the tick. */
export function assistantAccess(roles: PersonRoles, openingRoles: ReadonlySet<string>): AssistantAccess {
  const other = roles.direct.find((r) => r.code !== ASSISTANT_ROLE && openingRoles.has(r.id));
  if (other) return { kind: 'through', name: `the role ${other.name}` };
  const group = roles.viaGroups.find((g) => openingRoles.has(g.role.id));
  if (group) return { kind: 'through', name: `the group ${group.group.name}` };
  return roles.direct.some((r) => r.code === ASSISTANT_ROLE) ? { kind: 'ticked' } : { kind: 'none' };
}

/** A person's name as the table shows it: the display name, else the e-mail. */
export const personName = (u: Pick<UserSummary, 'display_name' | 'email'>) => (u.display_name || '').trim() || u.email;

/** Whether a row matches the search box: name or e-mail, case ignored. */
export const matchesSearch = (u: Pick<UserSummary, 'display_name' | 'email' | 'full_name'>, search: string) => {
  const needle = search.trim().toLowerCase();
  if (!needle) return true;
  return [u.display_name, u.full_name, u.email].some((v) => (v ?? '').toLowerCase().includes(needle));
};

/** The role filter: every role, people with no role at all, or the holders of one role (directly or through a group). */
export type RoleFilter = { kind: 'any' } | { kind: 'none' } | { kind: 'role'; roleId: string };

export function matchesRole(roles: PersonRoles, filter: RoleFilter): boolean {
  if (filter.kind === 'any') return true;
  if (filter.kind === 'none') return roles.direct.length === 0 && roles.viaGroups.length === 0;
  return roles.direct.some((r) => r.id === filter.roleId) || roles.viaGroups.some((g) => g.role.id === filter.roleId);
}

export type RoleChangeMode = 'give' | 'remove';

/** What giving or removing one role for the ticked people did. */
export interface RoleChangeOutcome {
  mode: RoleChangeMode;
  role: RoleRef;
  changed: string[];
  /** Already had it (give) or did not have it directly (remove): nothing to do. */
  unchanged: string[];
  /** The caller's own account: the server refuses a change of your own roles. */
  self: string[];
  failed: Array<{ name: string; reason: string }>;
}

type Ticked = Pick<UserSummary, 'id' | 'email' | 'display_name'>;

/**
 * Gives (`POST /roles/{id}/users/`) or removes (`DELETE`) one role for each ticked person, one call each. A refusal does
 * not stop the rest; the server's rules for a single assignment hold for every call (a system role needs a superuser,
 * the caller must hold what the role grants, the last administrator stays).
 */
export async function changeRole(
  mode: RoleChangeMode,
  role: RoleRef,
  people: readonly Ticked[],
  holderIds: ReadonlySet<string>,
  selfId: string | undefined
): Promise<RoleChangeOutcome> {
  const outcome: RoleChangeOutcome = { mode, role, changed: [], unchanged: [], self: [], failed: [] };
  for (const person of people) {
    const name = personName(person);
    if (person.id === selfId) {
      outcome.self.push(name);
      continue;
    }
    if (holderIds.has(person.id) === (mode === 'give')) {
      outcome.unchanged.push(name);
      continue;
    }
    try {
      if (mode === 'give') await rolesApi.assignUser(role.id, person.id);
      else await rolesApi.unassignUser(role.id, person.id);
      outcome.changed.push(name);
    } catch (error) {
      outcome.failed.push({ name, reason: serverMessage(error) });
    }
  }
  return outcome;
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** The sentences shown after a change. */
export function outcomeLines(o: RoleChangeOutcome): Array<{ text: string; warn: boolean }> {
  const lines: Array<{ text: string; warn: boolean }> = [];
  const done = o.mode === 'give' ? `Gave ${o.role.name} to` : `Removed ${o.role.name} from`;
  lines.push({ text: `${done} ${plural(o.changed.length, 'person').replace('persons', 'people')}.`, warn: false });
  if (o.unchanged.length > 0) {
    const why = o.mode === 'give' ? 'Already had it' : 'Did not hold it directly';
    lines.push({ text: `${why}: ${o.unchanged.join(', ')}.`, warn: false });
  }
  if (o.self.length > 0) lines.push({ text: 'Your own roles were left alone: someone else must change them.', warn: true });
  for (const f of o.failed) lines.push({ text: `Not changed: ${f.name}: ${f.reason}`, warn: true });
  return lines;
}

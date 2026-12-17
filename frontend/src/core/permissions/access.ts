import type { ProjectMembership, User } from '@/types/identity';
import { isBackendPermissionCode } from './backendCodes';
import { PERMISSION_MAP } from './permissionMap';
import type { PermissionRule } from './permissionMap';

/**
 * The one authorization rule of the frontend:
 *
 *   allowed = user.is_superuser
 *           ∨ (backend codes the gate maps to) ⊆ user.permissions       (global)
 *   and, for project data, an active membership of that project (an administrator by role needs none:
 *   `user.all_projects`, the server's own rule; the codes above still apply).
 *
 * `user.permissions` comes from `/auth/me/` and holds backend codes only. The server stays
 * authoritative (every request is checked again); this decides what the UI offers.
 * Deny by default: an unknown code is denied and reported once.
 */

export interface AccessContext {
  projectId?: string;
  showId?: string;
}

const warned = new Set<string>();

/** Rule for a gate code: an explicit mapping, else the code itself if the backend knows it. */
export function resolveRule(code: string): PermissionRule | null {
  const mapped = PERMISSION_MAP[code];
  if (mapped) return mapped;
  if (isBackendPermissionCode(code)) return { kind: 'codes', all: [code], why: 'Backend permission code.' };
  return null;
}

export function userHasCode(user: User, code: string): boolean {
  return user.is_superuser === true || (user.permissions ?? []).includes(code);
}

/**
 * Whether the user reaches every project without being a member of it: a superuser, or an administrator by role, as
 * `/auth/me/` says (CR-101). It opens projects only; what the user may do in them still follows their codes.
 */
export function reachesEveryProject(user: User): boolean {
  return user.is_superuser === true || user.all_projects === true;
}

/** Active membership of a project, matched by id or code (the API accepts both). */
export function findActiveMembership(user: User, projectId: string): ProjectMembership | undefined {
  const wanted = projectId.toLowerCase();
  return (user.project_memberships ?? []).find((pm) => {
    const matches =
      pm.project_id?.toLowerCase() === wanted ||
      pm.projectId?.toLowerCase() === wanted ||
      pm.project_code?.toLowerCase() === wanted;
    return matches && (pm.status ?? 'active').toLowerCase() === 'active';
  });
}

/** What an active membership of a project is limited to; `null` when it covers the whole project. */
export type PartialMembership = 'show' | 'department' | 'external';

/**
 * Whether the user's membership of `projectId` covers only part of it, and which part. The views that sum up a
 * project as a whole (its dashboard, summary, members, notes, schedule, activity) answer 404 to such a member:
 * the backend's `user_has_full_project_access` admits internal memberships bound to no show and naming no
 * department, and never a vendor or client membership (TM-002).
 *
 * `null` for a superuser or an administrator by role (whatever their membership says), for a whole-project
 * membership, and when there is no active membership at all: then the server decides.
 */
export function partialMembershipOf(user: User | null, projectId: string): PartialMembership | null {
  if (!user || reachesEveryProject(user) || !projectId) return null;
  const membership = findActiveMembership(user, projectId);
  if (!membership) return null;
  if (membership.vendor_id || membership.client_id) return 'external';
  if (membership.show_id || membership.showId) return 'show';
  if (membership.department || membership.department_id) return 'department';
  return null;
}

function membershipAllows(user: User, context: AccessContext): boolean {
  if (!context.projectId || reachesEveryProject(user)) return true;
  const membership = findActiveMembership(user, context.projectId);
  if (!membership) return false;
  if (context.showId && membership.scope === 'SHOW') {
    const memberShow = membership.show_id ?? membership.showId;
    if (memberShow && memberShow !== context.showId) return false;
  }
  return true;
}

export function evaluateAccess(user: User | null, code: string, context: AccessContext = {}): boolean {
  if (!user || !code || user.is_active === false) return false;

  const rule = resolveRule(code);
  if (!rule) {
    if (!warned.has(code)) {
      warned.add(code);
      console.warn(`[permissions] "${code}" is neither a backend code nor in PERMISSION_MAP; denying.`);
    }
    return false;
  }

  if (rule.kind === 'unbacked') return false;
  if (!membershipAllows(user, context)) return false;
  if (rule.kind === 'open') return true;

  const all = rule.all ?? [];
  const any = rule.any ?? [];
  const allOk = all.every((c) => userHasCode(user, c));
  const anyOk = any.length === 0 || any.some((c) => userHasCode(user, c));
  return allOk && anyOk;
}

/** Test seam. */
export function __resetPermissionWarningsForTests(): void {
  warned.clear();
}

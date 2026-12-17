import { describe, expect, it } from 'vitest';
import { isClientMemberOf } from '@/modules/production/review/clientMember';
import type { User } from '@/types/identity';
import { evaluateAccess, partialMembershipOf } from '../access';
import { filterAccessibleProjects } from '../accessControl';
import { checkUserHasProjectAccess, isPlatformSuperuser } from '../rbac';

/** CR-101: an administrator by role reaches every project (`all_projects` from `/auth/me/`), and no more than that. */
const base = { id: 'u', email: 'u@example.test', is_active: true, is_superuser: false, permissions: ['project.view', 'shot.create'], project_memberships: [] };
const admin = { ...base, all_projects: true } as User;
const other = { ...base, all_projects: false } as User;
const projects = [{ id: 'p-1' }, { id: 'p-2', status: 'Archived' }];
const clientOf = { project_id: 'p-1', client_id: 'c-1', status: 'active' };

describe('an administrator by role', () => {
  it('sees a project they are not a member of, and another person does not', () => {
    expect(filterAccessibleProjects(admin, projects).map((p) => p.id)).toEqual(['p-1']); // archived ones stay out
    expect(filterAccessibleProjects(other, projects)).toEqual([]);
    expect(checkUserHasProjectAccess(admin, 'p-1')).toBe(true);
    expect(checkUserHasProjectAccess(other, 'p-1')).toBe(false);
    expect(checkUserHasProjectAccess({ ...admin, is_active: false }, 'p-1')).toBe(false);
  });

  it('may do there what their codes allow, and nothing else', () => {
    expect(evaluateAccess(admin, 'shot.create', { projectId: 'p-1' })).toBe(true);
    expect(evaluateAccess(admin, 'shot.delete', { projectId: 'p-1' })).toBe(false);
    expect(evaluateAccess(other, 'shot.create', { projectId: 'p-1' })).toBe(false);
    expect(isPlatformSuperuser(admin)).toBe(false);
  });

  it('is not narrowed by a membership, as on the server', () => {
    const project_memberships = [clientOf] as unknown as User['project_memberships'];
    expect(partialMembershipOf({ ...admin, project_memberships }, 'p-1')).toBeNull();
    expect(partialMembershipOf({ ...other, project_memberships }, 'p-1')).toBe('external');
    expect(isClientMemberOf({ ...admin, project_memberships }, 'p-1')).toBe(false);
    expect(isClientMemberOf({ ...other, project_memberships }, 'p-1')).toBe(true);
  });
});

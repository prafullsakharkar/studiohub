import { apiClient } from '@/api/client/ApiClient';
import type { components } from '@/core/api/generated/openapi';
import { fetchAllRows, listFetcher } from '@/shared/data/listing';
import { createQueryKeys } from '@/shared/data/queryKeys';

type Schemas = components['schemas'];

/** `GET /identity/users/` row (a bare array, scoped to what the caller may see). */
/** CR-108 adds the login's profile names to every users answer; the OpenAPI snapshot predates them. */
interface LoginNames {
  first_name: string;
  last_name: string;
  /** CR-109: the name was set in StudioHub, so the directory no longer replaces it at sign-in. */
  name_set_here: boolean;
  /** CR-114: a deleted login, which those who see every user can read and restore. */
  is_deleted: boolean;
}
export type UserSummary = Schemas['UserList'] & LoginNames;
export type UserDetail = Schemas['UserDetail'] & LoginNames;

export const userKeys = createQueryKeys('identity-users');

/** `POST /identity/users/`. The password must satisfy the server policy (12+ characters, not common). */
export interface UserCreateInput {
  email: string;
  password: string;
}

/**
 * Account lifecycle actions: `POST /identity/users/{id}/<action>/`. The permission each needs is
 * enforced by the server (`identity.user.*`); the keys below are the URL segments.
 */
export const USER_ACTIONS = {
  activate: { path: 'activate', permission: 'identity.user.activate' },
  deactivate: { path: 'deactivate', permission: 'identity.user.deactivate' },
  suspend: { path: 'suspend', permission: 'identity.user.deactivate' },
  unsuspend: { path: 'unsuspend', permission: 'identity.user.activate' },
  archive: { path: 'archive', permission: 'identity.user.archive' },
  restore: { path: 'restore', permission: 'identity.user.restore' },
  resetPassword: { path: 'reset-password', permission: 'identity.user.reset_password' },
  forcePasswordChange: { path: 'force-password-change', permission: 'identity.user.update' },
  revokeSessions: { path: 'revoke-sessions', permission: 'identity.user.update' },
} as const;
export type UserAction = keyof typeof USER_ACTIONS;

/**
 * `POST /identity/users/{id}/set-password/` (CR-106, `identity.user.reset_password`): an administrator gives a local login a
 * new password. Never one's own (400 `own_account`) or a directory login (400 `password_managed_by_directory`); the policy
 * and the last 5 passwords apply (400 on `new_password`), every session of the person ends, and with `must_change` (the
 * server's default) the person chooses their own at the next sign-in.
 */
export interface UserSetPasswordInput {
  new_password: string;
  confirm_password: string;
  must_change: boolean;
}

export const usersApi = {
  list: listFetcher<UserSummary>('/api/v1/identity/users/'),
  get: (id: string, signal?: AbortSignal) => apiClient.get<UserDetail>(`/api/v1/identity/users/${id}/`, { signal }),
  create: (input: UserCreateInput) => apiClient.post<UserDetail>('/api/v1/identity/users/', input),
  /**
   * `PATCH /identity/users/{id}/` (`identity.user.update`). `email` is the login's sign-in address: another login's is a 400
   * on `email`. `first_name`/`last_name` (CR-108) are its profile's: both empty is a 400 on `first_name`; a directory login's
   * are then kept from the directory (`name_set_here`) until `name_from_directory: true` (CR-109). The linked person's name
   * and e-mail follow (DOM-MD-PER-10).
   */
  update: (id: string, patch: { is_staff?: boolean; is_active?: boolean; email?: string; first_name?: string; last_name?: string; name_from_directory?: boolean }) => apiClient.patch<UserDetail>(`/api/v1/identity/users/${id}/`, patch),
  /**
   * CR-114: the deleted login with this e-mail, if any (`?deleted=true&email=`, which matches part of an address, so the
   * exact one is picked). Only those who see every user get deleted logins.
   */
  deletedByEmail: async (email: string, signal?: AbortSignal) => {
    const rows = await fetchAllRows(usersApi.list, { deleted: 'true', email }, { signal });
    return rows.find((u) => u.email.toLowerCase() === email.trim().toLowerCase()) ?? null;
  },
  act: (id: string, action: UserAction) =>
    apiClient.post<{ detail?: string; sessions?: number }>(`/api/v1/identity/users/${id}/${USER_ACTIONS[action].path}/`, {}),
  setPassword: (id: string, input: UserSetPasswordInput) =>
    apiClient.post<{ detail: string; must_change: boolean }>(`/api/v1/identity/users/${id}/set-password/`, input),
  /** `POST …/require-mfa/` (`identity.user.require_mfa`, CR-40): two-factor sign-in for this account whatever the policy says. */
  requireMfa: (id: string, required: boolean) => apiClient.post<{ mfa_required: boolean }>(`/api/v1/identity/users/${id}/require-mfa/`, { required }),
};

/**
 * `POST /people/{id}/link-user/` and `/unlink-user/` (masterdata). 409 if the user is linked to another person, unless `move`
 * (CR-45): then that person is unlinked and loses its e-mail, and the login goes to this one.
 */
export const personLinkApi = {
  link: (personId: string, userId: string, move = false) =>
    apiClient.post<{ id: string; user: string | null }>(`/api/v1/people/${personId}/link-user/`, move ? { user: userId, move: true } : { user: userId }),
  unlink: (personId: string) => apiClient.post<{ id: string; user: string | null }>(`/api/v1/people/${personId}/unlink-user/`, {}),
};

import { apiClient } from '@/api/client/ApiClient';
import type { components } from '@/core/api/generated/openapi';
import { createQueryKeys } from '@/shared/data/queryKeys';

type Schemas = components['schemas'];

/**
 * `GET /identity/directory/`: the one directory (LDAP) configuration (CR-40, ADR-0039). The service
 * password is write-only; a read says only whether one is set (`bind_password_set`).
 */
export type DirectoryConfiguration = Schemas['DirectoryConfiguration'];
/** `PATCH` body: `bind_password` sets a new one, `''` clears it, absent keeps it. */
export type DirectoryConfigurationPatch = Schemas['PatchedDirectoryConfiguration'];

/**
 * Why a directory test could not ask the directory (CR-63): `detail` is the sentence to show, this the
 * code behind it. `unknown` keeps the old sentence.
 */
export type DirectoryFault =
  | 'unreachable'
  | 'certificate_untrusted'
  | 'certificate_name'
  | 'tls_failed'
  | 'starttls_refused'
  | 'bind_refused'
  | 'search_base'
  | 'unknown';

/** `POST …/test-connection/` (200 either way; `ok` says whether it worked). Shape from `_directory_flow.json`. */
export interface DirectoryConnectionResult {
  ok: boolean;
  detail: string;
  tested_at?: string;
  /** Present when the directory could not be asked (CR-63). */
  reason?: DirectoryFault;
}

/** One entry, as the "test a username" check shows it (the attributes a sign-in would copy). */
export interface DirectoryEntryPreview {
  dn: string;
  subject: string;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
  display_name: string;
}

/** `POST …/test-user/`: `found` false carries `detail`; found carries the entry and what stops it signing in. */
export interface DirectoryUserResult {
  ok: boolean;
  found: boolean;
  detail?: string;
  /** Present when the directory could not be asked (CR-63). */
  reason?: DirectoryFault;
  entry?: DirectoryEntryPreview;
  problems?: string[];
}

/**
 * `POST …/link/` (CR-58): link the local account with `email` to the entry with `username`. `dry_run`
 * checks and names the entry without linking (`linked: false`). A 400 names `email` or `username`; a 503
 * (`directory_unavailable`) means the directory could not be asked. Shape from `_directory_link_sync_cr58_flow.json`.
 */
export interface DirectoryLinkResult {
  email: string;
  username: string;
  dn: string;
  linked: boolean;
}

/**
 * `POST …/sync/` (CR-58): deactivate the directory accounts whose entry is gone, refresh the others.
 * `skipped` are usernames more than one entry matches (left alone). 409 (`directory_sign_in_off`) while sign-in
 * is off; 503 (`directory_unavailable`) when the directory cannot be asked, and then nothing changed.
 */
export interface DirectorySyncResult {
  dry_run: boolean;
  refreshed: number;
  deactivated: string[];
  skipped: string[];
}

/**
 * What `POST …/add/` (CR-96) did, or would do on a check, with one username:
 * - `added` / `would_add`: an account made as a first sign-in makes it, with the chosen role (else the default role);
 * - `exists`: the entry already has an account; with a role, it is given that role too;
 * - `own_account`: the caller's own account, whose roles are not changed;
 * - `not_found`, `ambiguous` (more than one entry, or the username moved to another entry), `no_email`;
 * - `email_taken`: the entry's e-mail belongs to an account not linked to it (Link does that on purpose).
 */
export type DirectoryAddStatus = 'added' | 'would_add' | 'exists' | 'own_account' | 'not_found' | 'ambiguous' | 'no_email' | 'email_taken';

export interface DirectoryAddRow {
  username: string;
  status: DirectoryAddStatus;
  email: string;
  display_name: string;
  dn: string;
}

/**
 * `POST …/add/` (CR-96): directory people added before their first sign-in. 403 when the caller may not give the
 * role (a system role needs a superuser), 400 on `usernames` (1 to 200) or `role_id`, 409 `directory_sign_in_off`,
 * 503 `directory_unavailable` (nothing changed). Shape from `_directory_add_cr96_flow.json`.
 */
export interface DirectoryAddResult {
  dry_run: boolean;
  role: { id: string; code: string; name: string } | null;
  rows: DirectoryAddRow[];
}

/** Usernames one add may name (Q-96-3). */
export const DIRECTORY_ADD_LIMIT = 200;

export const directoryKeys = createQueryKeys('identity-directory');

const BASE = '/api/v1/identity/directory/';

export const directoryApi = {
  get: (signal?: AbortSignal) => apiClient.get<DirectoryConfiguration>(BASE, { signal }),
  update: (patch: DirectoryConfigurationPatch) => apiClient.patch<DirectoryConfiguration>(BASE, patch),
  testConnection: () => apiClient.post<DirectoryConnectionResult>(`${BASE}test-connection/`, {}),
  testUser: (username: string) => apiClient.post<DirectoryUserResult>(`${BASE}test-user/`, { username }),
  link: (body: { email: string; username: string; dry_run: boolean }) => apiClient.post<DirectoryLinkResult>(`${BASE}link/`, body),
  sync: (dryRun: boolean) => apiClient.post<DirectorySyncResult>(`${BASE}sync/`, { dry_run: dryRun }),
  add: (body: { usernames: string[]; role_id?: string | null; dry_run: boolean }) => apiClient.post<DirectoryAddResult>(`${BASE}add/`, body),
};

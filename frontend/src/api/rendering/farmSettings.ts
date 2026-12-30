import { apiClient } from '@/api/client/ApiClient';
import { createQueryKeys } from '@/shared/data/queryKeys';

/**
 * `GET /rendering/settings/`: the one Muster connection (CR-111, ADR-0045), `render.farm.manage` only. Newer than the
 * generated schema snapshot, so typed here and pinned in `farmSettingsRowKeys.ts` to `_render_farm_settings_flow.json`.
 * The password is write-only: a read says only whether one is saved (`has_password`).
 */
export interface RenderFarmSettings {
  enabled: boolean;
  /** `https://…`, or `http://` to a private IP address only (Muster's sign-in sends the password in the address). */
  base_url: string;
  /** PEM of the web server's certificate or CA, for HTTPS with a studio certificate; empty trusts the system's. */
  ca_certificate: string;
  username: string;
  has_password: boolean;
  /** False when the server has no RENDER_FARM_ENCRYPTION_KEY: no password can be saved or read. */
  encryption_key_set: boolean;
  timeout_seconds: number;
  /** The farm's project codes followed, upper-cased; only their render jobs are copied. Turning on needs one. */
  projects: string[];
  /** The last passing connection test; cleared when a connection setting changes. Turning on needs one. */
  last_tested_at: string | null;
  last_synced_at: string | null;
  /** Why the last sync failed, in words; empty after a good one. */
  last_sync_error: string;
  updated_at: string;
}

/** `PATCH` body: `password` sets a new one, `''` removes it, absent keeps it. A 400 names the field. */
export type RenderFarmSettingsPatch = Partial<
  Pick<RenderFarmSettings, 'enabled' | 'base_url' | 'ca_certificate' | 'username' | 'timeout_seconds' | 'projects'>
> & { password?: string };

/** Why a connection test failed (`muster_client.REASONS`, and the password that cannot be read). */
export type RenderFarmFault = 'unreachable' | 'timeout' | 'certificate' | 'sign_in_refused' | 'bad_answer' | 'secret_unavailable';

/**
 * `POST /rendering/settings/test/` (200 either way): signs in with the saved settings and reads one queue entry.
 * `detail` is the sentence to show; `reason` is absent when the settings are not complete yet.
 */
export interface RenderFarmTestResult {
  ok: boolean;
  detail: string;
  tested_at?: string;
  reason?: RenderFarmFault;
}

export const renderFarmKeys = createQueryKeys('rendering-settings');

const BASE = '/api/v1/rendering/settings/';

export const renderFarmApi = {
  get: (signal?: AbortSignal) => apiClient.get<RenderFarmSettings>(BASE, { signal }),
  update: (patch: RenderFarmSettingsPatch) => apiClient.patch<RenderFarmSettings>(BASE, patch),
  test: () => apiClient.post<RenderFarmTestResult>(`${BASE}test/`, {}),
};

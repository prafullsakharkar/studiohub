/**
 * Exhaustive field list for the hand-written `RenderFarmSettings` type. It lives outside `__tests__` because tsconfig
 * excludes tests from `tsc`: `Record<keyof T, true>` only fails to compile when this file is compiled. The contract
 * test compares the list with the captured responses.
 */
import type { RenderFarmSettings } from './farmSettings';

export const RENDER_FARM_SETTINGS_KEYS: Record<keyof RenderFarmSettings, true> = {
  base_url: true,
  ca_certificate: true,
  enabled: true,
  encryption_key_set: true,
  has_password: true,
  last_sync_error: true,
  last_synced_at: true,
  last_tested_at: true,
  projects: true,
  timeout_seconds: true,
  updated_at: true,
  username: true,
};

import { useQuery } from '@tanstack/react-query';
import { apiClient } from '@/api/client/ApiClient';

/** `GET /api/v1/info/status/` (CR-67): which systems answer. */
export interface SystemStatus {
  status: 'operational' | 'degraded';
  checks: Record<string, 'ok' | 'down'>;
  checked_at: string;
}

/** The sign-in page asks again this often; the backend reuses one answer for 10 s. */
export const SYSTEM_STATUS_REFRESH_MS = 30_000;

export const useSystemStatus = () =>
  useQuery({
    queryKey: ['platform', 'system-status'],
    queryFn: () => apiClient.get<SystemStatus>('/api/v1/info/status/'),
    refetchInterval: SYSTEM_STATUS_REFRESH_MS,
    staleTime: SYSTEM_STATUS_REFRESH_MS / 2,
  });

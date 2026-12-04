import type { SystemStatus } from './useSystemStatus';

export type NetworkTone = 'live' | 'degraded' | 'down' | 'pending';

export interface NetworkStatus {
  tone: NetworkTone;
  text: string;
}

const SYSTEM_NAMES: Record<string, string> = { api: 'API', database: 'DATABASE', cache: 'CACHE' };

/**
 * The sign-in page's "STUDIO NETWORK STATUS" from the status query (CR-67). Every state is what the backend
 * just said: nothing is claimed before it answers, and a failed request reads as unreachable.
 */
export function networkStatus(query: { data?: SystemStatus; isError: boolean }): NetworkStatus {
  if (query.isError) return { tone: 'down', text: 'UNREACHABLE' };
  const data = query.data;
  if (!data) return { tone: 'pending', text: 'CHECKING…' };
  if (data.status === 'operational') return { tone: 'live', text: 'ALL SYSTEMS LIVE' };
  const down = Object.entries(data.checks ?? {})
    .filter(([, state]) => state !== 'ok')
    .map(([name]) => SYSTEM_NAMES[name] ?? name.toUpperCase());
  return { tone: 'degraded', text: down.length > 0 ? `DEGRADED: ${down.join(', ')} DOWN` : 'DEGRADED' };
}

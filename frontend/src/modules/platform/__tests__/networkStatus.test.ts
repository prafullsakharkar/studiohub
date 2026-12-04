import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import { networkStatus } from '../health/networkStatus';

const cr67 = loadSample('core/_status_cr67.json');

describe('networkStatus (GET /api/v1/info/status/, CR-67)', () => {
  it('is live only when the backend says every system answers', () => {
    expect(networkStatus({ data: cr67.operational.body, isError: false })).toEqual({ tone: 'live', text: 'ALL SYSTEMS LIVE' });
  });

  it('names what is down', () => {
    expect(networkStatus({ data: cr67.database_down.body, isError: false })).toEqual({
      tone: 'degraded',
      text: 'DEGRADED: DATABASE DOWN',
    });
    expect(networkStatus({ data: cr67.cache_down.body, isError: false }).text).toBe('DEGRADED: CACHE DOWN');
    const both = { ...cr67.cache_down.body, checks: { ...cr67.cache_down.body.checks, database: 'down' } };
    expect(networkStatus({ data: both, isError: false }).text).toBe('DEGRADED: DATABASE, CACHE DOWN');
  });

  it('claims nothing before the answer, and a failed request is unreachable', () => {
    expect(networkStatus({ data: undefined, isError: false })).toEqual({ tone: 'pending', text: 'CHECKING…' });
    expect(networkStatus({ data: undefined, isError: true })).toEqual({ tone: 'down', text: 'UNREACHABLE' });
    // A later failure wins over an older good answer.
    expect(networkStatus({ data: cr67.operational.body, isError: true }).tone).toBe('down');
  });
});

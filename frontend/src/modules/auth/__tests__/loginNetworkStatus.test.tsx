import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { LoginPage } from '../pages/LoginPage';

const cr67 = loadSample('core/_status_cr67.json');
const STATUS_PATH = '/api/v1/info/status/';
type Reply = { status: number; body: unknown };

function renderLogin() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={['/login']}>
        <AuthProvider>
          <LoginPage />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>
  );
}

/** Serve `reply()` for the status route (re-read on every request) and nothing for the rest. */
function serveStatus(reply: () => Reply) {
  return mockFetch((call) => (new URL(call.url).pathname === STATUS_PATH ? reply() : {}));
}

const pill = () => screen.getByRole('status');

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('the sign-in page shows the live system status (CR-67)', () => {
  it('says ALL SYSTEMS LIVE only once the backend says so', async () => {
    const { calls } = serveStatus(() => cr67.operational);
    renderLogin();

    await waitFor(() => expect(pill().textContent).toContain('ALL SYSTEMS LIVE'));
    expect(pill().getAttribute('data-tone')).toBe('live');
    expect(calls.filter((c) => new URL(c.url).pathname === STATUS_PATH)[0].method).toBe('GET');
  });

  it('names a system that is down', async () => {
    serveStatus(() => cr67.database_down);
    renderLogin();

    await waitFor(() => expect(pill().textContent).toContain('DEGRADED: DATABASE DOWN'));
    expect(pill().getAttribute('data-tone')).toBe('degraded');
    expect(pill().textContent).not.toContain('ALL SYSTEMS LIVE');
  });

  it('is unreachable when the backend does not answer', async () => {
    serveStatus(() => ({ status: 503, body: {} }));
    renderLogin();

    await waitFor(() => expect(pill().textContent).toContain('UNREACHABLE'));
    expect(pill().getAttribute('data-tone')).toBe('down');
  });

  it('claims nothing while the first answer is on its way', () => {
    serveStatus(() => cr67.operational);
    renderLogin();

    expect(pill().textContent).toContain('CHECKING…');
    expect(pill().textContent).not.toContain('ALL SYSTEMS LIVE');
  });

  it('asks again every 30 s and follows the change', async () => {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'setTimeout', 'clearTimeout'], shouldAdvanceTime: true });
    let reply: Reply = cr67.operational;
    serveStatus(() => reply);
    renderLogin();
    await waitFor(() => expect(pill().textContent).toContain('ALL SYSTEMS LIVE'));

    reply = cr67.cache_down;
    await act(() => vi.advanceTimersByTimeAsync(30_000));

    await waitFor(() => expect(pill().textContent).toContain('DEGRADED: CACHE DOWN'));
  });
});

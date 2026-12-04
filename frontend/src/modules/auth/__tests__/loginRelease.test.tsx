import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { LoginPage } from '../pages/LoginPage';

const cr66 = loadSample('core/_version_cr66.json');
const VERSION_PATH = '/api/v1/info/version/';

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

const statusPill = () => screen.getByText(/STUDIO NETWORK STATUS/).parentElement as HTMLElement;

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('the sign-in page names the live release (CR-66)', () => {
  it('shows the version and environment the backend reports, asking anonymously', async () => {
    const { calls } = mockFetch((call) =>
      new URL(call.url).pathname === VERSION_PATH ? { status: cr66.release.status, body: cr66.release.body } : {}
    );
    renderLogin();

    expect(await screen.findByText('• V4.32.0 PRODUCTION')).toBeTruthy();
    const asked = calls.filter((c) => new URL(c.url).pathname === VERSION_PATH);
    expect(asked).toHaveLength(1);
    expect(asked[0].method).toBe('GET');
  });

  it('shows the environment alone for a build without a version', async () => {
    mockFetch((call) =>
      new URL(call.url).pathname === VERSION_PATH ? { status: cr66.none.status, body: cr66.none.body } : {}
    );
    renderLogin();

    expect(await screen.findByText('• DEVELOPMENT')).toBeTruthy();
  });

  it('shows no release, and never the old fixed one, when the backend cannot say', async () => {
    const { calls } = mockFetch(() => ({ status: 503, body: {} }));
    renderLogin();

    await waitFor(() => expect(calls.some((c) => new URL(c.url).pathname === VERSION_PATH)).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(statusPill().textContent).not.toMatch(/•/);
    expect(statusPill().textContent).not.toMatch(/V4\.8/);
  });
});

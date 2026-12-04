import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AuthProvider } from '@/core/auth/AuthProvider';
import { tokenStorage } from '@/core/auth/tokenStorage';
import { mockFetch } from '@/test/fetchMock';
import { LoginPage } from '../pages/LoginPage';

/** The page's CAPABILITY_ROTATE_MS. */
const INTERVAL = 6000;
const TABS = ['Artist', 'Live Dailies', 'OpenUSD', 'Multi-Tenant'];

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

const active = () => TABS.filter((name) => screen.getByRole('button', { name }).getAttribute('aria-pressed') === 'true');
const wait = (ms: number) => act(() => vi.advanceTimersByTime(ms));

beforeEach(() => {
  localStorage.clear();
  mockFetch(() => ({})); // the login page asks the backend nothing until a form is sent
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  tokenStorage.clearTokens();
  vi.unstubAllGlobals();
});

describe('login page capability tabs switch on their own', () => {
  it('moves to the next tab every interval and wraps around after the last', async () => {
    renderLogin();
    expect(active()).toEqual(['Artist']);

    await wait(INTERVAL - 1);
    expect(active()).toEqual(['Artist']);
    await wait(1);
    expect(active()).toEqual(['Live Dailies']);
    await wait(INTERVAL);
    expect(active()).toEqual(['OpenUSD']);
    await wait(INTERVAL);
    expect(active()).toEqual(['Multi-Tenant']);
    await wait(INTERVAL);
    expect(active()).toEqual(['Artist']);
  });

  it('holds while the pointer is over the card, and goes on when it leaves', async () => {
    renderLogin();
    const card = screen.getByTestId('capability-card');

    fireEvent.mouseEnter(card);
    await wait(INTERVAL * 3);
    expect(active()).toEqual(['Artist']);

    fireEvent.mouseLeave(card);
    await wait(INTERVAL);
    expect(active()).toEqual(['Live Dailies']);
  });

  it('holds while keyboard focus is inside the card', async () => {
    renderLogin();
    const tab = screen.getByRole('button', { name: 'OpenUSD' });

    fireEvent.focus(tab);
    await wait(INTERVAL * 3);
    expect(active()).toEqual(['Artist']);

    fireEvent.blur(tab, { relatedTarget: document.body });
    await wait(INTERVAL);
    expect(active()).toEqual(['Live Dailies']);
  });

  it('a click selects the tab and starts the countdown again', async () => {
    renderLogin();
    await wait(INTERVAL - 1000);

    fireEvent.click(screen.getByRole('button', { name: 'OpenUSD' }));
    expect(active()).toEqual(['OpenUSD']);

    await wait(INTERVAL - 1);
    expect(active()).toEqual(['OpenUSD']);
    await wait(1);
    expect(active()).toEqual(['Multi-Tenant']);
  });

  it('does not switch on its own when the system asks for reduced motion; a click still works', async () => {
    vi.stubGlobal(
      'matchMedia',
      vi.fn((query: string) => ({ matches: query.includes('prefers-reduced-motion'), media: query }))
    );
    renderLogin();

    await wait(INTERVAL * 3);
    expect(active()).toEqual(['Artist']);

    fireEvent.click(screen.getByRole('button', { name: 'Live Dailies' }));
    expect(active()).toEqual(['Live Dailies']);
  });
});

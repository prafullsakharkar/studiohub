/**
 * The header shows the deployed release from `GET /api/v1/info/version/` (CR-66), the same label as the
 * sign-in page, in the toolbar and in the user menu; nothing while it has not answered or when it fails.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { mockFetch, type MockReply } from '@/test/fetchMock';
import { loadSample } from '@/test/samples';
import { Header } from '../Header';

const cr66 = loadSample('core/_version_cr66.json');

vi.mock('@/modules/auth', () => ({
  useAuth: () => ({
    user: { id: 'u-1', email: 'artist@studiohub.vfx', full_name: 'Plain Artist', is_superuser: false, role: 'Artist' },
    can: () => false,
    logout: vi.fn(),
  }),
}));
vi.mock('@/core/auth/useCurrentUser', () => ({ useCurrentUser: () => ({ user: null }) }));
vi.mock('@/providers/ThemeProvider', () => ({
  useThemeMode: () => ({ mode: 'dark', resolvedMode: 'dark', toggleTheme: vi.fn() }),
}));
vi.mock('@/shared/hooks/useKeyboardNavigation', () => ({ useKeyboardNavigation: () => undefined }));
vi.mock('../ProjectSwitcher', () => ({ ProjectSwitcher: () => null }));
vi.mock('@/shared/layouts/LayoutDensityControl', () => ({ LayoutDensityControl: () => null }));
vi.mock('@/shared/components/KeyboardShortcutsModal', () => ({ KeyboardShortcutsModal: () => null }));
vi.mock('@/modules/assistant', () => ({ AssistantButton: () => null }));
vi.mock('@/modules/notifications', () => ({ NotificationBell: () => null, DesktopNotices: () => null }));

function renderHeader(version: MockReply) {
  const { calls } = mockFetch((call) =>
    call.url.includes('/api/v1/info/version/') ? version : { status: 404, body: { detail: 'Not found.' } },
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <Header />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return calls;
}

describe('Header release label (CR-66)', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('shows the release in the toolbar and in the user menu', async () => {
    const calls = renderHeader({ status: cr66.release.status, body: cr66.release.body });
    expect(await screen.findByTestId('header-release')).toHaveProperty('textContent', 'V4.32.0 PRODUCTION');
    expect(calls.filter((c) => c.url.includes('/api/v1/info/version/'))).toHaveLength(1);
    fireEvent.click(screen.getByLabelText('User account menu'));
    expect(screen.getByTestId('user-menu-release').textContent).toBe('V4.32.0 PRODUCTION');
  });

  it('shows a build between releases as git describe names it', async () => {
    renderHeader({ status: cr66.between.status, body: cr66.between.body });
    expect(await screen.findByTestId('header-release')).toHaveProperty('textContent', 'V4.32.0-2-gabc1234 DOCKER');
  });

  it('shows nothing when the version request fails', async () => {
    const calls = renderHeader({ status: 503, body: { detail: 'Service unavailable.' } });
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/v1/info/version/'))).toBe(true));
    fireEvent.click(screen.getByLabelText('User account menu'));
    expect(screen.queryByTestId('header-release')).toBeNull();
    expect(screen.queryByTestId('user-menu-release')).toBeNull();
  });
});

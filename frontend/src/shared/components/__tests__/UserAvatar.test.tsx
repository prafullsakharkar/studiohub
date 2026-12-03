/**
 * UserAvatar shows the user's picture, or their initials when they have none. It never falls back to a picture on
 * another site: the page's Content-Security-Policy allows images from this origin only, and the old placeholder
 * (images.unsplash.com) showed as a broken image there and told that site about every page load.
 */
import { cleanup, render, screen } from '@testing-library/react';
import fs from 'node:fs';
import path from 'node:path';
import { afterEach, describe, expect, it } from 'vitest';
import { avatarInitials, UserAvatar } from '../UserAvatar';

afterEach(cleanup);

describe('avatarInitials', () => {
  it.each([
    ['Platform Admin', 'PA'],
    ['  maya   rao  singh ', 'MR'],
    ['Prafull', 'PR'],
    ['x', 'X'],
    ['', '?'],
    [null, '?'],
    [undefined, '?'],
  ])('%j gives %s', (name, initials) => {
    expect(avatarInitials(name)).toBe(initials);
  });
});

describe('UserAvatar', () => {
  it('shows the picture when there is one', () => {
    render(<UserAvatar url="/media/avatars/a.png" name="Maya Rao" className="w-7 h-7" />);
    const img = screen.getByRole('img', { name: 'Maya Rao' });
    expect(img.tagName).toBe('IMG');
    expect(img.getAttribute('src')).toBe('/media/avatars/a.png');
    expect(img.className).toContain('w-7');
  });

  it('shows the initials, and loads nothing, when there is no picture', () => {
    const { container } = render(<UserAvatar url={null} name="Maya Rao" className="w-7 h-7" />);
    const avatar = screen.getByRole('img', { name: 'Maya Rao' });
    expect(avatar.tagName).toBe('SPAN');
    expect(avatar.textContent).toBe('MR');
    expect(avatar.className).toContain('w-7');
    expect(container.querySelector('img')).toBeNull();
  });

  it('names a user without a name "User"', () => {
    render(<UserAvatar />);
    expect(screen.getByRole('img', { name: 'User' }).textContent).toBe('?');
  });
});

describe('no picture from another site', () => {
  it('the header and the sidebar name no external image', () => {
    for (const file of ['src/layouts/Header.tsx', 'src/layouts/Sidebar.tsx']) {
      const source = fs.readFileSync(path.resolve(process.cwd(), file), 'utf8');
      expect(source, file).not.toMatch(/src=\{[^}]*https?:\/\//);
      expect(source, file).not.toContain('unsplash.com');
    }
  });
});

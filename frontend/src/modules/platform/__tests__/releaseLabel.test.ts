import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import { releaseLabel } from '../health/releaseLabel';

const cr66 = loadSample('core/_version_cr66.json');
const before = loadSample('core/info__version.json').list_anon; // a backend before CR-66

describe('releaseLabel (GET /api/v1/info/version/, CR-66)', () => {
  it('names a tagged release and its environment', () => {
    expect(releaseLabel(cr66.release.body)).toBe('V4.32.0 PRODUCTION');
  });

  it('shows a build between releases as git describe names it', () => {
    expect(releaseLabel(cr66.between.body)).toBe('V4.32.0-2-gabc1234 DOCKER');
  });

  it('shows the environment alone when the build names no version', () => {
    expect(releaseLabel(cr66.none.body)).toBe('DEVELOPMENT');
  });

  it('reads an older backend too', () => {
    expect(releaseLabel(before.body)).toBe('V1.0.0 DEVELOPMENT');
  });

  it('adds the V when the version has none, and keeps an unknown environment as it is', () => {
    expect(releaseLabel({ version: '4.33.0', environment: 'staging' })).toBe('V4.33.0 STAGING');
  });

  it('is null when there is nothing to show', () => {
    expect(releaseLabel(undefined)).toBeNull();
    expect(releaseLabel(null)).toBeNull();
    expect(releaseLabel({})).toBeNull();
    expect(releaseLabel({ version: ' ', environment: '' })).toBeNull();
  });
});

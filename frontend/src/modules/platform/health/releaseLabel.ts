import type { VersionInfo } from './useVersionInfo';

/** DJANGO_ENV as people say it; "development" is what backends before CR-66 always answered. */
const ENVIRONMENT_LABELS: Record<string, string> = {
  local: 'Development',
  development: 'Development',
  docker: 'Docker',
  testing: 'Testing',
  ci: 'CI',
  production: 'Production',
};

/**
 * The release label for the sign-in page, from `GET /api/v1/info/version/` (CR-66): "V4.32.0 PRODUCTION",
 * "V4.32.0-2-gabc1234 DOCKER" between releases, the environment alone when the build names no version,
 * and null when there is nothing to show (the request failed or is still on its way).
 */
export function releaseLabel(info: Partial<VersionInfo> | null | undefined): string | null {
  if (!info) return null;
  const version = (info.version ?? '').trim();
  const environment = (info.environment ?? '').trim().toLowerCase();
  const parts: string[] = [];
  if (version) parts.push(`V${version.replace(/^v/i, '')}`);
  if (environment) parts.push((ENVIRONMENT_LABELS[environment] ?? environment).toUpperCase());
  return parts.length > 0 ? parts.join(' ') : null;
}

import { apiClient } from '@/api/client/ApiClient';
import { listFetcher } from '@/shared/data/listing';
import { createQueryKeys } from '@/shared/data/queryKeys';

/**
 * The Archived items page (CR-68): archived production records of every project, for whoever holds
 * `production.purge` (platform-admin). Shapes from `docs/sync/samples/production/_archive_cr68.json`.
 */
export const ARCHIVE_TYPES = ['project', 'episode', 'sequence', 'shot', 'asset', 'task'] as const;
export type ArchiveType = (typeof ARCHIVE_TYPES)[number];

/** The record whose archive took a row along; null when the row was archived on its own. */
export interface ArchivedRoot {
  type: ArchiveType;
  id: string;
  code: string;
}

/** One row of `GET /production/archive/` (paginated, newest first). */
export interface ArchivedRow {
  type: ArchiveType;
  id: string;
  code: string;
  name: string;
  project_id: string | null;
  project_code: string;
  project_name: string;
  deleted_at: string | null;
  deleted_by_name: string;
  archived_with: ArchivedRoot | null;
}

/** `POST /production/archive/purge/`: rows deleted (or, with `dry_run`, that would be) per model label. */
export interface ArchivePurgeResult {
  dry_run: boolean;
  total: number;
  counts: Record<string, number>;
}

export interface ArchiveTarget {
  type: ArchiveType;
  id: string;
}

const BASE = '/api/v1/production/archive/';

export const archiveKeys = createQueryKeys('production-archive');

export const archiveApi = {
  /** Filters: `type`, `project_id`, `search`, `archived_with` (`self`, the default, or `any`). */
  list: listFetcher<ArchivedRow>(BASE),
  /** The record's own restore: what was archived with it comes back; refused while a parent is archived. */
  restore: (target: ArchiveTarget) => apiClient.post<ArchiveTarget & { code: string }>(`${BASE}restore/`, target),
  /** Permanent delete of an archived record and everything under it; `dry_run` only counts. */
  purge: (target: ArchiveTarget, dryRun = false) => apiClient.post<ArchivePurgeResult>(`${BASE}purge/`, { ...target, dry_run: dryRun }),
};

const MODEL_LABELS: Record<string, string> = {
  'production.Project': 'projects',
  'production.Episode': 'episodes',
  'production.Sequence': 'sequences',
  'production.Shot': 'shots',
  'production.Asset': 'assets',
  'production.Task': 'tasks',
  'production.Version': 'versions',
  'production.Timelog': 'time logs',
  'production.ShotAsset': 'asset links',
  'production.PlaylistEntry': 'playlist entries',
  'production.ReviewItem': 'review items',
  'production.ProjectNote': 'notes',
  'core.Attachment': 'attached files',
  'publishing.PublishedFile': 'published files',
  'deliveries.DeliveryVersionRef': 'delivered versions',
  'deliveries.DeliveryPackage': 'deliveries',
};

/** "production.Shot" -> "shots"; a label with no entry reads as its model name. */
export const purgeLabel = (label: string): string => MODEL_LABELS[label] ?? label.split('.').pop() ?? label;

import { useQuery } from '@tanstack/react-query';
import { Copy } from 'lucide-react';
import type React from 'react';
import { Link } from 'react-router-dom';
import { attachmentKeys, attachmentsApi } from '@/api/core/attachments';
import type { Attachment } from '@/api/core/attachments';
import { mediaApi, versionsApi } from '@/api/production/review';
import type { Media, Version } from '@/api/production/review';
import { shotsApi } from '@/api/production/work';
import type { Task, TaskDetail, WorkPath } from '@/api/production/work';
import { SmartImg } from '@/components/ui/SmartImg';
import { formatDate, formatNumber } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { fetchAllRows } from '@/shared/data/listing';

/**
 * A3, the artist's "What you need": what the task's shot or asset already holds, read with the caller's own rights.
 * The shot's frames, the approved work of its other tasks (newest version per task), its plates and references
 * (media, Plate first) and the files attached to it. Each block asks only what the caller may read; a member limited
 * to one department sees that department's versions only (the server's rule, Q-82-3).
 * Shapes: docs/sync/samples/production/_task_context_flow.json (docs/sync/tools/test_capture_task_context.py).
 */

type Linked = 'Shot' | 'Asset';
const linkedOf = (task: Task): Linked | null => (task.entity_id && (task.entity_type === 'Shot' || task.entity_type === 'Asset') ? task.entity_type : null);

/** The newest approved version of each other task; `versions` come newest first. */
export function approvedWork(versions: Version[], taskId: string): Version[] {
  const seen = new Set<string>();
  return versions.filter((version) => {
    const key = version.task_id ?? `version:${version.id}`;
    if (version.task_id === taskId || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Plates first, then references, then every other category by name; a blank category is "Other", last. */
export function byCategory(media: Media[]): Array<[string, Media[]]> {
  const groups = new Map<string, Media[]>();
  for (const item of media) {
    const name = item.category.trim() || 'Other';
    groups.set(name, [...(groups.get(name) ?? []), item]);
  }
  const rank = (name: string) => (name === 'Plate' ? 0 : name === 'Reference' ? 1 : name === 'Other' ? 3 : 2);
  return [...groups.entries()].sort(([a], [b]) => rank(a) - rank(b) || a.localeCompare(b));
}

/** What to call a medium: its name or title when it has one (media made through the API have none), else the file in its link. */
export function mediaLabel(item: Media): string {
  const named = item.name || item.title || item.code || item.file_name;
  if (named) return named;
  const link = item.source_url || item.preview_url;
  const file = link ? decodeURIComponent(link.split(/[?#]/)[0].split('/').filter(Boolean).pop() ?? '') : '';
  return file || [item.category, item.media_type].filter(Boolean).join(' ') || 'Untitled';
}

const Block: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <section aria-label={title} className="space-y-2 rounded-xl border border-slate-800 bg-slate-900/50 p-4">
    <h3 className="text-sm font-semibold text-slate-200">{title}</h3>
    {children}
  </section>
);
const Quiet: React.FC<{ children: React.ReactNode }> = ({ children }) => <p className="text-xs text-slate-500">{children}</p>;
const Loading: React.FC = () => <Quiet>Loading…</Quiet>;
const Failed: React.FC = () => <p className="text-xs text-rose-300">This could not be loaded.</p>;
const External: React.FC<{ href: string; children: React.ReactNode }> = ({ href, children }) => (
  <a href={href} target="_blank" rel="noopener noreferrer" className="text-cyan-300 hover:underline">
    {children}
  </a>
);

const Frames: React.FC<{ shotId: string }> = ({ shotId }) => {
  const { data: shot, isLoading, error } = useQuery({ queryKey: [...shotsApi.keys.detail(shotId)], queryFn: ({ signal }) => shotsApi.get(shotId, signal) });
  if (isLoading) return <Loading />;
  if (error || !shot) return <Failed />;
  const length = shot.frame_out - shot.frame_in + 1;
  const handles = shot.handle_frames;
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
      <dt className="text-slate-500">Frames</dt>
      <dd className="text-slate-200">
        {shot.frame_in}–{shot.frame_out} <span className="text-slate-500">({formatNumber(length)} frames)</span>
      </dd>
      <dt className="text-slate-500">With handles</dt>
      <dd className="text-slate-200">
        {handles > 0 ? (
          <>
            {shot.frame_in - handles}–{shot.frame_out + handles} <span className="text-slate-500">({handles} each side)</span>
          </>
        ) : (
          'No handles'
        )}
      </dd>
    </dl>
  );
};

const ApprovedWork: React.FC<{ task: Task; linked: Linked }> = ({ task, linked }) => {
  const params = { entity_type: linked, entity_id: task.entity_id, status: 'Approved', ordering: '-created_at', page_size: 100 };
  const { data, isLoading, error } = useQuery({ queryKey: [...versionsApi.keys.lists(), 'approved-on', params], queryFn: ({ signal }) => versionsApi.list(params, signal) });
  if (isLoading) return <Loading />;
  if (error) return <Failed />;
  const rows = approvedWork(data?.results ?? [], task.id);
  if (rows.length === 0) return <Quiet>Nothing approved on this {linked.toLowerCase()} yet.</Quiet>;
  return (
    <ul aria-label={`Approved work on ${task.entity_code}`} className="space-y-2">
      {rows.map((version) => (
        <li key={version.id} aria-label={version.task_code ?? version.code} className="flex items-center gap-3 text-xs">
          {version.thumbnail_url && <SmartImg src={version.thumbnail_url} alt="" className="h-10 w-16 shrink-0 rounded object-cover" />}
          <div className="min-w-0 flex-1">
            <p className="truncate text-slate-200">
              {version.task_id && version.task_code ? (
                <Link to={`/tasks/${version.task_id}`} className="font-semibold text-cyan-300 hover:underline">
                  {version.task_code}
                </Link>
              ) : (
                <span className="font-semibold">{version.code}</span>
              )}
              {version.task_title && <span className="text-slate-400"> · {version.task_title}</span>}
            </p>
            <p className="text-slate-500">{[version.department, version.artist_name, formatDate(version.created_at)].filter(Boolean).join(' · ')}</p>
          </div>
          <Link to={`/versions/${version.id}`} className="shrink-0 text-cyan-300 hover:underline">
            Watch {version.version_number}
          </Link>
        </li>
      ))}
    </ul>
  );
};

const Plates: React.FC<{ task: Task; linked: Linked }> = ({ task, linked }) => {
  const canMedia = useCan('media.view');
  const filters = { entity_type: linked, entity_id: task.entity_id };
  const media = useQuery({ queryKey: [...mediaApi.keys.lists(), 'of', filters], queryFn: ({ signal }) => fetchAllRows(mediaApi.list, filters, { signal }), enabled: canMedia });
  const target = { type: linked, id: task.entity_id };
  const files = useQuery({ queryKey: [...attachmentKeys.lists(), target], queryFn: ({ signal }) => attachmentsApi.of(target, signal) });
  if ((canMedia && media.isLoading) || files.isLoading) return <Loading />;
  const groups = byCategory(media.data ?? []);
  const attached: Attachment[] = files.data ?? [];
  const entityPath = linked === 'Shot' ? `/shots/${task.entity_id}` : `/assets/${task.entity_id}`;
  return (
    <div className="space-y-3">
      {(media.error || files.error) && <Failed />}
      {groups.length === 0 && attached.length === 0 && !media.error && !files.error && (
        <Quiet>
          No plates or references on this {linked.toLowerCase()} yet. They are added on the{' '}
          <Link to={entityPath} className="text-cyan-300 hover:underline">
            {linked.toLowerCase()} page
          </Link>
          .
        </Quiet>
      )}
      {groups.map(([category, items]) => (
        <div key={category} className="space-y-1">
          <h4 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">{category}</h4>
          <ul aria-label={category} className="space-y-1.5">
            {items.map((item) => (
              <li key={item.id} aria-label={mediaLabel(item)} className="flex items-center gap-3 text-xs">
                {item.thumbnail_url && <SmartImg src={item.thumbnail_url} alt="" className="h-10 w-16 shrink-0 rounded object-cover" />}
                <div className="min-w-0 flex-1">
                  <p className="truncate text-slate-200">{mediaLabel(item)}</p>
                  <p className="text-slate-500">{[item.file_format, item.resolution].filter(Boolean).join(' · ')}</p>
                </div>
                <span className="flex shrink-0 gap-3">
                  {item.preview_url && <External href={item.preview_url}>Preview</External>}
                  {item.source_url && <External href={item.source_url}>Open</External>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {attached.length > 0 && (
        <div className="space-y-1">
          <h4 className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">Files</h4>
          <ul aria-label="Files" className="space-y-1.5">
            {attached.map((file) => (
              <li key={file.id} aria-label={file.name} className="flex items-center justify-between gap-3 text-xs">
                <span className="truncate text-slate-200">{file.name}</span>
                {file.download_url && <External href={file.download_url}>Download</External>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
};

export type System = keyof WorkPath;
const SYSTEM_LABELS: Record<System, string> = { linux: 'Linux', windows: 'Windows', mac: 'macOS' };

/** The OS this browser runs on, to show its folder first (Linux when it cannot tell: the studio's workstations). */
export function thisSystem(platform: string = typeof navigator === 'undefined' ? '' : navigator.platform || navigator.userAgent): System {
  const p = platform.toLowerCase();
  if (p.includes('win')) return 'windows';
  if (p.includes('mac') || p.includes('iphone') || p.includes('ipad')) return 'mac';
  return 'linux';
}

/** The folders to show: this OS's first, then the others the root names; an OS with no path is left out. */
export function foldersOf(path: WorkPath, first: System): Array<[System, string]> {
  const order: System[] = [first, ...(['linux', 'windows', 'mac'] as System[]).filter((s) => s !== first)];
  return order.filter((s) => path[s] !== '').map((s) => [s, path[s]]);
}

/** CR-82 (C-114): the folder the task's artist works in, from the project's work folder, with a copy button. */
const WorkFolder: React.FC<{ path: WorkPath }> = ({ path }) => {
  const folders = foldersOf(path, thisSystem());
  if (folders.length === 0) return <Quiet>The project's storage root names no folder for any system.</Quiet>;
  const copy = (system: System, folder: string) => {
    if (!navigator.clipboard) return notify.error('Copying is not available in this browser. Select the folder and copy it.');
    void navigator.clipboard.writeText(folder).then(
      () => notify.info(`${SYSTEM_LABELS[system]} folder copied.`),
      () => notify.error('The folder could not be copied. Select it and copy it.')
    );
  };
  return (
    <ul className="space-y-2">
      {folders.map(([system, folder], i) => (
        <li key={system} className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <p className="text-[11px] uppercase tracking-wide text-slate-500">{i === 0 ? `${SYSTEM_LABELS[system]} (this computer)` : SYSTEM_LABELS[system]}</p>
            <code className={`block break-all font-mono ${i === 0 ? 'text-sm text-slate-100' : 'text-xs text-slate-400'}`}>{folder}</code>
          </div>
          <button type="button" onClick={() => copy(system, folder)} aria-label={`Copy the ${SYSTEM_LABELS[system]} folder`} title="Copy" className="rounded-full p-1.5 text-slate-400 hover:bg-slate-800 hover:text-slate-100">
            <Copy className="h-3.5 w-3.5" />
          </button>
        </li>
      ))}
    </ul>
  );
};

/** The task page's "What you need" tab. */
export const TaskContextPanel: React.FC<{ task: Task | TaskDetail }> = ({ task }) => {
  const canShots = useCan('shot.view');
  const canVersions = useCan('version.view');
  const linked = linkedOf(task);
  const workPath = 'work_path' in task ? task.work_path : null;
  const folder = workPath && (
    <Block title="Work folder">
      <WorkFolder path={workPath} />
    </Block>
  );
  if (!linked)
    return folder ? (
      <div className="grid gap-4 lg:grid-cols-2">{folder}</div>
    ) : (
      <Quiet>This task is not on a shot or an asset, so there is nothing to gather for it.</Quiet>
    );
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {folder}
      {linked === 'Shot' && canShots && (
        <Block title="The shot">
          <Frames shotId={task.entity_id as string} />
        </Block>
      )}
      {canVersions && (
        <Block title={`Approved work on this ${linked.toLowerCase()}`}>
          <ApprovedWork task={task} linked={linked} />
        </Block>
      )}
      <Block title="Plates and references">
        <Plates task={task} linked={linked} />
      </Block>
    </div>
  );
};

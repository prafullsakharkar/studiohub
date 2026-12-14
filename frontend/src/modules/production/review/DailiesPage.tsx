import { useQuery } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Send } from 'lucide-react';
import type React from 'react';
import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { playlistsApi, reviewMediaInFlight, reviewMediaRefetchInterval, versionPlayback, versionsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { formatDateTime } from '@/core/locale/studioLocale';
import { partialMembershipOf } from '@/core/permissions/access';
import { useCan } from '@/core/permissions/useCan';
import { useToolbarProject } from '@/core/production/useActiveProjectScope';
import { notify } from '@/core/notifications/notify';
import { loadFeedback } from '@/modules/production/work/feedback';
import { Button } from '@/shared/components/Button';
import { MediaPlayer } from '@/shared/components/media/MediaPlayer';
import type { MediaPlayerHandle } from '@/shared/components/media/MediaPlayer';
import { toFps } from '@/shared/components/media/frameTime';
import { fetchAllRows } from '@/shared/data/listing';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { cn } from '@/shared/utils/cn';
import { PlaylistPicker } from './pickers';
import { queueFromSearch, queueParams, queueTitle, tickedFromSearch } from './reviewQueues';
import { type Outcome, VersionDecision, checkedLine } from './VersionDecision';

const WORD: Record<Outcome, string> = { approve: 'Approved', retake: 'Retake', keep_going: 'Keep going', check: 'Passed on' };
const AT_ONCE = 5;

interface Reel {
  versions: Version[];
  /** Playlist entries that are archived, deleted or out of the caller's reach. */
  missing: number;
}

/** A playlist's versions in its order, each once; an entry holds only an id, so they are read a few at a time. */
async function loadPlaylist(id: string, signal?: AbortSignal): Promise<Reel> {
  const { entries } = await playlistsApi.get(id, signal);
  const ids = [...new Set([...entries].sort((a, b) => a.item_order - b.item_order).flatMap((e) => e.version_id ?? []))];
  const versions: Version[] = [];
  for (let at = 0; at < ids.length; at += AT_ONCE) {
    const read = await Promise.allSettled(ids.slice(at, at + AT_ONCE).map((versionId) => versionsApi.get(versionId, signal)));
    versions.push(...read.flatMap((r) => (r.status === 'fulfilled' ? r.value : [])));
  }
  return { versions, missing: ids.length - versions.length };
}

/** What the artist wrote with this version, and the open notes of the rounds before it, the caller's own included. */
const Rounds: React.FC<{ version: Version; onFrame?: (frame: number) => void }> = ({ version, onFrame }) => {
  const { user } = useCurrentUser();
  const about = { projectId: version.project_id };
  const canTasks = useCan('task.view', about);
  const reviews = useCan('review.view', about);
  const notes = partialMembershipOf(user, version.project_id) === null;
  const taskId = version.task_id;
  const { data, isLoading, isError } = useQuery({
    queryKey: [...versionsApi.keys.detail(version.id), 'last-round'],
    queryFn: async ({ signal }) => {
      const { results } = await versionsApi.list({ task_id: taskId as string, ordering: '-created_at', page_size: 50 }, signal);
      const before = results.find((v) => v.version_index < version.version_index) ?? null;
      return { before, ...(await loadFeedback({ id: taskId as string, project_id: version.project_id }, { me: '', version: before, reviews, notes }, signal)) };
    },
    enabled: Boolean(taskId) && canTasks,
  });
  return (
    <div className="space-y-4 text-xs">
      <section aria-label="From the artist" className="space-y-1">
        <h2 className="font-semibold text-slate-200">From {version.artist_name || 'the artist'}</h2>
        <p className="whitespace-pre-wrap text-slate-300">{version.notes || <span className="text-slate-500">No note with this version.</span>}</p>
      </section>
      {taskId && canTasks && (
        <section aria-label="Open notes" className="space-y-2">
          <h2 className="font-semibold text-slate-200">Open notes{data?.before ? ` since ${data.before.version_number}` : ''}</h2>
          {isLoading && <p className="text-slate-500">Loading notes…</p>}
          {data && data.items.length === 0 && !data.incomplete && <p className="text-slate-500">None.</p>}
          <ul className="space-y-2">
            {data?.items.map((item) => (
              <li key={item.id} className="border-l-2 border-slate-700 pl-2">
                <p className="whitespace-pre-wrap text-slate-200">{item.text}</p>
                <p className="text-slate-500">
                  {[item.who, item.frame !== null && !onFrame && `frame ${item.frame}`, formatDateTime(item.at)].filter(Boolean).join(' · ')}
                  {item.frame !== null && onFrame && (
                    <>
                      {' · '}
                      {/* A4: the note was on the round before; see the same frame of this one */}
                      <button type="button" onClick={() => onFrame(item.frame as number)} className="text-cyan-300 hover:underline" aria-label={`Go to frame ${item.frame}`}>
                        frame {item.frame}
                      </button>
                    </>
                  )}
                </p>
              </li>
            ))}
          </ul>
          {(isError || data?.incomplete) && <p className="text-amber-300">Some notes could not be loaded.</p>}
        </section>
      )}
    </div>
  );
};

/** One version on screen. Keyed by its id, so a note never carries over to the next one. */
const Screen: React.FC<{ id: string; playlistId: string | null; onDecided: (outcome: Outcome) => void }> = ({ id, playlistId, onDecided }) => {
  const query = useQuery({ queryKey: versionsApi.keys.detail(id), queryFn: ({ signal }) => versionsApi.get(id, signal), refetchInterval: (q) => reviewMediaRefetchInterval([q.state.data]) });
  const version = query.data;
  const player = useRef<MediaPlayerHandle>(null);
  const stage = useRef<HTMLDivElement>(null);
  const [frame, setFrame] = useState<number | null>(null);
  const loaded = Boolean(version);
  // The player takes Space and the arrows while it has the focus.
  useEffect(() => {
    if (loaded) stage.current?.querySelector<HTMLElement>('[role="group"]')?.focus({ preventScroll: true });
  }, [loaded]);
  const shown = versionPlayback(version);
  return (
    <QueryBoundary isLoading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} entityName="version">
      {version && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
          <div ref={stage} className="space-y-3">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-slate-400">
              <Link to={`/versions/${version.id}`} className="text-sm font-semibold text-slate-100 hover:text-cyan-300">
                {version.code} · {version.version_number}
              </Link>
              <span>{[version.project_code, version.task_title, version.artist_name].filter(Boolean).join(' · ')}</span>
              <StatusBadge status={version.status} />
              {version.checked_at && <span className="text-emerald-300">{checkedLine(version)}</span>}
            </div>
            <MediaPlayer ref={player} label={version.code} src={shown.src} poster={shown.poster} sourceId={shown.sourceId} fps={toFps(shown.fps)} startFrame={version.start_frame ?? 1} onFrameChange={setFrame} />
            {reviewMediaInFlight(version.review_media_job) && <p className="text-xs text-amber-300">The review copy is still being made.</p>}
          </div>
          <div className="space-y-4">
            <VersionDecision version={version} keys frame={shown.src ? (frame ?? version.start_frame ?? 1) : null} onNoteFocus={() => player.current?.pause()} onDecided={onDecided} playlistId={playlistId} />
            <Rounds version={version} onFrame={shown.src ? (f) => player.current?.seekToFrame(f) : undefined} />
          </div>
        </div>
      )}
    </QueryBoundary>
  );
};

/**
 * Dailies (CR-72): the versions waiting for the caller's review, or a playlist, one after another with a decision on
 * each. The list is read once, so a decided version keeps its place until the list is read again. Opened from My
 * Reviews (CR-93) it plays that page's queue (`?queue=`), starting at the version clicked (`?start=`), or only the
 * versions ticked there (`?only=`): read afresh from the queue, so one decided or gone since is left out.
 */
export const DailiesPage: React.FC = () => {
  const [params, setParams] = useSearchParams();
  const playlist = params.get('playlist');
  // The toolbar's project, as on every production page; a playlist belongs to one project already.
  const project = useToolbarProject();
  const queue = playlist ? null : queueFromSearch(params, project);
  const ticked = queue ? tickedFromSearch(params) : null;
  const canPlaylists = useCan('playlist.view');
  const [current, setCurrent] = useState<string | null>(params.get('start'));
  const [decided, setDecided] = useState<Record<string, Outcome>>({});
  const reel = useQuery({
    queryKey: ['dailies', playlist, queue, project, ticked ? [...ticked] : null],
    queryFn: async ({ signal }): Promise<Reel> => {
      if (playlist) return loadPlaylist(playlist, signal);
      const rows = await fetchAllRows(versionsApi.list, (queue && queueParams(queue)) || { to_review: 'mine', ordering: 'created_at', project: project as string }, { signal });
      return { versions: ticked ? rows.filter((v) => ticked.has(v.id)) : rows, missing: 0 };
    },
    enabled: Boolean(playlist || project),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: 0,
  });
  // CR-90: a playlist's decisions are held until its notes are sent, by this button or an hour after the last one.
  const canDecide = useCan('version.update');
  const session = useQuery({ queryKey: ['dailies-session', playlist], queryFn: ({ signal }) => playlistsApi.detail(playlist as string, signal), enabled: Boolean(playlist) && canDecide });
  const waiting = playlist ? (session.data?.notes_waiting ?? 0) : 0;
  const [sending, setSending] = useState(false);
  const sendNotes = async () => {
    if (!playlist) return;
    setSending(true);
    try {
      const { people } = await playlistsApi.sendNotes(playlist);
      notify.success(`Notes sent to ${people} ${people === 1 ? 'person' : 'people'}.`);
    } catch (error) {
      notify.fromError(error);
    } finally {
      setSending(false);
      void session.refetch();
    }
  };
  const versions = reel.data?.versions ?? [];
  const waits = (v: Version) => v.status === 'Pending Review' && !decided[v.id];
  const found = versions.findIndex((v) => v.id === current);
  const at = found >= 0 ? found : Math.max(0, versions.findIndex(waits));
  const shown = versions[at];
  const left = versions.filter(waits).length;

  const restart = () => {
    setCurrent(null);
    setDecided({});
  };
  const onDecided = (id: string, decision: Outcome) => {
    setDecided((was) => ({ ...was, [id]: decision }));
    if (playlist) void session.refetch();
    // The next one still waiting, from here on and then from the top.
    const next = [...versions.slice(at + 1), ...versions.slice(0, at)].find(waits);
    setCurrent(next?.id ?? id);
  };

  return (
    <div className="w-full space-y-4 p-4 sm:p-6">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold tracking-tight text-white">Dailies</h1>
          <p className="mt-1 text-xs text-slate-400">{playlist ? 'A playlist, in order.' : queueTitle(queue, Boolean(ticked))}</p>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          {canPlaylists && (
            <div className="w-72">
              <PlaylistPicker
                label="Play a playlist"
                value={playlist}
                onChange={(id) => {
                  restart();
                  setParams(id ? { playlist: id } : {});
                }}
              />
            </div>
          )}
          {waiting > 0 && (
            <Button size="sm" variant="primary" disabled={sending} leftIcon={<Send className="h-3.5 w-3.5" aria-hidden />} onClick={() => void sendNotes()} title="Each artist is told once of every decision on their work, with its note. Sent by itself an hour after the last decision.">
              {`Send notes to artists (${waiting})`}
            </Button>
          )}
          <Button
            size="sm"
            variant="outline"
            disabled={reel.isFetching}
            onClick={async () => {
              await reel.refetch();
              restart();
            }}
          >
            Look for new versions
          </Button>
        </div>
      </div>
      <QueryBoundary
        isLoading={reel.isLoading}
        error={reel.error}
        onRetry={() => void reel.refetch()}
        entityName="dailies"
        isEmpty={versions.length === 0}
        empty={playlist ? { title: 'Nothing to play', description: 'This playlist has no versions you can open.' } : ticked ? { title: 'Nothing waits here', description: 'The versions you ticked in My Reviews no longer wait in that queue.' } : queue ? { title: 'Nothing waits here', description: 'This queue of My Reviews is empty.' } : { title: 'Nothing waits for your review', description: 'Versions arrive here when an artist submits work on a task you review.' }}
      >
        {shown && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="outline" aria-label="Previous version" disabled={at === 0} onClick={() => setCurrent(versions[at - 1].id)}>
                <ChevronLeft className="h-4 w-4" aria-hidden />
              </Button>
              <Button size="sm" variant="outline" aria-label="Next version" disabled={at === versions.length - 1} onClick={() => setCurrent(versions[at + 1].id)}>
                <ChevronRight className="h-4 w-4" aria-hidden />
              </Button>
              <span className="text-xs text-slate-400">
                {at + 1} of {versions.length}
              </span>
              <span role="status" className={cn('text-xs', left === 0 ? 'text-emerald-300' : 'text-slate-400')}>
                {left === 0 ? 'All decided.' : `${left} to decide`}
              </span>
              {(reel.data?.missing ?? 0) > 0 && <span className="text-xs text-amber-300">{reel.data?.missing} in this playlist cannot be opened.</span>}
            </div>
            <Screen key={shown.id} id={shown.id} playlistId={playlist} onDecided={(decision) => onDecided(shown.id, decision)} />
            <ol aria-label="Versions in these dailies" className="flex gap-2 overflow-x-auto pb-2">
              {versions.map((v) => (
                <li key={v.id}>
                  <button type="button" aria-current={v.id === shown.id} onClick={() => setCurrent(v.id)} className={cn('whitespace-nowrap rounded-lg border bg-slate-900/60 px-3 py-2 text-left text-xs', v.id === shown.id ? 'border-cyan-500/60' : 'border-slate-800 hover:border-slate-700')}>
                    <span className="block font-semibold text-slate-100">{v.code}</span>
                    <span className="block text-slate-400">{decided[v.id] ? WORD[decided[v.id]] : v.status}</span>
                  </button>
                </li>
              ))}
            </ol>
          </div>
        )}
      </QueryBoundary>
    </div>
  );
};

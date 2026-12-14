import { useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useId, useState } from 'react';
import { Link } from 'react-router-dom';
import { serverMessage } from '@/api/errors/serverMessage';
import { playlistsApi } from '@/api/production/review';
import type { Version } from '@/api/production/review';
import { Button } from '@/shared/components/Button';
import { Modal } from '@/shared/components/Modal';
import { Field, inputClass } from '@/shared/forms/FormParts';
import { cn } from '@/shared/utils/cn';
import { PlaylistPicker } from './pickers';

type Ticked = Pick<Version, 'id' | 'code'>;

/** What adding did: the playlist, how many went in, which were in it already and which were refused, with why. */
export interface AddedOutcome {
  playlist: { id: string; code: string; name: string };
  added: number;
  already: string[];
  failed: Array<{ code: string; reason: string }>;
}

/**
 * Puts the ticked versions in a playlist that exists, one `add-entry` each and in the queue's order. A version already
 * in it is left out (the server would list it twice) and one the server refuses does not stop the rest.
 */
export async function addToExisting(playlistId: string, versions: readonly Ticked[]): Promise<AddedOutcome> {
  const playlist = await playlistsApi.get(playlistId);
  const inIt = new Set(playlist.entries.flatMap((e) => e.version_id ?? []));
  const outcome: AddedOutcome = { playlist: { id: playlist.id, code: playlist.code, name: playlist.name }, added: 0, already: [], failed: [] };
  for (const v of versions) {
    if (inIt.has(v.id)) {
      outcome.already.push(v.code);
      continue;
    }
    try {
      await playlistsApi.addEntry(playlistId, { version_id: v.id });
      outcome.added += 1;
    } catch (error) {
      outcome.failed.push({ code: v.code, reason: serverMessage(error) });
    }
  }
  return outcome;
}

/** The server names a refused entry by its place ("Entry 2: Unknown version."); say which version that is. */
export function entryMessage(message: string, versions: readonly Ticked[]): string {
  return message.replace(/Entry (\d+):/g, (whole, n: string) => {
    const v = versions[Number(n) - 1];
    return v ? `${v.code}:` : whole;
  });
}

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** The sentence after adding. */
export function outcomeSentence({ playlist, added, already, failed }: AddedOutcome): string[] {
  const name = [playlist.code, playlist.name].filter(Boolean).join(' · ');
  return [
    `Added ${plural(added, 'version')} to ${name}.`,
    ...(already.length > 0 ? [`Already in it: ${already.join(', ')}.`] : []),
    ...failed.map((f) => `Not added: ${f.code}: ${f.reason}`),
  ];
}

interface Props {
  isOpen: boolean;
  /** `true` once something was added, so the page clears its ticks. */
  onClose: (added: boolean) => void;
  /** The toolbar's project: the playlists offered and the one made are of it. */
  project: string;
  /** The ticked versions, in the queue's order. */
  versions: readonly Ticked[];
  canCreate: boolean;
  canUpdate: boolean;
}

/**
 * Add to playlist on My Reviews: the ticked versions go into a playlist of the toolbar's project, a new one (made with
 * them in one call, `playlist.create`) or one that exists (`playlist.update`). After it, Dailies can play it.
 */
export const AddToPlaylistDialog: React.FC<Props> = ({ isOpen, onClose, project, versions, canCreate, canUpdate }) => {
  const queryClient = useQueryClient();
  const ids = useId();
  const [mode, setMode] = useState<'new' | 'existing'>(canCreate ? 'new' : 'existing');
  const [playlistId, setPlaylistId] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [code, setCode] = useState('');
  const [saving, setSaving] = useState(false);
  const [problem, setProblem] = useState('');
  const [outcome, setOutcome] = useState<AddedOutcome | null>(null);
  const ready = mode === 'existing' ? Boolean(playlistId) : Boolean(name.trim() && code.trim());

  const save = async () => {
    setSaving(true);
    setProblem('');
    try {
      if (mode === 'existing') {
        setOutcome(await addToExisting(playlistId as string, versions));
      } else {
        const made = await playlistsApi.create({ project, name: name.trim(), code: code.trim(), entries: versions.map((v) => ({ version_id: v.id })) });
        setOutcome({ playlist: { id: made.id, code: made.code, name: made.name }, added: made.entries.length, already: [], failed: [] });
      }
      await queryClient.invalidateQueries({ queryKey: playlistsApi.keys.all });
    } catch (error) {
      // A new playlist is made whole or not at all; nothing was written.
      setProblem(entryMessage(serverMessage(error), versions));
    } finally {
      setSaving(false);
    }
  };
  const close = () => onClose(Boolean(outcome && outcome.added > 0));

  return (
    <Modal
      isOpen={isOpen}
      onClose={close}
      title="Add to playlist"
      subtitle={`${plural(versions.length, 'ticked version')}, in the queue's order.`}
      footer={
        outcome ? (
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close}>
              Close
            </Button>
          </div>
        ) : (
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={close} disabled={saving}>
              Cancel
            </Button>
            <Button variant="primary" onClick={() => void save()} disabled={!ready || saving}>
              {mode === 'new' ? 'Make playlist' : 'Add'}
            </Button>
          </div>
        )
      }
    >
      {outcome ? (
        <div className="space-y-3 text-xs">
          <div role="status" className="space-y-1">
            {outcomeSentence(outcome).map((line) => (
              <p key={line} className={cn(line.startsWith('Not added') ? 'text-amber-300' : 'text-slate-200')}>
                {line}
              </p>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <Link to={`/dailies?playlist=${outcome.playlist.id}`} className="rounded-lg border border-cyan-500/50 px-3 py-1.5 text-cyan-200 hover:bg-cyan-500/10">
              Play in Dailies
            </Link>
            <Link to={`/playlists/${outcome.playlist.id}`} className="rounded-lg border border-slate-700 px-3 py-1.5 text-slate-200 hover:border-cyan-500/60">
              Open playlist
            </Link>
          </div>
        </div>
      ) : (
        <div className="space-y-4 text-xs">
          {canCreate && canUpdate && (
            <fieldset className="flex gap-4">
              <legend className="sr-only">Which playlist</legend>
              <label className="flex items-center gap-2 text-slate-200">
                <input type="radio" name={`${ids}-mode`} checked={mode === 'new'} onChange={() => setMode('new')} />A new playlist
              </label>
              <label className="flex items-center gap-2 text-slate-200">
                <input type="radio" name={`${ids}-mode`} checked={mode === 'existing'} onChange={() => setMode('existing')} />A playlist that exists
              </label>
            </fieldset>
          )}
          {mode === 'existing' ? (
            <PlaylistPicker value={playlistId} onChange={setPlaylistId} filters={{ project }} required />
          ) : (
            <>
              <Field id={`${ids}-name`} label="Name">
                <input id={`${ids}-name`} className={inputClass()} value={name} maxLength={255} onChange={(e) => setName(e.target.value)} />
              </Field>
              <Field id={`${ids}-code`} label="Code">
                <input id={`${ids}-code`} className={inputClass()} value={code} maxLength={50} onChange={(e) => setCode(e.target.value)} />
              </Field>
            </>
          )}
          {problem && (
            <p role="alert" className="text-rose-300">
              {problem}
            </p>
          )}
        </div>
      )}
    </Modal>
  );
};

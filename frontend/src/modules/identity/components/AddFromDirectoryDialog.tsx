import type React from 'react';
import { useId, useState } from 'react';
import { serverMessage } from '@/api/errors/serverMessage';
import { DIRECTORY_ADD_LIMIT, directoryApi } from '@/api/identity/directory';
import type { DirectoryAddResult, DirectoryAddStatus } from '@/api/identity/directory';
import type { Role } from '@/api/identity/rbac';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { Button } from '@/shared/components/Button';
import { Modal } from '@/shared/components/Modal';
import { Field, inputClass } from '@/shared/forms/FormParts';
import { cn } from '@/shared/utils/cn';

/** The usernames in what was pasted: split on commas, semicolons, spaces and lines; duplicates dropped, case ignored. */
export function parseUsernames(text: string): string[] {
  const seen = new Set<string>();
  const names: string[] = [];
  for (const part of text.split(/[\s,;]+/)) {
    const name = part.trim();
    if (name && !seen.has(name.toLowerCase())) {
      seen.add(name.toLowerCase());
      names.push(name);
    }
  }
  return names;
}

/** Each status in words; `warn` marks the rows nothing happens to. */
export const STATUS_TEXT: Record<DirectoryAddStatus, { text: string; warn: boolean }> = {
  would_add: { text: 'Will be added', warn: false },
  added: { text: 'Added', warn: false },
  exists: { text: 'Has an account', warn: false },
  own_account: { text: 'Your own account: its roles are left alone', warn: true },
  not_found: { text: 'Not in the directory', warn: true },
  ambiguous: { text: 'More than one directory entry: fix the directory first', warn: true },
  no_email: { text: 'No e-mail in the directory', warn: true },
  email_taken: { text: 'Its e-mail belongs to another account: link them on Directory (LDAP)', warn: true },
};

interface Props {
  roles: readonly Role[];
  /** `true` once someone was added or given the role, so the page refreshes. */
  onClose: (changed: boolean) => void;
  onChanged: () => Promise<void>;
}

/**
 * Add from directory (CR-96): paste directory usernames, choose a role, Check (a dry run), then Add. Accounts are made
 * as a first sign-in makes them, with the chosen role instead of the default one; an entry that already has an
 * account gets the role too. Mounted only while open.
 */
export const AddFromDirectoryDialog: React.FC<Props> = ({ roles, onClose, onChanged }) => {
  const id = useId();
  const [text, setText] = useState('');
  const [roleId, setRoleId] = useState('');
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');
  const [result, setResult] = useState<DirectoryAddResult | null>(null);
  const [changed, setChanged] = useState(false);

  const names = parseUsernames(text);
  const tooMany = names.length > DIRECTORY_ADD_LIMIT;
  const checked = result?.dry_run ? result : null;
  const done = result && !result.dry_run ? result : null;
  const toAdd = checked?.rows.filter((r) => r.status === 'would_add').length ?? 0;
  const toGive = checked && checked.role ? checked.rows.filter((r) => r.status === 'exists').length : 0;

  // Any edit asks for a new check: Add only ever sends what was checked.
  const edit = (fn: () => void) => {
    fn();
    setResult(null);
    setProblem('');
  };

  const send = async (dryRun: boolean) => {
    setBusy(true);
    setProblem('');
    try {
      const answer = await directoryApi.add({ usernames: names, role_id: roleId || null, dry_run: dryRun });
      setResult(answer);
      if (!dryRun && answer.rows.some((r) => r.status === 'added' || (answer.role && r.status === 'exists'))) {
        setChanged(true);
        await onChanged();
      }
    } catch (error) {
      setProblem(serverMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const close = () => onClose(changed);
  const shown = done ?? checked;

  return (
    <Modal
      isOpen
      onClose={close}
      size="lg"
      title="Add from directory"
      subtitle="Make the accounts of directory people before they sign in, with the role they need."
      footer={
        <div className="flex justify-end gap-2">
          {done ? (
            <Button variant="ghost" onClick={close}>
              Close
            </Button>
          ) : (
            <>
              <Button variant="ghost" onClick={close} disabled={busy}>
                Cancel
              </Button>
              <Button variant="outline" onClick={() => void send(true)} disabled={names.length === 0 || tooMany || busy}>
                Check
              </Button>
              <Button variant="primary" onClick={() => void send(false)} disabled={!checked || toAdd + toGive === 0 || busy} isLoading={busy && Boolean(checked)}>
                {toAdd > 0 ? `Add ${toAdd} ${toAdd === 1 ? 'person' : 'people'}` : 'Add'}
              </Button>
            </>
          )}
        </div>
      }
    >
      <div className="space-y-3 text-xs">
        {!done && (
          <>
            <Field id={`${id}-names`} label="Directory usernames" hint={`Commas, spaces or one per line; up to ${DIRECTORY_ADD_LIMIT}.`} error={tooMany ? `That is ${names.length}: add at most ${DIRECTORY_ADD_LIMIT} at a time.` : undefined}>
              <textarea id={`${id}-names`} rows={4} className={inputClass(tooMany)} value={text} onChange={(e) => edit(() => setText(e.target.value))} placeholder="jane.doe, sam.lee" />
            </Field>
            <Field id={`${id}-role`} label="Role">
              <SearchableSelect
                id={`${id}-role`}
                className={inputClass()}
                value={roleId}
                onChange={(v) => edit(() => setRoleId(v))}
                options={[{ value: '', label: 'The default role (Directory (LDAP) settings)' }, ...roles.filter((r) => r.is_active !== false).map((r) => ({ value: r.id, label: r.name }))]}
              />
            </Field>
            <p className="text-slate-400">
              {roleId
                ? 'New accounts get this role instead of the default one; people who already have an account get it too.'
                : 'New accounts get the default role, as at a first sign-in; people who already have an account are left as they are.'}
            </p>
          </>
        )}

        {problem && (
          <p role="alert" className="text-red-300">
            {problem}
          </p>
        )}

        {shown && (
          <div role="status" className="space-y-2">
            <p className="text-slate-200">{done ? doneSentence(done) : checkSentence(toAdd, toGive, shown)}</p>
            <ul aria-label={done ? 'What was done' : 'What adding would do'} className="max-h-64 divide-y divide-slate-800 overflow-y-auto rounded-lg border border-slate-800">
              {shown.rows.map((row) => (
                <li key={row.username} className="flex flex-wrap items-baseline justify-between gap-2 px-3 py-1.5">
                  <span>
                    <span className="font-mono text-slate-200">{row.username}</span>
                    {row.display_name && <span className="ml-2 text-slate-400">{row.display_name}</span>}
                    {row.email && <span className="ml-2 text-slate-500">{row.email}</span>}
                  </span>
                  <span className={cn(STATUS_TEXT[row.status].warn ? 'text-amber-300' : 'text-emerald-300')}>{STATUS_TEXT[row.status].text}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </Modal>
  );
};

const people = (n: number) => `${n} ${n === 1 ? 'person' : 'people'}`;

function checkSentence(toAdd: number, toGive: number, result: DirectoryAddResult): string {
  const role = result.role?.name;
  const parts = [toAdd > 0 ? `${people(toAdd)} will be added${role ? ` as ${role}` : ' with the default role'}` : 'Nobody new will be added'];
  if (role && toGive > 0) parts.push(`${people(toGive)} with an account will hold ${role}`);
  return `${parts.join('; ')}.`;
}

function doneSentence(result: DirectoryAddResult): string {
  const added = result.rows.filter((r) => r.status === 'added').length;
  const role = result.role?.name;
  const given = role ? result.rows.filter((r) => r.status === 'exists').length : 0;
  const parts = [`Added ${people(added)}${role ? ` as ${role}` : ''}`];
  if (role && given > 0) parts.push(`${people(given)} with an account now ${given === 1 ? 'holds' : 'hold'} ${role}`);
  return `${parts.join('; ')}.`;
}

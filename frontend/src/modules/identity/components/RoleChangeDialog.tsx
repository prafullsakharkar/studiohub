import type React from 'react';
import { useId, useMemo, useState } from 'react';
import type { Role } from '@/api/identity/rbac';
import type { UserSummary } from '@/api/identity/users';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { Button } from '@/shared/components/Button';
import { Modal } from '@/shared/components/Modal';
import { Field, inputClass } from '@/shared/forms/FormParts';
import { cn } from '@/shared/utils/cn';
import { changeRole, outcomeLines } from '../peopleAccess';
import type { RoleChangeMode, RoleChangeOutcome } from '../peopleAccess';

interface Props {
  mode: RoleChangeMode;
  people: ReadonlyArray<Pick<UserSummary, 'id' | 'email' | 'display_name'>>;
  roles: readonly Role[];
  holdersByRole: ReadonlyMap<string, ReadonlySet<string>>;
  selfId: string | undefined;
  /** `true` once something changed, so the page refreshes and clears its ticks. */
  onClose: (changed: boolean) => void;
  /** Called after the calls, before the outcome is shown. */
  onChanged: () => Promise<void>;
}

const plural = (n: number) => `${n} ${n === 1 ? 'person' : 'people'}`;

/**
 * Give one role to every ticked person, or remove it from them. Mounted only while open, so every open starts empty.
 * Removing offers only the roles at least one ticked person holds directly (a role from a group is removed on the group).
 */
export const RoleChangeDialog: React.FC<Props> = ({ mode, people, roles, holdersByRole, selfId, onClose, onChanged }) => {
  const id = useId();
  const [roleId, setRoleId] = useState('');
  const [saving, setSaving] = useState(false);
  const [outcome, setOutcome] = useState<RoleChangeOutcome | null>(null);

  const offered = useMemo(
    () => (mode === 'give' ? roles.filter((r) => r.is_active !== false) : roles.filter((r) => people.some((p) => holdersByRole.get(r.id)?.has(p.id)))),
    [mode, roles, people, holdersByRole]
  );
  const role = offered.find((r) => r.id === roleId);

  const apply = async () => {
    if (!role) return;
    setSaving(true);
    try {
      const result = await changeRole(mode, { id: role.id, name: role.name, code: role.code }, people, holdersByRole.get(role.id) ?? new Set(), selfId);
      if (result.changed.length > 0) await onChanged();
      setOutcome(result);
    } finally {
      setSaving(false);
    }
  };
  const close = () => onClose(Boolean(outcome && outcome.changed.length > 0));
  const title = mode === 'give' ? 'Give a role' : 'Remove a role';

  return (
    <Modal
      isOpen
      onClose={close}
      title={title}
      subtitle={`${plural(people.length)} ticked.`}
      footer={
        <div className="flex justify-end gap-2">
          {outcome ? (
            <Button variant="ghost" onClick={close}>
              Close
            </Button>
          ) : (
            <>
              <Button variant="ghost" onClick={close} disabled={saving}>
                Cancel
              </Button>
              <Button variant={mode === 'give' ? 'primary' : 'danger'} onClick={() => void apply()} disabled={!role || saving} isLoading={saving}>
                {mode === 'give' ? 'Give role' : 'Remove role'}
              </Button>
            </>
          )}
        </div>
      }
    >
      {outcome ? (
        <div role="status" className="space-y-1 text-xs">
          {outcomeLines(outcome).map((line) => (
            <p key={line.text} className={cn(line.warn ? 'text-amber-300' : 'text-slate-200')}>
              {line.text}
            </p>
          ))}
        </div>
      ) : (
        <div className="space-y-3 text-xs">
          <Field id={`${id}-role`} label="Role">
            <SearchableSelect
              id={`${id}-role`}
              className={inputClass()}
              value={roleId}
              onChange={setRoleId}
              options={[{ value: '', label: 'Choose a role…' }, ...offered.map((r) => ({ value: r.id, label: r.name }))]}
            />
          </Field>
          {mode === 'remove' && offered.length === 0 && <p className="text-slate-400">None of the ticked people holds a role directly. A role that comes from a group is removed on the group.</p>}
          <p className="text-slate-400">
            {mode === 'give'
              ? 'Each person gets the role on top of the ones they have. Their screens follow at their next page load.'
              : 'Only the role given to them directly is removed; a group that carries it still gives it.'}
          </p>
          <p className="max-h-32 overflow-y-auto text-slate-500">{people.map((p) => p.display_name || p.email).join(', ')}</p>
        </div>
      )}
    </Modal>
  );
};

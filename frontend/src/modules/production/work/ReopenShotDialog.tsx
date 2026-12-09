import { useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { auditKeys } from '@/api/audit/audit';
import { serverMessage } from '@/api/errors/serverMessage';
import { shotsApi } from '@/api/production/work';
import type { Shot } from '@/api/production/work';
import { notify } from '@/core/notifications/notify';
import { FormDialog } from '@/shared/forms/FormDialog';
import { REOPEN_SHOT_NOTE } from './shots';

const FIELD = 'mt-1 block w-full bg-slate-950 border border-slate-800 rounded-lg px-3 py-2 text-xs text-slate-200';

/** Sends an approved shot back to Retake with a reason (`POST shots/{id}/reopen/`, `shot.approve`, CR-76). */
export const ReopenShotDialog: React.FC<{ shot: Pick<Shot, 'id' | 'code'>; onClose: () => void }> = ({ shot, onClose }) => {
  const queryClient = useQueryClient();
  const [reason, setReason] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const onSubmit = async () => {
    if (!reason.trim() || saving) return;
    setSaving(true);
    try {
      await shotsApi.reopen(shot.id, reason.trim());
      await Promise.all([shotsApi.keys.all, auditKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey })));
      notify.success(`${shot.code} is back in Retake.`);
      onClose();
    } catch (e) {
      setError(serverMessage(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <FormDialog title={`Reopen ${shot.code}`} size="md" onClose={onClose} onSubmit={onSubmit} isSubmitting={saving} isDirty={reason !== ''} submitLabel="Reopen shot" submitDisabled={!reason.trim()} intro={<p className="mb-3 text-xs text-slate-400">{REOPEN_SHOT_NOTE}</p>}>
      <label className="block text-xs text-slate-400">
        Reason *
        <textarea
          rows={3}
          maxLength={500}
          value={reason}
          onChange={(e) => {
            setReason(e.target.value);
            setError(null);
          }}
          className={FIELD}
        />
      </label>
      {error && (
        <p role="alert" className="text-xs text-rose-300">
          {error}
        </p>
      )}
    </FormDialog>
  );
};

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download } from 'lucide-react';
import type React from 'react';
import { useRef, useState } from 'react';
import { ATTACHMENT_MAX_BYTES, attachmentKeys, attachmentsApi } from '@/api/core/attachments';
import type { Attachment, AttachmentTarget } from '@/api/core/attachments';
import { serverMessage } from '@/api/errors/serverMessage';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { useCurrentUser } from '@/core/auth/useCurrentUser';
import { formatDateTime } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { Button } from '@/shared/components/Button';
import { RowActionButton, RowActions } from '@/shared/components/RowActionButton';
import { formatBytes } from '@/modules/deliveries/format';

/**
 * The Attachments tab of a version, review, shot, asset or task (CR-52). Everyone who can open the record sees its
 * files and may add one; Delete shows to the uploader and to holders of `file.delete`.
 */
export const RecordAttachments: React.FC<{ target: AttachmentTarget }> = ({ target }) => {
  const { user } = useCurrentUser();
  const canDeleteAny = useCan('file.delete');
  const queryClient = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [problems, setProblems] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Attachment | null>(null);
  const queryKey = [...attachmentKeys.lists(), target.type, target.id];
  const query = useQuery({ queryKey, queryFn: ({ signal }) => attachmentsApi.of(target, signal) });
  const rows = query.data ?? [];
  const record = target.type.toLowerCase();

  // One at a time: a refused file (type, size, storage limit) does not stop the others.
  const upload = async (files: File[]) => {
    const failed: string[] = [];
    setProblems([]);
    for (const [index, file] of files.entries()) {
      setBusy(files.length > 1 ? `Uploading ${index + 1} of ${files.length}…` : 'Uploading…');
      try {
        if (file.size > ATTACHMENT_MAX_BYTES) failed.push(`${file.name}: larger than the ${formatBytes(ATTACHMENT_MAX_BYTES)} limit.`);
        else await attachmentsApi.upload(target, file);
      } catch (error) {
        failed.push(`${file.name}: ${serverMessage(error)}`);
      }
    }
    setBusy(null);
    setProblems(failed);
    const added = files.length - failed.length;
    if (added > 0) notify.success(added === 1 ? 'File added.' : `${added} files added.`);
    await queryClient.invalidateQueries({ queryKey });
  };

  const download = async (file: Attachment) => {
    try {
      const url = await attachmentsApi.downloadUrl(file.id);
      if (!url) throw new Error('This file can no longer be downloaded.');
      const link = document.createElement('a');
      link.href = url;
      link.download = file.name;
      document.body.appendChild(link);
      link.click();
      link.remove();
    } catch (error) {
      notify.fromError(error);
    }
  };

  return (
    <section aria-label="Attachments" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-200">Attachments{query.data ? ` (${rows.length})` : ''}</h2>
          <p className="text-[11px] text-slate-500">Everyone who can open this {record} can see and download its files, vendors and clients included.</p>
        </div>
        <input ref={input} type="file" multiple aria-label="Files to attach" className="hidden" onChange={(e) => { const files = Array.from(e.target.files ?? []); e.target.value = ''; if (files.length > 0) void upload(files); }} />
        <Button size="sm" variant="primary" disabled={busy !== null} onClick={() => input.current?.click()}>
          {busy ?? 'Add files'}
        </Button>
      </div>
      {problems.length > 0 && (
        <ul role="alert" className="space-y-1 rounded-lg border border-rose-500/40 bg-rose-500/10 p-3 text-xs text-rose-200 break-words">
          {problems.map((problem) => (
            <li key={problem}>{problem}</li>
          ))}
        </ul>
      )}
      <QueryBoundary isLoading={query.isLoading} error={query.error} onRetry={() => void query.refetch()} entityName="attachments" isEmpty={rows.length === 0} empty={{ title: 'No attachments', description: `Files added to this ${record} show here.` }}>
        <div className="table-scroll">
          <table aria-label="Attachments" className="w-full text-xs">
            <thead className="bg-slate-900 text-left text-slate-400">
              <tr>
                <th className="py-1 pr-3">File</th>
                <th className="py-1 pr-3">Size</th>
                <th className="py-1 pr-3">Added by</th>
                <th className="py-1 pr-3">Added</th>
                <th className="py-1 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800 text-slate-300">
              {rows.map((file) => (
                <tr key={file.id}>
                  <td className="py-1.5 pr-3 font-semibold text-slate-200 break-all">{file.name || 'Unnamed file'}</td>
                  <td className="py-1.5 pr-3 whitespace-nowrap">{formatBytes(file.file_size)}</td>
                  <td className="py-1.5 pr-3">{file.created_by_name || '—'}</td>
                  <td className="py-1.5 pr-3 whitespace-nowrap">{formatDateTime(file.created_at)}</td>
                  <td className="py-1.5 text-right">
                    <RowActions>
                      {file.download_url && <RowActionButton label="Download" icon={Download} aria-label={`Download ${file.name}`} onClick={() => void download(file)} />}
                      {(canDeleteAny || (Boolean(user?.id) && file.created_by === user?.id)) && <RowActionButton label="Delete" tone="danger" aria-label={`Delete ${file.name}`} onClick={() => setDeleting(file)} />}
                    </RowActions>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </QueryBoundary>
      <ConfirmDialog
        isOpen={deleting !== null}
        destructive
        title={`Delete ${deleting?.name ?? ''}?`}
        message={`The file is removed from this ${record} for everyone and cannot be brought back.`}
        confirmLabel="Delete"
        onConfirm={async () => {
          if (deleting) await attachmentsApi.remove(deleting.id);
          await queryClient.invalidateQueries({ queryKey });
        }}
        onClose={() => setDeleting(null)}
      />
    </section>
  );
};

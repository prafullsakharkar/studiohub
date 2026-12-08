import { apiClient } from '@/api/client/ApiClient';
import { reviewMediaUrl } from '@/api/production/review';
import { fetchAllRows, listFetcher } from '@/shared/data/listing';
import { createQueryKeys } from '@/shared/data/queryKeys';

/**
 * Files attached to a record (CR-52). Whoever may open the record sees and adds them; the uploader and holders of
 * `file.delete` delete them. Shapes from `docs/sync/samples/core/_attachments_cr52.json`.
 */
export type AttachmentEntityType = 'Version' | 'Review' | 'Shot' | 'Asset' | 'Task';

export interface AttachmentTarget {
  type: AttachmentEntityType;
  id: string;
}

export interface Attachment {
  id: string;
  name: string;
  file_size: number;
  mime_type: string;
  created_at: string;
  created_by: string | null;
  created_by_name: string;
  entity_type: AttachmentEntityType | '';
  entity_id: string | null;
  /** A signed link that works for five minutes; null when the row has no file. */
  download_url: string | null;
}

/** The server's limit for one file (`ATTACHMENT_MAX_BYTES`), checked before sending one that would be refused. */
export const ATTACHMENT_MAX_BYTES = 512 * 1024 * 1024;

/** The client's default is 30 seconds; a large file takes minutes. */
const UPLOAD_TIMEOUT_MS = 60 * 60 * 1000;
const BASE = '/api/v1/core/attachments/';
const listPage = listFetcher<Attachment>(BASE);

export const attachmentKeys = createQueryKeys('attachments');

export const attachmentsApi = {
  /** Every file of the record, newest first. */
  of: (target: AttachmentTarget, signal?: AbortSignal) => fetchAllRows(listPage, { entity_type: target.type, entity_id: target.id }, { signal }),
  /** The answer has no id: read the list again. */
  upload: (target: AttachmentTarget, file: File) => {
    const form = new FormData();
    form.append('name', file.name);
    form.append('entity_type', target.type);
    form.append('entity_id', target.id);
    form.append('file', file);
    return apiClient.upload<Partial<Attachment>>(BASE, form, { timeout: UPLOAD_TIMEOUT_MS });
  },
  /** A fresh download address: the one in a list is dead five minutes after the list was read. */
  downloadUrl: async (id: string) => reviewMediaUrl((await apiClient.get<Attachment>(`${BASE}${id}/`)).download_url),
  remove: (id: string) => apiClient.delete<void>(`${BASE}${id}/`),
};

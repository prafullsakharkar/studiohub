import { useQuery } from '@tanstack/react-query';
import type React from 'react';
import { storageRootsApi } from '@/api/publishing/publishing';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { fetchAllRows } from '@/shared/data/listing';
import { Field, inputClass } from '@/shared/forms/FormParts';

/**
 * The storage root a project's work folders are on (CR-82, C-114): one of the studio's active roots, or none. A stored root
 * that was retired stays chosen and is marked; the server checks a root only when it changes.
 */
export const WorkRootSelect: React.FC<{ value: string; onChange: (value: string) => void; error?: string }> = ({ value, onChange, error }) => {
  const roots = useQuery({
    queryKey: [...storageRootsApi.keys.lists(), 'all'],
    queryFn: ({ signal }) => fetchAllRows(storageRootsApi.list, {}, { signal }),
    staleTime: 5 * 60_000,
  });
  const active = (roots.data ?? []).filter((r) => r.is_active);
  const stray = value !== '' && roots.data !== undefined && !active.some((r) => r.code === value);
  const id = 'f-work_root';
  const hint = roots.isError
    ? 'The storage roots cannot be read, so this cannot be changed now.'
    : stray
      ? `${value} is not an active storage root: tasks show no work folder until another is chosen.`
      : 'The storage root the work folders are on. Leave it and the folder blank to show none.';
  return (
    <Field id={id} label="Work folder: storage root" error={error} hint={hint}>
      <SearchableSelect
        id={id}
        value={value}
        disabled={!roots.data}
        className={inputClass(Boolean(error))}
        onChange={onChange}
        options={[
          { value: '', label: 'None' },
          // the stored value while the roots load, or a retired one, so the form never shows a blank it would not send
          ...((!roots.data && value !== '') || stray ? [{ value, label: stray ? `${value} (not active)` : value }] : []),
          ...active.map((r) => ({ value: r.code, label: `${r.code} · ${r.name}` })),
        ]}
      />
    </Field>
  );
};

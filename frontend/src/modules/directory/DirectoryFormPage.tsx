import { auditKeys } from '@/api/audit/audit';
import { zodResolver } from '@hookform/resolvers/zod';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useContext, useEffect, useMemo, useRef } from 'react';
import { useWatch } from 'react-hook-form';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { evaluateAccess } from '@/core/permissions/access';
import { AuthContext } from '@/core/auth/AuthContext';
import { notify } from '@/core/notifications/notify';
import { useProjectCode } from '@/modules/production/hooks/useProjectCode';
import { withProjectPrefix } from '@/modules/production/codePrefix';
import { withCodePrefix } from '@/shared/utils/codePrefix';
import { FormPage } from '@/shared/forms/FormPage';
import { formDialogCopy } from '@/shared/forms/FormDialog';
import { useServerForm } from '@/shared/forms/useServerForm';
import { FieldInputs } from './FieldInputs';
import { type Values, blank, buildSchema, fromRow, isRecordProject, isVisible, wireValue } from './formModel';
import { useToolbarProject } from '@/core/production/useActiveProjectScope';
import type { DirectoryFormConfig, FieldDef } from './types';

/** One create/edit screen for every directory entity; field errors from a 400 land on the matching input. */
const NOTHING_LOCKED: Readonly<Record<string, string>> = {};
const NOTHING_HIDDEN: ReadonlyArray<string> = [];

export function DirectoryFormPage<T extends { id: string }>({ config }: { config: DirectoryFormConfig<T> }): React.ReactElement {
  const { id } = useParams();
  const editing = Boolean(id);
  const copy = formDialogCopy(config.noun, editing);
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const auth = useContext(AuthContext);
  const user = auth?.user ?? null;
  // Fields behind a permission (sensitive person data, client financials) are rendered, validated and sent only for callers who hold it.
  const fields = useMemo(() => config.fields.filter((f) => !f.permission || evaluateAccess(user, f.permission, {})), [config.fields, user]);
  const schema = useMemo(() => buildSchema(fields, editing), [fields, editing]);
  // What a field starts with on a new record: a parameter named like it in the address, else its blank.
  // A new record's own project: the address's, else the toolbar's (it is not chosen on the form).
  const toolbarProject = useToolbarProject();
  const startOf = (f: FieldDef) =>
    !editing && searchParams.get(f.name) !== null ? (searchParams.get(f.name) as string) : !editing && isRecordProject(f) ? (toolbarProject ?? '') : blank(f);
  const row = useQuery({ queryKey: [...config.queryKey, 'detail', id], queryFn: ({ signal }) => config.get(id as string, signal), enabled: editing });
  const shape = editing && row.data ? config.onEdit?.(row.data, (code) => evaluateAccess(user, code, {})) : undefined;
  const locked = shape?.locked ?? NOTHING_LOCKED;
  // Hidden fields keep their place in the schema (filled from the record) but are not shown, so never touched or sent.
  const hidden = shape?.hidden ?? NOTHING_HIDDEN;
  const shownFields = useMemo(() => fields.filter((f) => !hidden.includes(f.name)), [fields, hidden]);

  const {
    register,
    control,
    submit,
    reset,
    resetField,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting, isDirty, dirtyFields },
  } = useServerForm<Values>({ resolver: zodResolver(schema) as never, defaultValues: Object.fromEntries(fields.map((f) => [f.name, startOf(f)])) });
  // A field with `projectPrefix` (the code of a sequence, shot, asset, task) starts with the chosen project's code.
  const prefixed = !editing && fields.some((f) => f.kind === 'text' && f.projectPrefix);
  const chosenProject = String(useWatch({ control, name: 'project' }) ?? '');
  const { projectCode, code: codeOfChosenProject } = useProjectCode(chosenProject, prefixed);
  // A new record can be pre-filled from the address (`/tasks/new?project=…&entity_type=Shot`): a parameter named like a field fills it.

  // Fill the form ONCE per record. A background refetch (window focus, an invalidation after another
  // save) hands back a new object for the same record; resetting then would discard what the user is typing.
  const filledFor = useRef<string | null>(null);
  // The fields whose starting value the form holds. A field behind a permission can appear later, when the
  // signed-in user arrives after the form was set up; it then starts from the record (or its blank) as a clean
  // default, so it is neither shown empty nor sent as a change nobody made.
  const prepared = useRef(new Set(fields.map((f) => f.name)));
  useEffect(() => {
    if (row.data && filledFor.current !== row.data.id) {
      filledFor.current = row.data.id;
      reset(fromRow(fields, row.data as unknown as Record<string, unknown>));
    }
  }, [row.data, fields, reset]);
  useEffect(() => {
    const record = filledFor.current !== null && row.data ? (row.data as unknown as Record<string, unknown>) : null;
    for (const field of fields) {
      if (prepared.current.has(field.name)) continue;
      prepared.current.add(field.name);
      resetField(field.name, { defaultValue: record ? fromRow([field], record)[field.name] : startOf(field) });
    }
  });

  const onSubmit = submit(async (values) => {
    const touched = (field: FieldDef) => !editing || Boolean((dirtyFields as Record<string, unknown>)[field.name]);
    const payload: Record<string, unknown> = {};
    const held: Values = editing && row.data ? fromRow(fields, row.data as unknown as Record<string, unknown>) : {};
    for (const field of fields) {
      if (editing && field.clearWhenHidden && !isVisible(field, values) && held[field.name]) {
        payload[field.name] = wireValue(field, '');
        continue;
      }
      if (!touched(field) && !(!editing && searchParams.get(field.name) !== null)) continue;
      if (!isVisible(field, values)) continue;
      if (!editing && field.onlyOnEdit) continue; // never registered on a new record: it holds no value to send
      if (!editing && values[field.name] === '' && field.kind !== 'checkbox') continue; // leave optional blanks to the server defaults
      if (editing && config.immutableOnEdit?.includes(field.name)) continue;
      if (locked[field.name] !== undefined) continue; // the record does not own it (onEdit); a hidden field is never touched
      const wire = wireValue(field, values[field.name]);
      payload[field.name] = editing || field.kind !== 'text' ? wire : field.projectPrefix ? withProjectPrefix(await codeOfChosenProject(), wire) : field.codePrefix ? withCodePrefix(field.codePrefix, wire) : wire;
    }
    const saved = editing ? await config.update(id as string, payload) : await config.create(payload);
    // The server made the caller a member of what they just created; /auth/me must say so before the detail route checks it.
    if (!editing && config.refreshSessionOnCreate) {
      try {
        await auth?.refreshUser();
      } catch {
        // The record is saved; a failed reload must not turn that into an error. The next /auth/me catches up.
      }
    }
    await Promise.all([config.queryKey, ...(config.alsoInvalidate ?? []), auditKeys.all].map((queryKey) => queryClient.invalidateQueries({ queryKey }))); // a write adds a history entry
    notify.success(copy.saved);
    // An update may answer without the id (a project's PATCH does): after an edit the record is the one opened.
    navigate(config.afterSavePath ? config.afterSavePath(saved) : `${config.basePath}/${editing ? id : saved.id}`, { replace: true });
  });

  return (
    <FormPage
      title={copy.title}
      description={editing ? `Change the details of this ${config.noun}.` : `Fill in the details to create a ${config.noun}.`}
      editing={editing}
      backTo={config.basePath}
      backLabel={config.listTitle}
      onSubmit={onSubmit}
      isSubmitting={isSubmitting}
      isDirty={isDirty}
      serverError={serverError}
      submitLabel={copy.submitLabel}
      loading={{ isLoading: editing && row.isLoading, error: editing ? row.error : null, onRetry: () => void row.refetch(), entityName: config.noun }}
    >
      <FieldInputs grid projectCode={projectCode} fields={shownFields} recordId={id} editing={editing} immutableOnEdit={config.immutableOnEdit} locked={locked} hints={shape?.hints} register={register} control={control} errors={errors} clearServerError={clearServerError} />
    </FormPage>
  );
}

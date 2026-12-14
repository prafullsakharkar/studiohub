import type React from 'react';
import { Controller, useWatch } from 'react-hook-form';
import type { Control, FieldErrors, UseFormRegister } from 'react-hook-form';
import { Field, inputClass } from '@/modules/identity/components/ui';
import { projectCodePrefix } from '@/modules/production/codePrefix';
import { FormSelect } from '@/shared/forms/FormSelect';
import { ProjectPicker } from '@/modules/production/work/pickers';
import { type Values, isRecordProject, isVisible, joinIds, splitIds } from './formModel';
import type { FieldDef } from './types';

export interface FieldInputsProps {
  fields: ReadonlyArray<FieldDef>;
  parentId?: string;
  /** The record being edited, for pickers that list what belongs to it. */
  recordId?: string;
  editing: boolean;
  immutableOnEdit?: ReadonlyArray<string>;
  register: UseFormRegister<Values>;
  control: Control<Values>;
  errors: FieldErrors<Values>;
  clearServerError: () => void;
  /** The chosen project's code, for a field with `projectPrefix` (its `CODE_` is shown before the input and added on save; a `codePrefix` is shown the same way). */
  projectCode?: string;
  /** A page form: two columns on wide screens, long fields (text areas, JSON, several records) across both. A dialog stacks them. */
  grid?: boolean;
}

const WIDE_KINDS: ReadonlySet<string> = new Set(['textarea', 'json', 'multi-entity']);

/** Renders the inputs of a directory form from its field definitions. */
export const FieldInputs: React.FC<FieldInputsProps> = ({ fields, parentId, recordId, editing, immutableOnEdit, register, control, errors, clearServerError, projectCode, grid = false }) => {
  const err = (name: string) => (errors[name]?.message as string | undefined) ?? undefined;
  const values = useWatch({ control }) as Values;
  const shown = fields.filter((field) => isVisible(field, values) && !(editing && field.onlyOnCreate) && !(!editing && field.onlyOnEdit));
  const nodes = shown.map((field) => {
    const readOnly = editing && immutableOnEdit?.includes(field.name);
    const id = `f-${field.name}`;
    if (field.kind === 'checkbox') {
      return (
        <label key={field.name} className="flex items-center gap-2 text-xs text-slate-300">
          <input type="checkbox" {...register(field.name)} /> {field.label}
        </label>
      );
    }
    if (isRecordProject(field)) {
      // Fixed: the toolbar's project (or a parent record's) on a new record, the record's own on a saved one.
      return (
        <Controller
          key={field.name}
          control={control}
          name={field.name}
          render={({ field: f }) => <ProjectPicker label={field.label} value={String(f.value ?? '') || null} onChange={() => undefined} disabled error={err(field.name)} />}
        />
      );
    }
    if (field.kind === 'entity') {
      return (
        <Controller
          key={field.name}
          control={control}
          name={field.name}
          render={({ field: f }) => <>{field.render({ parentId, recordId, values, value: String(f.value ?? ''), onChange: (v) => { clearServerError(); f.onChange(v); }, error: err(field.name) })}</>}
        />
      );
    }
    if (field.kind === 'multi-entity') {
      return (
        <Controller
          key={field.name}
          control={control}
          name={field.name}
          render={({ field: f }) => <>{field.render({ values, value: splitIds(f.value), onChange: (ids) => { clearServerError(); f.onChange(joinIds(ids)); }, error: err(field.name) })}</>}
        />
      );
    }
    const prefix = field.kind !== 'text' || editing ? '' : field.projectPrefix ? projectCodePrefix(projectCode) : (field.codePrefix ?? '');
    return (
      <Field key={field.name} id={id} label={`${field.label}${field.required ? ' *' : ''}`} error={err(field.name)} hint={readOnly ? 'Cannot be changed after creation.' : prefix ? `${prefix} is added in front of what you type. ${field.hint ?? ''}`.trim() : field.hint}>
        {field.kind === 'json' ? (
          <textarea id={id} rows={10} spellCheck={false} disabled={readOnly} className={`${inputClass(Boolean(err(field.name)))} font-mono`} {...register(field.name, { onChange: clearServerError })} />
        ) : field.kind === 'textarea' ? (
          <textarea id={id} rows={3} disabled={readOnly} className={inputClass(Boolean(err(field.name)))} {...register(field.name, { onChange: clearServerError })} />
        ) : field.kind === 'select' ? (
          <FormSelect
            id={id}
            control={control}
            name={field.name}
            disabled={readOnly}
            onValueChange={clearServerError}
            className={inputClass(Boolean(err(field.name)))}
            options={[{ value: '', label: field.required ? 'Choose…' : '—' }, ...field.options.map((o) => ({ value: o.value, label: o.label }))]}
          />
        ) : prefix ? (
          <div className="flex items-stretch gap-2">
            <span aria-label="Code prefix" className="flex items-center px-3 rounded-lg border border-slate-700 bg-slate-800 text-slate-300 font-mono text-sm">
              {prefix}
            </span>
            <input id={id} type="text" disabled={readOnly} maxLength={field.maxLength ? field.maxLength - prefix.length : undefined} className={`${inputClass(Boolean(err(field.name)))} flex-1`} {...register(field.name, { onChange: clearServerError })} />
          </div>
        ) : (
          <input id={id} type={field.kind === 'text' ? 'text' : field.kind === 'datetime' ? 'datetime-local' : field.kind} disabled={readOnly} maxLength={field.maxLength} className={inputClass(Boolean(err(field.name)))} {...register(field.name, { onChange: clearServerError })} />
        )}
      </Field>
    );
  });
  if (!grid) return <>{nodes}</>;
  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
      {shown.map((field, index) => (
        <div key={field.name} className={WIDE_KINDS.has(field.kind) ? 'sm:col-span-2' : undefined}>
          {nodes[index]}
        </div>
      ))}
    </div>
  );
};

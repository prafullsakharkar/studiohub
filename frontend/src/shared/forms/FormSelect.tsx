import type React from 'react';
import { Controller } from 'react-hook-form';
import type { Control, FieldValues, Path } from 'react-hook-form';
import { SearchableSelect, type SearchableSelectProps } from '@/components/forms/SearchableSelect';

export type FormSelectProps<T extends FieldValues> = Omit<SearchableSelectProps, 'value' | 'onChange' | 'onBlur'> & {
  control: Control<T>;
  name: Path<T>;
  /** Runs after the value changes (e.g. `clearServerError`), as `register(name, { onChange })` did. */
  onValueChange?: (value: string) => void;
};

/** A SearchableSelect bound to a react-hook-form field (string values), where a form used `register` on a <select>. */
export function FormSelect<T extends FieldValues>({ control, name, onValueChange, ...props }: FormSelectProps<T>): React.ReactElement {
  return (
    <Controller
      control={control}
      name={name}
      render={({ field }) => (
        <SearchableSelect
          {...props}
          value={field.value == null ? '' : String(field.value)}
          onChange={(value) => {
            field.onChange(value);
            onValueChange?.(value);
          }}
          onBlur={field.onBlur}
        />
      )}
    />
  );
}

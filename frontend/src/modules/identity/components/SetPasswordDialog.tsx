import { zodResolver } from '@hookform/resolvers/zod';
import type React from 'react';
import { z } from 'zod';
import { usersApi } from '@/api/identity/users';
import { notify } from '@/core/notifications/notify';
import { FormDialog } from '@/shared/forms/FormDialog';
import { useServerForm } from '@/shared/forms/useServerForm';
import { Field, inputClass } from './ui';

const schema = z
  .object({
    new_password: z.string().min(1, 'Enter the new password'),
    confirm_password: z.string().min(1, 'Enter it again'),
    must_change: z.boolean(),
  })
  .refine((v) => v.new_password === v.confirm_password, { path: ['confirm_password'], message: 'Passwords do not match.' });
type Values = z.infer<typeof schema>;

/**
 * Set password (CR-106): an administrator gives a local login a new password. The server applies the password policy and the
 * last 5 passwords, and its messages land on the fields; every session of the person ends. Mount it only while open.
 */
export const SetPasswordDialog: React.FC<{ userId: string; email: string; onClose: () => void; onDone: () => Promise<void> | void }> = ({ userId, email, onClose, onDone }) => {
  const {
    register,
    submit,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting, isDirty },
  } = useServerForm<Values>({ resolver: zodResolver(schema), defaultValues: { new_password: '', confirm_password: '', must_change: true } });

  const onSubmit = submit(async (values) => {
    const result = await usersApi.setPassword(userId, values);
    await onDone();
    notify.success(result.detail);
    onClose();
  });

  return (
    <FormDialog
      title="Set password"
      subtitle={email}
      size="md"
      onClose={onClose}
      onSubmit={onSubmit}
      isSubmitting={isSubmitting}
      isDirty={isDirty}
      serverError={serverError}
      submitLabel="Set password"
      intro={<p className="text-xs text-slate-400">Give the new password to the person yourself: it is not sent anywhere. Every session of this login ends.</p>}
    >
      <Field id="set-password-new" label="New password" error={errors.new_password?.message} hint="At least 12 characters, with upper and lower case and a digit; not one of their last 5.">
        <input id="set-password-new" type="password" autoComplete="new-password" className={inputClass(Boolean(errors.new_password))} {...register('new_password', { onChange: clearServerError })} />
      </Field>
      <Field id="set-password-confirm" label="New password again" error={errors.confirm_password?.message}>
        <input id="set-password-confirm" type="password" autoComplete="new-password" className={inputClass(Boolean(errors.confirm_password))} {...register('confirm_password', { onChange: clearServerError })} />
      </Field>
      <label htmlFor="set-password-must-change" className="flex items-center gap-2 text-xs text-slate-300">
        <input id="set-password-must-change" type="checkbox" className="h-3.5 w-3.5 accent-cyan-500" {...register('must_change')} />
        Ask them to choose their own at next sign-in
      </label>
    </FormDialog>
  );
};

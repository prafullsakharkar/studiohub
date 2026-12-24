import { zodResolver } from '@hookform/resolvers/zod';
import type React from 'react';
import { z } from 'zod';
import { usersApi } from '@/api/identity/users';
import { notify } from '@/core/notifications/notify';
import { FormDialog } from '@/shared/forms/FormDialog';
import { useServerForm } from '@/shared/forms/useServerForm';
import { Field, inputClass } from './ui';

const schema = z.object({ email: z.string().trim().min(1, 'Enter an email address').email('Enter a valid email address') });
type Values = z.infer<typeof schema>;

/**
 * Change e-mail: a local login's sign-in address, `PATCH /identity/users/{id}/`. The linked person's e-mail follows it on
 * the server, which is why the person form cannot change it. Another login's address is refused on the field. Mount it
 * only while open.
 */
export const ChangeEmailDialog: React.FC<{ userId: string; email: string; onClose: () => void; onDone: () => Promise<void> | void }> = ({ userId, email, onClose, onDone }) => {
  const {
    register,
    submit,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting, isDirty },
  } = useServerForm<Values>({ resolver: zodResolver(schema), defaultValues: { email } });

  const onSubmit = submit(async (values) => {
    if (values.email.toLowerCase() === email.toLowerCase()) {
      onClose();
      return;
    }
    const saved = await usersApi.update(userId, { email: values.email });
    await onDone();
    notify.success(`The login now signs in as ${saved.email}.`);
    onClose();
  });

  return (
    <FormDialog
      title="Change e-mail"
      subtitle={email}
      size="md"
      onClose={onClose}
      onSubmit={onSubmit}
      isSubmitting={isSubmitting}
      isDirty={isDirty}
      serverError={serverError}
      submitLabel="Change e-mail"
      intro={<p className="text-xs text-slate-400">The person signs in with the new address from now on, and their person record takes it too. Tell them.</p>}
    >
      <Field id="change-email" label="New e-mail" error={errors.email?.message}>
        <input id="change-email" type="email" autoComplete="off" className={inputClass(Boolean(errors.email))} {...register('email', { onChange: clearServerError })} />
      </Field>
    </FormDialog>
  );
};

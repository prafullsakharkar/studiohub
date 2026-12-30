import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useState } from 'react';
import { mapHttpError } from '@/api/errors/errorMapper';
import { renderFarmApi, renderFarmKeys } from '@/api/rendering/farmSettings';
import type { RenderFarmSettings, RenderFarmSettingsPatch, RenderFarmTestResult } from '@/api/rendering/farmSettings';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { notify } from '@/core/notifications/notify';
import { PageShell, formatDate } from '@/modules/identity/components/ui';
import { SystemNav } from '@/modules/settings';
import { Button } from '@/shared/components/Button';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Field, FormBanner, inputClass } from '@/shared/forms/FormParts';
import { useServerForm } from '@/shared/forms/useServerForm';

/** The form's fields: everything editable except `enabled`, which has its own switch (turning on needs a passing test). */
interface FormValues {
  base_url: string;
  ca_certificate: string;
  username: string;
  password: string;
  clear_password: boolean;
  timeout_seconds: number;
  /** The farm's project codes, separated by commas or spaces; the backend upper-cases them and drops repeats. */
  projects: string;
}

const toForm = (s: RenderFarmSettings): FormValues => ({
  base_url: s.base_url ?? '',
  ca_certificate: s.ca_certificate ?? '',
  username: s.username ?? '',
  password: '',
  clear_password: false,
  timeout_seconds: s.timeout_seconds ?? 10,
  projects: (s.projects ?? []).join(', '),
});

export const projectCodes = (text: string) => text.split(/[\s,]+/).filter(Boolean);

/** The PATCH body: the password only when typed (a new one) or when "remove" is ticked (`''`); absent keeps it. */
const toPatch = ({ password, clear_password, projects, ...rest }: FormValues): RenderFarmSettingsPatch => {
  const patch: RenderFarmSettingsPatch = { ...rest, projects: projectCodes(projects) };
  if (password) patch.password = password;
  else if (clear_password) patch.password = '';
  return patch;
};

/** A 400 names one field (`enabled`, `projects`): its sentence says why. */
const failureText = (error: unknown) => Object.values(mapHttpError(error).fieldErrors).flat()[0] ?? mapHttpError(error).message;

const Section: React.FC<{ title: string; children: React.ReactNode }> = ({ title, children }) => (
  <section aria-label={title} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-3">
    <h2 className="text-xs font-bold text-white">{title}</h2>
    {children}
  </section>
);

const StatusCard: React.FC<{ settings: RenderFarmSettings; onChanged: (s: RenderFarmSettings) => void }> = ({ settings, onChanged }) => {
  const [error, setError] = useState<string | null>(null);
  const toggle = useMutation({
    mutationFn: (enabled: boolean) => renderFarmApi.update({ enabled }),
    onSuccess: (saved) => {
      setError(null);
      onChanged(saved);
      notify.success(saved.enabled ? 'The farm sync is on.' : 'The farm sync is off.');
    },
    onError: (e) => setError(failureText(e)),
  });

  return (
    <Section title="Farm sync">
      <div className="flex flex-wrap items-center gap-2">
        <StatusBadge status={settings.enabled ? 'enabled' : 'disabled'} label={settings.enabled ? 'On' : 'Off'} />
      </div>
      <dl className="grid grid-cols-[max-content_1fr] gap-x-4 gap-y-1 text-[11px]">
        <dt className="text-slate-500">Last successful test</dt>
        <dd className="text-slate-200">{settings.last_tested_at ? formatDate(settings.last_tested_at) : 'never (or the connection changed since)'}</dd>
        <dt className="text-slate-500">Last sync</dt>
        <dd className="text-slate-200">{settings.last_synced_at ? formatDate(settings.last_synced_at) : 'never'}</dd>
      </dl>
      {settings.last_sync_error && (
        <p role="alert" className="text-[11px] text-rose-400">
          The last sync failed: {settings.last_sync_error}
        </p>
      )}
      {!settings.encryption_key_set && (
        <p role="status" className="text-[11px] text-amber-300">
          The server has no RENDER_FARM_ENCRYPTION_KEY, so the farm password cannot be saved or read.
        </p>
      )}
      <p className="text-[11px] text-slate-500">
        While on, StudioHub reads the farm's queue every minute and copies the render jobs of the projects below. It never changes anything on the farm.
      </p>
      {error && (
        <p role="alert" className="text-[11px] text-rose-400">
          {error}
        </p>
      )}
      <Button size="sm" variant={settings.enabled ? 'outline' : 'primary'} isLoading={toggle.isPending} onClick={() => toggle.mutate(!settings.enabled)}>
        {settings.enabled ? 'Turn the farm sync off' : 'Turn the farm sync on'}
      </Button>
    </Section>
  );
};

const SettingsForm: React.FC<{ settings: RenderFarmSettings; onChanged: (s: RenderFarmSettings) => void }> = ({ settings, onChanged }) => {
  const {
    register,
    submit,
    reset,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting },
  } = useServerForm<FormValues>({ defaultValues: toForm(settings) });
  const text = (name: keyof FormValues) => register(name, { onChange: clearServerError });

  const onSave = submit(async (values) => {
    const saved = await renderFarmApi.update(toPatch(values));
    reset(toForm(saved));
    onChanged(saved);
    notify.success('Render farm settings saved.');
  });

  return (
    <form noValidate onSubmit={onSave} className="space-y-4">
      <FormBanner error={serverError} />
      <Section title="Muster Dispatcher">
        <p className="text-[11px] text-slate-500">
          Changing the address, account or certificate clears the last test: test again before the sync can be turned on. While it is on, turn it off first.
        </p>
        <Field id="farm-base-url" label="Web server address" error={errors.base_url?.message} hint="e.g. http://192.168.1.33:9890. Plain HTTP only to a private IP address; HTTPS for a name.">
          <input id="farm-base-url" type="text" autoComplete="off" className={inputClass(Boolean(errors.base_url))} {...text('base_url')} />
        </Field>
        <Field id="farm-ca" label="Certificate or CA (PEM)" error={errors.ca_certificate?.message} hint="Only for HTTPS with a studio certificate. Leave empty otherwise.">
          <textarea id="farm-ca" rows={3} className={inputClass(Boolean(errors.ca_certificate))} {...text('ca_certificate')} />
        </Field>
        <Field id="farm-username" label="Muster username" error={errors.username?.message}>
          <input id="farm-username" type="text" autoComplete="off" className={inputClass(Boolean(errors.username))} {...text('username')} />
        </Field>
        <Field
          id="farm-password"
          label="Muster password"
          error={errors.password?.message}
          hint={settings.has_password ? 'A password is saved. Type a new one to replace it; leave empty to keep it.' : 'No password is saved.'}
        >
          <input id="farm-password" type="password" autoComplete="new-password" className={inputClass(Boolean(errors.password))} {...text('password')} />
        </Field>
        {settings.has_password && (
          <label htmlFor="farm-clear-password" className="flex items-center gap-2 text-xs text-slate-300">
            <input id="farm-clear-password" type="checkbox" className="h-3.5 w-3.5 accent-cyan-500" {...text('clear_password')} />
            Remove the saved password
          </label>
        )}
        <Field id="farm-timeout" label="Timeout (seconds)" error={errors.timeout_seconds?.message}>
          <input
            id="farm-timeout"
            type="number"
            min={1}
            max={60}
            className={inputClass(Boolean(errors.timeout_seconds))}
            {...register('timeout_seconds', { valueAsNumber: true, onChange: clearServerError })}
          />
        </Field>
      </Section>

      <Section title="Projects to follow">
        <Field
          id="farm-projects"
          label="Farm project codes"
          error={errors.projects?.message}
          hint="The project codes the farm's jobs carry, e.g. GRO; separate several with commas. Only their render jobs are copied, and the sync needs at least one."
        >
          <input id="farm-projects" type="text" autoComplete="off" className={inputClass(Boolean(errors.projects))} {...text('projects')} />
        </Field>
      </Section>

      <Button type="submit" size="sm" variant="primary" isLoading={isSubmitting}>
        Save settings
      </Button>
    </form>
  );
};

const ConnectionTest: React.FC<{ onTested: () => void }> = ({ onTested }) => {
  const [result, setResult] = useState<RenderFarmTestResult | null>(null);
  const test = useMutation({
    mutationFn: renderFarmApi.test,
    onSuccess: (r) => {
      setResult(r);
      onTested();
    },
    onError: (e) => setResult({ ok: false, detail: failureText(e) }),
  });
  return (
    <Section title="Test the connection">
      <p className="text-[11px] text-slate-500">Signs in with the saved settings and reads one entry of the queue. Save first.</p>
      <Button size="sm" variant="secondary" isLoading={test.isPending} onClick={() => test.mutate()}>
        Test connection
      </Button>
      {result && (
        <p role="status" className={result.ok ? 'text-[11px] text-emerald-300' : 'text-[11px] text-rose-400'}>
          {result.detail}
        </p>
      )}
    </Section>
  );
};

/** `/settings/system/render-farm`: the Muster connection and the projects whose render jobs are copied (CR-111). Needs `render.farm.manage`. */
export const RenderFarmSettingsPage: React.FC = () => {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: renderFarmKeys.all, queryFn: ({ signal }) => renderFarmApi.get(signal) });
  const onChanged = (saved: RenderFarmSettings) => queryClient.setQueryData(renderFarmKeys.all, saved);
  const refetch = () => void queryClient.invalidateQueries({ queryKey: renderFarmKeys.all });

  return (
    <>
      <SystemNav />
      <PageShell title="Render farm" subtitle="The studio's Muster farm: StudioHub reads its render jobs and links them to tasks. Read only.">
        <QueryBoundary isLoading={settings.isLoading} error={settings.error} onRetry={() => void settings.refetch()} entityName="render farm settings">
          {settings.data && (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] max-w-6xl">
              <SettingsForm settings={settings.data} onChanged={onChanged} />
              <div className="space-y-4">
                <StatusCard settings={settings.data} onChanged={onChanged} />
                <ConnectionTest onTested={refetch} />
              </div>
            </div>
          )}
        </QueryBoundary>
      </PageShell>
    </>
  );
};

import type React from 'react';
import { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Controller } from 'react-hook-form';
import { Plus, Shield } from 'lucide-react';
import { Link, useNavigate } from 'react-router-dom';
import { z } from 'zod';
import { rolesApi, roleKeys } from '@/api/identity/rbac';
import type { Role } from '@/api/identity/rbac';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { useCan } from '@/core/permissions/useCan';
import { notify } from '@/core/notifications/notify';
import { usePaginatedList } from '@/shared/data/usePaginatedList';
import { FormDialog } from '@/shared/forms/FormDialog';
import { useServerForm } from '@/shared/forms/useServerForm';
import { Badge } from '@/shared/components/Badge';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Button } from '@/shared/components/Button';
import { Pagination } from '@/shared/components/Pagination';
import { SearchInput } from '@/shared/components/SearchInput';
import { Field, FormBanner, PageShell, Table, inputClass } from '../components/ui';
import { ACCESS_TABS } from '../routes';

const PRIORITIES = [
  { value: 10, label: 'Admin' },
  { value: 20, label: 'Manager' },
  { value: 30, label: 'Lead' },
  { value: 40, label: 'Member' },
  { value: 50, label: 'Guest' },
  { value: 60, label: 'Viewer' },
] as const;

// The backend owns the rules (unique code, immutable afterwards); we only require what it requires.
const createSchema = z.object({
  name: z.string().trim().min(1, 'Enter a name'),
  code: z
    .string()
    .trim()
    .min(1, 'Enter a code')
    .regex(/^[a-z0-9][a-z0-9_.-]*$/, 'Use lowercase letters, digits, dots, dashes and underscores'),
  description: z.string().optional(),
  priority: z.number(),
});
type CreateValues = z.infer<typeof createSchema>;

const CreateRoleForm: React.FC<{ onClose: () => void; onCreated: (role: Role) => void }> = ({ onClose, onCreated }) => {
  const queryClient = useQueryClient();
  const {
    register,
    control,
    submit,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting, isDirty },
  } = useServerForm<CreateValues>({ resolver: zodResolver(createSchema), defaultValues: { name: '', code: '', description: '', priority: 40 } });

  const create = useMutation({
    mutationFn: rolesApi.create,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: roleKeys.all }),
  });

  const onSubmit = submit(async (values) => {
    const role = await create.mutateAsync({
      name: values.name,
      code: values.code,
      description: values.description || undefined,
      priority: values.priority as Role['priority'],
    });
    notify.success(`Role "${role.name}" was created.`);
    onCreated(role);
  });

  return (
    <FormDialog title="New role" onClose={onClose} onSubmit={onSubmit} isSubmitting={isSubmitting} isDirty={isDirty} serverError={serverError} submitLabel="Create role">
      <Field id="role-name" label="Name *" error={errors.name?.message}>
        <input id="role-name" className={inputClass(Boolean(errors.name))} {...register('name', { onChange: clearServerError })} />
      </Field>
      <Field id="role-code" label="Code *" error={errors.code?.message} hint="Unique and permanent: it cannot be changed after the role is created.">
        <input id="role-code" className={inputClass(Boolean(errors.code))} {...register('code', { onChange: clearServerError })} />
      </Field>
      <Field id="role-priority" label="Level" error={errors.priority?.message}>
        <Controller
          control={control}
          name="priority"
          render={({ field }) => (
            <SearchableSelect
              id="role-priority"
              className={inputClass(Boolean(errors.priority))}
              value={String(field.value)}
              onChange={(v) => field.onChange(Number(v))}
              onBlur={field.onBlur}
              options={PRIORITIES.map((p) => ({ value: String(p.value), label: p.label }))}
            />
          )}
        />
      </Field>
      <Field id="role-description" label="Description" error={errors.description?.message}>
        <textarea id="role-description" rows={3} className={inputClass(Boolean(errors.description))} {...register('description')} />
      </Field>
    </FormDialog>
  );
};

/** Mounted only while open, so every open starts from an empty form. */
const CreateRoleDialog: React.FC<{ isOpen: boolean; onClose: () => void; onCreated: (role: Role) => void }> = ({ isOpen, onClose, onCreated }) => (isOpen ? <CreateRoleForm onClose={onClose} onCreated={onCreated} /> : null);

export const RolesPage: React.FC = () => {
  const navigate = useNavigate();
  const canCreate = useCan('identity.role.create');
  const [creating, setCreating] = useState(false);
  const list = usePaginatedList<Role>({ queryKey: roleKeys.lists(), fetchPage: rolesApi.list, ordering: 'priority' });

  return (
    <PageShell
      title="Roles"
      subtitle="A role is a set of permissions. Users receive roles directly or through groups."
      tabs={ACCESS_TABS}
      actions={
        canCreate ? (
          <Button variant="primary" size="sm" leftIcon={<Plus className="h-4 w-4" />} onClick={() => setCreating(true)}>
            New role
          </Button>
        ) : undefined
      }
    >
      <SearchInput value={list.search} onChange={(e) => list.setSearch(e.target.value)} placeholder="Search roles by name or code" aria-label="Search roles" className="max-w-sm" />

      <QueryBoundary
        isLoading={list.isLoading}
        error={list.rows.length === 0 ? list.error : null}
        onRetry={() => void list.refetch()}
        entityName="roles"
        isEmpty={list.rows.length === 0}
        empty={{ title: 'No roles found', description: list.search ? 'No role matches your search.' : 'No roles have been created yet.', icon: <Shield className="h-8 w-8" /> }}
      >
        <Table label="Roles" columns={['Name', 'Code', 'Level', 'Scope', 'Status']}>
          {list.rows.map((role) => (
            <tr key={role.id} className="hover:bg-slate-900/60">
              <td className="px-4 py-2">
                <Link to={`/access/roles/${role.id}`} className="font-semibold text-cyan-300 hover:underline">
                  {role.name}
                </Link>
                {role.description && <p className="text-[11px] text-slate-500 line-clamp-1">{role.description}</p>}
              </td>
              <td className="px-4 py-2 font-mono text-slate-300">{role.code}</td>
              <td className="px-4 py-2 text-slate-300">{PRIORITIES.find((p) => p.value === role.priority)?.label ?? '—'}</td>
              <td className="px-4 py-2 capitalize text-slate-300">{role.scope}</td>
              <td className="px-4 py-2 space-x-1">
                {role.is_system && <Badge variant="purple">System</Badge>}
                <StatusBadge status={role.is_active === false ? 'Inactive' : 'Active'} />
              </td>
            </tr>
          ))}
        </Table>
        <Pagination
          currentPage={list.page}
          totalCount={list.count}
          pageSize={list.pageSize}
          totalPages={list.pageCount}
          onPageChange={list.setPage}
          onPageSizeChange={list.setPageSize}
          itemLabel="roles"
        />
      </QueryBoundary>

      <CreateRoleDialog isOpen={creating} onClose={() => setCreating(false)} onCreated={(role) => navigate(`/access/roles/${role.id}`)} />
    </PageShell>
  );
};

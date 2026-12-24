import { PERSON_STATUSES, peopleApi } from '@/api/masterdata/directory';
import type { Person } from '@/api/masterdata/directory';
import { departmentKeys, departmentsApi } from '@/api/masterdata/departments';
import { officesApi, teamsApi } from '@/api/masterdata/directory';
import { usersApi } from '@/api/identity/users';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { TIME_ZONES } from '@/shared/utils/timeZones';
import type { DirectoryFormConfig, DirectoryListConfig, EditShape } from '../types';
import { DepartmentPicker, OfficePicker, PositionPicker, TeamPicker } from '../pickers';


export const peopleListConfig: DirectoryListConfig<Person> = {
  title: 'People',
  noun: 'person',
  subtitle: 'Everyone who works with the studio. A person may have a login (see the Account tab).',
  queryKey: peopleApi.keys.all,
  fetchPage: peopleApi.list,
  remove: peopleApi.remove,
  rowName: (p) => p.full_name || p.name,
  defaultOrdering: 'name',
  searchPlaceholder: 'Search name, employee code or email…',
  basePath: '/people',
  managePermission: 'masterdata.directory.manage',
  filters: [
    { key: 'status', label: 'Status', options: PERSON_STATUSES },
    { key: 'department', label: 'Department', optionsFrom: { queryKey: departmentKeys.all, fetchPage: departmentsApi.list, getLabel: (d: { name: string }) => d.name } },
    { key: 'team', label: 'Team', optionsFrom: { queryKey: teamsApi.keys.all, fetchPage: teamsApi.list, getLabel: (t: { name: string }) => t.name } },
    { key: 'office', label: 'Office', optionsFrom: { queryKey: officesApi.keys.all, fetchPage: officesApi.list, getLabel: (o: { name: string }) => o.name } },
  ],
  columns: [
    { header: 'Name', cell: (p) => p.full_name || p.name, sortField: 'name' },
    { header: 'Employee code', cell: (p) => p.employee_code || '—', sortField: 'employee_code' },
    // Email and phone are absent for callers without masterdata.person.view_sensitive (observed on the wire).
    { header: 'Email', cell: (p) => p.email || '—' },
    { header: 'Department', cell: (p) => p.department_name || '—' },
    { header: 'Team', cell: (p) => p.team_name || '—' },
    { header: 'Office', cell: (p) => p.office_name || '—' },
    { header: 'Status', cell: (p) => <StatusBadge status={p.status ?? 'active'} /> },
  ],
  rowActions: (p) => {
    const name = p.full_name || p.name;
    if (p.status === 'archived') return [{ label: 'Restore', confirm: `Restore ${name}?`, run: () => peopleApi.act(p.id, 'restore') }];
    if (p.status === 'inactive') return [{ label: 'Reactivate', confirm: `Reactivate ${name}?`, run: () => peopleApi.act(p.id, 'reactivate') }];
    return [{ label: 'Deactivate', confirm: `Deactivate ${name}? They stay in the directory but are marked inactive.`, destructive: true, run: () => peopleApi.act(p.id, 'deactivate') }];
  },
  exportColumns: [
    { header: 'Name', value: (p) => p.full_name || p.name },
    { header: 'Employee code', value: (p) => p.employee_code },
    { header: 'Email', value: (p) => p.email },
    { header: 'Department', value: (p) => p.department_name },
    { header: 'Team', value: (p) => p.team_name },
    { header: 'Office', value: (p) => p.office_name },
    { header: 'Status', value: (p) => p.status },
  ],
};

const SENSITIVE = 'masterdata.person.view_sensitive';

// Seniority and availability are free text to the API (at most 32 characters each), so these lists are the form's
// choice, sent as shown; a person saved with another value keeps it, offered as "(current)" until changed.
const choices = (values: ReadonlyArray<string>) => values.map((value) => ({ value, label: value }));
export const SENIORITY_OPTIONS = choices(['Trainee', 'Junior', 'Mid-level', 'Senior', 'Lead', 'Principal']);
export const AVAILABILITY_OPTIONS = choices(['Available', 'Partially available', 'Busy', 'On leave', 'Unavailable']);
export const TIME_ZONE_OPTIONS = choices(TIME_ZONES);

/**
 * The person form's record: the person, and for one with a login what the form needs of it (CR-108). `login` is `local`
 * or `ldap` as the login says, `none` without a login, `unknown` when the caller cannot read the login.
 */
export type PersonFormRecord = Person & { first_name: string; last_name: string; login: 'local' | 'ldap' | 'none' | 'unknown' };

/** Where a name and e-mail the person form cannot change are changed instead. */
export const FROM_DIRECTORY: Readonly<Record<string, string>> = {
  name: 'Comes from the studio directory: change it there.',
  email: 'Comes from the studio directory: change it there.',
};
export const FROM_LOGIN: Readonly<Record<string, string>> = {
  name: 'Comes from their login: someone who manages logins changes it here, or they change it under My account → Profile.',
  email: 'Comes from their login: someone who manages logins changes it here.',
};
const LOGIN_NAME_FIELDS = ['first_name', 'last_name'];

/**
 * A person with a login takes its name and e-mail from it, and the API refuses them on the person ("Owned by the linked
 * user account"). For a local login and a holder of `identity.user.update`, First name, Last name and Email are the
 * login's and saved to it (Q-108-1, Q-108-3); anyone else, and a directory login (Q-108-2), sees Name and Email read-only.
 */
export function personEditShape(person: PersonFormRecord, can: (code: string) => boolean): EditShape {
  if (person.login === 'none') return { hidden: LOGIN_NAME_FIELDS };
  if (person.login === 'local' && can('identity.user.update')) return { hidden: ['name'], hints: { email: 'Their login’s: also the address they sign in with from now on.' } };
  return { hidden: LOGIN_NAME_FIELDS, locked: person.login === 'ldap' ? FROM_DIRECTORY : FROM_LOGIN };
}

async function getPersonForForm(id: string, signal?: AbortSignal): Promise<PersonFormRecord> {
  const person = await peopleApi.get(id, signal);
  if (!person.user) return { ...person, first_name: '', last_name: '', login: 'none' };
  try {
    const login = await usersApi.get(person.user, signal);
    return { ...person, first_name: login.first_name ?? '', last_name: login.last_name ?? '', login: login.auth_source === 'ldap' ? 'ldap' : 'local' };
  } catch (error) {
    if (signal?.aborted) throw error;
    return { ...person, first_name: '', last_name: '', login: 'unknown' }; // the login is not the caller's to read
  }
}

/** The names and the e-mail of a person with a login go to the login (its person follows on the server), the rest to the person. */
async function updatePersonFromForm(id: string, patch: Record<string, unknown>): Promise<PersonFormRecord> {
  const { first_name, last_name, email, ...rest } = patch;
  const person = await peopleApi.get(id);
  const toLogin: { first_name?: string; last_name?: string; email?: string } = {};
  if (first_name !== undefined) toLogin.first_name = String(first_name);
  if (last_name !== undefined) toLogin.last_name = String(last_name);
  if (email !== undefined) {
    if (person.user) toLogin.email = String(email);
    else rest.email = email;
  }
  if (person.user && Object.keys(toLogin).length > 0) await usersApi.update(person.user, toLogin);
  if (Object.keys(rest).length > 0) await peopleApi.update(id, rest as never);
  return getPersonForForm(id);
}

export const peopleFormConfig: DirectoryFormConfig<PersonFormRecord> = {
  noun: 'person',
  listTitle: 'People',
  basePath: '/people',
  queryKey: peopleApi.keys.all,
  get: getPersonForForm,
  create: async (input) => ({ ...(await peopleApi.create(input as never)), first_name: '', last_name: '', login: 'none' }),
  update: updatePersonFromForm,
  onEdit: personEditShape,
  fields: [
    { kind: 'text', name: 'name', label: 'Name', required: true },
    { kind: 'text', name: 'first_name', label: 'First name', onlyOnEdit: true, maxLength: 100, hint: 'Their login’s; the person’s name follows.' },
    { kind: 'text', name: 'last_name', label: 'Last name', onlyOnEdit: true, maxLength: 100 },
    // CR-105: optional, as HR gives it; the API refuses one already in use (case ignored) or with a space.
    { kind: 'text', name: 'employee_code', label: 'Employee code', hint: 'As HR gives it, for example MA0123. Letters, digits, - _ / . only.' },
    { kind: 'email', name: 'email', label: 'Email', permission: SENSITIVE },
    { kind: 'tel', name: 'phone', label: 'Phone', permission: SENSITIVE },
    { kind: 'textarea', name: 'description', label: 'Description' },
    { kind: 'entity', name: 'department', label: 'Department', render: (p) => <DepartmentPicker {...p} value={p.value || null} onChange={(id) => p.onChange(id ?? '')} /> },
    { kind: 'entity', name: 'team', label: 'Team', render: (p) => <TeamPicker {...p} value={p.value || null} onChange={(id) => p.onChange(id ?? '')} /> },
    { kind: 'entity', name: 'office', label: 'Office', render: (p) => <OfficePicker {...p} value={p.value || null} onChange={(id) => p.onChange(id ?? '')} /> },
    { kind: 'entity', name: 'role', label: 'Position', render: (p) => <PositionPicker label="Position" {...p} value={p.value || null} onChange={(id) => p.onChange(id ?? '')} /> },
    { kind: 'select', name: 'seniority', label: 'Seniority', options: SENIORITY_OPTIONS },
    { kind: 'select', name: 'timezone', label: 'Timezone', options: TIME_ZONE_OPTIONS, hint: 'Type to search, for example Kolkata.' },
    { kind: 'select', name: 'availability_status', label: 'Availability', options: AVAILABILITY_OPTIONS },
    { kind: 'text', name: 'security_clearance', label: 'Security clearance', permission: SENSITIVE },
    { kind: 'date', name: 'date_of_birth', label: 'Date of birth', permission: SENSITIVE },
    { kind: 'text', name: 'nationality', label: 'Nationality', permission: SENSITIVE },
  ],
};

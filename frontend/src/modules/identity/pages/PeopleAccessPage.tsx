import type React from 'react';
import { useMemo, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { Minus, Plus, UserPlus, Users } from 'lucide-react';
import { Navigate } from 'react-router-dom';
import { serverMessage } from '@/api/errors/serverMessage';
import { groupKeys, roleKeys, rolesApi } from '@/api/identity/rbac';
import type { Role } from '@/api/identity/rbac';
import { userKeys } from '@/api/identity/users';
import type { UserSummary } from '@/api/identity/users';
import { SearchableSelect } from '@/components/forms/SearchableSelect';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { formatDateTime } from '@/core/locale/studioLocale';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { useAuth } from '@/modules/auth';
import { Badge } from '@/shared/components/Badge';
import { Button } from '@/shared/components/Button';
import { Pagination } from '@/shared/components/Pagination';
import { SearchInput } from '@/shared/components/SearchInput';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { PageShell, Table, inputClass } from '../components/ui';
import type { TableSort } from '../components/ui';
import { AddFromDirectoryDialog } from '../components/AddFromDirectoryDialog';
import { RoleChangeDialog } from '../components/RoleChangeDialog';
import { useAccessOverview } from '../hooks/useAccessOverview';
import { useAfterAccessChange } from '../hooks/useIdentityData';
import { ASSISTANT_ROLE, NO_ROLES, assistantAccess, matchesRole, matchesSearch, personName } from '../peopleAccess';
import type { AssistantAccess, PersonRoles, RoleChangeMode, RoleFilter } from '../peopleAccess';
import { ACCESS_TABS } from '../routes';

const ASSISTANT_COLUMN = 'AI Assistant';
const COLUMNS = ['', 'Person', 'Sign-in', 'Roles', ASSISTANT_COLUMN, 'Last seen', 'Status'] as const;
const SORTABLE = ['Person', 'Last seen'];

const parseFilter = (value: string): RoleFilter => (value === '' ? { kind: 'any' } : value === 'none' ? { kind: 'none' } : { kind: 'role', roleId: value });

/**
 * Access → People: everyone with the roles they hold, and a role given to or removed from every ticked person in one
 * action. Reading who holds a role needs `identity.user.view` and `identity.role.view`; changing it `identity.role.update`
 * (and the server's rules for each assignment).
 */
export const PeopleAccessPage: React.FC = () => {
  const canSee = useCan(['identity.user.view', 'identity.role.view']);
  return (
    <PageShell title="People" subtitle="Everyone who can sign in, and the roles they hold. Tick people to give or remove a role for all of them at once, or add directory people before they first sign in." tabs={ACCESS_TABS}>
      {canSee ? (
        <PeopleAccess />
      ) : (
        <p role="note" className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 text-xs text-slate-400">
          Who holds a role is user data: it needs the <span className="font-mono text-slate-300">identity.user.view</span> and{' '}
          <span className="font-mono text-slate-300">identity.role.view</span> permissions.
        </p>
      )}
    </PageShell>
  );
};

/** `/access`: People for whoever may read it, else Roles. */
export const AccessHome: React.FC = () => {
  const canSee = useCan(['identity.user.view', 'identity.role.view']);
  return <Navigate to={canSee ? '/access/people' : '/access/roles'} replace />;
};

const PeopleAccess: React.FC = () => {
  const { user: me } = useAuth();
  const canEdit = useCan('identity.role.update');
  const canSeeGroups = useCan('identity.group.view');
  const canAdd = useCan('identity.directory.manage');
  const [adding, setAdding] = useState(false);
  const afterChange = useAfterAccessChange();
  const overview = useAccessOverview({ withGroups: canSeeGroups });

  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('');
  const [showInactive, setShowInactive] = useState(false);
  const [sort, setSort] = useState<{ by: string; direction: 'asc' | 'desc' }>({ by: 'Person', direction: 'asc' });
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(50);
  const [ticked, setTicked] = useState<ReadonlySet<string>>(new Set());
  const [changing, setChanging] = useState<RoleChangeMode | null>(null);

  const { assistantRole } = overview;

  const rolesOf = (id: string): PersonRoles => overview.byUser.get(id) ?? NO_ROLES;

  const rows = useMemo(() => {
    const roleFilter = parseFilter(filter);
    const shown = overview.users.filter((u) => (showInactive || u.is_active) && matchesSearch(u, search) && matchesRole(overview.byUser.get(u.id) ?? NO_ROLES, roleFilter));
    const sign = sort.direction === 'asc' ? 1 : -1;
    return [...shown].sort((a, b) => {
      if (sort.by === 'Last seen') return sign * (a.last_seen ?? '').localeCompare(b.last_seen ?? '');
      return sign * personName(a).localeCompare(personName(b), undefined, { sensitivity: 'base' });
    });
  }, [overview.users, overview.byUser, search, filter, showInactive, sort]);

  const pageCount = Math.max(1, Math.ceil(rows.length / pageSize));
  const current = Math.min(page, pageCount);
  const pageRows = rows.slice((current - 1) * pageSize, current * pageSize);

  // Only the people still shown count as ticked: a search or filter change never acts on hidden rows.
  const tickedRows = rows.filter((u) => ticked.has(u.id));
  const allTicked = rows.length > 0 && tickedRows.length === rows.length;
  const toggle = (id: string) => {
    const next = new Set(ticked);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    setTicked(next);
  };
  const resetPage = () => setPage(1);

  const tableSort: TableSort = {
    columns: SORTABLE,
    by: sort.by,
    direction: sort.direction,
    onSort: (column) => setSort((s) => ({ by: column, direction: s.by === column && s.direction === 'asc' ? 'desc' : 'asc' })),
  };

  return (
    <>
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <SearchInput
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            resetPage();
          }}
          placeholder="Search by name or e-mail"
          aria-label="Search people"
          className="max-w-sm"
        />
        <div className="w-full sm:w-56">
          <SearchableSelect
            id="people-role-filter"
            aria-label="Filter by role"
            className={inputClass()}
            value={filter}
            onChange={(v) => {
              setFilter(v);
              resetPage();
            }}
            options={[{ value: '', label: 'Every role' }, { value: 'none', label: 'No role' }, ...overview.roles.map((r) => ({ value: r.id, label: r.name }))]}
          />
        </div>
        <label className="flex items-center gap-2 text-xs text-slate-400">
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(e) => {
              setShowInactive(e.target.checked);
              resetPage();
            }}
          />
          Show inactive accounts
        </label>
        {canAdd && (
          <Button size="sm" variant="outline" className="sm:ml-auto" leftIcon={<UserPlus className="h-4 w-4" />} onClick={() => setAdding(true)}>
            Add from directory…
          </Button>
        )}
      </div>

      {canEdit && (
        <div role="toolbar" aria-label="Ticked people" className="flex flex-wrap items-center gap-2 text-xs">
          <span className="text-slate-400">{tickedRows.length === 0 ? 'Tick people to give or remove a role for all of them.' : `${tickedRows.length} ${tickedRows.length === 1 ? 'person' : 'people'} ticked`}</span>
          <Button size="sm" variant="primary" leftIcon={<Plus className="h-4 w-4" />} disabled={tickedRows.length === 0} onClick={() => setChanging('give')}>
            Give role…
          </Button>
          <Button size="sm" variant="outline" leftIcon={<Minus className="h-4 w-4" />} disabled={tickedRows.length === 0} onClick={() => setChanging('remove')}>
            Remove role…
          </Button>
          {tickedRows.length > 0 && (
            <Button size="sm" variant="ghost" onClick={() => setTicked(new Set())}>
              Clear
            </Button>
          )}
        </div>
      )}

      {overview.groupsIncomplete && <p className="text-xs text-amber-300">Some groups could not be read: roles that come through them are not shown.</p>}

      {assistantRole && (
        <p className="text-xs text-slate-400">
          The {ASSISTANT_COLUMN} check decides who may use the assistant. For many people at once, tick them, then Give role… and choose {assistantRole.name}. Superusers always have it; vendor and client members never do.
        </p>
      )}

      <QueryBoundary
        isLoading={overview.isLoading}
        error={overview.error}
        onRetry={() => void overview.refetch()}
        entityName="people"
        isEmpty={rows.length === 0}
        empty={{ title: 'Nobody found', description: search || filter ? 'Nobody matches the search or the role filter.' : 'No accounts yet.', icon: <Users className="h-8 w-8" /> }}
      >
        <Table label="People and their roles" columns={assistantRole ? COLUMNS : COLUMNS.filter((c) => c !== ASSISTANT_COLUMN)} sort={tableSort}>
          {pageRows.map((u) => (
            <PersonRow
              key={u.id}
              user={u}
              roles={rolesOf(u.id)}
              isMe={u.id === me?.id}
              tickable={canEdit}
              ticked={ticked.has(u.id)}
              onTick={() => toggle(u.id)}
              assistant={
                assistantRole && (
                  <AssistantCheck
                    user={u}
                    role={assistantRole}
                    access={assistantAccess(rolesOf(u.id), overview.openingRoles)}
                    isMe={u.id === me?.id}
                    canChange={canEdit && Boolean(me?.is_superuser)}
                  />
                )
              }
            />
          ))}
        </Table>
        {canEdit && (
          <label className="flex items-center gap-2 text-xs text-slate-400">
            <input type="checkbox" checked={allTicked} onChange={() => setTicked(allTicked ? new Set() : new Set(rows.map((u) => u.id)))} />
            Tick all {rows.length} shown (every page)
          </label>
        )}
        <Pagination
          currentPage={current}
          totalCount={rows.length}
          pageSize={pageSize}
          totalPages={pageCount}
          onPageChange={setPage}
          onPageSizeChange={(size) => {
            setPageSize(size);
            resetPage();
          }}
          itemLabel="people"
        />
      </QueryBoundary>

      {adding && <AddFromDirectoryDialog roles={overview.roles.filter((r) => r.code !== ASSISTANT_ROLE)} onChanged={() => afterChange(roleKeys.all, userKeys.all)} onClose={() => setAdding(false)} />}

      {changing && (
        <RoleChangeDialog
          mode={changing}
          people={tickedRows}
          roles={overview.roles}
          holdersByRole={overview.holdersByRole}
          selfId={me?.id}
          onChanged={() => afterChange(roleKeys.all, groupKeys.all, userKeys.all)}
          onClose={(changed) => {
            setChanging(null);
            if (changed) setTicked(new Set());
          }}
        />
      )}
    </>
  );
};

/**
 * Whether this person may use the assistant (CR-103): a tick gives them the AI Assistant role, clearing it removes that role.
 * Locked where the server would refuse (a seeded role needs a superuser, nobody changes their own roles) and where the
 * person has the assistant through something else, which a tick can't take away.
 */
const AssistantCheck: React.FC<{ user: UserSummary; role: Role; access: AssistantAccess; isMe: boolean; canChange: boolean }> = ({ user: u, role, access, isMe, canChange }) => {
  const afterChange = useAfterAccessChange();
  const name = personName(u);
  const change = useMutation({
    mutationFn: (give: boolean) => (give ? rolesApi.assignUser(role.id, u.id) : rolesApi.unassignUser(role.id, u.id)),
    onSuccess: () => afterChange([...roleKeys.detail(role.id), 'users']),
    onError: (error) => notify.error(`${name}: ${serverMessage(error)}`),
  });
  const locked =
    access.kind === 'through'
      ? `Has it through ${access.name}`
      : isMe
        ? 'Your own roles: someone else must change them'
        : canChange
          ? undefined
          : 'Only a superuser can change it';
  return (
    <input
      type="checkbox"
      aria-label={`AI Assistant for ${name}`}
      title={locked}
      checked={change.isPending ? change.variables : access.kind !== 'none'}
      disabled={Boolean(locked) || change.isPending}
      onChange={(e) => change.mutate(e.target.checked)}
    />
  );
};

const PersonRow: React.FC<{ user: UserSummary; roles: PersonRoles; isMe: boolean; tickable: boolean; ticked: boolean; onTick: () => void; assistant?: React.ReactNode }> = ({
  user: u,
  roles,
  isMe,
  tickable,
  ticked,
  onTick,
  assistant,
}) => {
  const name = personName(u);
  return (
    <tr className="hover:bg-slate-900/60">
      <td className="w-8 px-4 py-2">{tickable && <input type="checkbox" aria-label={`Tick ${name}`} checked={ticked} onChange={onTick} />}</td>
      <td className="px-4 py-2">
        <span className="font-semibold text-slate-100">{name}</span>
        {isMe && <span className="ml-2 text-[11px] text-slate-500">(you)</span>}
        {name !== u.email && <p className="text-[11px] text-slate-500">{u.email}</p>}
      </td>
      <td className="px-4 py-2 text-slate-300">{u.auth_source === 'ldap' ? 'Directory' : 'Local'}</td>
      <td className="px-4 py-2">
        <div className="flex flex-wrap gap-1">
          {roles.direct.map((r) => (
            <Badge key={r.id} variant="cyan">
              {r.name}
            </Badge>
          ))}
          {roles.viaGroups.map((g) => (
            <Badge key={`${g.group.id}:${g.role.id}`} variant="outline" title={`From the group ${g.group.name}`}>
              {g.role.name} · {g.group.name}
            </Badge>
          ))}
          {roles.direct.length === 0 && roles.viaGroups.length === 0 && <span className="text-slate-500">No role</span>}
        </div>
      </td>
      {assistant && <td className="px-4 py-2">{assistant}</td>}
      <td className="px-4 py-2 text-slate-400">{u.last_seen ? formatDateTime(u.last_seen) : 'Never'}</td>
      <td className="px-4 py-2">
        <StatusBadge status={u.is_active ? 'Active' : 'Inactive'} />
      </td>
    </tr>
  );
};

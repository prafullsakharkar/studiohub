import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import type React from 'react';
import { useMemo, useState } from 'react';
import { z } from 'zod';
import { zodResolver } from '@hookform/resolvers/zod';
import { ledgersApi } from '@/api/identity/ledgers';
import type { IpBlacklistEntry, LedgerWindow } from '@/api/identity/ledgers';
import { ConfirmDialog } from '@/components/system/ConfirmDialog';
import { QueryBoundary } from '@/components/system/QueryBoundary';
import { notify } from '@/core/notifications/notify';
import { useCan } from '@/core/permissions/useCan';
import { useServerForm } from '@/shared/forms/useServerForm';
import { StatusBadge } from '@/shared/components/StatusBadge';
import { Button } from '@/shared/components/Button';
import { Pagination } from '@/shared/components/Pagination';
import { createQueryKeys } from '@/shared/data/queryKeys';
import { Field, FormBanner, PageShell, Table, formatDate, inputClass } from '../components/ui';
import type { TableSort } from '../components/ui';
import { useUsersIndex } from '../hooks/useIdentityData';
import { ACCESS_TABS } from '../routes';
import { RowActionButton, RowActions } from '@/shared/components/RowActionButton';

const ledgerKeys = createQueryKeys('identity-ledgers');

type Section = 'events' | 'logins' | 'attempts' | 'ips';

const SECTIONS: ReadonlyArray<{ id: Section; label: string; permission: string }> = [
  { id: 'events', label: 'Security events', permission: 'identity.security_event.view' },
  { id: 'logins', label: 'Login history', permission: 'identity.login_history.view' },
  { id: 'attempts', label: 'Login attempts', permission: 'identity.login_attempt.view' },
  { id: 'ips', label: 'IP blacklist', permission: 'identity.ip_blacklist.view' },
];

const PAGE_SIZE = 25;
const isoDay = (d: Date) => d.toISOString().slice(0, 10);
const daysAgo = (n: number) => isoDay(new Date(Date.now() - n * 86_400_000));

type SortValue = string | number | null | undefined;
type Sort = { by: string; direction: 'asc' | 'desc' };

interface LedgerColumn<T> {
  header: string;
  className: string;
  cell: (row: T) => React.ReactNode;
  /** What the header sorts by: the text on screen, or a number. */
  value: (row: T) => SortValue;
}

// `numeric` puts 10.0.0.9 before 10.0.0.10.
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const isBlank = (v: SortValue) => v === null || v === undefined || v === '';

/** Sorted by one column; a row without a value goes last either way, and equal rows show the newest first. */
function sortRows<T>(rows: T[], value: ((row: T) => SortValue) | undefined, direction: Sort['direction'], time: (row: T) => string): T[] {
  if (!value) return rows;
  const sign = direction === 'asc' ? 1 : -1;
  return rows
    .map((row) => ({ row, value: value(row), time: Date.parse(time(row)) }))
    .sort((a, b) => {
      if (isBlank(a.value) !== isBlank(b.value)) return isBlank(a.value) ? 1 : -1;
      const order = typeof a.value === 'number' && typeof b.value === 'number' ? a.value - b.value : collator.compare(String(a.value ?? ''), String(b.value ?? ''));
      return order * sign || b.time - a.time;
    })
    .map((entry) => entry.row);
}

/**
 * The ledgers answer a bare array of every row in range (docs/sync Q-10), so the window is always
 * sent, and sorting (every row, not the page on screen) and paging happen here on the rows we received.
 */
function useWindowedRows<T>({
  section,
  fetcher,
  window,
  columns,
  time,
  initialSort,
}: {
  section: Section;
  fetcher: (params: LedgerWindow, signal?: AbortSignal) => Promise<T[]>;
  window: LedgerWindow;
  columns: ReadonlyArray<LedgerColumn<T>>;
  time: (row: T) => string;
  initialSort: Sort;
}) {
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState(initialSort);
  const query = useQuery({ queryKey: [...ledgerKeys.all, section, window], queryFn: ({ signal }) => fetcher(window, signal) });
  const rows = sortRows(query.data ?? [], columns.find((c) => c.header === sort.by)?.value, sort.direction, time);
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE));
  const current = Math.min(page, pageCount);
  const tableSort: TableSort = {
    columns: columns.map((c) => c.header),
    ...sort,
    onSort: (by) => {
      setSort((now) => ({ by, direction: now.by === by && now.direction === 'asc' ? 'desc' : 'asc' }));
      setPage(1);
    },
  };
  return { query, visible: rows.slice((current - 1) * PAGE_SIZE, current * PAGE_SIZE), page: current, setPage, total: rows.length, pageCount, tableSort };
}

const Cells = <T,>({ row, columns }: { row: T; columns: ReadonlyArray<LedgerColumn<T>> }) => (
  <>
    {columns.map((c) => (
      <td key={c.header} className={`px-4 py-2 ${c.className}`}>
        {c.cell(row)}
      </td>
    ))}
  </>
);

const Pager: React.FC<{ state: { page: number; total: number; pageCount: number; setPage: (p: number) => void }; label: string }> = ({ state, label }) => (
  <Pagination currentPage={state.page} totalCount={state.total} pageSize={PAGE_SIZE} totalPages={state.pageCount} onPageChange={state.setPage} itemLabel={label} />
);

const WindowedTable = <T extends { id: string }>({
  section,
  label,
  fetcher,
  window,
  columns,
  time,
}: {
  section: Section;
  label: string;
  fetcher: (params: LedgerWindow, signal?: AbortSignal) => Promise<T[]>;
  window: LedgerWindow;
  columns: ReadonlyArray<LedgerColumn<T>>;
  /** When the row happened; the table opens on its When column, newest first. */
  time: (row: T) => string;
}) => {
  const state = useWindowedRows({ section, fetcher, window, columns, time, initialSort: { by: 'When', direction: 'desc' } });
  return (
    <QueryBoundary
      isLoading={state.query.isLoading}
      error={state.query.error}
      onRetry={() => void state.query.refetch()}
      entityName={label}
      isEmpty={state.total === 0}
      empty={{ title: `No ${label.toLowerCase()} in this period`, description: 'Widen the date range to look further back.' }}
    >
      <Table label={label} columns={columns.map((c) => c.header)} sort={state.tableSort}>
        {state.visible.map((item) => (
          <tr key={item.id}>
            <Cells row={item} columns={columns} />
          </tr>
        ))}
      </Table>
      <Pager state={state} label="entries" />
    </QueryBoundary>
  );
};

const ipOf = (entry: IpBlacklistEntry) => entry.ip_address ?? entry.network ?? '';
const ipStatus = (entry: IpBlacklistEntry) => (entry.expired ? 'Expired' : entry.is_active ? 'Blocking' : 'Paused');
const IP_COLUMNS: ReadonlyArray<LedgerColumn<IpBlacklistEntry>> = [
  { header: 'Address', className: 'font-mono text-slate-200', cell: ipOf, value: ipOf },
  { header: 'Description', className: 'text-slate-400', cell: (e) => e.description || '—', value: (e) => e.description },
  { header: 'Hits', className: 'text-slate-400', cell: (e) => e.hit_count, value: (e) => e.hit_count },
  { header: 'Status', className: '', cell: (e) => <StatusBadge status={ipStatus(e)} />, value: ipStatus },
];
const NO_WINDOW: LedgerWindow = {};

const ipSchema = z.object({ ip_address: z.string().trim().min(1, 'Enter an IP address'), description: z.string().optional() });
type IpValues = z.infer<typeof ipSchema>;

const IpBlacklist: React.FC = () => {
  const queryClient = useQueryClient();
  const canCreate = useCan('identity.ip_blacklist.create');
  const canUpdate = useCan('identity.ip_blacklist.update');
  const canDelete = useCan('identity.ip_blacklist.delete');
  const [removing, setRemoving] = useState<{ id: string; ip: string } | null>(null);
  const state = useWindowedRows({
    section: 'ips',
    fetcher: ledgersApi.ipBlacklist,
    window: NO_WINDOW,
    columns: IP_COLUMNS,
    time: (e) => e.created_at,
    initialSort: { by: 'Address', direction: 'asc' },
  });
  const refresh = () => queryClient.invalidateQueries({ queryKey: [...ledgerKeys.all, 'ips'] });

  const {
    register,
    submit,
    reset,
    serverError,
    clearServerError,
    formState: { errors, isSubmitting },
  } = useServerForm<IpValues>({ resolver: zodResolver(ipSchema), defaultValues: { ip_address: '', description: '' } });

  const onAdd = submit(async (values) => {
    await ledgersApi.addIp({ ip_address: values.ip_address, ...(values.description ? { description: values.description } : {}) });
    reset();
    await refresh();
    notify.success(`${values.ip_address} is now blocked.`);
  });

  const toggle = useMutation({
    mutationFn: (entry: { id: string; is_active: boolean }) => (entry.is_active ? ledgersApi.deactivateIp(entry.id) : ledgersApi.activateIp(entry.id)),
    onSuccess: refresh,
    onError: (error) => notify.error(error instanceof Error ? error.message : 'Could not update the entry.'),
  });

  return (
    <div className="page-fill space-y-4">
      {canCreate && (
        <form noValidate onSubmit={onAdd} className="space-y-3">
          <FormBanner error={serverError} />
          <div className="flex flex-col sm:flex-row sm:items-end gap-3">
            <div className="flex-1">
              <Field id="ip-address" label="IP address" error={errors.ip_address?.message}>
                <input id="ip-address" className={inputClass(Boolean(errors.ip_address))} {...register('ip_address', { onChange: clearServerError })} />
              </Field>
            </div>
            <div className="flex-1">
              <Field id="ip-description" label="Description (optional)">
                <input id="ip-description" className={inputClass()} {...register('description')} />
              </Field>
            </div>
            <Button type="submit" variant="primary" size="sm" isLoading={isSubmitting}>
              Block IP
            </Button>
          </div>
        </form>
      )}

      <QueryBoundary
        isLoading={state.query.isLoading}
        error={state.query.error}
        onRetry={() => void state.query.refetch()}
        entityName="IP blacklist"
        isEmpty={state.total === 0}
        empty={{ title: 'No blocked addresses', description: 'Blocked IP addresses are rejected before they can sign in.' }}
      >
        <Table label="IP blacklist" columns={[...IP_COLUMNS.map((c) => c.header), '']} sort={state.tableSort}>
          {state.visible.map((entry) => (
            <tr key={entry.id}>
              <Cells row={entry} columns={IP_COLUMNS} />
              <td className="px-4 py-2 text-right whitespace-nowrap">
                <RowActions>
                  {canUpdate && <RowActionButton label={entry.is_active ? 'Pause' : 'Resume'} onClick={() => toggle.mutate({ id: entry.id, is_active: entry.is_active })} />}
                  {canDelete && <RowActionButton label="Remove" tone="danger" onClick={() => setRemoving({ id: entry.id, ip: ipOf(entry) })} />}
                </RowActions>
              </td>
            </tr>
          ))}
        </Table>
        <Pager state={state} label="addresses" />
      </QueryBoundary>

      <ConfirmDialog
        isOpen={removing !== null}
        title="Remove from blacklist"
        message={`Stop blocking ${removing?.ip ?? 'this address'}?`}
        confirmLabel="Remove"
        destructive
        onClose={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          await ledgersApi.removeIp(removing.id);
          await refresh();
        }}
      />
    </div>
  );
};

export const SecurityLogPage: React.FC = () => {
  const allowed = [useCan('identity.security_event.view'), useCan('identity.login_history.view'), useCan('identity.login_attempt.view'), useCan('identity.ip_blacklist.view')];
  const visible = SECTIONS.filter((_, i) => allowed[i]);
  const [chosen, setChosen] = useState<Section | null>(null);
  const section = visible.find((s) => s.id === chosen)?.id ?? visible[0]?.id;
  const [start, setStart] = useState(daysAgo(7));
  const [end, setEnd] = useState(isoDay(new Date()));
  const window = useMemo<LedgerWindow>(() => ({ start_date: start, end_date: end }), [start, end]);
  const users = useUsersIndex();
  const who = (id: string | null | undefined) => (id ? (users.byId.get(id)?.email ?? id.slice(0, 8)) : '—');

  return (
    <PageShell title="Security log" subtitle="Who signed in, what security-relevant events happened, and which addresses are blocked." tabs={ACCESS_TABS}>
      {visible.length === 0 ? (
        <p role="note" className="rounded-lg border border-slate-800 bg-slate-900/60 p-4 text-xs text-slate-400">
          You do not hold any of the security-log permissions (<span className="font-mono text-slate-300">identity.security_event.view</span>,{' '}
          <span className="font-mono text-slate-300">identity.login_history.view</span>, <span className="font-mono text-slate-300">identity.login_attempt.view</span>,{' '}
          <span className="font-mono text-slate-300">identity.ip_blacklist.view</span>).
        </p>
      ) : (
        <>
          <div role="tablist" aria-label="Security log sections" className="flex gap-1 border-b border-slate-800 overflow-x-auto">
            {visible.map((s) => (
              <button
                key={s.id}
                type="button"
                role="tab"
                aria-selected={section === s.id}
                onClick={() => setChosen(s.id)}
                className={`px-3 py-2 text-xs font-semibold whitespace-nowrap border-b-2 -mb-px ${section === s.id ? 'border-cyan-400 text-cyan-300' : 'border-transparent text-slate-400 hover:text-slate-200'}`}
              >
                {s.label}
              </button>
            ))}
          </div>

          {section !== 'ips' && (
            <div className="flex flex-wrap items-end gap-3">
              <Field id="log-from" label="From">
                <input id="log-from" type="date" className={inputClass()} value={start} max={end} onChange={(e) => setStart(e.target.value)} />
              </Field>
              <Field id="log-to" label="To">
                <input id="log-to" type="date" className={inputClass()} value={end} min={start} onChange={(e) => setEnd(e.target.value)} />
              </Field>
            </div>
          )}

          {section === 'events' && (
            <WindowedTable
              section="events"
              label="Security events"
              fetcher={ledgersApi.securityEvents}
              window={window}
              time={(r) => r.occurred_at}
              columns={[
                { header: 'When', className: 'text-slate-400', cell: (r) => formatDate(r.occurred_at), value: (r) => Date.parse(r.occurred_at) },
                { header: 'Event', className: 'font-mono text-slate-200', cell: (r) => r.event_type, value: (r) => r.event_type },
                { header: 'User', className: 'text-slate-300', cell: (r) => who(r.user), value: (r) => (r.user ? who(r.user) : null) },
                { header: 'IP', className: 'font-mono text-slate-400', cell: (r) => r.ip_address ?? '—', value: (r) => r.ip_address },
              ]}
            />
          )}
          {section === 'logins' && (
            <WindowedTable
              section="logins"
              label="Login history"
              fetcher={ledgersApi.loginHistory}
              window={window}
              time={(r) => r.created_at}
              columns={[
                { header: 'When', className: 'text-slate-400', cell: (r) => formatDate(r.created_at), value: (r) => Date.parse(r.created_at) },
                { header: 'User', className: 'text-slate-300', cell: (r) => who(r.user), value: (r) => (r.user ? who(r.user) : null) },
                { header: 'Type', className: 'text-slate-300', cell: (r) => r.login_type, value: (r) => r.login_type },
                { header: 'Method', className: 'text-slate-300', cell: (r) => r.login_method, value: (r) => r.login_method },
                { header: 'Result', className: '', cell: (r) => <StatusBadge status={r.status} />, value: (r) => r.status },
                { header: 'IP', className: 'font-mono text-slate-400', cell: (r) => r.ip_address ?? '—', value: (r) => r.ip_address },
              ]}
            />
          )}
          {section === 'attempts' && (
            <WindowedTable
              section="attempts"
              label="Login attempts"
              fetcher={ledgersApi.loginAttempts}
              window={window}
              time={(r) => r.attempted_at}
              columns={[
                { header: 'When', className: 'text-slate-400', cell: (r) => formatDate(r.attempted_at), value: (r) => Date.parse(r.attempted_at) },
                { header: 'Username', className: 'text-slate-300', cell: (r) => r.username, value: (r) => r.username },
                { header: 'Result', className: '', cell: (r) => <StatusBadge status={r.success ? 'Success' : 'Failed'} />, value: (r) => (r.success ? 'Success' : 'Failed') },
                { header: 'Reason', className: 'text-slate-400', cell: (r) => r.reason || '—', value: (r) => r.reason },
                { header: 'IP', className: 'font-mono text-slate-400', cell: (r) => r.ip_address ?? '—', value: (r) => r.ip_address },
              ]}
            />
          )}
          {section === 'ips' && <IpBlacklist />}
        </>
      )}
    </PageShell>
  );
};

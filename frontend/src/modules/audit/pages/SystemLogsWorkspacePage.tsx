import React from 'react';
import { useSearchParams } from 'react-router-dom';
import { useAuth } from '@/modules/auth';
import { cn } from '@/shared/utils/cn';
import { ApiRequestsPage } from './ApiRequestsPage';
import { ErrorLogsPage } from './ErrorLogsPage';
import { ChangeLogsPage } from './ChangeLogsPage';
import { LoginHistoryPage } from './LoginHistoryPage';
import { SELECTED } from '@/shared/utils/kitStyles';

const TABS = [
  { id: 'api-requests', label: 'API Requests', permission: 'api_requests.view' },
  { id: 'error-logs', label: 'Errors', permission: 'error_logs.view' },
  { id: 'change-logs', label: 'Changes', permission: 'change_logs.view' },
  { id: 'login-history', label: 'Logins', permission: 'login_history.view' },
] as const;

type TabId = (typeof TABS)[number]['id'];

export const SystemLogsWorkspacePage: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const { can } = useAuth();
  const visible = TABS.filter((t) => can(t.permission));
  const requested = searchParams.get('tab') as TabId | null;
  const active: TabId = visible.some((t) => t.id === requested) ? (requested as TabId) : (visible[0]?.id ?? 'api-requests');

  const setTab = (tab: TabId) => {
    const next = new URLSearchParams(searchParams);
    next.set('tab', tab);
    setSearchParams(next, { replace: true });
  };

  return (
    <div className="flex-1 flex flex-col min-h-0">
      <div className="flex items-center gap-1.5 px-4 sm:px-6 pt-4" role="tablist" aria-label="System logs">
        {visible.map((tab) => (
          <button
            key={tab.id}
            role="tab"
            aria-selected={active === tab.id}
            onClick={() => setTab(tab.id)}
            className={cn(
              'px-3.5 py-1.5 rounded-lg font-medium transition-all whitespace-nowrap text-xs',
              active === tab.id ? SELECTED : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/60'
            )}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div className="flex-1 flex flex-col min-h-0">
        {active === 'error-logs' && <ErrorLogsPage />}
        {active === 'change-logs' && <ChangeLogsPage />}
        {active === 'login-history' && <LoginHistoryPage />}
        {active !== 'error-logs' && active !== 'change-logs' && active !== 'login-history' && <ApiRequestsPage />}
      </div>
    </div>
  );
};

import type React from 'react';
import { useActiveProjectScope } from '@/core/production/useActiveProjectScope';
import { DirectoryListPage } from '@/modules/directory/DirectoryListPage';
import { useFarmListConfig } from '../farm';

const FarmList: React.FC<{ projectId: string }> = ({ projectId }) => <DirectoryListPage config={useFarmListConfig({ projectId })} />;

/** `/farm` (`render.view`): the render farm of the project chosen in the toolbar, and of that project only. */
export const FarmPage: React.FC = () => {
  const scope = useActiveProjectScope();
  if (!scope)
    return (
      <div className="w-full space-y-4 p-4 sm:p-6">
        <h1 className="text-xl font-bold tracking-tight text-white">Render farm</h1>
        <p className="text-sm text-slate-400">Choose a project in the toolbar.</p>
      </div>
    );
  return <FarmList projectId={scope.projectId} />;
};

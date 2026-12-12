import type React from 'react';
import { useActiveProjectScope } from '@/core/production/useActiveProjectScope';
import { DirectoryFormPage } from '@/modules/directory/DirectoryFormPage';
import { DirectoryListPage } from '@/modules/directory/DirectoryListPage';
import { shotsFormConfig, useShotsListConfig } from '@/modules/production/work/shots';
import { GradeExport } from '../components/GradeExport';
import { GradeImport } from '../components/GradeImport';
import { ShotBulkAdd } from '../components/ShotBulkAdd';

/**
 * Shots of the project chosen in the toolbar's project switcher. Bulk add, Import grades (RP-20) and Export grades
 * (RP-27) open on that project.
 */
export const ShotsPage: React.FC = () => {
  const scope = useActiveProjectScope();
  const config = useShotsListConfig(scope);
  const projectId = scope?.projectId;
  return (
    <DirectoryListPage
      config={{
        ...config,
        headerExtra: () => (
          <>
            <ShotBulkAdd projectId={projectId} />
            <GradeImport projectId={projectId} />
            <GradeExport projectId={projectId} />
          </>
        ),
      }}
    />
  );
};

export const ShotFormPage: React.FC = () => <DirectoryFormPage config={shotsFormConfig} />;

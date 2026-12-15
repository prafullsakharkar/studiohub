import type React from 'react';
import { BackgroundJobsPage } from './BackgroundJobsPage';

/**
 * `/jobs`: the background jobs. It had a Tracks tab for usage events, but nothing in the app sends one, so the tab
 * only ever showed an empty list and was removed (2026-12-15).
 */
export const JobsWorkspacePage: React.FC = () => (
  <div className="flex-1 flex flex-col min-h-0">
    <BackgroundJobsPage />
  </div>
);

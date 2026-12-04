// Public boundary for the platform module.
// External code imports from '@/modules/platform', never deep paths.
export { ApiHealthPage } from './pages/ApiHealthPage';
export { platformRoutes } from './routes/platformRoutes';
export { useVersionInfo } from './health/useVersionInfo';
export { releaseLabel } from './health/releaseLabel';
export { useSystemStatus } from './health/useSystemStatus';
export { networkStatus } from './health/networkStatus';
export type { NetworkTone } from './health/networkStatus';

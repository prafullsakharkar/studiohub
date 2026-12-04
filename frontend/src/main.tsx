import './core/validation/zodConfig';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './index.css';
import { getApiConfig } from './api/client/config';
import { logger } from './core/logging/logger';

async function bootstrap() {
  try {
    const config = getApiConfig();
    logger.info(
      'Bootstrap',
      `StudioHub initialized (Base URL: "${config.baseUrl || '/'}")`
    );
  } catch (err) {
    logger.error('Bootstrap', 'Error during bootstrap initialization', err);
  }

  // App is imported here, after zodConfig has run. A static import would not wait: the build puts it in other chunks,
  // which the browser evaluates before this file's own code, so their schemas would be built (and Zod would probe
  // `new Function`, a CSP violation) before jitless is set.
  const { default: App } = await import('./App');

  const rootElement = document.getElementById('root');
  if (rootElement) {
    createRoot(rootElement).render(
      <StrictMode>
        <App />
      </StrictMode>
    );
  }
}

bootstrap();

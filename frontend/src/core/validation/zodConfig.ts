import { z } from 'zod';

/**
 * Zod 4 compiles fast object parsers with `new Function` after probing whether the page allows it. The probe alone is a
 * Content-Security-Policy violation on every page under the policy nginx sends (`script-src 'self'`, no 'unsafe-eval':
 * infrastructure/docker/nginx/default.conf). jitless keeps Zod on its interpreted parsers, which give the same results,
 * and skips the probe. Imported first in main.tsx so it is set before any schema parses.
 */
z.config({ jitless: true });

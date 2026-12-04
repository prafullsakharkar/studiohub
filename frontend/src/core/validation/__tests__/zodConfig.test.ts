/**
 * Zod runs jitless: it never probes `new Function`, which the page's Content-Security-Policy (script-src 'self', no
 * 'unsafe-eval') reports as a violation on every page. main.tsx imports the setting before anything else.
 */
import fs from 'node:fs';
import path from 'node:path';
import { describe, expect, it } from 'vitest';
import { z } from 'zod';
import '../zodConfig';

describe('zodConfig', () => {
  it('sets jitless', () => {
    expect(z.config().jitless).toBe(true);
  });

  it('parses objects the same way without the compiled parser', () => {
    const schema = z.object({ code: z.string().min(1), count: z.number().int() });
    expect(schema.parse({ code: 'A', count: 2, extra: true })).toEqual({ code: 'A', count: 2 });
    expect(schema.safeParse({ code: '', count: 1.5 }).success).toBe(false);
  });

  it('is the first import of main.tsx, and App is imported only after it has run', () => {
    const main = fs.readFileSync(path.resolve(process.cwd(), 'src/main.tsx'), 'utf8');
    expect(main.split('\n')[0]).toBe("import './core/validation/zodConfig';");
    // A static `import App` is evaluated (in its own chunks) before main.tsx's code, so before the setting.
    expect(main).not.toMatch(/^import\s+App\b/m);
    expect(main).toMatch(/await import\('\.\/App'\)/);
  });
});

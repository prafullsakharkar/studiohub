import { describe, expect, it } from 'vitest';
import { loadSample } from '@/test/samples';
import { RENDER_FARM_SETTINGS_KEYS } from '../farmSettingsRowKeys';

// CR-111: the render farm settings, captured from the backend (docs/sync/tools/test_capture_render_farm.py).
type Captured = { status: number; body: any };
const flow = loadSample<Record<string, Captured>>('rendering/_render_farm_settings_flow.json');
const keys = (o: object) => Object.keys(o).sort();
const SETTINGS = ['settings_initial', 'settings_save', 'settings_enable', 'settings_after_sync', 'settings_password_cleared'];

describe('render farm settings type matches the captured responses', () => {
  it.each(SETTINGS)('%s has exactly the typed fields', (name) => {
    expect(flow[name].status).toBe(200);
    expect(keys(flow[name].body)).toEqual(keys(RENDER_FARM_SETTINGS_KEYS));
  });
});

describe('the rules the screen relies on', () => {
  it('never returns the password, only whether one is saved', () => {
    expect(flow.settings_save.body.password).toBeUndefined();
    expect(flow.settings_save.body.has_password).toBe(true);
    expect(flow.settings_password_cleared.body.has_password).toBe(false);
  });

  it('upper-cases the project codes and drops repeats', () => {
    expect(flow.settings_save.request.body.projects).toEqual(['gro', ' GRO ']);
    expect(flow.settings_save.body.projects).toEqual(['GRO']);
  });

  it('names the field of a refused save', () => {
    expect(flow.settings_http_name_400.status).toBe(400);
    expect(flow.settings_http_name_400.body.base_url[0]).toMatch(/private IP address/);
    expect(flow.settings_bad_project_400.body.projects[0]).toMatch(/not a project code/);
    expect(flow.settings_enable_untested_400.body.enabled[0]).toMatch(/successful connection test first/);
    expect(flow.settings_no_projects_while_on_400.body.projects[0]).toMatch(/at least one farm project/);
  });

  it('answers a test with 200 either way, a reason only when Muster was asked', () => {
    expect(flow.test_before_saving).toMatchObject({ status: 200, body: { ok: false } });
    expect(flow.test_before_saving.body.reason).toBeUndefined();
    expect(flow.test_refused.body).toMatchObject({ ok: false, reason: 'sign_in_refused' });
    expect(flow.test_passed.body).toMatchObject({ ok: true, detail: 'Signed in and read the queue.' });
  });

  it('records the sync: when it ran and no error', () => {
    expect(flow.settings_after_sync.body.last_synced_at).toEqual(expect.any(String));
    expect(flow.settings_after_sync.body.last_sync_error).toBe('');
  });

  it('is refused to an artist', () => {
    expect(flow.settings_artist_403.status).toBe(403);
  });
});

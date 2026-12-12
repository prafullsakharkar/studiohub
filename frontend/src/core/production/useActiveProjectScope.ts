import { useProductionStore } from './useProductionStore';

/**
 * The project chosen in the toolbar's project switcher, or `null` before one is chosen (the switcher picks the first
 * project the caller may open as soon as the projects load).
 *
 * Every production page and list reads its project from here and nowhere else: no page has a project picker or a
 * Project filter of its own. Switching the project in the toolbar is how a page shows another project.
 */
export function useToolbarProject(): string | null {
  return useProductionStore((s) => s.activeProjectId) || null;
}

/**
 * The toolbar's project as a list scope (`{ projectId }`), or `undefined` with none chosen. The sidebar's lists pass it
 * to their config, so they show that project only, without a Project filter or column, and follow the switcher.
 */
export function useActiveProjectScope(): { projectId: string } | undefined {
  const projectId = useToolbarProject();
  return projectId ? { projectId } : undefined;
}

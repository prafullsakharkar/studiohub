"""Rendering permissions (docs/sync CR-111, Q-111-5)."""


class RenderPermissions:
    # The project's farm: every linked job of the tasks the caller can open. Platform-admin, org-admin,
    # production-admin, vfx-supervisor and lead-artist hold it; without it a person sees their own renders only.
    VIEW = "render.view"
    # The connection settings and the jobs that belong to no project (platform-admin, with the full catalog).
    FARM_MANAGE = "render.farm.manage"

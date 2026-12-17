"""
CR-100 (D-72): the creator of each existing project becomes a member of it, as creating one now does.

Only a creator with no membership row at all there: one who was removed, or whose membership is
suspended or ended, stays as they are. Inactive and deleted accounts are left out. Data only.
"""

from django.db import migrations


def add_creators(apps, schema_editor):
    Project = apps.get_model("production", "Project")
    ProjectMembership = apps.get_model("production", "ProjectMembership")
    Role = apps.get_model("identity", "Role")

    members = set(ProjectMembership._base_manager.values_list("project_id", "user_id"))
    created = Project._base_manager.filter(
        created_by__is_active=True, created_by__is_deleted=False
    ).values_list("id", "created_by_id")
    role = Role._base_manager.filter(code="production-admin", is_deleted=False).first()
    ProjectMembership._base_manager.bulk_create(
        ProjectMembership(
            project_id=project_id,
            user_id=user_id,
            role="Production Admin",
            roles=["Production Admin"],
            role_ref=role,
            scope="PROJECT",
            status="active",
        )
        for project_id, user_id in created
        if (project_id, user_id) not in members
    )


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0007_cr98_fill_last_seen"),
        ("production", "0027_cr94_review_routing"),
    ]

    operations = [migrations.RunPython(add_creators, migrations.RunPython.noop)]

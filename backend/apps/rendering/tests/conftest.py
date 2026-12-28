"""Shared builders for the rendering tests (docs/sync CR-111)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from apps.production.models import Project
from apps.production.tests.factories import (
    ProjectFactory,
    SequenceFactory,
    ShotFactory,
    TaskFactory,
)
from apps.publishing.tests.helpers import storage_root

WORK_PATTERN = "{project}/{sequence}/{shot}/{department}"
RENDER_PATTERN = "{sequence}/{shot}/{department}"
SEEN = datetime(2026, 12, 28, 9, 0, tzinfo=UTC)
LATER = datetime(2026, 12, 28, 9, 1, tzinfo=UTC)


@pytest.fixture
def root():
    return storage_root(
        "PROJECTS",
        linux_path="/mnt/projects",
        windows_path="P:\\projects",
        mac_path="/Volumes/projects",
    )


@pytest.fixture
def project(root):
    project = ProjectFactory.create(code="RND1")
    Project.objects.filter(pk=project.pk).update(
        work_root="PROJECTS",
        work_folder=WORK_PATTERN,
        review_source_root="PROJECTS",
        review_source_folder="RND1/review",
        render_folder=RENDER_PATTERN,
    )
    project.refresh_from_db()
    return project


@pytest.fixture
def shot(project):
    sequence = SequenceFactory.create(project=project, code="SQ010", name="Opening")
    return ShotFactory.create(project=project, code="SH0100", sequence=sequence)


@pytest.fixture
def lighting(project, shot):
    return TaskFactory.create(
        project=project,
        code="SH0100_LGT",
        shot=shot,
        entity_type="Shot",
        entity_id=str(shot.pk),
        department="Lighting",
    )

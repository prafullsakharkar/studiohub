"""
`manage.py bootstrap` and `manage.py reset_database`, and the fresh initial migrations they rely on.

The wipe command never touches a database here: its guards are checked, and the part that runs SQL
is replaced. The migrations are the ones in the repository, built from nothing in the test database.
"""

from __future__ import annotations

from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from apps.core.management.commands import bootstrap, reset_database

pytestmark = pytest.mark.django_db

ADMIN = "boss@example.com"
STRONG = "Correct-Horse-Battery-9!"


def run(*args: str) -> str:
    out = StringIO()
    call_command("bootstrap", "--no-migrate", *args, stdout=out, stderr=StringIO())
    return out.getvalue()


def admin_user():
    from django.contrib.auth import get_user_model

    return get_user_model().all_objects.get(email=ADMIN)


@pytest.fixture
def env(monkeypatch):
    """A development environment with the admin's email and password supplied."""
    monkeypatch.setenv("DJANGO_ENV", "testing")
    monkeypatch.setenv("INITIAL_ADMIN_EMAIL", ADMIN)
    monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", STRONG)
    return monkeypatch


@pytest.mark.usefixtures("seeded_platform_class")
class TestBootstrap:
    def test_it_creates_a_working_superuser_with_the_admin_role(self, env):
        output = run()

        user = admin_user()
        assert user.is_superuser and user.is_staff and user.is_active
        assert user.check_password(STRONG)
        assert user.profile.must_change_password is True
        from apps.identity.models import UserRole

        assert list(UserRole.objects.filter(user=user).values_list("role__code", flat=True)) == [
            "platform-admin"
        ]
        assert "created" in output

    def test_the_password_is_never_printed(self, env):
        output = run()

        assert STRONG not in output
        assert bootstrap.DEV_ADMIN_PASSWORD not in output

    def test_running_again_keeps_the_account_and_its_password(self, env):
        run()
        user = admin_user()
        user.set_password("Changed-By-The-Admin-7!")
        user.save()
        profile = user.profile
        profile.must_change_password = False
        profile.save()

        output = run()

        again = admin_user()
        assert again.pk == user.pk and again.check_password("Changed-By-The-Admin-7!")
        assert again.profile.must_change_password is False
        assert "already exists" in output
        assert "Password:" not in output

    def test_reset_password_sets_it_again_and_forces_a_change(self, env):
        run()
        user = admin_user()
        user.set_password("Changed-By-The-Admin-7!")
        user.save()

        run("--reset-password")

        again = admin_user()
        assert again.check_password(STRONG)
        assert again.profile.must_change_password is True

    def test_a_demoted_admin_gets_the_flags_back(self, env):
        run()
        user = admin_user()
        user.is_superuser = user.is_staff = False
        user.is_active = False
        user.save()

        run()

        again = admin_user()
        assert again.is_superuser and again.is_staff and again.is_active

    def test_it_still_works_when_the_shared_cache_is_down(self, env, monkeypatch):
        from django.core.cache.backends.locmem import LocMemCache

        real_get = LocMemCache.get

        def get(self, key, *args, **kwargs):
            if key == "bootstrap-ping" and self._name != "bootstrap":
                raise ConnectionError("redis is not reachable")
            return real_get(self, key, *args, **kwargs)

        monkeypatch.setattr(LocMemCache, "get", get)

        output = run()

        assert admin_user().check_password(STRONG)
        assert "not reachable" in output

    def test_development_defaults_are_used_only_where_allowed(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "testing")
        monkeypatch.delenv("INITIAL_ADMIN_EMAIL", raising=False)
        monkeypatch.delenv("INITIAL_ADMIN_PASSWORD", raising=False)

        output = run()

        from django.contrib.auth import get_user_model

        user = get_user_model().objects.get(email=bootstrap.DEV_ADMIN_EMAIL)
        assert user.check_password(bootstrap.DEV_ADMIN_PASSWORD)
        assert "development default" in output and bootstrap.DEV_ADMIN_PASSWORD not in output


def catalog_counts() -> dict[str, int]:
    from apps.masterdata.models import (
        MasterAssetType,
        MasterFileType,
        MasterReviewType,
        MasterShotType,
        MasterTaskType,
        Software,
        SoftwareVersion,
    )

    models = (
        Software,
        SoftwareVersion,
        MasterTaskType,
        MasterAssetType,
        MasterShotType,
        MasterReviewType,
        MasterFileType,
    )
    return {model.__name__: model.all_objects.count() for model in models}


@pytest.mark.usefixtures("seeded_platform_class", "env")
class TestBootstrapCatalog:
    """A new setup gets seed_catalog's starter set, as it gets departments; a catalog in use is left alone."""

    def test_a_new_setup_gets_the_starter_catalog(self) -> None:
        from apps.masterdata.management.commands import seed_catalog as data

        assert not any(catalog_counts().values())

        output = run()

        after = catalog_counts()
        assert after["Software"] == len(data.SOFTWARE)
        assert after["SoftwareVersion"] == len(data.SOFTWARE_VERSIONS)
        assert after["MasterTaskType"] == len(data.TASK_TYPES)
        assert after["MasterAssetType"] == len(data.ASSET_TYPES)
        assert after["MasterShotType"] == len(data.SHOT_TYPES)
        assert after["MasterReviewType"] == len(data.REVIEW_TYPES)
        assert after["MasterFileType"] == len(data.FILE_TYPES)
        assert "seeding the starter set" in output

    def test_running_again_adds_nothing_and_brings_no_deleted_row_back(self) -> None:
        from apps.masterdata.models import MasterAssetType

        _ = run()
        _ = MasterAssetType.objects.get(code="hdri").delete()  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
        seeded = catalog_counts()

        output = run()

        assert catalog_counts() == seeded
        assert not MasterAssetType.objects.filter(code="hdri").exists()
        assert "already has entries" in output

    def test_a_catalog_the_studio_keeps_is_not_added_to(self) -> None:
        from apps.masterdata.services.catalog import MasterAssetTypeService

        _ = MasterAssetTypeService.create(  # pyright: ignore[reportUnknownMemberType]
            actor=None, system=True, data={"code": "creature", "name": "Creature"}
        )

        _ = run()

        assert catalog_counts() == {**dict.fromkeys(catalog_counts(), 0), "MasterAssetType": 1}

    def test_a_deleted_entry_still_counts_as_a_catalog_in_use(self) -> None:
        from apps.masterdata.services.catalog import MasterAssetTypeService

        row = MasterAssetTypeService.create(  # pyright: ignore[reportUnknownMemberType]
            actor=None, system=True, data={"code": "creature", "name": "Creature"}
        )
        _ = row.delete()  # pyright: ignore[reportUnknownMemberType]

        _ = run()

        assert catalog_counts()["Software"] == 0

    def test_no_catalog_leaves_a_new_setup_empty(self) -> None:
        output = run("--no-catalog")

        assert not any(catalog_counts().values())
        assert "--no-catalog" in output


class TestBootstrapRefusals:
    @pytest.mark.parametrize("environment", ["production", "docker", "ci", "staging"])
    def test_no_password_outside_development_is_an_error_and_changes_nothing(
        self, monkeypatch, environment
    ):
        monkeypatch.setenv("DJANGO_ENV", environment)
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", ADMIN)
        monkeypatch.delenv("INITIAL_ADMIN_PASSWORD", raising=False)

        with pytest.raises(CommandError, match="INITIAL_ADMIN_PASSWORD is required"):
            run()

        from django.contrib.auth import get_user_model

        assert not get_user_model().all_objects.exists()

    def test_no_email_outside_development_is_an_error(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "production")
        monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", STRONG)
        monkeypatch.delenv("INITIAL_ADMIN_EMAIL", raising=False)

        with pytest.raises(CommandError, match="INITIAL_ADMIN_EMAIL is required"):
            run()

    @pytest.mark.parametrize("weak", ["short1!", "password123", "12345678901234"])
    def test_a_weak_supplied_password_is_refused(self, monkeypatch, weak):
        monkeypatch.setenv("DJANGO_ENV", "production")
        monkeypatch.setenv("INITIAL_ADMIN_EMAIL", ADMIN)
        monkeypatch.setenv("INITIAL_ADMIN_PASSWORD", weak)

        with pytest.raises(CommandError, match="not acceptable") as caught:
            run()

        assert weak not in str(caught.value)


class TestResetDatabase:
    @pytest.fixture(autouse=True)
    def _no_sql(self, monkeypatch):
        """Replace the part that drops tables; the guards in front of it are what is tested."""
        self.wiped: list[str] = []

        def fake(_self, name):
            self.wiped.append(name)
            return 5, []

        monkeypatch.setattr(reset_database.Command, "_wipe", fake)

    def wipe(self, *args: str) -> str:
        out = StringIO()
        call_command("reset_database", *args, stdout=out, stderr=StringIO())
        return out.getvalue()

    def test_it_needs_the_name_repeated_and_changes_nothing_without_it(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "testing")

        with pytest.raises(CommandError, match="Nothing was changed"):
            self.wipe("--name", "some_db")
        with pytest.raises(CommandError, match="Nothing was changed"):
            self.wipe("--name", "some_db", "--yes-wipe", "another_db")
        with pytest.raises(CommandError, match="Nothing was changed"):
            self.wipe()

        assert self.wiped == []

    def test_the_message_names_the_database_it_would_wipe(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "testing")

        with pytest.raises(CommandError) as caught:
            self.wipe("--name", "some_db")

        assert "/some_db as " in str(caught.value) and "--yes-wipe some_db" in str(caught.value)

    @pytest.mark.parametrize("environment", ["production", "staging", "anything-else"])
    def test_it_refuses_outside_development_even_when_confirmed(self, monkeypatch, environment):
        monkeypatch.setenv("DJANGO_ENV", environment)

        with pytest.raises(CommandError, match="Refusing to run"):
            self.wipe("--name", "some_db", "--yes-wipe", "some_db")

        assert self.wiped == []

    def test_confirmed_in_development_it_wipes_the_named_database_only(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "testing")

        output = self.wipe("--name", "some_db", "--yes-wipe", "some_db")

        assert self.wiped == ["some_db"]
        assert "5 tables removed" in output

    def test_tables_it_cannot_drop_are_reported_not_hidden(self, monkeypatch):
        monkeypatch.setenv("DJANGO_ENV", "testing")
        monkeypatch.setattr(
            reset_database.Command, "_wipe", lambda _self, _name: (3, ["theirs_a", "theirs_b"])
        )

        with pytest.raises(CommandError, match="2 tables are still there.*theirs_a"):
            self.wipe("--name", "some_db", "--yes-wipe", "some_db")


class TestFreshInitialMigrations:
    """The repository's migrations, applied from nothing, leave what a new project needs."""

    def test_the_models_and_the_migrations_agree(self):
        call_command("makemigrations", check=True, dry_run=True, verbosity=0)

    def test_there_is_one_initial_migration_chain_per_app(self):
        from django.db.migrations.loader import MigrationLoader

        loader = MigrationLoader(connection)
        for app in (
            "audit",
            "core",
            "deliveries",
            "identity",
            "masterdata",
            "notifications",
            "production",
            "rendering",
        ):
            names = sorted(name for label, name in loader.disk_migrations if label == app)
            assert names and names[0] == "0001_initial", (app, names)
            # 0002 only where apps depend on each other; audit's 0003 adds project scope and the
            # append-only triggers to tables that already exist in deployed databases (TM-011), and its
            # 0004 the Celery task job type (CR-97, choices only);
            # deliveries' 0003 changes a QC item foreign key to SET_NULL on tables that deployed
            # databases already hold, so it cannot be folded into 0001 (CR-21); identity's 0003 adds
            # directory sign-in (ADR-0039, CR-40) to a users table deployed databases already hold,
            # and its 0004 the TLS options of that configuration row (CR-41), and its 0005 frees the codes of
            # roles and groups deleted before deleting released them (CR-59), and its 0006 the switch that
            # links an existing account at directory sign-in (CR-61), and its 0007 fills when people were last
            # seen from their sessions (CR-98, data only); production's 0003 adds the
            # version of a review comment and annotation, and its 0004 drops six JSON copies from the
            # versions table (review-pipeline RP-1, C-RP-05 and WP 1.6), both on tables deployed
            # databases already hold; its 0005 adds note replies, links and a task to the notes table,
            # and its 0006 back-fills those links from the notes already there (RP-2, WP 2.1, WP 2.6);
            # its 0007 adds the approval roll-up switch to the projects table (RP-3, WP 3.1); its 0008
            # adds review media (RP-5, WP 5.1) and its 0009 note mentions (RP-6, WP 6.3); its 0010
            # image sequences on review media and the burn-in switch on projects (RP-12, WP 12.1); its
            # 0011 a remake's link and burn-in date on review media (RP-14, WP 14.1); its 0012 the
            # review view and look on projects and an upload's colour space on review media (RP-15,
            # WP 15.2); its 0013 how long a sequence's frames are kept and what a copy was kept as it
            # is against (RP-16, WP 16.1 and 16.4); its 0014 the published file a copy is read from
            # (RP-17, WP 17.2); its 0015 a project's review folder on studio storage (RP-18,
            # WP 18.1); its 0016 the per-shot grades and their project switch (RP-20, WP 20.1); its
            # 0017 who may download review copies, on the projects table (RP-23, WP 23.1); its 0018
            # the slate before downloaded copies and its line, on the projects table (RP-25, WP 25.1);
            # its 0019 resolves each project's client and adds the vendors its tasks and members name
            # (CR-60), data on tables deployed databases already hold; its 0020 the archive batch of
            # eleven tables deployed databases already hold (CR-68); its 0021 a project's default reviewers
            # (CR-75), a new table; its 0022 the task a split part came from, on the tasks table, linking
            # the parts already split by their codes (CR-78); its 0023 a project's work folder, two blank columns
            # (CR-82); its 0024 a project's render folder, one blank column (CR-84); its 0025 who passed a
            # version on for approval and when, two blank columns on the versions table (CR-86); its 0026 a Dailies
            # session's held decisions, a new table (CR-90); its 0027 a project's CG supervisor, a blank
            # column, and a default reviewer's department, a blank column with its constraints (CR-94);
            # its 0028 the creators who were not members of their own projects, data only (CR-100).
            # notifications' 0002 adds the review kinds and preferences (RP-11), its 0003 the delivery,
            # publishing and milestone kinds (RP-13, WP 13.3), on a table deployed databases already hold;
            # its 0004 the kind for a task's reviewer (RP-19, WP 19.1); its 0005 the daily summary's two columns
            # on the preferences table (CR-85); its 0006 the kind for checked work passed on (CR-86); its 0007 the
            # time approved and Dailies notes kinds (CR-88, CR-90); its 0008 the kind for a submit with no
            # reviewer (CR-94). core's 0003 adds the record a
            # file belongs to, on an attachments table deployed databases already hold (CR-52).
            # masterdata's 0003 a person's employee code, a blank column with its constraint (CR-105).
            # identity's 0008 marks a name set in StudioHub, one boolean column with its default (CR-109).
            limit = {
                "audit": 4,
                "core": 3,
                "deliveries": 3,
                "identity": 8,
                "masterdata": 3,
                "notifications": 8,
                "production": 28,
            }.get(app, 2)
            assert len(names) <= limit, (app, names)

    @pytest.mark.skipif(connection.vendor != "postgresql", reason="the extension is PostgreSQL's")
    def test_btree_gist_is_installed_for_the_exclusion_constraints(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 FROM pg_extension WHERE extname = 'btree_gist'")
            assert cursor.fetchone() is not None

    def test_the_default_work_calendar_seed_creates_it_once(self):
        """
        The migration seeds the calendar, but any ``transaction=True`` test empties the table for
        the rest of a reused test database, so this runs the migration's own function instead.
        """
        from importlib import import_module

        from django.apps import apps as django_apps

        from apps.scheduling.models import WorkCalendar

        seed = import_module("apps.scheduling.migrations.0001_initial").create_default_calendar
        WorkCalendar.all_objects.all().delete()

        seed(django_apps, None)
        seed(django_apps, None)

        calendar = WorkCalendar.objects.get(is_default=True)
        assert calendar.code == "STUDIO" and calendar.working_weekdays == [1, 2, 3, 4, 5]
        assert calendar.hours_per_day == 8 and calendar.time_zone == "UTC"
        assert WorkCalendar.objects.count() == 1

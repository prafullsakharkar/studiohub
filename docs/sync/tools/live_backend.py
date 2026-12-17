"""
Hosts a REAL Django server for frontend end-to-end checks (docs/sync, Phase 1).

pytest-django's `live_server` runs the application on a random local port against the pytest
test database (a separate, throwaway database; this module asserts the name is test-prefixed).
`transaction=True` means pytest-django flushes that test database's tables when the run ends,
exactly as it does for any transactional test.

It seeds (each exercises a different backend rule):
  admin    superuser, MFA not enrolled  -> restricted session (only me/logout/MFA setup work)
  enroll   superuser, MFA not enrolled  -> used up by the enrollment end-to-end test
  manager  superuser, MFA enrolled      -> signs in with a TOTP code and uses the app
  artist   seeded `artist` role         -> ordinary user
  mfa      ordinary user, MFA enrolled  -> MFA login (TOTP + recovery codes)
  pwdue    ordinary user owing a password change
  bootstrap superuser owing a password change AND MFA enrollment (the account `manage.py bootstrap` creates)
  delegate ordinary user holding `live-delegate` and `live-viewer` (Phase 2: RBAC admin without being a superuser)
  selfmfa  ordinary user without MFA (Phase 2: voluntary enrollment from My account)
  lead     holds the seeded `lead-artist` role, no MFA (Phase 6: approves time and shots)
  supervisor holds the seeded `vfx-supervisor` role, no MFA (Phase 7: decides reviews)
  studioadmin holds the seeded `platform-admin` role and is not a superuser, no MFA (CR-100: an administrator by role)
  audit    a queued and a failed background job and an open error log (Phase 4)
  roles    `live-escalation` (grants project.delete, held by nobody), `live-viewer` (grants shot.view) and `live-delegate` (grants identity.role.update/view + identity.user.view)

With SYNC_LIVE_MEDIA=1 (review-pipeline RP-10, WP 10.6) review movies work too: REVIEW_MEDIA_ENABLED is on, files go to
a temporary MEDIA_ROOT, and instead of a Celery worker a thread here processes each queued row by calling the worker's
own function (ReviewMediaService.process) with the host's ffmpeg. live.json then names a two-second test movie
and a folder of eight EXR frames ("media": {"movie": path, "sequence": folder}; RP-12), and the same frames and movie on a
studio storage root the worker reads ("studio": {"root": "LIVE", "sequence": pattern, "movie": path}; RP-17). The harness only: nothing else runs review media without a worker.
Writes the connection details to $SYNC_LIVE_INFO, then keeps serving
until $SYNC_LIVE_STOP exists (or 20 minutes pass; $SYNC_LIVE_MINUTES changes that).

    cd backend
    SYNC_LIVE_INFO=/path/live.json SYNC_LIVE_STOP=/path/stop \
      uv run pytest -c pyproject.toml --rootdir . -p no:cacheprovider --no-cov -q -s \
      ../docs/sync/tools/live_backend.py
"""

from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

INFO = Path(os.environ["SYNC_LIVE_INFO"])
STOP = Path(os.environ["SYNC_LIVE_STOP"])
PASSWORDS = {
    "admin": "Live-Admin-Pass!9",
    "enroll": "Live-Enroll-Pass!9",
    "manager": "Live-Manager-Pass!9",
    "artist": "Live-Artist-Pass!9",
    "mfa": "Live-Mfa-Pass!9",
    "pwdue": "Live-Pwdue-Pass!9",
    "bootstrap": "Live-Bootstrap-Pass!9",
    "delegate": "Live-Delegate-Pass!9",
    "selfmfa": "Live-Selfmfa-Pass!9",
    "lead": "Live-Lead-Pass!9",
    "supervisor": "Live-Supervisor-Pass!9",
    "producer": "Live-Producer-Pass!9",
    "studioadmin": "Live-Studioadmin-Pass!9",
}


def _media_worker(settings, monkeypatch, tmp_path) -> dict:
    """SYNC_LIVE_MEDIA=1: review media on, and a thread in place of the media worker. Returns what live.json shows."""
    from django.db import connection as thread_connection

    from apps.production.services import review_media as service_module
    from apps.production.services.review_media import ReviewMediaService

    settings.MEDIA_ROOT = str(tmp_path / "media")
    settings.MEDIA_ACCEL_PREFIX = ""
    settings.REVIEW_MEDIA_ENABLED = True
    # RP-14: burn-ins need a font; the worker image's Debian path is not on every host
    fonts = (
        os.environ.get("REVIEW_MEDIA_BURN_IN_FONT", ""),
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    )
    settings.REVIEW_MEDIA_BURN_IN_FONT = next((f for f in fonts if f and Path(f).is_file()), fonts[1])
    jobs: queue.Queue[str] = queue.Queue()
    # The upload's on_commit hook hands the row to the thread instead of Celery.
    monkeypatch.setattr(service_module, "enqueue", lambda media_id: jobs.put(str(media_id)))

    def work() -> None:
        while True:
            media_id = jobs.get()
            try:
                ReviewMediaService.process(media_id)
            except Exception as exc:  # the worker logs and marks the row; the harness keeps serving
                print(f"LIVE_MEDIA_ERROR {media_id}: {exc!r}", flush=True)
            finally:
                thread_connection.close()

    threading.Thread(target=work, name="live-media-worker", daemon=True).start()
    movie = tmp_path / "live_movie.mov"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24", "-frames:v", "48",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(movie)],
        check=True,
    )  # fmt: skip
    # RP-12 (WP 12.7): eight EXR frames, 1001 to 1008, for a sequence upload (needs ffmpeg's EXR encoder).
    frames = tmp_path / "live_sequence"
    frames.mkdir()
    subprocess.run(
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24", "-frames:v", "8",
         "-pix_fmt", "gbrpf32le", "-start_number", "1001", str(frames / "live_comp.%04d.exr")],
        check=True,
    )  # fmt: skip
    # RP-17 (WP 17.7): a studio storage root the worker reads (code LIVE), holding the same frames and movie where a
    # pipeline would have published them; the live test registers them as published files and copies from there.
    studio = tmp_path / "studio"
    published = studio / "shots/live/comp/v001"
    published.mkdir(parents=True)
    for frame in sorted(frames.iterdir()):
        shutil.copyfile(frame, published / frame.name)
    shutil.copyfile(movie, published / "live_comp.mov")
    settings.PUBLISHING_STORAGE_MOUNTS = {"LIVE": str(studio)}
    return {
        "movie": str(movie),
        "sequence": str(frames),
        "studio": {
            "root": "LIVE",
            "sequence": "shots/live/comp/v001/live_comp.%04d.exr",
            "movie": "shots/live/comp/v001/live_comp.mov",
        },
    }


@pytest.mark.django_db(transaction=True)
def test_serve(live_server, django_user_model, settings, monkeypatch, tmp_path):
    from django.core.management import call_command
    from django.db import connection

    assert connection.settings_dict["NAME"].startswith("test_"), "refusing: not a test database"
    media = _media_worker(settings, monkeypatch, tmp_path) if os.environ.get("SYNC_LIVE_MEDIA") == "1" else None

    call_command("init_platform", stdout=open(os.devnull, "w"), stderr=open(os.devnull, "w"))

    from apps.identity.models import Role, UserRole
    from apps.identity.tests.mfa_helpers import enable_mfa, pending_secret

    from apps.identity.models import Profile

    users = django_user_model.objects
    users.create_superuser(email="admin@example.test", password=PASSWORDS["admin"])
    users.create_superuser(email="enroll@example.test", password=PASSWORDS["enroll"])
    manager = users.create_superuser(email="manager@example.test", password=PASSWORDS["manager"])
    enable_mfa(manager)
    artist = users.create_user(email="artist@example.test", password=PASSWORDS["artist"])
    UserRole.objects.create(user=artist, role=Role.objects.get(code="artist"))
    mfa = users.create_user(email="mfa@example.test", password=PASSWORDS["mfa"])
    mfa.is_active = True
    mfa.save()
    recovery_codes = enable_mfa(mfa)
    pwdue = users.create_user(email="pwdue@example.test", password=PASSWORDS["pwdue"])
    pwdue.is_active = True
    pwdue.save()
    Profile.objects.update_or_create(user=pwdue, defaults={"must_change_password": True})
    bootstrap = users.create_superuser(email="bootstrap@example.test", password=PASSWORDS["bootstrap"])
    Profile.objects.update_or_create(user=bootstrap, defaults={"must_change_password": True})

    from apps.identity.models import Permission, RolePermission

    def make_role(code: str, name: str, permission_codes: list[str]) -> Role:
        role = Role.objects.create(name=name, code=code, scope="organization", priority=40)
        for permission_code in permission_codes:
            RolePermission.objects.create(role=role, permission=Permission.objects.get(code=permission_code), granted=True)
        return role

    make_role("live-viewer", "Live Viewer", ["shot.view"])
    make_role("live-escalation", "Live Escalation", ["project.delete"])
    delegate_role = make_role("live-delegate", "Live Delegate", ["identity.role.update", "identity.role.view", "identity.user.view"])
    delegate = users.create_user(email="delegate@example.test", password=PASSWORDS["delegate"])
    delegate.is_active = True
    delegate.save()
    UserRole.objects.create(user=delegate, role=delegate_role)
    UserRole.objects.create(user=delegate, role=Role.objects.get(code="live-viewer"))
    selfmfa = users.create_user(email="selfmfa@example.test", password=PASSWORDS["selfmfa"])
    selfmfa.is_active = True
    selfmfa.save()
    lead = users.create_user(email="lead@example.test", password=PASSWORDS["lead"])
    lead.is_active = True
    lead.save()
    UserRole.objects.create(user=lead, role=Role.objects.get(code="lead-artist"))
    supervisor = users.create_user(email="supervisor@example.test", password=PASSWORDS["supervisor"])
    supervisor.is_active = True
    supervisor.save()
    UserRole.objects.create(user=supervisor, role=Role.objects.get(code="vfx-supervisor"))

    producer = users.create_user(email="producer@example.test", password=PASSWORDS["producer"])
    producer.is_active = True
    producer.save()
    UserRole.objects.create(user=producer, role=Role.objects.get(code="production-admin"))

    studioadmin = users.create_user(email="studioadmin@example.test", password=PASSWORDS["studioadmin"])
    studioadmin.is_active = True
    studioadmin.save()
    UserRole.objects.create(user=studioadmin, role=Role.objects.get(code="platform-admin"))

    # Deliveries (Phase 8): a project the supervisor, producer, lead and artist belong to, and published
    # versions with registered files (the registry has no UI before Phase 9, so they are built here).
    from apps.deliveries.tests.helpers import _Request, storage_root
    from apps.production.models import ProjectMembership
    from apps.production.tests.factories import ProjectFactory, ShotFactory, VersionFactory
    from apps.publishing.services.files import PublishedFileService

    dlv_project = ProjectFactory.create(code="LIVEDLV", name="Live deliveries")
    for member in (supervisor, producer, lead, artist):
        ProjectMembership.objects.create(user=member, project=dlv_project, status="active", role="Artist")
    dlv_versions = []
    for n in range(1, 5):
        shot = ShotFactory.create(project=dlv_project, code=f"LSH{n:03d}", name=f"Live shot {n}")
        version = VersionFactory.create(project=dlv_project, code=f"LDV{n:03d}", status="Approved", is_published=True, shot=shot)
        PublishedFileService.register(
            actor=manager,
            request=_Request(manager),
            version_id=version.pk,
            data={"version_id": str(version.pk), "storage_root": storage_root().code, "relative_path": f"live/{version.code}/plate.exr", "size_bytes": 2048 * n, "sha256": f"{n:x}" * 64, "role": "main"},
        )
        dlv_versions.append({"id": str(version.pk), "code": version.code, "version_number": version.version_number})

    from apps.audit.models import BackgroundJob, ErrorLog

    BackgroundJob.objects.create(job_type="report", status=BackgroundJob.STATUS_QUEUED, job_id="live-job-queued")
    BackgroundJob.objects.create(job_type="report", status=BackgroundJob.STATUS_FAILED, job_id="live-job-failed")
    ErrorLog.objects.create(error_type="server", severity=ErrorLog.SEVERITY_ERROR, message="Live open error", user=manager)

    INFO.write_text(
        json.dumps(
            {
                "url": live_server.url,
                "users": {k: {"email": f"{k}@example.test", "password": v} for k, v in PASSWORDS.items()},
                "mfa": {"secret": pending_secret(mfa), "recovery_codes": list(recovery_codes)},
                "manager": {"secret": pending_secret(manager)},
                "dlv": {"project": str(dlv_project.pk), "versions": dlv_versions},
                "media": media,
            },
            indent=1,
        )
    )
    print(f"LIVE_READY {live_server.url}", flush=True)

    deadline = time.time() + float(os.environ.get("SYNC_LIVE_MINUTES", "20")) * 60
    while time.time() < deadline and not STOP.exists():
        time.sleep(0.5)

"""
CR-99: when Redis is down, a submit that was saved answers as saved, people already signed in keep
working, and the review copies left waiting are queued again by the sweep.
"""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.notifications.models import Notification
from apps.production.models import ReviewMedia, Version
from apps.production.services import review_media as media_module
from apps.production.services.review_media import ReviewMediaService
from apps.production.tests.factories import ProjectFactory, VersionFactory
from apps.production.tests.test_cr72_dailies import MOV, _role, _task

#: nothing listens there: the connection is refused at once
DEAD = "redis://127.0.0.1:1/0"
PASSWORD = "Correct-horse-battery-9!"


@pytest.fixture
def media_on(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.REVIEW_MEDIA_ENABLED = True
    cache.clear()


@pytest.fixture
def queue_down(monkeypatch):
    from core.celery import app

    real = app.send_task
    monkeypatch.setattr(
        app,
        "send_task",
        lambda *args, **kwargs: real(*args, **kwargs, connection=app.connection_for_write(DEAD)),
    )


def _signed_in(user):
    user.set_password(PASSWORD)
    user.is_email_verified = True
    user.save()
    answer = APIClient().post(
        reverse("api:v1:auth-compat:auth-login"),
        {"email": user.email, "password": PASSWORD},
        format="json",
    )
    client = APIClient(raise_request_exception=False)
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {answer.json()['tokens']['access']}")
    return client


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("cache_down", [False, True], ids=["queue-down", "redis-down"])
def test_a_submit_answers_as_saved(media_on, queue_down, settings, cache_down):
    project = ProjectFactory.create(code="OUTAGE")
    artist, coordinator = _role(project, "artist"), _role(project, "production-admin")
    project.coordinator = coordinator
    project.save(update_fields=["coordinator"])
    task = _task(project, "In Progress", assignee=artist, reviewer=None)
    client = _signed_in(artist)
    if cache_down:
        settings.CACHES = {
            "default": {
                "BACKEND": "django.core.cache.backends.redis.RedisCache",
                "LOCATION": DEAD,
            }
        }

    assert client.get(f"/api/v1/tasks/{task.pk}/").status_code == 200
    answer = client.post(
        f"/api/v1/tasks/{task.pk}/submit/",
        {"file": SimpleUploadedFile("shot.mov", MOV), "notes": "v1"},
        format="multipart",
    )

    assert answer.status_code == 202, answer.content
    assert answer.json()["review_media_job"]["status"] == "queued"
    assert Version.all_objects.count() == 1
    assert ReviewMedia.objects.get().status == "queued"
    task.refresh_from_db()
    assert task.status == "Pending Review"
    # what follows the commit still runs: nobody reviews this task, so the coordinator is told (CR-94)
    assert Notification.objects.filter(recipient=coordinator, kind="review_unrouted").exists()


@pytest.mark.django_db
class TestTheSweep:
    @pytest.fixture
    def sent(self, media_on, monkeypatch):
        calls: list[str] = []

        def enqueue(media_id):
            calls.append(str(media_id))
            return True

        monkeypatch.setattr(media_module, "enqueue", enqueue)
        return calls

    @staticmethod
    def _row(status="queued", minutes=11):
        then = timezone.now() - timedelta(minutes=minutes)
        return ReviewMedia.objects.create(
            version=(version := VersionFactory.create()),
            project=version.project,
            kind="video",
            status=status,
            source_path=f"review/{minutes}/source.mov",
            queued_at=then,
            started_at=then if status == "processing" else None,
        )

    def test_it_queues_a_waiting_copy_again_once_an_hour(self, sent):
        row = self._row()

        ReviewMediaService.sweep()
        ReviewMediaService.sweep()
        assert sent == [str(row.pk)]

        cache.clear()  # the hour is over
        ReviewMediaService.sweep()
        assert sent == [str(row.pk)] * 2
        row.refresh_from_db()
        assert row.status == "queued"

    def test_it_leaves_new_and_started_copies_alone(self, sent):
        self._row(minutes=9)
        self._row(status="processing")
        self._row(status="ready")
        self._row(status="failed")

        ReviewMediaService.sweep()

        assert sent == []

    def test_a_copy_waiting_a_day_fails_as_before(self, sent):
        row = self._row(minutes=24 * 60 + 1)

        assert ReviewMediaService.sweep() == 1

        row.refresh_from_db()
        assert (row.status, row.error_code) == ("failed", "timeout")
        assert sent == []

    def test_a_failed_send_is_tried_at_the_next_sweep(self, media_on, monkeypatch):
        row = self._row()
        answers = [False, True]
        calls: list[str] = []

        def enqueue(media_id):
            calls.append(str(media_id))
            return answers.pop(0)

        monkeypatch.setattr(media_module, "enqueue", enqueue)

        ReviewMediaService.sweep()
        ReviewMediaService.sweep()
        ReviewMediaService.sweep()

        assert calls == [str(row.pk)] * 2


def test_enqueue_says_whether_it_was_sent(queue_down, db, monkeypatch):
    from core.celery import app

    assert media_module.enqueue("00000000-0000-0000-0000-000000000000") is False

    monkeypatch.setattr(app, "send_task", lambda *args, **kwargs: None)
    assert media_module.enqueue("00000000-0000-0000-0000-000000000000") is True

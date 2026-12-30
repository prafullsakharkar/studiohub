"""
The Muster connection (docs/sync CR-111): one row, edited from Settings -> Render farm.

``password`` holds ciphertext only (``apps.rendering.services.secret``); it is write-only through the API and left
out of the change log (``audit_exclude_fields``).
"""

from __future__ import annotations

from django.conf import settings
from django.db import models


class MusterConfiguration(models.Model):
    SINGLETON_PK = 1

    # Off by default; turning it on needs a successful connection test (as the directory's does).
    enabled = models.BooleanField(default=False)

    # The Dispatcher's web server, such as https://muster.studio.lan:9891. Muster's sign-in sends the password in the
    # address, so plain HTTP is accepted only for a private IP address on the studio network.
    base_url = models.CharField(max_length=512, blank=True, default="")

    # PEM of the certificate (or its CA) the web server presents, when it is not one the system trusts.
    ca_certificate = models.TextField(blank=True, default="")

    username = models.CharField(max_length=150, blank=True, default="")

    password = models.TextField(blank=True, default="")

    timeout_seconds = models.PositiveSmallIntegerField(default=10)

    # The farm's project codes whose render jobs StudioHub keeps, such as ["GRO"]; every other job is left out.
    projects = models.JSONField(default=list, blank=True)

    last_tested_at = models.DateTimeField(blank=True, null=True)

    # The sync's last good read of the queue, and why the last one failed (a fixed sentence, no farm text).
    last_synced_at = models.DateTimeField(blank=True, null=True)

    last_sync_error = models.CharField(max_length=255, blank=True, default="")

    updated_at = models.DateTimeField(auto_now=True)

    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="+",
    )

    audit_exclude_fields = ("password", "ca_certificate", "last_synced_at", "last_sync_error")

    class Meta:
        db_table = "rendering_muster_configuration"

    def __str__(self) -> str:
        return f"Muster ({'on' if self.enabled else 'off'})"

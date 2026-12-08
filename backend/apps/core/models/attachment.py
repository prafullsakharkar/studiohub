"""
Attachment model for file attachments.
"""
from __future__ import annotations

import uuid

from django.db import models
from django.utils import timezone

from apps.core.choices.file import FileType
from apps.core.filesystem.storage import StorageService
from apps.core.models.bases.entity import EntityModel


def attachment_upload_path(instance: Attachment, filename: str) -> str:
    """
    Generate upload path for attachments.
    
    Format: attachments/{organization_id}/{year}/{month}/{uuid}_{filename}
    """
    
    # Get organization from instance if available
    org_id = "unknown"
    organization = getattr(instance, "organization", None)
    if organization is not None and organization.id:
        org_id = str(organization.id)
    
    # Generate unique filename
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if not (ext.isalnum() and ext.isascii() and len(ext) <= 10):
        ext = "dat"
    unique_filename = f"{uuid.uuid4().hex}.{ext}"
    
    # Create path with date-based organization
    now = timezone.now()
    return f"attachments/{org_id}/{now.year}/{now.month:02d}/{unique_filename}"


class Attachment(EntityModel):
    """
    Attachment model for storing file references and metadata.
    
    An attachment stands alone (its uploader's own) or belongs to one record, named by ``entity_type``
    and ``entity_id`` (CR-52). Which records can carry files, and who may open them, is the owning
    app's to say (``apps.core.services.attachment_records``).
    """

    file = models.FileField(
        upload_to=attachment_upload_path,
        max_length=500,
        help_text="The actual file stored",
    )

    name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="Display name of the attachment",
    )

    description = models.TextField(
        blank=True,
        default="",
        help_text="Description of the attachment",
    )

    file_type = models.CharField(
        max_length=20,
        choices=[(tag.value, tag.name.replace("_", " ").title()) for tag in FileType],
        default=FileType.DOCUMENT.value,
        db_index=True,
        help_text="Type of file",
    )

    mime_type = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="MIME type of the file",
    )

    file_size = models.PositiveBigIntegerField(
        default=0,
        db_index=True,
        help_text="Size of the file in bytes",
    )

    storage_key = models.CharField(
        max_length=500,
        unique=True,
        db_index=True,
        help_text="Unique key for storage reference",
    )

    is_public = models.BooleanField(
        default=False,
        help_text="Whether this attachment can be accessed without authentication",
    )

    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        db_index=True,
        help_text="When this attachment should expire",
    )

    entity_type = models.CharField(
        max_length=32,
        blank=True,
        default="",
        help_text="Kind of record this file belongs to (empty: none)",
    )

    entity_id = models.UUIDField(
        null=True,
        blank=True,
        help_text="Id of the record this file belongs to",
    )

    class Meta:
        db_table = "core_attachment"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["entity_type", "entity_id"], name="core_attachment_entity_idx"),
        ]
        verbose_name = "Attachment"
        verbose_name_plural = "Attachments"
        

    def __str__(self) -> str:
        return self.name or f"Attachment {self.id}"

    @property
    def url(self) -> str:
        """Get the URL for this attachment."""
        return StorageService.get_file_url(self.storage_key)

    @property
    def filename(self) -> str:
        """Get the original filename."""
        return (self.file.name or "").split("/")[-1] if self.file else ""

    @property
    def extension(self) -> str:
        """Get the file extension."""
        return self.filename.split(".")[-1].lower() if "." in self.filename else ""

    def delete(self, *args, **kwargs) -> tuple[int, dict[str, int]]:
        """Delete the attachment and the underlying file."""
        # Delete the file from storage
        file_name = self.file.name if self.file else None
        if file_name and StorageService.exists(file_name):
            StorageService.delete_file(file_name)
        
        # Delete the database record
        return super().delete(*args, **kwargs)

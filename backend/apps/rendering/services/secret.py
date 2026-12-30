"""
Encryption of the Muster service account's password at rest (docs/sync CR-111, Q-111-4).

A key of its own (``RENDER_FARM_ENCRYPTION_KEYS``), never ``SECRET_KEY``, the MFA key or the directory's, with the same
fail-closed mechanics (``apps.core.security.fernet``).
"""

from __future__ import annotations

from rest_framework import status
from rest_framework.exceptions import APIException

from apps.core.security.fernet import FieldCipher


class FarmSecretUnavailable(APIException):
    """The farm password cannot be encrypted or decrypted right now."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The render farm password cannot be stored or read: no encryption key is set."
    default_code = "render_farm_secret_unavailable"


_cipher = FieldCipher(
    keys_setting="RENDER_FARM_ENCRYPTION_KEYS",
    error=FarmSecretUnavailable,
)

encrypt = _cipher.encrypt
decrypt = _cipher.decrypt

from rest_framework import status
from rest_framework.exceptions import APIException

__all__ = ["EmailTakenByDeletedLogin"]


class EmailTakenByDeletedLogin(APIException):
    """A new login with a deleted login's e-mail: restore that one instead (CR-114). Found with ``?deleted=true``."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "email_taken_deleted"

    def __init__(self):
        super().__init__(
            {
                "email": [
                    "A deleted login has this e-mail. Restore that login instead of making a new one."
                ]
            },
            self.default_code,
        )

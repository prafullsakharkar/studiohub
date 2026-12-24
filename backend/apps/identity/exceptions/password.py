from rest_framework import status
from rest_framework.exceptions import APIException

__all__ = ["OwnPasswordNotByAdministrator"]


class OwnPasswordNotByAdministrator(APIException):
    """One's own password is changed with the current one, never by the administrator's route (CR-106)."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = "Change your own password on your account page, with your current password."
    default_code = "own_account"

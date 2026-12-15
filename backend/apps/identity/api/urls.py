from django.urls import path

from apps.identity.api.routers import (
    urlpatterns as router_urls,
)
from apps.identity.api.views.authentication import (
    ChangePasswordAPIView,
    ForgotPasswordAPIView,
    LoginAPIView,
    LogoutAPIView,
    RefreshAPIView,
    ResendVerificationAPIView,
    ResetPasswordAPIView,
)

from .views.authentication import (
    MFADisableAPIView,
    MFAEnrollAPIView,
    MFARecoveryCodesAPIView,
    MFARecoveryVerifyAPIView,
    MFAVerifyAPIView,
    TrustedDeviceListAPIView,
    TrustedDeviceRevokeAPIView,
)
from .views.directory import DirectoryConfigurationViewSet
from .views.mfa_compat import (
    MFAAdminResetView,
    MFAConfigView,
    MFARecoveryCodesRegenerateView,
    MFARecoveryCodesView,
    MFATOTPDisableView,
    MFATOTPEnableView,
    MFATOTPSetupView,
    MFATOTPVerifyView,
)

urlpatterns = router_urls + [
    path(
        "login/",
        LoginAPIView.as_view(),
        name="login",
    ),
    path(
        "logout/",
        LogoutAPIView.as_view(),
        name="logout",
    ),
    path(
        "refresh/",
        RefreshAPIView.as_view(),
        name="refresh",
    ),
    path(
        "password/change/",
        ChangePasswordAPIView.as_view(),
        name="change-password",
    ),
    path(
        "password/forgot/",
        ForgotPasswordAPIView.as_view(),
        name="forgot-password",
    ),
    path(
        "password/reset/",
        ResetPasswordAPIView.as_view(),
        name="reset-password",
    ),
    path(
        "email/resend/",
        ResendVerificationAPIView.as_view(),
        name="resend-verification",
    ),
    path(
        "auth/mfa/enroll/",
        MFAEnrollAPIView.as_view(),
        name="mfa-enroll",
    ),
    path(
        "auth/mfa/verify/",
        MFAVerifyAPIView.as_view(),
        name="mfa-verify",
    ),
    path(
        "auth/mfa/disable/",
        MFADisableAPIView.as_view(),
        name="mfa-disable",
    ),
    path(
        "auth/mfa/recovery/",
        MFARecoveryCodesAPIView.as_view(),
        name="mfa-recovery",
    ),
    path(
        "auth/mfa/recovery/verify/",
        MFARecoveryVerifyAPIView.as_view(),
        name="mfa-recovery-verify",
    ),
    path(
        "auth/mfa/devices/",
        TrustedDeviceListAPIView.as_view(),
        name="trusted-devices",
    ),
    path(
        "auth/mfa/devices/revoke/",
        TrustedDeviceRevokeAPIView.as_view(),
        name="trusted-device-revoke",
    ),
    # Frontend-compatible MFA (Phase C — MFAService.ts)
    path("mfa/config/", MFAConfigView.as_view(), name="mfa-config-compat"),
    path("mfa/totp/setup/", MFATOTPSetupView.as_view(), name="mfa-totp-setup"),
    path("mfa/totp/enable/", MFATOTPEnableView.as_view(), name="mfa-totp-enable"),
    path("mfa/totp/verify/", MFATOTPVerifyView.as_view(), name="mfa-totp-verify"),
    path("mfa/totp/disable/", MFATOTPDisableView.as_view(), name="mfa-totp-disable"),
    path("mfa/recovery-codes/", MFARecoveryCodesView.as_view(), name="mfa-recovery-codes"),
    path(
        "mfa/recovery-codes/regenerate/",
        MFARecoveryCodesRegenerateView.as_view(),
        name="mfa-recovery-codes-regenerate",
    ),
    path("mfa/admin/reset/<str:user_id>/", MFAAdminResetView.as_view(), name="mfa-admin-reset"),
    # Directory (LDAP) settings (ADR-0039)
    path(
        "directory/",
        DirectoryConfigurationViewSet.as_view({"get": "retrieve", "patch": "partial_update"}),
        name="directory",
    ),
    path(
        "directory/test-connection/",
        DirectoryConfigurationViewSet.as_view({"post": "test_connection"}),
        name="directory-test-connection",
    ),
    path(
        "directory/test-user/",
        DirectoryConfigurationViewSet.as_view({"post": "test_user"}),
        name="directory-test-user",
    ),
    path(
        "directory/link/",
        DirectoryConfigurationViewSet.as_view({"post": "link"}),
        name="directory-link",
    ),
    path(
        "directory/sync/",
        DirectoryConfigurationViewSet.as_view({"post": "sync"}),
        name="directory-sync",
    ),
    path(
        "directory/add/",
        DirectoryConfigurationViewSet.as_view({"post": "add"}),
        name="directory-add",
    ),
]

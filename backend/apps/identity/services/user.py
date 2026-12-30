from django.db import transaction

from apps.core.services.business import (
    BusinessService,
)
from apps.identity.events import (
    UserActivated,
    UserArchived,
    UserCreated,
    UserDeactivated,
    UserDeleted,
    UserRestored,
    UserUpdated,
)
from apps.identity.models import (
    Profile,
    User,
)
from apps.identity.validators.user import (
    UserValidator,
)


class UserService(
    BusinessService,
):
    """
    Write operations for User.
    """

    model = User

    validator_class = UserValidator

    event_map = {
        "create": UserCreated,
        "update": UserUpdated,
        "delete": UserDeleted,
        "restore": UserRestored,
        "archive": UserArchived,
        "activate": UserActivated,
        "deactivate": UserDeactivated,
    }

    @classmethod
    def invalidate_cache(cls, instance):
        super().invalidate_cache(instance)
        from apps.identity.services.permission_cache import PermissionCacheService

        PermissionCacheService.invalidate(user=instance)

    @classmethod
    def _normalized_email(cls, email):
        """
        Canonical email form: lower-cased local part and domain.

        ``BaseUserManager.normalize_email`` only lower-cases the domain, so the
        explicit ``.lower()`` is required for the case-insensitive uniqueness
        contract.
        """

        if not email:
            return email

        return User.objects.normalize_email(email.strip()).lower()

    @classmethod
    def before_create(cls, **validated_data):
        email = validated_data.get("email")

        if email:
            validated_data["email"] = cls._normalized_email(email)

        return validated_data

    @classmethod
    def before_update(cls, instance, **validated_data):
        email = validated_data.get("email")

        if email:
            validated_data["email"] = cls._normalized_email(email)

        return instance, validated_data

    @classmethod
    def create(
        cls,
        *,
        user=None,
        **validated_data,
    ):
        from apps.identity.services.user_password import (
            UserPasswordService,
        )

        password = validated_data.pop(
            "password",
            None,
        )

        instance = super().create(
            user=user,
            **validated_data,
        )

        if password:
            UserPasswordService.set_password(
                user=instance,
                password=password,
            )

        return instance

    @classmethod
    @transaction.atomic
    def update(
        cls,
        instance,
        *,
        user=None,
        **validated_data,
    ):
        """
        Update a user, refusing to turn off the last administrator's ``is_active`` or
        ``is_superuser`` (DOM-RBAC-05, CR-62).

        ``first_name``/``last_name`` (CR-108) go to the profile, with ``display_name`` "First Last" so the
        linked person's name follows, and are kept from the directory's copy (``name_set_here``, CR-109);
        ``name_from_directory`` lets the next sign-in or sync copy the directory's name again.
        """
        names = {
            key: validated_data.pop(key)
            for key in ("first_name", "last_name")
            if key in validated_data
        }
        if names:
            cls._set_profile_names(instance, names)
        if validated_data.pop("name_from_directory", False):
            cls._use_directory_name(instance)

        turns_off = any(
            field in validated_data and getattr(instance, field) and not validated_data[field]
            for field in ("is_active", "is_superuser")
        )
        if not turns_off:
            return super().update(instance, user=user, **validated_data)

        from apps.identity.services.rbac import RbacGuardMixin

        before = RbacGuardMixin._admin_holder_ids()

        result = super().update(instance, user=user, **validated_data)

        RbacGuardMixin._ensure_admins_remain(before)

        return result

    @classmethod
    @transaction.atomic
    def delete(
        cls,
        instance,
        *,
        user=None,
    ):
        """Soft-delete a user, refusing to remove the last administrator.

        CR-114: the account is closed first, as archive does (inactive; sessions, tokens and keys ended), so a
        deleted login is never left "active".
        """
        from apps.identity.services.rbac import RbacGuardMixin

        before = RbacGuardMixin._admin_holder_ids()

        if instance.is_active:
            cls._close_account(instance)

        result = super().delete(
            instance,
            user=user,
        )

        RbacGuardMixin._ensure_admins_remain(before)

        return result

    @classmethod
    @transaction.atomic
    def restore(
        cls,
        instance,
        *,
        user=None,
    ):
        """Bring a deleted or archived login back, able to sign in (CR-114, Q-114-1 A).

        A deleted login is undeleted (its e-mail is still its own: ``uniq_identity_user_email_lower`` covers deleted
        logins too); an inactive one is then activated, so the tokens suspended with the account come back and a
        deliberately revoked one does not. A live, active login is left as it is.
        """
        if not instance.is_deleted and instance.is_active:
            return instance

        instance = super().restore(
            instance,
            user=user,
        )

        if not instance.is_active:
            cls.activate(
                instance,
                user=user,
            )

        return instance

    @classmethod
    @transaction.atomic
    def set_mfa_required(
        cls,
        instance,
        *,
        required: bool,
        actor=None,
    ):
        """
        Require MFA for one account, or stop requiring it (ADR-0039 decision 5). Turning it on
        makes the account enrol at its next request (the restricted session); a factor already
        enrolled keeps being asked for after it is turned off.
        """
        if instance.mfa_required == required:
            return instance

        instance.mfa_required = required

        instance.save(
            update_fields=[
                "mfa_required",
                "updated_at",
            ],
        )

        from apps.identity.choices import SecurityEventType
        from apps.identity.services.security_event import SecurityEventService

        SecurityEventService.create(
            user=instance,
            event_type=SecurityEventType.SETTINGS_UPDATED,
            description=(
                "MFA required by an administrator."
                if required
                else "MFA no longer required by an administrator."
            ),
            metadata={
                "area": "mfa_required",
                "mfa_required": required,
                "actor_id": str(actor.pk) if actor is not None else None,
            },
        )

        return instance

    @classmethod
    def _use_directory_name(cls, instance) -> None:
        """Let the next sign-in or sync copy the directory's name again (CR-109); the cached profile, for the answer."""
        profile = getattr(instance, "profile", None)
        if profile is not None:
            profile.name_set_here = False
            profile.save(update_fields=["name_set_here", "updated_at"])

    @classmethod
    def _set_profile_names(cls, instance, names) -> None:
        # The user's own cached profile (creating one fills that cache too), so the answer shows what was written.
        profile = (
            getattr(instance, "profile", None) or Profile.objects.get_or_create(user=instance)[0]
        )
        for key, value in names.items():
            setattr(profile, key, value)  # trimmed by the serializer
        # The person's name is the display name first (identity_values): keep it in step.
        profile.display_name = f"{profile.first_name} {profile.last_name}".strip()[:255]
        # Set here: a directory login's sign-in and sync leave it alone from now on (CR-109).
        profile.name_set_here = True
        profile.save(
            update_fields=["first_name", "last_name", "display_name", "name_set_here", "updated_at"]
        )

    @classmethod
    @transaction.atomic
    def set_password_by_admin(
        cls,
        instance,
        *,
        password,
        must_change=True,
        user=None,
        request=None,
    ):
        """An administrator gives a local account a new password (CR-106).

        Never one's own (``own_account``: that needs the current password) and never a directory account
        (``password_managed_by_directory``, in ``PasswordService``). The policy and history apply, every session
        ends, and with ``must_change`` the person chooses their own password at the next sign-in.
        """
        from apps.identity.exceptions.password import OwnPasswordNotByAdministrator
        from apps.identity.services.user_password import UserPasswordService

        if user is not None and user.pk == instance.pk:
            raise OwnPasswordNotByAdministrator()

        UserPasswordService.set_password(
            user=instance,
            password=password,
            request=request,
            actor=user,
        )

        if must_change:
            profile, _ = Profile.objects.get_or_create(user=instance)
            profile.must_change_password = True
            profile.save(update_fields=["must_change_password", "updated_at"])

        return instance

    @classmethod
    def reset_password(
        cls,
        instance,
        *,
        user=None,
    ):
        """Admin password reset: force a change on next login, revoke all."""
        from apps.identity.services.password import PasswordService

        PasswordService.refuse_directory_account(instance)

        profile, _ = Profile.objects.get_or_create(
            user=instance,
        )

        profile.must_change_password = True

        profile.save(
            update_fields=[
                "must_change_password",
                "updated_at",
            ],
        )

        from apps.identity.authentication.token import TokenService
        from apps.identity.choices import SecurityEventType
        from apps.identity.services.security_event import SecurityEventService

        TokenService.revoke_all_for_user(
            user=instance,
        )

        SecurityEventService.create(
            user=instance,
            event_type=SecurityEventType.PASSWORD_RESET,
            description="Password reset by an administrator.",
            metadata={"origin": "admin"},
        )

        return instance

    @classmethod
    def activate(
        cls,
        instance,
        *,
        user=None,
    ):
        """
        Activate a user.

        ``User`` has no lifecycle ``status`` column, so the base
        ``LifecycleService.change_status`` flow is replaced with the
        ``is_active`` flag while keeping event publishing and cache
        invalidation.
        """

        instance.is_active = True

        instance.save(
            update_fields=[
                "is_active",
                "updated_at",
            ],
        )

        from apps.identity.choices import SecurityEventType
        from apps.identity.models import ApiKey, PersonalAccessToken
        from apps.identity.services.security_event import SecurityEventService

        # Only credentials suspended with the account come back; one that was
        # deliberately revoked (revoked_at set) stays revoked.
        PersonalAccessToken.objects.filter(
            user=instance,
            is_active=False,
            revoked_at__isnull=True,
        ).update(is_active=True)

        ApiKey.objects.for_principal(instance).filter(
            is_active=False,
            revoked_at__isnull=True,
        ).update(is_active=True)

        SecurityEventService.create(
            user=instance,
            event_type=SecurityEventType.ACCOUNT_ACTIVATED,
            description="Account activated.",
        )

        cls.publish_event(
            cls.ACTIVATE,
            instance=instance,
            user=user,
        )

        cls.invalidate_cache(instance)

        return instance

    @classmethod
    def _close_account(
        cls,
        instance,
    ):
        """
        Disable a user and everything that can authenticate as them (SEC-DEACT-01).

        Runs inside the caller's transaction so a partially completed cascade
        rolls back: the account flag, sessions and refresh tokens, personal
        access tokens, API keys and the audit event succeed or fail together.
        Refuses to close the last administrator's account (DOM-RBAC-05, CR-62).
        """
        from apps.identity.services.rbac import RbacGuardMixin

        before = RbacGuardMixin._admin_holder_ids()

        instance.is_active = False

        instance.save(
            update_fields=[
                "is_active",
                "updated_at",
            ],
        )

        RbacGuardMixin._ensure_admins_remain(before)

        from apps.identity.authentication.token import TokenService
        from apps.identity.choices import SecurityEventType
        from apps.identity.models import ApiKey, PersonalAccessToken
        from apps.identity.services.security_event import SecurityEventService

        TokenService.revoke_all_for_user(
            user=instance,
        )

        PersonalAccessToken.objects.filter(
            user=instance,
            is_active=True,
        ).update(is_active=False)

        ApiKey.objects.for_principal(instance).filter(
            is_active=True,
        ).update(is_active=False)

        SecurityEventService.create(
            user=instance,
            event_type=SecurityEventType.ACCOUNT_DEACTIVATED,
            description="Account deactivated.",
        )

    @classmethod
    @transaction.atomic
    def deactivate(
        cls,
        instance,
        *,
        user=None,
    ):
        """
        Deactivate a user via the ``is_active`` flag.
        """

        cls._close_account(instance)

        cls.publish_event(
            cls.DEACTIVATE,
            instance=instance,
            user=user,
        )

        cls.invalidate_cache(instance)

        return instance

    @classmethod
    @transaction.atomic
    def archive(
        cls,
        instance,
        *,
        user=None,
    ):
        """
        Archive a user.

        ``User`` has no lifecycle ``status`` column, so archival maps onto
        deactivation (``is_active``) while publishing the distinct ARCHIVE
        event for audit purposes.
        """

        cls._close_account(instance)

        cls.publish_event(
            cls.ARCHIVE,
            instance=instance,
            user=user,
        )

        cls.invalidate_cache(instance)

        return instance

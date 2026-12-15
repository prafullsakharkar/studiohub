"""
Linking an account to the directory and bringing directory accounts in step with it (ADR-0039
decisions 6 and 10, CR-58).

The ``ldap_link`` and ``ldap_sync`` commands and the Directory (LDAP) screen
(``POST /api/v1/identity/directory/link/`` and ``…/sync/``) both call these, so the two never
drift apart.

- ``link``: sign-in never links by e-mail by itself (whoever controls an entry's mail attribute
  would take the account over); an administrator links an account once they know the two are the
  same person. From then on the account signs in with the directory username only: its local
  password is removed and its sessions end.
- ``add`` (CR-96): an administrator makes the accounts of directory people before their first
  sign-in, as that sign-in would, with the role they need instead of the default one. An entry
  that already has an account gets the role too; an e-mail that belongs to an unlinked account is
  never taken over (``link`` does that on purpose).
- ``sync``: an account whose entry is gone, no longer matches the filter (the place to exclude
  disabled accounts), or now belongs to another entry is deactivated: its sessions, tokens and keys
  end. Every other directory account has its name and e-mail refreshed. The directory is asked
  about everyone before anything changes, so an outage never deactivates anyone.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.exceptions import APIException

from apps.identity.models import ExternalIdentity, User
from apps.identity.models.directory import ExternalIdentityProvider
from apps.identity.services.directory.client import DirectoryAmbiguous, DirectoryUnavailable
from apps.identity.services.directory.configuration import DirectoryConfigurationService
from apps.identity.services.directory.secret import DirectorySecretUnavailable
from apps.identity.services.directory.sign_in import DirectorySignIn

logger = logging.getLogger(__name__)


class DirectoryUnreachable(APIException):
    """The directory could not be asked (no connection, a timeout, a failed service bind, no key)."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The directory cannot be reached; nothing changed."
    default_code = "directory_unavailable"


class DirectorySignInOff(APIException):
    """A sync needs directory sign-in to be on: there is nothing to compare with otherwise."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "Directory sign-in is off; nothing to compare with."
    default_code = "directory_sign_in_off"


@dataclass(frozen=True)
class LinkResult:
    email: str
    username: str
    dn: str
    linked: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "email": self.email,
            "username": self.username,
            "dn": self.dn,
            "linked": self.linked,
        }


@dataclass
class SyncResult:
    dry_run: bool
    refreshed: int = 0
    deactivated: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "refreshed": self.refreshed,
            "deactivated": self.deactivated,
            "skipped": self.skipped,
        }


class AddStatus:
    """What ``add`` did, or would do, with one username (CR-96)."""

    ADDED = "added"
    WOULD_ADD = "would_add"
    EXISTS = "exists"
    OWN_ACCOUNT = "own_account"
    NOT_FOUND = "not_found"
    AMBIGUOUS = "ambiguous"
    NO_EMAIL = "no_email"
    EMAIL_TAKEN = "email_taken"


#: Usernames one ``add`` request may name (Q-96-3): one directory search each.
ADD_LIMIT = 200


@dataclass(frozen=True)
class AddRow:
    username: str
    status: str
    email: str = ""
    display_name: str = ""
    dn: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "username": self.username,
            "status": self.status,
            "email": self.email,
            "display_name": self.display_name,
            "dn": self.dn,
        }


@dataclass
class AddResult:
    dry_run: bool
    role: dict[str, str] | None
    rows: list[AddRow] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "dry_run": self.dry_run,
            "role": self.role,
            "rows": [row.as_dict() for row in self.rows],
        }


def _refused(name: str, message: str) -> serializers.ValidationError:
    return serializers.ValidationError({name: [message]})


def _unreachable(exc: Exception) -> DirectoryUnreachable:
    return DirectoryUnreachable(f"The directory cannot be reached ({exc}); nothing changed.")


class DirectoryAccountService:
    @classmethod
    def link(cls, *, actor: User | None, email: str, username: str, dry_run: bool) -> LinkResult:
        """
        Link the local account with ``email`` to the entry with ``username``.

        Raises ``ValidationError`` (on ``email`` or ``username``) when the two cannot be linked,
        ``DirectoryUnreachable`` when the directory cannot be asked.
        """
        from apps.identity.authentication.token import TokenService
        from apps.identity.choices import SecurityEventType
        from apps.identity.services.security_event import SecurityEventService

        user = User.objects.filter(email__iexact=email.strip()).first()
        if user is None:
            raise _refused("email", "No account has this e-mail.")
        if ExternalIdentity.objects.filter(user=user).exists():
            raise _refused("email", "This account is already linked to the directory.")

        config = DirectoryConfigurationService.get()
        try:
            entry = DirectoryConfigurationService.client(config).find(username)
        except (DirectoryUnavailable, DirectorySecretUnavailable) as exc:
            raise _unreachable(exc) from None
        except DirectoryAmbiguous:
            raise _refused("username", "More than one entry has this username.") from None
        if entry is None:
            raise _refused("username", "No directory entry has this username.")
        if ExternalIdentity.objects.filter(subject=entry.subject).exists():
            raise _refused("username", "This directory entry is already linked to another account.")

        result = LinkResult(email=user.email, username=entry.username, dn=entry.dn, linked=False)
        if dry_run:
            return result

        metadata: dict[str, Any] = {"area": "directory_link", "username": entry.username}
        if actor is not None:
            metadata["actor"] = str(actor.pk)
        with transaction.atomic():
            ExternalIdentity.objects.create(
                user=user,
                provider=ExternalIdentityProvider.LDAP,
                subject=entry.subject,
                username=entry.username,
                dn=entry.dn,
                last_synced_at=timezone.now(),
            )
            user.set_unusable_password()
            user.save(update_fields=["password", "updated_at"])
            TokenService.revoke_all_for_user(user=user)
            SecurityEventService.create(
                user=user,
                event_type=SecurityEventType.SETTINGS_UPDATED,
                description="Account linked to the directory by an administrator.",
                metadata=metadata,
            )
        return LinkResult(email=user.email, username=entry.username, dn=entry.dn, linked=True)

    @classmethod
    def add(
        cls,
        *,
        actor: User | None,
        usernames: list[str],
        role_id: Any = None,
        dry_run: bool,
    ) -> AddResult:
        """
        Make the accounts of directory people before they sign in (CR-96).

        Every username is looked up before anything changes, and the writes are one transaction.
        With ``role_id`` the role is given by ``RoleService.assign_user`` with the caller as the
        actor, so a single assignment's rules hold; they are checked once, before anything is
        made. Without it a new account gets the configured default role, as at sign-in.

        Raises ``DirectorySignInOff`` while directory sign-in is off, ``DirectoryUnreachable``
        (nothing changed) when the directory cannot be asked, ``ValidationError`` on ``role_id``
        and ``PermissionDenied`` when the caller may not give the role.
        """
        from rest_framework.exceptions import PermissionDenied

        from apps.identity.constants.permissions import RolePermissions
        from apps.identity.models import Role, UserRole
        from apps.identity.services.rbac import RoleService
        from apps.identity.services.user import UserService

        config = DirectoryConfigurationService.active()
        if config is None:
            raise DirectorySignInOff(
                "Directory sign-in is off; an added account could not sign in."
            )

        role = None
        if role_id is not None:
            role = Role.objects.filter(pk=role_id, is_deleted=False).first()
            if role is None:
                raise _refused("role_id", "No role has this id.")
            if not role.is_active:
                raise _refused("role_id", "This role is not active.")
            # The checks of a single assignment (``POST /roles/{id}/users/``), made once up front.
            if not RoleService._actor_holds(actor, RolePermissions.UPDATE):
                raise PermissionDenied("Giving a role needs the identity.role.update permission.")
            RoleService._guard_system_mutation(role, actor)
            RoleService._require_holds_role(actor, role)

        names: list[str] = []
        seen: set[str] = set()
        for raw in usernames:
            name = raw.strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                names.append(name)

        try:
            client = DirectoryConfigurationService.client(config)
            found: dict[str, Any] = {}
            for name in names:
                try:
                    found[name] = client.find(name)
                except DirectoryAmbiguous:
                    found[name] = AddStatus.AMBIGUOUS
        except (DirectoryUnavailable, DirectorySecretUnavailable) as exc:
            raise _unreachable(exc) from None

        result = AddResult(
            dry_run=dry_run,
            role={"id": str(role.pk), "code": role.code, "name": role.name} if role else None,
        )
        to_make = []
        to_give = []
        emails: set[str] = set()
        for name in names:
            entry = found[name]
            if entry is None or entry == AddStatus.AMBIGUOUS:
                status_ = AddStatus.NOT_FOUND if entry is None else AddStatus.AMBIGUOUS
                result.rows.append(AddRow(username=name, status=status_))
                continue
            row = {
                "username": entry.username or name,
                "email": entry.email,
                "display_name": entry.display_name
                or f"{entry.first_name} {entry.last_name}".strip(),
                "dn": entry.dn,
            }
            linked = (
                ExternalIdentity.objects.select_related("user")
                .filter(provider=ExternalIdentityProvider.LDAP, subject=entry.subject)
                .first()
            )
            if linked is not None:
                if role is not None and actor is not None and linked.user.pk == actor.pk:
                    # Nobody changes their own roles; the rest of the list goes on.
                    result.rows.append(AddRow(status=AddStatus.OWN_ACCOUNT, **row))
                    continue
                if (
                    role is not None
                    and not UserRole.objects.filter(
                        user=linked.user, role=role, is_deleted=False
                    ).exists()
                ):
                    to_give.append(linked.user)
                result.rows.append(AddRow(status=AddStatus.EXISTS, **row))
                continue
            if ExternalIdentity.objects.filter(
                provider=ExternalIdentityProvider.LDAP, username__iexact=entry.username or name
            ).exists():
                # The username now names another entry: sign-in refuses it, so does this.
                result.rows.append(AddRow(status=AddStatus.AMBIGUOUS, **row))
                continue
            if not entry.email:
                result.rows.append(AddRow(status=AddStatus.NO_EMAIL, **row))
                continue
            email = UserService._normalized_email(entry.email)
            if email in emails or User.all_objects.filter(email__iexact=email).exists():
                result.rows.append(AddRow(status=AddStatus.EMAIL_TAKEN, **row))
                continue
            emails.add(email)
            to_make.append((entry, email))
            result.rows.append(
                AddRow(status=AddStatus.WOULD_ADD if dry_run else AddStatus.ADDED, **row)
            )

        if dry_run:
            return result

        metadata: dict[str, Any] = {"origin": "directory_add"}
        if actor is not None:
            metadata["actor"] = str(actor.pk)
        with transaction.atomic():
            for entry, email in to_make:
                user = DirectorySignIn.make_account(
                    entry,
                    email=email,
                    description="Account added from the directory by an administrator.",
                    metadata=metadata,
                )
                if role is None:
                    DirectorySignIn._grant_default_role(user, config.default_role_code)
                else:
                    RoleService.assign_user(role=role, user=user, actor=actor)
            for user in to_give:
                RoleService.assign_user(role=role, user=user, actor=actor)
        return result

    @classmethod
    def sync(cls, *, actor: User | None, dry_run: bool) -> SyncResult:
        """
        Deactivate directory accounts whose entry is gone; refresh the others.

        Raises ``DirectorySignInOff`` while directory sign-in is off and ``DirectoryUnreachable``
        (nothing changed) when the directory cannot be asked about every account.
        """
        from apps.identity.services.user import UserService

        config = DirectoryConfigurationService.active()
        if config is None:
            raise DirectorySignInOff()

        try:
            client = DirectoryConfigurationService.client(config)
            identities = list(
                ExternalIdentity.objects.select_related("user")
                .filter(provider=ExternalIdentityProvider.LDAP, user__is_active=True)
                .order_by("username")
            )
            # Ask the directory about everyone first: an outage half-way through changes nothing.
            found = {}
            ambiguous = set()
            for identity in identities:
                try:
                    found[identity.pk] = client.find(identity.username)
                except DirectoryAmbiguous:
                    # A filter that matches too much is a configuration fault, not a leaver.
                    ambiguous.add(identity.pk)
        except (DirectoryUnavailable, DirectorySecretUnavailable) as exc:
            raise _unreachable(exc) from None

        result = SyncResult(dry_run=dry_run)
        for identity in identities:
            if identity.pk in ambiguous:
                result.skipped.append(identity.username)
                continue
            entry = found[identity.pk]
            if entry is None or entry.subject != identity.subject:
                if not dry_run:
                    try:
                        with transaction.atomic():
                            UserService.deactivate(identity.user, user=actor)
                    except ValidationError:
                        # The last administrator stays active (DOM-RBAC-05, CR-62).
                        logger.warning("directory sync: the last administrator was not deactivated")
                        result.skipped.append(identity.username)
                        continue
                result.deactivated.append(identity.username)
                continue
            result.refreshed += 1
            if not dry_run:
                with transaction.atomic():
                    DirectorySignIn.refresh(identity=identity, entry=entry)
        return result

"""StudioHub's API, always as the person who is asking: there is no account of the assistant's own."""

from __future__ import annotations

import asyncio
import ssl
from dataclasses import dataclass, field
from typing import Any

import httpx

from studiohub_assistant.config import Settings

API = "/api/v1/"
PAGE = 500  # the most rows the API gives at once
# Answers to a signed-in person who may do nothing else until they have settled it.
_UNSETTLED = {"mfa_enrollment_required", "password_change_required"}


class StudioHubError(Exception):
    code = "studiohub_unavailable"


class SignInNeeded(StudioHubError):
    code = "sign_in_needed"


class Unsettled(StudioHubError):
    """
    Signed in, but a password change or two-factor set-up comes first.

    Not a 401: the web application signs the person out on one.
    """

    code = "sign_in_unfinished"


class NotOffered(StudioHubError):
    """This person may not use the assistant."""

    code = "not_offered"


class Hidden(StudioHubError):
    """Not found or not allowed: the two are never told apart, so that an answer gives away nothing."""

    code = "hidden"


@dataclass(frozen=True, slots=True)
class Person:
    id: str
    name: str
    email: str = ""
    # StudioHub's permission codes, to leave out a change the person clearly can't make. The API still decides.
    permissions: frozenset[str] = frozenset()
    is_superuser: bool = False
    # Projects of which StudioHub shows this person a part only (a membership for a department or a show): the
    # project's code, and whose work it is, such as "the Compositing department's".
    sees_part: dict[str, str] = field(default_factory=dict)

    def may(self, code: str) -> bool:
        return self.is_superuser or code in self.permissions


@dataclass(frozen=True, slots=True)
class Refused:
    """StudioHub said no to a change: its own sentence, written by StudioHub, and its code."""

    code: str
    message: str


class Lost(StudioHubError):
    """A change was sent and no answer came back: it may or may not have been made."""

    code = "no_answer"


def connect(settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.api_url,
        headers={"Host": settings.api_host} if settings.api_host else None,
        timeout=httpx.Timeout(settings.api_timeout, connect=3.0),
        verify=ssl.create_default_context(cafile=settings.api_ca) if settings.api_ca else True,
        # As in model.py: no proxy from the environment and no redirect may carry the person's token elsewhere.
        trust_env=False,
        follow_redirects=False,
        transport=transport,
    )


class StudioHub:
    """One question's worth of calls. Holds the person's token in memory and goes away with the question."""

    def __init__(self, http: httpx.AsyncClient, token: str, *, client_address: str | None = None) -> None:
        self._http = http
        self._headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        if client_address:
            # So that StudioHub's own logs name the person's computer. It believes this only from a trusted proxy.
            self._headers["X-Forwarded-For"] = client_address
        self._slots = asyncio.Semaphore(6)

    def __repr__(self) -> str:
        return "<StudioHub>"

    async def get(self, path: str, **params: Any) -> dict[str, Any]:
        try:
            async with self._slots:
                response = await self._http.get(API + path, params=params, headers=self._headers)
            body = response.json() if response.content else {}
        except (httpx.HTTPError, ValueError) as error:
            raise StudioHubError("StudioHub did not answer") from error
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise SignInNeeded("the person has to sign in again")
        if _code(body) in _UNSETTLED:
            raise Unsettled("the person has to finish signing in first")
        if response.status_code in {httpx.codes.FORBIDDEN, httpx.codes.NOT_FOUND}:
            raise Hidden("not found or not allowed")
        if response.status_code == httpx.codes.OK and isinstance(body, list):
            # The catalogs (task types, asset types) come as a bare list.
            return {"count": len(body), "next": None, "previous": None, "results": body}
        if response.status_code != httpx.codes.OK or not isinstance(body, dict):
            raise StudioHubError(f"StudioHub answered {response.status_code}")
        return body

    async def check(self, path: str, body: dict[str, Any]) -> dict[str, Any] | Refused:
        """A question StudioHub takes as a POST and that writes nothing: a dry run, or which codes exist."""
        try:
            return await self.send("POST", path, body, several=True)
        except Lost as error:
            raise StudioHubError("StudioHub did not answer") from error

    async def send(
        self, method: str, path: str, body: dict[str, Any], *, several: bool = False
    ) -> dict[str, Any] | Refused:
        """
        One change, sent once and never repeated: the answer, or StudioHub's refusal.

        ``several`` records take StudioHub longer (3.5 s for fifty tasks, 2026-12-19), so they are waited for longer.
        Raises ``Lost`` when it may have been made but no answer came, and ``SignInNeeded`` when the sign-in ended.
        """
        try:
            async with self._slots:
                # Project notes are served under /api/organizations/ only, so a full path is taken as it is.
                url = path if path.startswith("/api/") else API + path
                wait = self._http.timeout
                if several:
                    wait = httpx.Timeout(4 * (wait.read or 15.0), connect=wait.connect)
                response = await self._http.request(method, url, json=body, headers=self._headers, timeout=wait)
        except httpx.TransportError as error:
            raise Lost("no answer to a change") from error
        try:
            answer = response.json() if response.content else {}
        except ValueError:
            answer = {}
        if response.status_code == httpx.codes.UNAUTHORIZED:
            raise SignInNeeded("the person has to sign in again")
        if _code(answer) in _UNSETTLED:
            raise Unsettled("the person has to finish signing in first")
        if response.status_code >= httpx.codes.INTERNAL_SERVER_ERROR:
            raise Lost(f"StudioHub answered {response.status_code}")
        if response.status_code >= httpx.codes.BAD_REQUEST:
            return Refused(_code(answer) or str(response.status_code), _message(answer))
        return answer if isinstance(answer, dict) else {}

    async def count(self, path: str, **params: Any) -> int:
        return int((await self.get(path, page_size=1, **params))["count"])

    async def person(self) -> Person:
        """
        Who the token belongs to, if they may use the assistant.

        A token of a person who still owes a password change or MFA passes ``auth/me``, so a plain route is
        asked too. Members for a vendor or a client are left out even when their role would allow it
        (Q-102-4: the studio's own people first).
        """
        me, _ = await asyncio.gather(self.get("auth/me/"), self._settled())
        if me.get("must_change_password"):
            raise Unsettled("the person has to change their password first")
        allowed = me.get("is_superuser") is True or "assistant.use" in (me.get("permissions") or [])
        outside = any(one.get("vendor_id") or one.get("client_id") for one in me.get("project_memberships") or [])
        if not allowed or outside:
            raise NotOffered("not offered to this person")
        return Person(
            id=str(me["id"]),
            name=str(me.get("full_name") or ""),
            email=str(me.get("email") or ""),
            permissions=frozenset(str(code) for code in me.get("permissions") or []),
            is_superuser=me.get("is_superuser") is True,
            sees_part=_parts(me),
        )

    async def _settled(self) -> None:
        try:
            await self.get("projects/", page_size=1)
        except Hidden:
            return


def _parts(me: dict[str, Any]) -> dict[str, str]:
    """By project code, what a membership that names a department or a show leaves the person to see."""
    if me.get("is_superuser") is True or me.get("all_projects") is True:
        return {}
    whole, parts = set(), {}
    for one in me.get("project_memberships") or []:
        if one.get("status", "active") != "active":
            continue
        code, department = str(one.get("project_code") or ""), str(one.get("department") or "").strip()
        if department:
            parts[code] = f"the {department} department's"
        elif one.get("department_id") or one.get("show_id"):
            parts[code] = "one department's" if one.get("department_id") else "one show's"
        else:
            whole.add(code)
    return {code: whose for code, whose in parts.items() if code not in whole}


def _code(body: Any) -> str | None:
    if not isinstance(body, dict):
        return None
    nested = body.get("error")
    return body.get("code") or (nested.get("code") if isinstance(nested, dict) else None)


def _message(body: Any) -> str:
    """StudioHub's own sentence for a refusal: ``detail``, or the first message of a field."""
    if not isinstance(body, dict):
        return ""
    detail = body.get("detail")
    if isinstance(detail, str):
        return detail
    for value in body.values():
        if isinstance(value, list) and value and isinstance(value[0], str):
            return value[0]
        if isinstance(value, str) and value:
            return value
    return ""

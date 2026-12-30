"""
The Muster 9 Dispatcher's web server, read only (docs/sync CR-111).

Standard library only (``urllib``), GET only: StudioHub signs in, lists the queue and the templates, and never calls
an action. What the Dispatcher at the studio answered (captured 2026-12-30, ``docs/sync/samples/rendering/``):

- ``GET /api/login?username=&password=`` gives ``ResponseData.authToken``; every other call sends it as
  ``authToken`` in the query string;
- every answer is ``{"ResponseData": ..., "ResponseStatus": {"Code": 200, "Description": "OK"}}``;
- ``GET /api/queue/list`` lists every job and folder, oldest ``jobId`` first. ``$select`` (fields) works, and
  ``$skip`` works together with ``$top``; ``$filter`` and ``$orderby`` are ignored. The whole queue is about 63 MB,
  the fields StudioHub reads without ``attributes`` about 5 MB, so the sync reads those and asks for
  ``attributes`` (scene file, frames, output) only from the first job it does not have yet;
- ``GET /api/templates/list`` names each ``templateId``.

The address, the token and the password are never logged or put in an error: a failure is a ``MusterFault`` with a
fixed ``reason``.
"""

from __future__ import annotations

import json
import ssl
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

#: the job fields the sync reads every time (``attributes`` only when it needs a job's details)
JOB_FIELDS = (
    "jobId",
    "jobName",
    "templateId",
    "objectType",
    "packetType",
    "project",
    "shot",
    "owner",
    "status",
    "progress",
    "isPaused",
    "creationTime",
    "startingTime",
    "endingTime",
)
#: the largest answer read; the whole queue with every field was 63 MB
MAX_ANSWER_BYTES = 256 * 1024 * 1024


class MusterFault(Exception):
    """A call that failed; ``reason`` is one of ``REASONS``."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


#: what each fault means, in words that say what to change (no text of the farm's)
REASONS = {
    "unreachable": "The Dispatcher's web server did not answer: check the address and port, and that its web "
    "server is on.",
    "timeout": "The Dispatcher's web server took too long to answer: raise the timeout or check the network.",
    "certificate": "The web server's certificate was not trusted: paste its certificate or CA, or check its name.",
    "sign_in_refused": "Muster refused the username or password.",
    "bad_answer": "The Dispatcher answered something StudioHub does not understand.",
}


class MusterClient:
    def __init__(
        self,
        *,
        base_url: str,
        username: str,
        password: str,
        timeout: float = 10,
        ca_certificate: str = "",
    ) -> None:
        self._base = base_url.rstrip("/")
        self._username = username
        self._password = password
        self._timeout = timeout
        self._ca_certificate = ca_certificate
        self._token: str | None = None

    @classmethod
    def from_configuration(cls, config: Any) -> MusterClient:
        from apps.rendering.services import secret

        return cls(
            base_url=config.base_url,
            username=config.username,
            password=secret.decrypt(config.password),
            timeout=config.timeout_seconds,
            ca_certificate=config.ca_certificate,
        )

    # -- the calls ----------------------------------------------------------------------------------------------

    def sign_in(self) -> None:
        data = self._get(
            "login", {"username": self._username, "password": self._password}, signing_in=True
        )
        token = data.get("authToken") if isinstance(data, dict) else None
        if not isinstance(token, str) or not token:
            raise MusterFault("sign_in_refused")
        self._token = token

    def templates(self) -> dict[int, str]:
        """Each template's id and name."""
        data = self._get("templates/list", {})
        rows = data.get("templates") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise MusterFault("bad_answer")
        return {
            row["id"]: str(row.get("name") or "")
            for row in rows
            if isinstance(row, dict) and isinstance(row.get("id"), int)
        }

    def jobs(self, *, top: int | None = None) -> list[dict[str, Any]]:
        """Every job and folder of the queue, oldest first, with ``JOB_FIELDS`` only."""
        params: dict[str, Any] = {"$select": ",".join(JOB_FIELDS)}
        if top is not None:
            params["$top"] = top
        return self._queue(params)

    def attributes(self, *, skip: int, top: int) -> dict[str, dict[str, Any]]:
        """The ``attributes`` of the ``top`` queue entries from position ``skip``, by job id."""
        rows = self._queue({"$select": "jobId,attributes", "$skip": skip, "$top": top})
        return {
            str(row["jobId"]): row["attributes"]
            for row in rows
            if "jobId" in row and isinstance(row.get("attributes"), dict)
        }

    # -- plumbing -----------------------------------------------------------------------------------------------

    def _queue(self, params: dict[str, Any]) -> list[dict[str, Any]]:
        data = self._get("queue/list", params)
        rows = data.get("queue") if isinstance(data, dict) else None
        if not isinstance(rows, list):
            raise MusterFault("bad_answer")
        return [row for row in rows if isinstance(row, dict)]

    def _context(self) -> ssl.SSLContext | None:
        if not self._base.startswith("https://"):
            return None
        context = ssl.create_default_context()
        if self._ca_certificate:
            context.load_verify_locations(cadata=self._ca_certificate)
        return context

    def _get(self, path: str, params: dict[str, Any], *, signing_in: bool = False) -> Any:
        if not signing_in:
            if self._token is None:
                self.sign_in()
            params = {**params, "authToken": self._token}
        if not self._base.startswith(("http://", "https://")):
            # Never file: or a custom scheme (MusterConfigurationService also refuses them).
            raise MusterFault("unreachable")
        request = Request(  # noqa: S310 - the scheme is http or https, checked just above
            f"{self._base}/api/{path}?{urlencode(params)}", headers={"Accept": "application/json"}
        )
        try:
            context = self._context()
            with urlopen(request, timeout=self._timeout, context=context) as answer:  # noqa: S310
                body = answer.read(MAX_ANSWER_BYTES + 1)
        except HTTPError as exc:
            raise MusterFault(
                "sign_in_refused" if exc.code in (401, 403) else "bad_answer"
            ) from None
        except TimeoutError:
            raise MusterFault("timeout") from None
        except ssl.SSLError:
            raise MusterFault("certificate") from None
        except URLError as exc:
            if isinstance(exc.reason, ssl.SSLError):
                raise MusterFault("certificate") from None
            if isinstance(exc.reason, TimeoutError):
                raise MusterFault("timeout") from None
            raise MusterFault("unreachable") from None
        except (OSError, ValueError):
            raise MusterFault("unreachable") from None
        if len(body) > MAX_ANSWER_BYTES:
            raise MusterFault("bad_answer")
        try:
            answer_json = json.loads(body)
        except ValueError:
            raise MusterFault("bad_answer") from None
        status = answer_json.get("ResponseStatus") if isinstance(answer_json, dict) else None
        code = status.get("Code") if isinstance(status, dict) else None
        if code != 200:
            raise MusterFault(
                "sign_in_refused" if signing_in or code in (401, 403) else "bad_answer"
            )
        return answer_json.get("ResponseData")

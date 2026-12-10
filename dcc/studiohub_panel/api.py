"""
A small StudioHub API client on the standard library (urllib), for the Python inside Nuke, Maya and Houdini.

It sends ``Authorization: Token <secret>``, the personal access token the artist made on their Account page, and JSON.
Every failure is an :class:`ApiError` with the HTTP status (0 when the server cannot be reached), the server's stable
``code`` and a sentence to show.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen

from studiohub_panel import __version__

TIMEOUT = 30


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def clean_base_url(url: str) -> str:
    """The StudioHub address as typed (``https://studiohub.example``), without a trailing slash; http or https only."""
    url = (url or "").strip().rstrip("/")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ApiError(0, "bad_address", "Type StudioHub's address, starting with https:// or http://.")
    return url


def _first(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and value:
        return _first(value[0])
    if isinstance(value, dict):
        for item in value.values():
            found = _first(item)
            if found:
                return found
    return ""


def error_of(status: int, body: Any) -> ApiError:
    """StudioHub's error bodies: ``{"detail": …, "error": {"code"}}`` or field errors (``{"path": ["…"]}``)."""
    code = ""
    message = ""
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict):
            code = str(error.get("code") or "")
        code = str(body.get("code") or code)
        message = _first(body.get("detail")) or _first({k: v for k, v in body.items() if k not in ("error", "code")})
    if status == 401:
        message = "The token was refused: it may have expired or been revoked. Make a new one on your Account page."
        code = code or "not_authenticated"
    return ApiError(status, code or "error", message or f"StudioHub answered {status}.")


class Client:
    def __init__(self, base_url: str, token: str, timeout: float = TIMEOUT):
        self.base_url = clean_base_url(base_url)
        self.token = (token or "").strip()
        self.timeout = timeout

    def request(self, method: str, path: str, params: dict | None = None, body: Any = None) -> Any:
        url = self.base_url + path
        if params:
            url += "?" + urlencode({k: v for k, v in params.items() if v is not None})
        headers = {
            "Accept": "application/json",
            "Authorization": "Token " + self.token,
            "User-Agent": "StudioHub-DCC-Panel/" + __version__,
        }
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = Request(url, data=data, headers=headers, method=method)  # noqa: S310
        try:
            # http or https only: clean_base_url checked the scheme
            with urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                raw = response.read()
        except HTTPError as exc:
            raw = exc.read()
            try:
                parsed = json.loads(raw.decode("utf-8")) if raw else None
            except ValueError:
                parsed = None
            raise error_of(exc.code, parsed) from None
        except (TimeoutError, URLError, OSError) as exc:
            reason = getattr(exc, "reason", exc)
            raise ApiError(0, "unreachable", f"StudioHub cannot be reached at {self.base_url} ({reason}).") from None
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except ValueError:
            raise ApiError(0, "not_json", f"{self.base_url} did not answer like StudioHub. Check the address.") from None

    def get(self, path: str, params: dict | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, body: Any) -> Any:
        return self.request("POST", path, body=body)

    def patch(self, path: str, body: Any) -> Any:
        return self.request("PATCH", path, body=body)

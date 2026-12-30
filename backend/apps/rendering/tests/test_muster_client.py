"""The Muster client's calls and faults, with ``urlopen`` replaced (docs/sync CR-111); no network."""

from __future__ import annotations

import json
import ssl
from email.message import Message
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

import pytest

from apps.rendering.services import muster_client
from apps.rendering.services.muster_client import JOB_FIELDS, REASONS, MusterClient, MusterFault

OK = {"Code": 200, "Time": 1798608935, "Description": "OK"}


class _Answer:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]

    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


class FakeDispatcher:
    """Answers by path; records each request's path and query."""

    def __init__(self, answers):
        self.answers = answers
        self.calls: list[tuple[str, dict[str, list[str]]]] = []

    def __call__(self, request, timeout=None, context=None):
        parts = urlsplit(request.full_url)
        path = parts.path.removeprefix("/api/")
        self.calls.append((path, parse_qs(parts.query)))
        answer = self.answers[path]
        if isinstance(answer, Exception):
            raise answer
        return _Answer(answer if isinstance(answer, bytes) else json.dumps(answer).encode())


def _ok(data):
    return {"ResponseData": data, "ResponseStatus": OK}


@pytest.fixture
def dispatcher(monkeypatch):
    fake = FakeDispatcher(
        {
            "login": _ok({"account": "studiohub", "authToken": "tok-123"}),
            "templates/list": _ok(
                {"templates": [{"id": 104, "name": "MayaRender"}, {"name": "no id"}]}
            ),
            "queue/list": _ok(
                {"queue": [{"jobId": 7, "status": 1, "attributes": {"job_file": {"value": "a"}}}]}
            ),
        }
    )
    monkeypatch.setattr(muster_client, "urlopen", fake)
    return fake


def _client(url="http://192.168.1.33:9890"):
    return MusterClient(base_url=url + "/", username="studiohub", password="pa ss&", timeout=5)


class TestCalls:
    def test_sign_in_sends_the_credentials_and_later_calls_the_token(self, dispatcher):
        client = _client()
        client.sign_in()
        client.templates()

        (login, login_query), (templates, query) = dispatcher.calls
        assert (login, login_query) == (
            "login",
            {"username": ["studiohub"], "password": ["pa ss&"]},
        )
        assert (templates, query) == ("templates/list", {"authToken": ["tok-123"]})

    def test_a_call_before_signing_in_signs_in_first(self, dispatcher):
        _client().jobs()

        assert [path for path, _ in dispatcher.calls] == ["login", "queue/list"]

    def test_the_queue_is_read_with_the_job_fields_only(self, dispatcher):
        assert _client().jobs(top=1) == [
            {"jobId": 7, "status": 1, "attributes": {"job_file": {"value": "a"}}}
        ]

        query = dispatcher.calls[-1][1]
        assert query["$select"] == [",".join(JOB_FIELDS)] and "attributes" not in JOB_FIELDS
        assert query["$top"] == ["1"]

    def test_attributes_are_read_from_a_position_with_skip_and_top_together(self, dispatcher):
        assert _client().attributes(skip=7461, top=16) == {"7": {"job_file": {"value": "a"}}}

        query = dispatcher.calls[-1][1]
        assert (query["$select"], query["$skip"], query["$top"]) == (
            ["jobId,attributes"],
            ["7461"],
            ["16"],
        )

    def test_templates_by_id(self, dispatcher):
        assert _client().templates() == {104: "MayaRender"}


class TestFaults:
    @pytest.mark.parametrize(
        ("error", "reason"),
        [
            (HTTPError("u", 401, "no", Message(), None), "sign_in_refused"),
            (HTTPError("u", 500, "no", Message(), None), "bad_answer"),
            (URLError(ConnectionRefusedError()), "unreachable"),
            (URLError(TimeoutError()), "timeout"),
            (TimeoutError(), "timeout"),
            (URLError(ssl.SSLCertVerificationError("bad cert")), "certificate"),
            (ssl.SSLError("bad"), "certificate"),
            (OSError("no route"), "unreachable"),
        ],
    )
    def test_each_failure_is_a_fault_with_a_fixed_reason(self, dispatcher, error, reason):
        dispatcher.answers["login"] = error

        with pytest.raises(MusterFault) as caught:
            _client().sign_in()

        assert caught.value.reason == reason and reason in REASONS

    def test_a_refused_sign_in_answer_is_sign_in_refused(self, dispatcher):
        dispatcher.answers["login"] = {"ResponseData": None, "ResponseStatus": {"Code": 401}}

        with pytest.raises(MusterFault) as caught:
            _client().sign_in()

        assert caught.value.reason == "sign_in_refused"

    def test_a_status_that_is_not_200_is_a_fault_even_with_data(self, dispatcher):
        dispatcher.answers["queue/list"] = {
            "ResponseData": {"queue": []},
            "ResponseStatus": {"Code": 500},
        }
        dispatcher.answers["login"] = {
            "ResponseData": {"authToken": "t"},
            "ResponseStatus": {"Code": 403},
        }

        with pytest.raises(MusterFault, match="sign_in_refused"):
            _client().sign_in()
        client = _client()
        client._token = "t"
        with pytest.raises(MusterFault, match="bad_answer"):
            client.jobs()

    def test_a_sign_in_without_a_token_is_refused(self, dispatcher):
        dispatcher.answers["login"] = _ok({"account": "studiohub"})

        with pytest.raises(MusterFault, match="sign_in_refused"):
            _client().sign_in()

    @pytest.mark.parametrize(
        "answer",
        [b"<html>Page not found</html>", _ok({"nothing": []}), {"ResponseStatus": {"Code": 500}}],
    )
    def test_an_answer_that_is_not_a_queue_is_a_bad_answer(self, dispatcher, answer):
        dispatcher.answers["queue/list"] = answer

        with pytest.raises(MusterFault) as caught:
            _client().jobs()

        assert caught.value.reason == "bad_answer"

    def test_a_fault_never_carries_the_password_the_token_or_the_address(self, dispatcher):
        dispatcher.answers["queue/list"] = HTTPError(
            "http://192.168.1.33:9890/api/queue/list?authToken=tok-123", 500, "no", Message(), None
        )

        with pytest.raises(MusterFault) as caught:
            _client().jobs()

        # ``from None``: a logged traceback does not show the HTTP error, whose URL holds the token.
        assert caught.value.__cause__ is None and caught.value.__suppress_context__
        for secret in ("pa ss&", "tok-123", "192.168.1.33"):
            assert secret not in str(caught.value) and secret not in repr(caught.value)

    def test_an_address_that_is_not_http_or_https_is_never_opened(self, dispatcher):
        client = MusterClient(base_url="file:///etc", username="u", password="p")

        with pytest.raises(MusterFault, match="unreachable"):
            client.sign_in()
        assert dispatcher.calls == []

    def test_a_certificate_that_is_not_pem_is_a_certificate_fault(self, dispatcher):
        client = MusterClient(
            base_url="https://muster:9891",
            username="u",
            password="p",
            ca_certificate="not a certificate",
        )

        with pytest.raises(MusterFault) as caught:
            client.sign_in()

        assert caught.value.reason == "certificate"

"""The client and the panel's calls, against captured answers served over real HTTP."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

import pytest

from studiohub_panel import __version__, work
from studiohub_panel.api import ApiError, Client, clean_base_url, error_of


def _task(flow):
    return flow["token_task_detail"]["body"]


def _client(server, token="secret-token"):
    return Client(server.url + "/", token)


class TestClient:
    def test_sends_the_token_and_reads_json(self, server, flow):
        server.answer("GET", "/api/v1/identity/users/me/", "token_users_me")
        user = work.me(_client(server))
        assert user["id"] == flow["token_users_me"]["body"]["id"]
        sent = server.requests[0]
        assert sent["headers"]["Authorization"] == "Token secret-token"
        assert sent["headers"]["Accept"] == "application/json"
        assert sent["headers"]["User-Agent"] == "StudioHub-DCC-Panel/" + __version__

    def test_the_address_is_http_or_https_only(self):
        assert clean_base_url(" https://studiohub.example/ ") == "https://studiohub.example"
        for bad in ("", "studiohub.example", "file:///etc/passwd", "ftp://studiohub.example", "https://"):
            with pytest.raises(ApiError) as caught:
                clean_base_url(bad)
            assert caught.value.code == "bad_address"

    def test_a_refused_token_says_to_make_a_new_one(self, server, flow):
        server.answer("GET", "/api/v1/auth/me/", "token_auth_me_401")
        with pytest.raises(ApiError) as caught:
            _client(server).get("/api/v1/auth/me/")
        assert (caught.value.status, caught.value.code) == (401, "not_authenticated")
        assert "Make a new one on your Account page" in caught.value.message

    def test_a_scope_refusal_keeps_the_server_code_and_sentence(self, server, flow):
        server.answer("GET", "/api/v1/notifications/unread-count/", "token_inbox_403")
        with pytest.raises(ApiError) as caught:
            _client(server).get("/api/v1/notifications/unread-count/")
        assert (caught.value.status, caught.value.code) == (403, "credential_scope_not_applicable")
        assert caught.value.message == "This endpoint cannot be used with a scoped API key or token."
        assert "Token for the DCC panel" in work.error_text(caught.value)

    def test_field_errors_and_bodies_that_are_not_json(self):
        assert (
            error_of(400, {"path": ["This file is not in the review folder."], "error": {"code": "validation_error"}}).message
            == "This file is not in the review folder."
        )
        assert error_of(400, {"path": ["x"], "error": {"code": "validation_error"}}).code == "validation_error"
        assert error_of(500, None).message == "StudioHub answered 500."

    def test_unreachable_and_not_studiohub(self, server):
        server.routes[("GET", "/api/v1/identity/users/me/")] = (200, b"<html>a proxy page</html>")
        with pytest.raises(ApiError) as caught:
            work.me(_client(server))
        assert caught.value.code == "not_json"
        url = server.url
        server.http.shutdown()
        server.http.server_close()
        with pytest.raises(ApiError) as caught:
            work.me(Client(url, "t", timeout=2))
        assert (caught.value.status, caught.value.code) == (0, "unreachable")
        assert url in caught.value.message


class TestMyWork:
    def test_four_sections_by_status_each_by_due_date(self, server, flow):
        server.answer("GET", "/api/v1/tasks/", "token_my_tasks")
        sections = work.my_work(_client(server), "user-1", search="  comp ")
        assert [(s["title"], s["status"]) for s in sections] == [
            ("Fix first", "Retake"),
            ("Working on", "In Progress"),
            ("Up next", "Not Started"),
            ("Waiting for review", "Pending Review"),
        ]
        asked = [parse_qs(urlsplit(r["path"]).query) for r in server.requests]
        assert [q["status"] for q in asked] == [["Retake"], ["In Progress"], ["Not Started"], ["Pending Review"]]
        assert all(q["assignee_id"] == ["user-1"] and q["ordering"] == ["due_date"] and q["page_size"] == ["50"] and q["search"] == ["comp"] for q in asked)
        assert [t["code"] for t in sections[2]["tasks"]] == ["DCC_SH0010_COMP"]
        assert sections[2]["more"] == 0

    def test_no_search_sends_none_and_more_counts_the_rest(self, server, flow):
        page = dict(flow["token_my_tasks"]["body"], count=73)
        server.routes[("GET", "/api/v1/tasks/")] = (200, page)
        sections = work.my_work(_client(server), "user-1", search=" ")
        assert "search" not in parse_qs(urlsplit(server.requests[0]["path"]).query, keep_blank_values=True)
        assert sections[0]["more"] == 72


class TestTask:
    def test_the_work_folder_for_each_computer(self, server, flow):
        tid = _task(flow)["id"]
        server.answer("GET", f"/api/v1/tasks/{tid}/", "token_task_detail")
        detail = work.task(_client(server), tid)
        assert work.work_folder(detail, "linux") == "/mnt/projects/DCC/DCC_SQ010/DCC_SH0010/Compositing"
        assert work.work_folder(detail, "darwin") == "/Volumes/projects/DCC/DCC_SQ010/DCC_SH0010/Compositing"
        assert work.work_folder(detail, "win32") == "P:\\DCC\\DCC_SQ010\\DCC_SH0010\\Compositing"
        assert work.work_folder(dict(detail, work_path=None), "linux") == ""
        assert work.work_folder(dict(detail, work_path={"linux": "", "windows": "P:\\x", "mac": ""}), "linux") == ""

    def test_start_moves_it_to_in_progress(self, server, flow):
        tid = _task(flow)["id"]
        server.answer("PATCH", f"/api/v1/tasks/{tid}/", "token_task_starts")
        assert work.start(_client(server), tid)["status"] == "In Progress"
        assert server.requests[0]["body"] == {"status": "In Progress"}
        assert server.requests[0]["headers"]["Content-Type"] == "application/json"

    def test_submits_a_movie_by_path_with_notes(self, server, flow):
        tid = _task(flow)["id"]
        server.answer("GET", f"/api/v1/tasks/{tid}/renders/", "token_task_renders")
        server.answer("POST", f"/api/v1/tasks/{tid}/submit/", "token_submits_path")
        newest = work.renders(_client(server), tid)["renders"][0]
        version = work.submit(_client(server), tid, newest, "  From Nuke ")
        assert version["code"] == "DCC_SH0010_V001"
        assert server.requests[1]["body"] == {"path": "DCC_SQ010/DCC_SH0010/Compositing/dcc_sh0010_comp_v001.mov", "notes": "From Nuke"}

    def test_a_sequence_sends_its_frames_and_no_empty_notes(self, server, flow):
        tid = _task(flow)["id"]
        server.answer("POST", f"/api/v1/tasks/{tid}/submit/", "token_submits_path")
        sequence = {"path": "SQ/SH/v002/comp_v002.%04d.exr", "first_frame": 1001, "last_frame": 1048}
        work.submit(_client(server), tid, sequence, "   ")
        assert server.requests[0]["body"] == {"path": "SQ/SH/v002/comp_v002.%04d.exr", "first_frame": 1001, "last_frame": 1048}

    def test_a_refused_submit_says_why(self, server, flow):
        tid = _task(flow)["id"]
        server.routes[("POST", f"/api/v1/tasks/{tid}/submit/")] = (
            403,
            {"detail": "This task is assigned to someone else.", "error": {"code": "not_your_task"}},
        )
        with pytest.raises(ApiError) as caught:
            work.submit(_client(server), tid, {"path": "x.mov"})
        assert work.error_text(caught.value) == "This task is not yours."


class TestLabels:
    def test_render_and_task_lines(self, flow):
        movie = flow["token_task_renders"]["body"]["renders"][0]
        assert work.render_label(movie) == "dcc_sh0010_comp_v001.mov"
        assert (
            work.render_label({"name": "comp.%04d.exr", "first_frame": 1001, "last_frame": 1048, "frames": 46, "missing": 2})
            == "comp.%04d.exr (1001-1048, 46 frames, 2 missing)"
        )
        row = flow["token_my_tasks"]["body"]["results"][0]
        assert work.describe(dict(row, due_date="2026-12-12")) == "DCC_SH0010_COMP · Comp · DCC_SH0010 · due 2026-12-12"
        assert work.describe(dict(row, due_date=None, entity_code="")) == "DCC_SH0010_COMP · Comp"

    def test_os_keys_and_a_missing_folder(self, tmp_path):
        assert [work.os_key(p) for p in ("win32", "darwin", "linux")] == ["windows", "mac", "linux"]
        with pytest.raises(ApiError) as caught:
            work.open_folder(str(tmp_path / "not-here"))
        assert caught.value.code == "folder_missing"
        with pytest.raises(ApiError):
            work.open_folder("")

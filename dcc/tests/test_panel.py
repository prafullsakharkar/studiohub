"""The Qt panel, offscreen, against captured answers served over real HTTP. Skipped where no PySide is installed."""

from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6" if os.environ.get("STUDIOHUB_QT", "6") == "6" else "PySide2")

from studiohub_panel.panel import Panel, SubmitDialog  # noqa: E402
from studiohub_panel.qt import QtCore, QtWidgets  # noqa: E402

LINUX_FOLDER = "/mnt/projects/DCC/DCC_SQ010/DCC_SH0010/Compositing"


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Store:
    """``config`` without a file: what was loaded, saved and forgotten."""

    def __init__(self, url="", token=""):
        self.saved = {"url": url, "token": token}
        self.saves: list = []
        self.forgotten = 0

    def load(self):
        return dict(self.saved)

    def save(self, url, token):
        self.saves.append((url, token))
        self.saved = {"url": url, "token": token}

    def forget(self):
        self.forgotten += 1
        self.saved["token"] = ""


@pytest.fixture
def studio(server, flow):
    """The captured answers for the artist's task: who they are, My Work, the task, starting, renders, submitting."""
    tid = flow["token_task_detail"]["body"]["id"]
    server.answer("GET", "/api/v1/identity/users/me/", "token_users_me")
    server.answer("GET", "/api/v1/tasks/", "token_my_tasks")
    server.answer("GET", f"/api/v1/tasks/{tid}/", "token_task_detail")
    server.answer("PATCH", f"/api/v1/tasks/{tid}/", "token_task_starts")
    server.answer("GET", f"/api/v1/tasks/{tid}/renders/", "token_task_renders")
    server.answer("POST", f"/api/v1/tasks/{tid}/submit/", "token_submits_path")
    return tid


def _signed_in(app, server, store=None):
    store = store or Store(url=server.url, token="secret")
    return Panel(store=store), store


def _heads(panel):
    return [panel.tree.topLevelItem(i).text(0) for i in range(panel.tree.topLevelItemCount())]


def _select(panel, code):
    for i in range(panel.tree.topLevelItemCount()):
        head = panel.tree.topLevelItem(i)
        for j in range(head.childCount()):
            if head.child(j).text(0).startswith(code):
                panel.tree.setCurrentItem(head.child(j))
                return head.child(j)
    raise AssertionError(code + " is not listed")


def _requests(server, method, part=""):
    return [r for r in server.requests if r["method"] == method and part in r["path"]]


class TestSignIn:
    def test_nothing_saved_asks_for_the_token_with_the_studios_address(self, app, server):
        panel = Panel(store=Store(url="https://studiohub.example"))
        assert panel.pages.currentIndex() == 0
        assert panel.url.text() == "https://studiohub.example"
        assert panel.token.echoMode() == QtWidgets.QLineEdit.Password
        assert server.requests == []

    def test_a_pasted_token_is_checked_saved_and_cleared(self, app, server, studio, flow):
        store = Store()
        panel = Panel(store=store)
        panel.url.setText(server.url + "/")
        panel.token.setText("  pasted-token ")
        panel.sign_in_button.click()
        assert store.saves == [(server.url, "pasted-token")], "saved as checked, without the slash or spaces"
        assert panel.token.text() == ""
        assert panel.pages.currentIndex() == 1
        assert panel.who.text() == "Signed in as " + flow["token_users_me"]["body"]["display_name"]
        assert server.requests[0]["headers"]["Authorization"] == "Token pasted-token"

    def test_a_saved_token_signs_in_without_saving_again(self, app, server, studio):
        panel, store = _signed_in(app, server)
        assert panel.pages.currentIndex() == 1
        assert store.saves == []

    def test_a_refused_token_stays_on_sign_in_and_is_not_saved(self, app, server, flow):
        server.answer("GET", "/api/v1/identity/users/me/", "token_auth_me_401")
        store = Store()
        panel = Panel(store=store)
        panel.url.setText(server.url)
        panel.token.setText("old")
        panel.sign_in_button.click()
        assert panel.pages.currentIndex() == 0
        assert "Make a new one on your Account page" in panel.sign_in_message.text()
        assert store.saves == []

    def test_a_bad_address_says_so(self, app, server):
        panel = Panel(store=Store())
        panel.url.setText("studiohub.example")
        panel.token.setText("t")
        panel.sign_in_button.click()
        assert panel.sign_in_message.text() == "Type StudioHub's address, starting with https:// or http://."
        assert server.requests == []

    def test_sign_out_forgets_the_token(self, app, server, studio):
        panel, store = _signed_in(app, server)
        panel.sign_out()
        assert store.forgotten == 1
        assert panel.pages.currentIndex() == 0
        assert panel.tree.topLevelItemCount() == 0


class TestMyWork:
    def test_four_sections_with_counts_and_the_task_under_up_next(self, app, server, studio):
        panel, _ = _signed_in(app, server)
        assert _heads(panel) == ["Fix first (1)", "Working on (1)", "Up next (1)", "Waiting for review (1)"]
        head = panel.tree.topLevelItem(2)
        row = head.child(0)
        assert (row.text(0), row.text(1), row.text(2)) == ("DCC_SH0010_COMP · Comp · DCC_SH0010", "DCC", "Not Started")
        assert not (head.flags() & QtCore.Qt.ItemIsSelectable), "a section's heading cannot be picked"

    def test_more_than_one_page_says_where_the_rest_is_and_search_is_sent(self, app, server, studio, flow):
        server.routes[("GET", "/api/v1/tasks/")] = (200, dict(flow["token_my_tasks"]["body"], count=51))
        panel, _ = _signed_in(app, server)
        panel.search.setText("comp")
        panel.refresh()
        head = panel.tree.topLevelItem(0)
        assert head.text(0) == "Fix first (51)"
        assert head.child(1).text(0) == "50 more: search, or open My Work in StudioHub"
        assert "search=comp" in _requests(server, "GET", "/api/v1/tasks/?")[-1]["path"]

    def test_nothing_picked_nothing_to_do(self, app, server, studio):
        panel, _ = _signed_in(app, server)
        assert not any(b.isEnabled() for b in (panel.open_button, panel.copy_button, panel.start_button, panel.submit_button))


class TestTaskActions:
    @pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the captured Linux path")
    def test_picking_a_task_shows_its_folder_and_copies_it(self, app, server, studio):
        panel, _ = _signed_in(app, server)
        _select(panel, "DCC_SH0010_COMP")
        assert panel.folder.text() == "Work folder: " + LINUX_FOLDER
        assert panel.open_button.isEnabled() and panel.copy_button.isEnabled()
        assert panel.start_button.isEnabled() and panel.submit_button.isEnabled()
        panel.copy_button.click()
        assert QtWidgets.QApplication.clipboard().text() == LINUX_FOLDER
        panel.tree.clearSelection()
        _select(panel, "DCC_SH0010_COMP")
        assert len(_requests(server, "GET", f"/api/v1/tasks/{studio}/")) == 1, "a task's detail is read once"

    def test_no_folder_for_this_computer(self, app, server, studio, flow):
        server.routes[("GET", f"/api/v1/tasks/{studio}/")] = (200, dict(flow["token_task_detail"]["body"], work_path=None))
        panel, _ = _signed_in(app, server)
        _select(panel, "DCC_SH0010_COMP")
        assert panel.folder.text() == "This task has no work folder for this computer."
        assert not panel.open_button.isEnabled() and not panel.copy_button.isEnabled()

    def test_start_moves_it_and_says_so(self, app, server, studio):
        panel, _ = _signed_in(app, server)
        _select(panel, "DCC_SH0010_COMP")
        panel.start_button.click()
        assert _requests(server, "PATCH")[0]["body"] == {"status": "In Progress"}
        assert panel.message.text() == "DCC_SH0010_COMP is in progress."

    def test_only_a_not_started_task_starts_and_a_waiting_one_is_not_submitted(self, app, server, studio, flow):
        rows = flow["token_my_tasks"]["body"]
        waiting = dict(rows["results"][0], status="Pending Review")
        server.routes[("GET", "/api/v1/tasks/")] = (200, dict(rows, results=[waiting]))
        panel, _ = _signed_in(app, server)
        _select(panel, "DCC_SH0010_COMP")
        assert not panel.start_button.isEnabled()
        assert not panel.submit_button.isEnabled()
        working = dict(rows["results"][0], status="Retake")
        server.routes[("GET", "/api/v1/tasks/")] = (200, dict(rows, results=[working]))
        panel.refresh()
        _select(panel, "DCC_SH0010_COMP")
        assert not panel.start_button.isEnabled()
        assert panel.submit_button.isEnabled()

    def test_a_refused_start_says_why(self, app, server, studio):
        server.routes[("PATCH", f"/api/v1/tasks/{studio}/")] = (403, {"detail": "This task is assigned to someone else.", "error": {"code": "not_your_task"}})
        panel, _ = _signed_in(app, server)
        _select(panel, "DCC_SH0010_COMP")
        panel.start_button.click()
        assert panel.message.text() == "This task is not yours."

    def test_a_submit_that_went_through_is_reported(self, app, server, studio):
        class Accepted:
            def __init__(self, client, row, parent):
                self.version = {"code": "DCC_SH0010_V001"}
                self.row = row

            def exec(self):
                return 1

        store = Store(url=server.url, token="secret")
        panel = Panel(store=store, submit_dialog=Accepted)
        _select(panel, "DCC_SH0010_COMP")
        panel.submit_button.click()
        assert panel.message.text() == "Submitted DCC_SH0010_V001: its review copy is being made."


class TestSubmitDialog:
    def _client(self, server):
        from studiohub_panel.api import Client

        return Client(server.url, "secret")

    def test_the_newest_render_is_chosen_and_sent_with_the_notes(self, app, server, studio, flow):
        row = flow["token_my_tasks"]["body"]["results"][0]
        dialog = SubmitDialog(self._client(server), row)
        assert dialog.renders.count() == 1
        assert dialog.renders.currentText() == "dcc_sh0010_comp_v001.mov"
        assert dialog.submit_button.isEnabled()
        dialog.notes.setPlainText("Fixed the edge")
        dialog.submit_button.click()
        assert _requests(server, "POST")[0]["body"] == {"path": "DCC_SQ010/DCC_SH0010/Compositing/dcc_sh0010_comp_v001.mov", "notes": "Fixed the edge"}
        assert dialog.version["code"] == "DCC_SH0010_V001"
        assert dialog.result() == QtWidgets.QDialog.Accepted

    @pytest.mark.parametrize(
        ("answer", "says"),
        [
            ({"available": False, "truncated": False, "renders": []}, "This project names no render folder on studio storage."),
            ({"available": True, "truncated": False, "renders": []}, "No render was found in this task's folder yet."),
        ],
        ids=["no-render-folder", "no-render"],
    )
    def test_nothing_to_submit(self, app, server, studio, flow, answer, says):
        server.routes[("GET", f"/api/v1/tasks/{studio}/renders/")] = (200, answer)
        dialog = SubmitDialog(self._client(server), flow["token_my_tasks"]["body"]["results"][0])
        assert dialog.message.text().startswith(says)
        assert not dialog.submit_button.isEnabled()

    def test_a_large_folder_and_a_refused_submit(self, app, server, studio, flow):
        answer = dict(flow["token_task_renders"]["body"], truncated=True)
        server.routes[("GET", f"/api/v1/tasks/{studio}/renders/")] = (200, answer)
        refused = {"path": ["This file is not in the review folder."], "error": {"code": "validation_error"}}
        server.routes[("POST", f"/api/v1/tasks/{studio}/submit/")] = (400, refused)
        dialog = SubmitDialog(self._client(server), flow["token_my_tasks"]["body"]["results"][0])
        assert dialog.message.text() == "The folder is large: only part of it was read."
        dialog.submit_button.click()
        assert dialog.message.text() == "This file is not in the review folder."
        assert dialog.version is None


class TestHosts:
    def test_one_window_however_often_the_menu_is_picked(self, app, tmp_path, monkeypatch):
        from studiohub_panel import hosts

        monkeypatch.setenv("STUDIOHUB_PANEL_CONFIG", str(tmp_path / "panel.json"))
        monkeypatch.setattr(hosts, "_window", None)
        first = hosts.show()
        assert hosts.show() is first
        assert first.isVisible() and first.pages.currentIndex() == 0
        first.close()

    def test_maya_s_main_window_is_found_by_its_name(self, app):
        from studiohub_panel import hosts

        maya = QtWidgets.QMainWindow()
        maya.setObjectName("MayaWindow")
        try:
            assert hosts.main_window() is maya
        finally:
            maya.setObjectName("")
            maya.deleteLater()

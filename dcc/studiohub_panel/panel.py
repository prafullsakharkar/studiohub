"""
The panel: sign in with a token once, then My Work's sections. A task's work folder opens or is copied, a Not Started
task starts, and a task in one of the working statuses is submitted for review with a render from its folder on studio
storage, the newest first. Each call is short and made on the spot, with a wait cursor.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from studiohub_panel import config, work
from studiohub_panel.api import ApiError, Client
from studiohub_panel.qt import QtCore, QtGui, QtWidgets

ROLE = QtCore.Qt.UserRole


def _exec(dialog: Any) -> int:
    run = getattr(dialog, "exec", None) or dialog.exec_
    return run()


class _Busy:
    def __enter__(self) -> None:
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)

    def __exit__(self, *_: Any) -> None:
        QtWidgets.QApplication.restoreOverrideCursor()


class SubmitDialog(QtWidgets.QDialog):
    """Pick a render (the newest is chosen), write a note, submit."""

    def __init__(self, client: Client, row: dict, parent: Any = None):
        super().__init__(parent)
        self.client = client
        self.row = row
        self.version: dict | None = None
        self.setWindowTitle("Submit {} for review".format(row.get("code", "")))
        layout = QtWidgets.QVBoxLayout(self)
        self.renders = QtWidgets.QComboBox()
        self.renders.setAccessibleName("Render")
        self.notes = QtWidgets.QPlainTextEdit()
        self.notes.setAccessibleName("Notes")
        self.notes.setPlaceholderText("What changed (optional)")
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        self.submit_button = QtWidgets.QPushButton("Submit for review")
        self.submit_button.clicked.connect(self._submit)
        cancel = QtWidgets.QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        layout.addWidget(QtWidgets.QLabel("Render on studio storage"))
        layout.addWidget(self.renders)
        layout.addWidget(self.notes)
        layout.addWidget(self.message)
        buttons = QtWidgets.QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(cancel)
        buttons.addWidget(self.submit_button)
        layout.addLayout(buttons)
        self.rows: list = []
        self._load()

    def _load(self) -> None:
        try:
            with _Busy():
                found = work.renders(self.client, self.row["id"])
        except ApiError as error:
            self._refuse(work.error_text(error))
            return
        if not found.get("available"):
            self._refuse("This project names no render folder on studio storage. Submit from StudioHub in the browser.")
            return
        self.rows = list(found.get("renders") or [])
        if not self.rows:
            self._refuse("No render was found in this task's folder yet.")
            return
        for render in self.rows:
            self.renders.addItem(work.render_label(render), render["path"])
        if found.get("truncated"):
            self.message.setText("The folder is large: only part of it was read.")

    def _refuse(self, text: str) -> None:
        self.message.setText(text)
        self.submit_button.setEnabled(False)

    def _submit(self) -> None:
        render = self.rows[self.renders.currentIndex()]
        try:
            with _Busy():
                self.version = work.submit(self.client, self.row["id"], render, self.notes.toPlainText())
        except ApiError as error:
            self.message.setText(work.error_text(error))
            return
        self.accept()


class Panel(QtWidgets.QWidget):
    def __init__(self, parent: Any = None, client_factory: Callable[[str, str], Client] = Client, store: Any = config, submit_dialog: Any = SubmitDialog):
        super().__init__(parent)
        self.setWindowTitle("StudioHub: My Work")
        self.client_factory = client_factory
        self.store = store
        self.submit_dialog = submit_dialog
        self.client: Client | None = None
        self.user: dict = {}
        self.details: dict = {}
        self.pages = QtWidgets.QStackedLayout(self)
        self.pages.addWidget(self._sign_in_page())
        self.pages.addWidget(self._work_page())
        saved = self.store.load()
        self.url.setText(saved["url"])
        if saved["url"] and saved["token"]:
            self._sign_in(saved["url"], saved["token"], save=False)

    # ---------------------------------------------------------------- sign in

    def _sign_in_page(self) -> Any:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        intro = QtWidgets.QLabel(
            "Sign in with a personal access token: on StudioHub, open your Account page, Tokens, and press Token for the DCC panel. Paste the token here once."
        )
        intro.setWordWrap(True)
        self.url = QtWidgets.QLineEdit()
        self.url.setAccessibleName("StudioHub address")
        self.url.setPlaceholderText("https://studiohub.example")
        self.token = QtWidgets.QLineEdit()
        self.token.setAccessibleName("Token")
        self.token.setEchoMode(QtWidgets.QLineEdit.Password)
        self.sign_in_button = QtWidgets.QPushButton("Sign in")
        self.sign_in_button.clicked.connect(lambda: self._sign_in(self.url.text(), self.token.text(), save=True))
        self.sign_in_message = QtWidgets.QLabel()
        self.sign_in_message.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(QtWidgets.QLabel("StudioHub address"))
        layout.addWidget(self.url)
        layout.addWidget(QtWidgets.QLabel("Token"))
        layout.addWidget(self.token)
        layout.addWidget(self.sign_in_button)
        layout.addWidget(self.sign_in_message)
        layout.addStretch(1)
        return page

    def _sign_in(self, url: str, token: str, save: bool) -> None:
        try:
            client = self.client_factory(url, token)
            with _Busy():
                user = work.me(client)
        except ApiError as error:
            self.sign_in_message.setText(error.message)
            self.pages.setCurrentIndex(0)
            return
        if save:
            self.store.save(client.base_url, client.token)
        self.client, self.user = client, user
        self.token.clear()
        self.sign_in_message.clear()
        self.who.setText("Signed in as {}".format(user.get("display_name") or user.get("email") or ""))
        self.pages.setCurrentIndex(1)
        self.refresh()

    def sign_out(self) -> None:
        self.store.forget()
        self.client, self.user, self.details = None, {}, {}
        self.tree.clear()
        self.pages.setCurrentIndex(0)

    # ---------------------------------------------------------------- my work

    def _work_page(self) -> Any:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        top = QtWidgets.QHBoxLayout()
        self.who = QtWidgets.QLabel()
        self.search = QtWidgets.QLineEdit()
        self.search.setAccessibleName("Search my tasks")
        self.search.setPlaceholderText("Search my tasks")
        self.search.returnPressed.connect(self.refresh)
        refresh = QtWidgets.QPushButton("Refresh")
        refresh.clicked.connect(self.refresh)
        sign_out = QtWidgets.QPushButton("Sign out")
        sign_out.clicked.connect(self.sign_out)
        top.addWidget(self.who, 1)
        top.addWidget(self.search)
        top.addWidget(refresh)
        top.addWidget(sign_out)
        self.tree = QtWidgets.QTreeWidget()
        self.tree.setHeaderLabels(["Task", "Project", "Status", "Due"])
        self.tree.setAccessibleName("My Work")
        self.tree.itemSelectionChanged.connect(self._selected)
        self.folder = QtWidgets.QLabel()
        self.folder.setWordWrap(True)
        self.folder.setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
        actions = QtWidgets.QHBoxLayout()
        self.open_button = QtWidgets.QPushButton("Open work folder")
        self.open_button.clicked.connect(self._open_folder)
        self.copy_button = QtWidgets.QPushButton("Copy folder path")
        self.copy_button.clicked.connect(self._copy_folder)
        self.start_button = QtWidgets.QPushButton("Start")
        self.start_button.clicked.connect(self._start)
        self.submit_button = QtWidgets.QPushButton("Submit for review…")
        self.submit_button.clicked.connect(self._submit)
        for button in (self.open_button, self.copy_button, self.start_button, self.submit_button):
            actions.addWidget(button)
        self.message = QtWidgets.QLabel()
        self.message.setWordWrap(True)
        layout.addLayout(top)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.folder)
        layout.addLayout(actions)
        layout.addWidget(self.message)
        self._enable(None)
        return page

    def refresh(self, keep_message: bool = False) -> None:
        if self.client is None:
            return
        if not keep_message:
            self.message.clear()
        try:
            with _Busy():
                sections = work.my_work(self.client, str(self.user.get("id", "")), self.search.text())
        except ApiError as error:
            self.message.setText(work.error_text(error))
            return
        self.tree.clear()
        self.details = {}
        for section in sections:
            head = QtWidgets.QTreeWidgetItem(["{} ({})".format(section["title"], len(section["tasks"]) + section["more"])])
            head.setFlags(QtCore.Qt.ItemIsEnabled)
            self.tree.addTopLevelItem(head)
            for row in section["tasks"]:
                item = QtWidgets.QTreeWidgetItem(
                    [work.describe(row), str(row.get("project_code") or ""), str(row.get("status") or ""), str(row.get("due_date") or "")]
                )
                item.setData(0, ROLE, row)
                head.addChild(item)
            if section["more"]:
                more = QtWidgets.QTreeWidgetItem(["{} more: search, or open My Work in StudioHub".format(section["more"])])
                more.setFlags(QtCore.Qt.ItemIsEnabled)
                head.addChild(more)
            head.setExpanded(True)
        self._enable(None)

    def selected(self) -> dict | None:
        items = self.tree.selectedItems()
        row = items[0].data(0, ROLE) if items else None
        return row if isinstance(row, dict) else None

    def _selected(self) -> None:
        row = self.selected()
        if row is None or self.client is None:
            self._enable(None)
            return
        if row["id"] not in self.details:
            try:
                with _Busy():
                    self.details[row["id"]] = work.task(self.client, row["id"])
            except ApiError as error:
                self.message.setText(work.error_text(error))
                self.details[row["id"]] = {}
        self._enable(row)

    def _enable(self, row: dict | None) -> None:
        path = work.work_folder(self.details.get(row["id"], {})) if row else ""
        self.folder.setText(("Work folder: " + path) if path else ("This task has no work folder for this computer." if row else ""))
        self.open_button.setEnabled(bool(path))
        self.copy_button.setEnabled(bool(path))
        self.start_button.setEnabled(bool(row) and row.get("status") == "Not Started")
        self.submit_button.setEnabled(bool(row) and row.get("status") in work.SUBMITTABLE)

    def _open_folder(self) -> None:
        row = self.selected()
        try:
            work.open_folder(work.work_folder(self.details.get(row["id"], {})) if row else "")
        except ApiError as error:
            self.message.setText(error.message)

    def _copy_folder(self) -> None:
        row = self.selected()
        path = work.work_folder(self.details.get(row["id"], {})) if row else ""
        if path:
            QtGui.QGuiApplication.clipboard().setText(path)
            self.message.setText("Copied " + path)

    def _start(self) -> None:
        row = self.selected()
        if row is None or self.client is None:
            return
        try:
            with _Busy():
                work.start(self.client, row["id"])
        except ApiError as error:
            self.message.setText(work.error_text(error))
            return
        self.message.setText("{} is in progress.".format(row.get("code", "")))
        self.refresh(keep_message=True)

    def _submit(self) -> None:
        row = self.selected()
        if row is None or self.client is None:
            return
        dialog = self.submit_dialog(self.client, row, self)
        if _exec(dialog) and dialog.version:
            self.message.setText("Submitted {}: its review copy is being made.".format(dialog.version.get("code", "")))
            self.refresh(keep_message=True)

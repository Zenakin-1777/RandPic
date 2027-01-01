"""Choosing the app password, and unlocking with it."""

from __future__ import annotations

import math

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from randpic import APP_NAME
from randpic.services import Services
from randpic.storage import app_lock
from randpic.ui.widgets import button, centered, confirm, label


class _PasswordPage(QWidget):
    """A narrow column in the middle of the window."""

    def __init__(self, title: str, text: str) -> None:
        super().__init__()
        content = QWidget()
        self.column = QVBoxLayout(content)
        self.column.setSpacing(12)
        self.column.addWidget(label(title, "title"))
        self.column.addWidget(label(text, "muted", wrap=True))
        self.message = label("", "error", wrap=True)
        outer = QVBoxLayout(self)
        outer.addStretch(2)
        outer.addLayout(centered(content, 380))
        outer.addStretch(3)

    def password_field(self, placeholder: str) -> QLineEdit:
        field = QLineEdit()
        field.setEchoMode(QLineEdit.EchoMode.Password)
        field.setPlaceholderText(placeholder)
        field.setAccessibleName(placeholder)
        self.column.addWidget(field)
        return field


class SetPasswordPage(_PasswordPage):
    done = pyqtSignal()

    def __init__(self, services: Services) -> None:
        super().__init__(
            "Choose a password",
            f"{APP_NAME} asks for it when it starts and after it locks. "
            "If you forget it, the app has to be set up again.",
        )
        self._services = services
        self._first = self.password_field("Password")
        self._second = self.password_field("Password again")
        self.column.addWidget(self.message)
        self._submit = button("Set password", self._save, "primary")
        self.column.addWidget(self._submit)
        self._first.returnPressed.connect(self._second.setFocus)
        self._second.returnPressed.connect(self._save)
        self.setFocusProxy(self._first)

    def _save(self) -> None:
        password = self._first.text()
        if len(password) < app_lock.MIN_PASSWORD_LENGTH:
            self.message.setText(f"Use at least {app_lock.MIN_PASSWORD_LENGTH} characters.")
            return
        if password != self._second.text():
            self.message.setText("The two passwords don't match.")
            return
        # Without a password on record, anything left over belongs to a setup that was reset or
        # tampered with. Clearing it keeps deleting the settings file from bypassing the lock.
        self._services.erase_everything()
        self._submit.setEnabled(False)

        def created(state: app_lock.LockState) -> None:
            self._services.store.update(lock=state)
            self.done.emit()

        self._services.tasks.submit(lambda _: app_lock.create(password), created)


class LoginPage(_PasswordPage):
    unlocked = pyqtSignal()
    reset = pyqtSignal()

    def __init__(self, services: Services) -> None:
        super().__init__(f"Unlock {APP_NAME}", "Enter your app password to see your playlists.")
        self._services = services
        self._field = self.password_field("Password")
        self.column.addWidget(self.message)
        self._submit = button("Unlock", self._try, "primary")
        self.column.addWidget(self._submit)
        self.column.addWidget(button("Forgot password?", self._forgot, "link"))
        self._field.returnPressed.connect(self._try)
        self._clock = QTimer(self)
        self._clock.setInterval(500)
        self._clock.timeout.connect(self._show_wait)
        self.setFocusProxy(self._field)
        self._show_wait()

    def _try(self) -> None:
        state = self._services.store.config.lock
        password = self._field.text()
        if state is None or not password or not self._submit.isEnabled():
            return
        self._submit.setEnabled(False)

        def checked(result: tuple[bool, app_lock.LockState]) -> None:
            accepted, new_state = result
            self._services.store.update(lock=new_state)
            self._submit.setEnabled(True)
            self._field.clear()
            if accepted:
                self.message.clear()
                self.unlocked.emit()
            else:
                self.message.setText("That password isn't right.")
                self._show_wait()

        self._services.tasks.submit(lambda _: app_lock.attempt(state, password), checked)

    def _show_wait(self) -> None:
        state = self._services.store.config.lock
        seconds = math.ceil(app_lock.seconds_until_allowed(state)) if state else 0
        self._field.setEnabled(seconds == 0)
        self._submit.setEnabled(seconds == 0)
        if seconds:
            self.message.setText(f"Too many wrong passwords. Try again in {seconds} s.")
            self._clock.start()
        elif self._clock.isActive():
            self._clock.stop()
            self.message.clear()
            self._field.setFocus()

    def _forgot(self) -> None:
        if confirm(
            self,
            "Set up RandPic again?",
            "This erases the server connection, all playlists and stored images on this computer. "
            "Nothing changes on the server.",
            "Erase and start over",
        ):
            self._services.erase_everything()
            self.reset.emit()

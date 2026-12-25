"""Local, opt-in recovery key verification and enrollment before a firmware change.

Only the system's cryptsetup or cryptenroll runs as administrator. Key
material stays outside the Settings helper protocol.
"""
import gettext
import os
from pathlib import Path
import re
import resource
import subprocess
import sys


tr = gettext.translation("monet", localedir=Path(__file__).resolve().parents[2] / "locale",
                         fallback=True).gettext
PKEXEC = "/usr/bin/pkexec"
ENROLL = "/usr/bin/systemd-cryptenroll"
CRYPTSETUP = "/usr/bin/cryptsetup"


def system_volume():
    """Only the live Monet root on one directly mapped TPM-backed LUKS partition."""
    try:
        words = Path("/proc/cmdline").read_text().split()
        ids = [w.split("=", 1)[1].removeprefix("luks-") for w in words if w.startswith("rd.luks.uuid=")]
        if len(ids) != 1 or not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", ids[0]):
            return None
        uuid = ids[0]
        if (f"rd.luks.options={uuid}=tpm2-device=auto" not in words
                or any(w.startswith("rd.luks.key=") for w in words)):
            return None
        mapper = "/dev/mapper/luks-" + uuid
        root = subprocess.check_output(["/usr/bin/findmnt", "-no", "SOURCE", "/sysroot"],
                                       text=True, timeout=3).strip().split("[", 1)[0]
        if root != mapper:
            return None
        chain = subprocess.check_output(["/usr/bin/lsblk", "-snr", "-o", "TYPE,FSTYPE,UUID,PATH", root],
                                        text=True, timeout=3).splitlines()
        if len(chain) != 3 or not chain[0].startswith("crypt ") or not chain[2].startswith("disk "):
            return None
        kind, fs, parent_id, parent = chain[1].split()
        node = Path("/dev/disk/by-uuid") / uuid
        if ((kind, fs, parent_id) == ("part", "crypto_LUKS", uuid)
                and node.is_block_device() and node.resolve(strict=True) == Path(parent)):
            return str(node)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return None


def command(volume):
    # No paths supplied by the UI. Recheck the live mapping on confirmation.
    if not volume or volume != system_volume():
        return None
    return [PKEXEC, "--disable-internal-agent", ENROLL, "--unlock-tpm2-device=auto",
            "--recovery-key", volume]


def recovery_text(output):
    if not re.fullmatch(rb"[a-z]{8}(?:-[a-z]{8}){7}\n?", output):
        return ""
    return output.strip().decode("ascii")


def check_command(volume):
    # Never accept a device or a key on the command line. Require the supplied
    # key, even if a TPM plugin could otherwise unlock this volume automatically.
    if not volume or volume != system_volume():
        return None
    return [PKEXEC, "--disable-internal-agent", CRYPTSETUP, "open", "--type=luks2",
            "--test-passphrase", "--disable-external-tokens", "--tries=1", "--key-file=-", volume]


def check_window(volume):
    from PySide6.QtCore import QProcess, Qt
    from PySide6.QtGui import QRegularExpressionValidator
    from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout

    class Check(QDialog):
        busy = False

        def reject(self):
            if not self.busy:
                field.setText("")
                super().reject()

    dialog = Check()
    dialog.setWindowTitle(tr("Disk recovery key"))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(26, 22, 26, 22)
    layout.setSpacing(16)
    title = tr("Check a saved key")
    heading = QLabel(title)
    font = heading.font()
    font.setBold(True)
    font.setPointSize(16)
    heading.setFont(font)
    layout.addWidget(heading)
    instructions = tr("Enter the eight groups from your Monet recovery key. Dashes are optional. This checks the key locally without restarting or changing your keys.")
    note = QLabel(instructions)
    note.setWordWrap(True)
    note.setMinimumWidth(420)
    layout.addWidget(note)
    field = QLineEdit()
    field.setAccessibleName(tr("Disk recovery key"))
    field.setLayoutDirection(Qt.LeftToRight)
    field.setEchoMode(QLineEdit.Password)
    field.setInputMethodHints(Qt.ImhHiddenText | Qt.ImhSensitiveData | Qt.ImhNoPredictiveText | Qt.ImhNoAutoUppercase)
    field.setAcceptDrops(False)
    field.setValidator(QRegularExpressionValidator(r"[a-zA-Z]{8}(?:[- ]?[a-zA-Z]{8}){7}", field))
    layout.addWidget(field)
    count = QLabel()
    layout.addWidget(count)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    buttons.addStretch()
    close = QPushButton(tr("Cancel"))
    close.clicked.connect(dialog.reject)
    buttons.addWidget(close)
    check = QPushButton(tr("Check key"))
    check.setDefault(True)
    buttons.addWidget(check)
    retry = QPushButton(tr("Try again"))
    retry.setAutoDefault(False)
    retry.hide()
    buttons.addWidget(retry)

    def update():
        letters = sum(c.isalpha() for c in field.text())
        count.setText(tr("%1 of 64 letters").replace("%1", str(letters)))
        check.setEnabled(bool(volume) and not dialog.busy and field.hasAcceptableInput())

    def finish(ok, *, allow_retry=False):
        dialog.busy = False
        field.setText("")
        field.hide()
        count.hide()
        check.hide()
        retry.setVisible(not ok and allow_retry)
        close.setText(tr("Close"))
        close.setEnabled(True)
        close.setDefault(True)
        close.setFocus()
        heading.setText(tr("Key verified") if ok else tr("Key not verified"))
        if ok:
            note.setText(tr("This key works for your Monet disk. Keep your copy outside this PC."))
        elif allow_retry:
            note.setText(tr("Keep your firmware settings unchanged. Check your copy and try again, or add another key."))
        else:
            note.setText(tr("Keep your firmware settings unchanged until you have a working recovery key."))

    def start_over():
        if dialog.busy or not retry.isVisible():
            return
        retry.hide()
        heading.setText(title)
        note.setText(instructions)
        close.setText(tr("Cancel"))
        field.setText("")
        field.show()
        count.show()
        check.show()
        check.setDefault(True)
        update()
        field.setFocus()

    def verify():
        if dialog.busy or not field.hasAcceptableInput():
            return
        dialog.busy = True
        check.setEnabled(False)
        close.setEnabled(False)
        args = check_command(volume)
        if not args:
            finish(False)
            return
        letters = field.text().replace("-", "").replace(" ", "").lower()
        # Reset the edit history too, so Undo cannot restore the last entry.
        field.setText("")
        field.hide()
        count.hide()
        note.setText(tr("Approve the system prompt to check the key."))
        # A retry starts with an empty input pipe and a fresh device check.
        process = QProcess(dialog)
        process.setStandardErrorFile(QProcess.nullDevice())
        process.setStandardOutputFile(QProcess.nullDevice())
        process.finished.connect(lambda code, status: finish(code == 0 and status == QProcess.NormalExit,
                                                              allow_retry=True))
        process.finished.connect(process.deleteLater)
        process.errorOccurred.connect(lambda error: finish(False) if error == QProcess.FailedToStart else None)
        process.start(args[0], args[1:])
        # The installer and cryptenroll both store the dashes and no newline.
        process.write("-".join(letters[i:i+8] for i in range(0, 64, 8)).encode("ascii"))
        process.closeWriteChannel()

    field.textChanged.connect(update)
    check.clicked.connect(verify)
    retry.clicked.connect(start_over)
    update()
    if not volume:
        finish(False)
    return dialog


def window(volume):
    from PySide6.QtCore import QEvent, QProcess, Qt, QTimer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

    class Recovery(QDialog):
        busy = False
        key = ""

        def reject(self):
            if not self.busy and (not self.key or saved.isChecked()):
                super().reject()

        def changeEvent(self, event):
            super().changeEvent(event)
            if self.key and event.type() == QEvent.ActivationChange and not self.isActiveWindow():
                hide_key()

    dialog = Recovery()
    dialog.setWindowTitle(tr("Disk recovery key"))
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(26, 22, 26, 22)
    layout.setSpacing(16)
    heading = QLabel(tr("Add a recovery key?"))
    font = heading.font()
    font.setBold(True)
    font.setPointSize(16)
    heading.setFont(font)
    layout.addWidget(heading)
    note = QLabel(tr("Anyone with this key can unlock your disk. Existing keys will keep working. Stop screen sharing and have somewhere private to write it down before you continue."))
    note.setWordWrap(True)
    note.setMinimumWidth(420)
    layout.addWidget(note)
    secret = QLabel()
    secret.setTextFormat(Qt.PlainText)
    secret.setLayoutDirection(Qt.LeftToRight)
    secret.setFont(QFontDatabase.systemFont(QFontDatabase.FixedFont))
    secret.setTextInteractionFlags(Qt.NoTextInteraction)
    secret.setAlignment(Qt.AlignCenter)
    secret.setFixedHeight(secret.fontMetrics().height() * 3)
    secret.hide()
    layout.addWidget(secret)
    saved = QCheckBox(tr("I saved this key outside the computer."))
    saved.hide()
    layout.addWidget(saved)
    buttons = QHBoxLayout()
    layout.addLayout(buttons)
    buttons.addStretch()
    cancel = QPushButton(tr("Cancel"))
    cancel.setDefault(True)
    cancel.clicked.connect(dialog.reject)
    buttons.addWidget(cancel)
    action = QPushButton(tr("Create key"))
    action.setAutoDefault(False)
    action.setEnabled(bool(volume))
    buttons.addWidget(action)
    timer = QTimer(dialog)
    timer.setSingleShot(True)
    process = QProcess(dialog)
    process.setStandardErrorFile(QProcess.nullDevice())
    process.setStandardInputFile(QProcess.nullDevice())

    def hide_key():
        secret.clear()
        timer.stop()
        action.setText(tr("Show key"))

    def failed():
        dialog.busy = False
        heading.setText(tr("Couldn’t confirm a new key"))
        note.setText(tr("Keep your firmware settings unchanged until you have a working recovery key."))
        action.hide()
        cancel.setText(tr("Close"))
        cancel.setEnabled(True)

    def finished(code, status):
        if code != 0 or status != QProcess.NormalExit:
            failed()
            return
        dialog.key = recovery_text(bytes(process.readAllStandardOutput()))
        if not dialog.key:
            failed()
            return
        dialog.busy = False
        heading.setText(tr("Save your new recovery key"))
        note.setText(tr("Write down both lines in order, including every dash. The key hides after a minute and when you switch windows. Once you close this window you cannot display it again."))
        secret.show()
        saved.show()
        saved.setEnabled(False)
        cancel.setText(tr("Done"))
        saved.toggled.connect(cancel.setEnabled)
        action.setEnabled(True)
        hide_key()
        action.setFocus()

    def activate():
        if dialog.key:
            if secret.text():
                hide_key()
            else:
                secret.setText(dialog.key[:36] + "\n" + dialog.key[36:])
                saved.setEnabled(True)
                action.setText(tr("Hide key"))
                timer.start(60000)
            return
        if dialog.busy:
            return
        dialog.busy = True
        action.setEnabled(False)
        cancel.setEnabled(False)
        args = command(volume)
        if not args:
            failed()
            return
        note.setText(tr("Approve the system prompt to add a key. Keep this window open."))
        process.start(args[0], args[1:])

    timer.timeout.connect(hide_key)
    action.clicked.connect(activate)
    process.finished.connect(finished)
    process.errorOccurred.connect(lambda error: failed() if error == QProcess.FailedToStart else None)
    if not volume:
        failed()
    return dialog


def main():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.argv[1:] not in ([], ["--check"]):
        return
    from PySide6.QtCore import QLockFile, QStandardPaths
    from PySide6.QtWidgets import QApplication

    app = QApplication(["monet-disk-recovery"])
    app.setDesktopFileName("monet-settings")
    lock = QLockFile(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation) + "/monet-disk-recovery.lock")
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        return
    build = check_window if sys.argv[1:] == ["--check"] else window
    dialog = build(system_volume())
    dialog.exec()


if __name__ == "__main__":
    main()

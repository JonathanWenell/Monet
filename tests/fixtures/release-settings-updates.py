#!/usr/bin/env python3
"""Read the installed Settings page as the signed-in release VM test user.

Run after each update attempt with the expected automatic and personal states.
The probe observes the real QML and helper. It never starts an update.
"""
import argparse
import json
import os
from pathlib import Path
import pwd
import runpy
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("automatic", choices=("on", "off"))
    parser.add_argument("personal", choices=("idle", "done", "skipped", "retry", "failed"))
    expected = parser.parse_args()
    if (os.environ.get("MONET_RELEASE_VM") != "1"
            or pwd.getpwuid(os.geteuid()).pw_name != "beta"
            or not Path("/run/monet099-qualification").is_file()
            or subprocess.check_output(["systemd-detect-virt"], text=True).strip() not in ("kvm", "qemu")):
        raise SystemExit("Run in the marked disposable release VM as the beta user.")

    subprocess.run(["systemctl", "--user", "is-active", "--quiet", "monet-user-update.timer"],
                   check=True, timeout=10)
    os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
    from PySide6.QtCore import QCoreApplication, QObject, QTimer
    from PySide6.QtQml import QQmlApplicationEngine

    observed = {}

    class ObservedEngine(QQmlApplicationEngine):
        def load(self, url):
            super().load(url)
            if self.rootObjects():
                self.window = self.rootObjects()[0]
                self.poll = QTimer(self)
                self.poll.timeout.connect(self.check_page)
                self.poll.start(100)
                QTimer.singleShot(45000, lambda: QCoreApplication.exit(1))

        def check_page(self):
            label = self.window.findChild(QObject, "personalUpdateStatus")
            observed.update(automatic=self.window.property("autoUpdatesState"),
                            personal=self.window.property("personalUpdateState"),
                            message=label.property("text") if label else "",
                            visible=bool(label and label.property("visible")))
            if (observed["automatic"] == expected.automatic and observed["personal"] == expected.personal
                    and observed["visible"] and observed["message"] and not self.window.property("updateHistoryBusy")):
                self.poll.stop()
                observed["matched"] = True
                QCoreApplication.quit()

    launcher = "/usr/libexec/monet-settings"
    sys.argv = [launcher, "updates"]
    start = runpy.run_path(launcher)["main"]
    start.__globals__["QQmlApplicationEngine"] = ObservedEngine
    result = start()
    if result or not observed.get("matched"):
        raise SystemExit(f"Settings did not show {vars(expected)}. Last observation was {observed}")
    print(json.dumps(observed))


if __name__ == "__main__":
    main()

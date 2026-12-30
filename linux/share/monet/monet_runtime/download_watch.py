"""Wake the existing scan service when a browser finishes or renames a download."""
from pathlib import Path
import subprocess

from gi.repository import Gio, GLib


def request_scan():
    # The scanner resolves Downloads again. An event never supplies a path to open.
    subprocess.run(['/usr/bin/systemctl', '--user', 'start', '--no-block', 'monet-download-scan.service'],
                   stdin=subprocess.DEVNULL, check=False, timeout=5)


class Watch:
    def __init__(self, request=request_scan, delay_ms=4000):
        self.request, self.delay_ms = request, delay_ms
        self.pending = 0
        self.folder = None
        config = Path(GLib.get_user_config_dir()) / 'user-dirs.dirs'
        self.config = Gio.File.new_for_path(str(config)).monitor_file(Gio.FileMonitorFlags.NONE, None)
        self.config.connect('changed', self.reconfigure)
        self.reconfigure()

    def reconfigure(self, *args):
        GLib.reload_user_special_dirs_cache()
        home = Path.home().resolve()
        target = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        root = Path(target or home / 'Downloads').resolve()
        if home.is_relative_to(root):
            root = home / 'Downloads'
        if self.folder:
            self.folder.cancel()
        self.folder = Gio.File.new_for_path(str(root)).monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.folder.connect('changed', self.changed)

    def changed(self, monitor, source, destination, event):
        # Wait past the scanner's three-second stability check. Keep one wakeup per
        # burst even if a browser is still changing other files in the folder.
        if not self.pending and event in (Gio.FileMonitorEvent.CHANGES_DONE_HINT, Gio.FileMonitorEvent.MOVED_IN,
                                          Gio.FileMonitorEvent.RENAMED, Gio.FileMonitorEvent.CREATED):
            self.pending = GLib.timeout_add(self.delay_ms, self.scan)

    def scan(self):
        self.pending = 0
        self.request()
        return GLib.SOURCE_REMOVE

    def close(self):
        self.config.cancel()
        self.folder.cancel()
        if self.pending:
            GLib.source_remove(self.pending)
            self.pending = 0


if __name__ == '__main__':
    watch = Watch()
    GLib.MainLoop().run()

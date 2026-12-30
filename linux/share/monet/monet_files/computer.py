"""Files' This PC view. Dolphin follows these non-executable links in the current tab."""
import fcntl
import json
import os
from pathlib import Path
import stat
import tempfile
from urllib.parse import unquote, urlsplit
import xml.etree.ElementTree as ET

from .navigation import read_places
from .strings import tr

FOLDERS = (("DESKTOP", "user-desktop"), ("DOCUMENTS", "folder-documents"),
           ("DOWNLOAD", "folder-download"), ("MUSIC", "folder-music"),
           ("PICTURES", "folder-pictures"), ("VIDEOS", "folder-videos"))
OWNED = b"[Desktop Entry]\nType=Link\nX-Monet-ThisPC=1\n"
FOLDER_ICONS = frozenset(icon for _, icon in FOLDERS) | {"user-home"}
PIN_ICON = "folder-favorites"


def location():
    return Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "monet" / "This PC"


def places_file():
    return location().parent.parent / "user-places.xbel"


def pins(places, seen):
    """Mirror visible local Places without probing possibly disconnected disks."""
    try:
        data, _ = read_places(places)
    except (OSError, ValueError):
        return
    yield from pinned_folders(data, seen)


def pinned_folders(data, seen):
    """Parse a bounded Places snapshot shared by This PC and Find."""
    try:
        root = ET.fromstring(data.decode("utf-8"))
    except (ValueError, ET.ParseError):
        return
    landing = location()
    seen = set(seen) | {landing, Path("/")}
    for item in root.findall("bookmark"):
        meta = {field.tag.lower(): (field.text or "").strip() for field in item.findall("info/metadata/*")}
        if (any(meta.get(key, "").lower() in ("true", "1") for key in ("ishidden", "issystemitem"))
                or meta.get("udi") or meta.get("onlyinapp") or meta.get("id", "").startswith("monet-")):
            continue
        try:
            url = urlsplit(item.get("href", ""))
            if url.scheme != "file" or url.netloc or url.query or url.fragment:
                continue
            path = Path(unquote(url.path, errors="strict"))
        except ValueError:
            continue
        if (path.anchor != "/" or ".." in path.parts or "\0" in str(path)
                or path in seen or landing in path.parents):
            continue
        seen.add(path)
        yield item.findtext("title") or path.name, path, PIN_ICON


def drive_icon(names):
    """Prefer the device family over a generic fallback or a folder icon."""
    for name in names:
        name = name.removesuffix("-symbolic")
        if name.startswith(("media-optical", "drive-optical")):
            return "drive-optical"
        if name.startswith(("drive-removable-media-usb", "drive-harddisk-usb", "media-flash-usb")):
            return "drive-removable-media-usb"
        if name.startswith(("drive-removable", "media-flash")):
            return "drive-removable-media"
        if name.startswith(("folder-remote", "folder-network", "network-server")):
            return "folder-network"
        if name.startswith("drive-harddisk-"):
            return name
    return "drive-harddisk"


def devices():
    from gi.repository import Gio, GioUnix

    # GLib applies the desktop's display rules (including x-gvfs-hide/show).
    # Also include local data disks conventionally mounted by an administrator in /mnt.
    mounts, _ = GioUnix.mount_entries_get()
    result = []
    for mount in mounts:
        path = Path(mount.get_mount_path())
        if path == Path("/") or "x-gvfs-hide" in (mount.get_options() or "").split(","):
            continue
        under_mnt = Path("/mnt") in path.parents and mount.get_device_path().startswith("/dev/")
        if not under_mnt and not mount.guess_should_display():
            continue
        icon = mount.guess_icon()
        names = icon.get_names() if isinstance(icon, Gio.ThemedIcon) else ()
        result.append((mount.guess_name() or path.name, path, drive_icon(names)))
    return sorted(result, key=lambda item: str(item[1]))


def entries():
    from gi.repository import GLib

    seen = {Path.home()}
    yield tr("Home"), Path.home(), "user-home"
    for kind, icon in FOLDERS:
        folder = GLib.get_user_special_dir(getattr(GLib.UserDirectory, "DIRECTORY_" + kind))
        if folder:
            path = Path(folder)
            if path.is_absolute() and path not in seen and path.is_dir():
                seen.add(path)
                yield path.name, path, icon

    yield tr("System drive"), Path("/"), "preferences-system-disks"
    disks = devices()
    yield from disks
    yield from pins(places_file(), seen | {path for _, path, _ in disks})


def existing(path, *, drive_index=False):
    """Inspect only our small generated regular files. Never follow a user's link."""
    try:
        if not stat.S_ISREG(path.lstat().st_mode):
            return b""
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError:
        return b""
    try:
        info = os.fstat(fd)
        if stat.S_ISREG(info.st_mode) and info.st_size <= 32768:
            if drive_index:
                # Only reuse a private snapshot with the same protections as a fresh one.
                if info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) == 0o600 and info.st_nlink == 1:
                    return os.read(fd, 32768)
                return b""
            content = os.read(fd, 32768)
            if content.startswith(OWNED):
                return content
    finally:
        os.close(fd)
    return b""


def publish_drives(folder, drives):
    """Share the displayed roots with Up without making Files query mounts."""
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    if not runtime or not Path(runtime).is_absolute() or folder != location():
        return
    index = Path(runtime) / "monet/this-pc-drives.json"
    data = json.dumps({"page": str(folder), "drives": drives}).encode()
    try:
        # A Places edit or unrelated mount event often leaves all drive labels intact.
        if existing(index, drive_index=True) == data:
            return
        index.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        stream = tempfile.NamedTemporaryFile(dir=index.parent, prefix=".drives-", delete=False)
        temp = Path(stream.name)
        try:
            with stream:
                stream.write(data)
            temp.replace(index)
        finally:
            temp.unlink(missing_ok=True)
    except OSError:
        pass  # The shortcuts and ordinary navigation still work without it.


def mount_generations():
    """Map reusable mountinfo IDs to the kernel's unique IDs without probing paths."""
    import subprocess
    try:
        rows = subprocess.run(['findmnt', '--kernel=listmount', '--raw', '--noheadings',
                               '--output', 'ID,UNIQ-ID'], capture_output=True, timeout=2, check=True).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    result = {}
    for line in rows.splitlines():
        fields = line.split()
        if len(fields) == 2 and all(value.isdigit() for value in fields):
            result[fields[0].decode()] = fields[1].decode()
    return result


def refresh(folder=None, items=None):
    folder = folder or location()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.is_symlink():
        raise OSError("This PC is a symbolic link")
    with (folder.parent / ".this-pc.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        wanted = set()
        drives = {}
        table = None
        for name, target, icon in entries() if items is None else items:
            # The filename is also the label in Dolphin's local file view.
            label = "".join(" " if ord(c) < 32 or c in "/\\" else c for c in name).strip(" .")
            label = label.encode("utf-8", "replace")[:200].decode("utf-8", "ignore") or tr("Drive")
            dest = folder / label
            suffix = 1
            while dest in wanted or existing(dest) == b"":
                suffix += 1
                dest = folder / f"{label} ({suffix})"
            wanted.add(dest)
            group = "pinned" if icon == PIN_ICON else "folders" if icon in FOLDER_ICONS else "drives"
            data = OWNED + f"X-Monet-Group={group}\nName={dest.name}\nIcon={icon}\nURL={target.as_uri()}\n".encode()
            if group == "drives" and target != Path("/"):
                # A replacement can have the same path, label and icon. Change
                # just that shortcut so KDirLister invalidates its old reading.
                if table is None:
                    from .drives import mounts
                    generations = mount_generations()
                    try:
                        table = mounts()
                    except OSError:
                        table = {}
                mount_id = table[target][0] if target in table else "0"
                data += f"X-Monet-MountId={mount_id}\n".encode()
                if mount_id in generations:
                    data += f"X-Monet-UniqueId={generations[mount_id]}\n".encode()
            old = existing(dest)
            if old != data:
                with tempfile.NamedTemporaryFile(dir=folder, prefix=".link-", delete=False) as stream:
                    stream.write(data)
                    temp = Path(stream.name)
                try:
                    if old is None:
                        try:
                            os.link(temp, dest)
                        except FileExistsError:
                            continue  # An item placed by the user takes precedence.
                    elif old and existing(dest) == old:
                        temp.replace(dest)
                    else:
                        continue
                finally:
                    temp.unlink(missing_ok=True)
            if group == "drives":
                drives[str(target)] = dest.name
        for path in folder.iterdir():
            if path not in wanted and not path.name.startswith(".") and existing(path):
                path.unlink()
        publish_drives(folder, drives)
    return folder


def watch():
    from gi.repository import Gio, GioUnix, GLib

    # No periodic scan. GLib's Unix mount monitor observes the kernel mount table.
    loop = GLib.MainLoop()
    timer = 0

    def update():
        nonlocal timer
        timer = 0
        GLib.reload_user_special_dirs_cache()
        refresh()
        return GLib.SOURCE_REMOVE

    def changed(*_):
        nonlocal timer
        if not timer:
            timer = GLib.timeout_add(250, update)

    mounts = GioUnix.MountMonitor.get()
    mounts.connect("mounts-changed", changed)
    mounts.connect("mountpoints-changed", changed)
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    settings = Gio.File.new_for_path(str(config / "user-dirs.dirs")).monitor_file(Gio.FileMonitorFlags.NONE, None)
    settings.connect("changed", changed)
    places = Gio.File.new_for_path(str(places_file())).monitor_file(Gio.FileMonitorFlags.NONE, None)
    places.connect("changed", changed)
    update()
    loop.run()

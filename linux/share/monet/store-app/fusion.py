"""Finish a reviewed, dedicated Fusion installation without starting Wine."""
import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile


NAME = "Autodesk Fusion 360"
SLUG = "Autodesk-Fusion-360"
APP = "monet-autodesk-fusion.desktop"
IDENTITY = "monet-autodesk-identity.desktop"


def small(path, limit=65536):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("Unexpected configuration file")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Configuration changed")
    return data


def program(root, path):
    # Do not let a Windows junction or a stale symlink redirect a shortcut.
    if not path.is_file() or path.resolve(strict=True) != path or not path.is_relative_to(root):
        raise ValueError("Missing executable")
    with path.open("rb") as stream:
        if stream.read(2) != b"MZ":
            raise ValueError("Invalid executable")
    return path


def profile(raw):
    """Only add a missing override to an otherwise untouched overrides map.

    Bottles stores these top-level fields as plain scalars. Leave custom
    YAML, existing overrides and the user's program definitions alone.
    """
    rows = raw.splitlines()
    for key, value in (("Name", NAME), ("Path", SLUG), ("Environment", "Application"),
                       ("Custom_Path", "false"), ("Arch", "win64")):
        if [x for x in rows if x.startswith((key + ":").encode())] != [f"{key}: {value}".encode()]:
            raise ValueError("Not a dedicated application bottle")
    overrides, = [x for x in rows if x.startswith(b"DLL_Overrides:")]
    if overrides == b"DLL_Overrides: {}":
        return re.sub(rb"(?m)^DLL_Overrides: \{\}(?=\r?$)", b"DLL_Overrides:\n    bcp47langs: d", raw)
    if overrides == b"DLL_Overrides:" and b"    bcp47langs: d" in rows:
        return raw
    raise ValueError("Custom DLL settings")


def plan(home):
    root = home / ".var/app/com.usebottles.bottles/data/bottles/bottles" / SLUG
    config = root / "bottle.yml"
    if not config.is_file() or root.resolve(strict=True) != root:
        return None
    raw = small(config)
    updated = profile(raw)
    production = root / "drive_c/Program Files/Autodesk/webdeploy/production"
    # Only the launcher paired with the production INI follows Fusion updates.
    ini, = production.glob("*/FusionLauncher.exe.ini")
    if ini.resolve(strict=True) != ini or not re.fullmatch("[a-f0-9]{32,64}", ini.parent.name):
        return None
    launcher = program(production, ini.with_suffix(""))
    contents = small(ini).decode("utf-16")
    build, = re.findall(r'(?im)^cmd\s*=\s*"{1,2}C:\\Program Files\\Autodesk\\webdeploy\\production\\'
                        r'([a-f0-9]{32,64})\\Fusion360\.exe"{1,2}\s*$', contents)
    folder = production / build
    executable = program(production, folder / "Fusion360.exe")
    identity = program(production, folder / "Autodesk Identity Manager/AdskIdentityManager.exe")
    icon = root / "icons/fusion.png"
    if not icon.is_file() or not small(icon, 1024 * 1024).startswith(b"\x89PNG\r\n\x1a\n"):
        icon = folder / "API/InternalAddins/ManufacturingSustainabilityInsights/resources/Fusion360.ico"
    if not icon.is_file() or icon.resolve() != icon:
        icon = "com.usebottles.bottles"
    digest = hashlib.sha256(raw + contents.encode())
    for path in (launcher, executable, identity):
        info = path.stat()
        digest.update(str((path, info.st_ino, info.st_size, info.st_mtime_ns)).encode())
    return config, raw, updated, launcher, identity, icon, digest.hexdigest()


def inspect(home, apps):
    if (apps / APP).exists():
        return ""
    try:
        found = plan(home)
        return found[-1] if found else ""
    except (OSError, ValueError, RuntimeError):
        return ""


def shortcut(path, icon, *, identity=False):
    # A single desktop field code passes the return URI to Autodesk itself.
    # The Store never receives the link, and Bottles must not log its command.
    if any(c in str(path) for c in '"$`\\%\n\r\t'):
        raise ValueError("Unsupported path")
    options = "--env=LOG_LEVEL=CRITICAL " if identity else ""
    command = (f'/usr/bin/flatpak run {options}--command=bottles-cli com.usebottles.bottles '
               f'run -b "{NAME}" -e "{path}"')
    header = f"[Desktop Entry]\nType=Application\nTerminal=false\nTryExec=/usr/bin/flatpak\nIcon={icon}\n"
    if identity:
        return (header + "Name=Autodesk Identity Manager\nNoDisplay=true\n"
                f"MimeType=x-scheme-handler/adskidmgr;\nExec={command} -- %u\n").encode()
    return (header + "Name=Autodesk Fusion\nCategories=Graphics;Engineering;3DGraphics;\n"
            f"Keywords=Fusion 360;CAD;CAM;Autodesk;\nStartupWMClass=fusion360.exe\nExec={command}\n").encode()


def save(path, data, *, replace=False):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        try:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
            if replace:
                os.replace(tmp, path)
            else:
                os.link(tmp, path)  # No clobber, even if a shortcut appeared during review.
        finally:
            tmp.unlink(missing_ok=True)


def browser_handler():
    from gi.repository import Gio
    return Gio.AppInfo.get_default_for_uri_scheme("adskidmgr")


def finish(home, apps, reviewed, browser):
    """Runs off the UI thread after confirmation. Never quit running apps."""
    created = []
    try:
        running = subprocess.check_output(["flatpak", "ps", "--columns=application"], text=True, timeout=5)
        if "com.usebottles.bottles" in running.split():
            return "busy"
        found = plan(home)
        if not found or found[-1] != reviewed or (apps / APP).exists():
            return "changed"
        config, raw, updated, launcher, identity, icon, _ = found
        files = {apps / APP: shortcut(launcher, icon)}
        if browser:
            if browser_handler() or (apps / IDENTITY).exists():
                return "handler"
            files[apps / IDENTITY] = shortcut(identity, icon, identity=True)
        apps.mkdir(parents=True, exist_ok=True)
        if updated != raw:
            backup = config.with_name("bottle.yml.before-monet-fusion")
            if not backup.exists():
                save(backup, raw)
            if small(backup) != raw:
                return "changed"
        for path, content in files.items():
            save(path, content)
            created.append((path, content))
        if small(config) != raw:
            raise ValueError("Profile changed")
        if updated != raw:
            save(config, updated, replace=True)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError):
        for path, data in created:
            try:
                if small(path) == data:
                    path.unlink()
            except (OSError, ValueError):
                pass
        return "failed"
    try:
        subprocess.run(["update-desktop-database", str(apps)], check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return "refresh"
    return "ready"

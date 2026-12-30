"""Review the dedicated Fusion bottle and open Autodesk's updating launcher."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import stat
import sys
import time


NAME = "Autodesk Fusion 360"
SLUG = "Autodesk-Fusion-360"
APP = "monet-autodesk-fusion.desktop"
IDENTITY = "monet-autodesk-identity.desktop"
BOTTLES = "com.usebottles.bottles"
PRODUCTION = Path("drive_c/Program Files/Autodesk/webdeploy/production")
BUILD_ICON = Path("API/InternalAddins/ManufacturingSustainabilityInsights/resources/Fusion360.ico")
WEB = b"Environment_Variables:\n    WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS: --disable-gpu"
EMPTY = b"Environment_Variables: {}"
HELPER = f'/usr/bin/python3 -I "{Path(__file__).absolute()}"'
COMMAND = HELPER + " --open"
AUTO_GRAPHICS = b"X-Monet-FusionGraphics=automatic\n"


def small(path, limit=65536):
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("Unexpected configuration file")
        data = os.read(fd, limit + 1)
    finally:
        os.close(fd)
    if len(data) != info.st_size:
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
    if overrides == b"DLL_Overrides:" and re.search(rb"(?m)^DLL_Overrides:\r?\n    bcp47langs: d\r?$", raw):
        return raw
    raise ValueError("Custom DLL settings")


def bottle(home):
    return home / ".var/app/com.usebottles.bottles/data/bottles/bottles" / SLUG


def installation(home):
    root = bottle(home)
    config = root / "bottle.yml"
    if not config.is_file() or root.resolve(strict=True) != root:
        raise ValueError("Missing Fusion bottle")
    production = root / PRODUCTION
    # Only the launcher paired with the production INI follows Fusion updates.
    ini, = production.glob("*/FusionLauncher.exe.ini")
    if ini.resolve(strict=True) != ini or not re.fullmatch("[a-f0-9]{32,64}", ini.parent.name):
        raise ValueError("Unexpected Fusion launcher")
    launcher = program(production, ini.with_suffix(""))
    manifest = small(ini)
    contents = manifest.decode("utf-16")
    build, = re.findall(r'(?im)^cmd\s*=\s*"{1,2}C:\\Program Files\\Autodesk\\webdeploy\\production\\'
                        r'([a-f0-9]{32,64})\\Fusion360\.exe"{1,2}\s*$', contents)
    folder = production / build
    executable = program(production, folder / "Fusion360.exe")
    identity = program(production, folder / "Autodesk Identity Manager/AdskIdentityManager.exe")
    # A deployment can keep the old executables around while switching the
    # launcher to a different build. Don't mix the two snapshots.
    if list(production.glob("*/FusionLauncher.exe.ini")) != [ini] or small(ini) != manifest:
        raise ValueError("Fusion build changed")
    return config, launcher, executable, identity, contents


def fusion_icon(root, build):
    """Broken artwork must not disable setup or prevent a launch."""
    for path, magic in ((root / "icons/fusion.png", b"\x89PNG\r\n\x1a\n"),
                        (build / BUILD_ICON, b"\x00\x00\x01\x00")):
        try:
            if path.resolve(strict=True) == path and small(path, 1024 * 1024).startswith(magic):
                return path
        except (OSError, ValueError, RuntimeError):
            continue
    return BOTTLES


def plan(home):
    import hashlib

    config, launcher, executable, identity, contents = installation(home)
    raw = small(config)
    updated = profile(raw)
    icon = fusion_icon(config.parent, executable.parent)
    digest = hashlib.sha256(raw + contents.encode() + os.fsencode(icon))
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


def shortcut(path, icon, *, identity=False, legacy=False, automatic=False):
    # Browser returns are handled in an isolated process, never by the Store.
    if any(c in str(path) + str(Path(__file__).absolute()) for c in '"$`\\%\n\r\t'):
        raise ValueError("Unsupported path")
    options = "--env=LOG_LEVEL=CRITICAL " if identity else ""
    command = (f'/usr/bin/flatpak run {options}--command=bottles-cli com.usebottles.bottles '
               f'run -b "{NAME}" -e "{path}"')
    header = f"[Desktop Entry]\nType=Application\nTerminal=false\nTryExec=/usr/bin/flatpak\nIcon={icon}\n"
    if identity:
        if not legacy:
            command = HELPER + " --return"
        else:
            command += " --"
        return (header + "Name=Autodesk Identity Manager\nNoDisplay=true\n"
                f"MimeType=x-scheme-handler/adskidmgr;\nExec={command} %u\n").encode()
    if not legacy:
        command = COMMAND
    entry = (header + "Name=Autodesk Fusion\nCategories=Graphics;Engineering;3DGraphics;\n"
             f"Keywords=Fusion 360;CAD;CAM;Autodesk;\nStartupWMClass=fusion360.exe\nExec={command}\n").encode()
    return entry + AUTO_GRAPHICS if automatic and not legacy else entry


def save(path, data, *, replace=False):
    import tempfile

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


def managed(entry, expected, comment):
    """Recognize the two shipped key orders, including early preview shortcuts."""
    return sorted(entry.replace(comment + b"\n", b"").splitlines()) == sorted(expected.splitlines())


def generated_icon(root, entry):
    """Recognize only addresses we wrote, even after Autodesk removed the old build."""
    icons = re.findall(rb"(?m)^Icon=(.+)$", entry)
    if len(icons) != 1:
        return None
    icon = os.fsdecode(icons[0])
    if icon in (BOTTLES, str(root / "icons/fusion.png")):
        return icon
    build = re.search(r"/production/([a-f0-9]{32,64})/", icon)
    if build and icon == str(root / PRODUCTION / build[1] / BUILD_ICON):
        return icon
    return None


def direct_entry(root, entry, *, identity=False):
    # Current shortcuts use the OS helper, independent of the installed build.
    icon = generated_icon(root, entry)
    return icon is not None and entry == shortcut(root, icon, identity=identity,
                                                  automatic=entry.endswith(AUTO_GRAPHICS))


def legacy_app(root, entry):
    build = re.search(rb'/production/([a-f0-9]{32,64})/FusionLauncher\.exe"', entry)
    icon = generated_icon(root, entry)
    if not build or not icon:
        return False
    old = root / PRODUCTION / build[1].decode() / "FusionLauncher.exe"
    return managed(entry, shortcut(old, icon, legacy=True), b"Comment=Open Autodesk Fusion in Bottles")


def missing_target(root, apps, entry, *, identity):
    """Recognize only generated commands whose original target disappeared."""
    icon = generated_icon(root, entry)
    if not icon:
        return False
    expected = shortcut(root, icon, identity=identity, automatic=entry.endswith(AUTO_GRAPHICS))
    if entry == expected:
        return False
    preview = apps.parent / "monet-desktop-preview"
    targets = (preview / "own-windows/share/monet/store-app/fusion.py",
               preview / "monet/store-app/fusion.py")
    for path in targets:
        old = f'/usr/bin/python3 -I "{path}"'.encode()
        if entry == expected.replace(HELPER.encode(), old):
            break
    else:
        # Older images called a particular Autodesk build through Flatpak.
        # Reconstruct the command from known paths, never run or follow
        # an executable supplied by a desktop entry.
        build = re.search(rb'/production/([a-f0-9]{32,64})/[^"\n]+\.exe"', entry)
        if not build:
            return False
        target = "Autodesk Identity Manager/AdskIdentityManager.exe" if identity else "FusionLauncher.exe"
        path = root / PRODUCTION / build[1].decode() / target
        if entry != shortcut(path, icon, identity=identity, legacy=True):
            return False
    try:
        path.stat()
    except FileNotFoundError:
        return True
    return False


def repair_shortcuts(home, apps):
    """Reconnect broken shortcuts before session restore, without starting Wine."""
    root = bottle(home)
    pending = {}
    for name in (APP, IDENTITY):
        try:
            entry = small(apps / name)
            if missing_target(root, apps, entry, identity=name == IDENTITY):
                pending[name] = entry
        except (OSError, ValueError):
            continue
    if not pending:
        return
    try:
        with bottle_lock(root / "drive_c") as acquired:
            if not acquired:
                return
            config, raw, _, launcher, identity, icon, _ = plan(home)
            for name, entry in pending.items():
                handler = name == IDENTITY
                updated = shortcut(identity if handler else launcher, icon, identity=handler,
                                   automatic=entry.endswith(AUTO_GRAPHICS))
                if (small(config) == raw and missing_target(root, apps, entry, identity=handler)
                        and small(apps / name) == entry):
                    save(apps / name, updated, replace=True)
    except (OSError, ValueError, RuntimeError):
        return  # Setup or an update may be in progress. Try again next sign-in.


def parameters(raw):
    # Edit only Bottles' ordinary, flat Parameters mapping, never a similarly
    # named value in a program or custom YAML block.
    sections = re.findall(rb"(?m)^Parameters:\n((?:    [^\n]*\n)+)", raw)
    return sections[0] if len(sections) == 1 else b""


def graphics_pair(drm=Path("/sys/class/drm"), nodes=Path("/dev/dri")):
    """Offer Bottles' PRIME switch only for a clear Intel/NVIDIA pair.

    Read driver metadata without opening the GPU or starting a Flatpak.
    """
    try:
        devices = {}
        for render in drm.glob("renderD[0-9]*"):
            if not os.access(nodes / render.name, os.R_OK | os.W_OK):
                return False
            device = render / "device"
            vendor = (device / "vendor").read_text().strip()
            if vendor in devices:
                return False
            driver = (device / "driver").readlink().name
            try:
                primary = (device / "boot_vga").read_text().strip()
            except FileNotFoundError:
                primary = None  # 3D controllers need not expose boot_vga.
            devices[vendor] = (driver, primary)
        return (len(devices) == 2 and devices.get("0x8086") in (("i915", "1"), ("xe", "1"))
                and devices.get("0x10de") in (("nvidia", "0"), ("nvidia", None)))
    except OSError:
        return False


def controls(raw):
    params = parameters(raw)
    dpi = re.findall(rb"(?m)^    custom_dpi: ([0-9]{2,3})$", params)
    can_scale = len(dpi) == 1 and b"    dpi_scaling: default\n" in params and b"    wayland: false\n" in params
    web = re.findall(rb"(?m)^Environment_Variables:.*(?:\n    [^\n]*)*", raw)
    dedicated = None
    gpu = re.findall(rb"(?m)^    discrete_gpu:(.*)$", params)
    if (web in ([EMPTY], [WEB]) and gpu in ([b" true"], [b" false"])
            and len(re.findall(rb"(?m)^Parameters:", raw)) == 1
            and re.findall(rb"(?m)^    dxvk:(.*)$", params) == [b" true"] and graphics_pair()):
        dedicated = gpu == [b" true"]
    return dict(dpi=int(dpi[0]) if can_scale else 0, dedicated=dedicated,
                web=web == [WEB], canWeb=web in ([EMPTY], [WEB]))


def review(found, apps):
    import hashlib

    config, raw, _, _, _, _, fingerprint = found
    installed = (apps / APP).exists()
    if installed:
        current = small(apps / APP)
        if not direct_entry(config.parent, current) and not legacy_app(config.parent, current):
            raise ValueError("Unmanaged desktop entry")
        fingerprint = hashlib.sha256(fingerprint.encode() + current).hexdigest()
    else:
        current = None
    automatic = bool(current and current.endswith(AUTO_GRAPHICS))
    return dict(controls(raw), installed=installed, automatic=automatic, fingerprint=fingerprint), current


def options(home, apps):
    try:
        return review(plan(home), apps)[0]
    except (OSError, ValueError, RuntimeError):
        return {}


def tuned(raw, dpi, web, *, dedicated=None):
    available = controls(raw)
    params = parameters(raw)
    changed = params
    if dpi:
        if not available["dpi"] or not 96 <= dpi <= 240 or type(dpi) is not int:
            raise ValueError("Unsupported display size")
        changed = re.sub(rb"(?m)^    custom_dpi: [0-9]+$", f"    custom_dpi: {dpi}".encode(), changed)
    # The Application template enables two game runtimes by default. Keep
    # custom and mixed settings intact. Graphics changes require a separate choice.
    flags = (b"    use_eac_runtime: true\n", b"    use_be_runtime: true\n")
    if all(key in params for key in (*flags, b"    use_runtime: false\n")):
        for key in flags:
            changed = changed.replace(key, key.replace(b"true", b"false"))
    if dedicated is not None:
        if type(dedicated) is not bool or available["dedicated"] is None:
            raise ValueError("Unsupported graphics choice")
        value = b"true" if dedicated else b"false"
        changed = re.sub(rb"(?m)^    discrete_gpu: (true|false)$", b"    discrete_gpu: " + value, changed)
    if params:
        raw = raw.replace(b"Parameters:\n" + params, b"Parameters:\n" + changed, 1)
    if web is not None:
        if not available["canWeb"] or type(web) is not bool:
            raise ValueError("Custom environment")
        # Only WebView2 uses software rendering. Fusion's CAD viewport still
        # has hardware acceleration, as does its built-in Chromium renderer.
        raw = re.sub(rb"(?m)^" + re.escape(WEB if available["web"] else EMPTY) + rb"$",
                     lambda _: WEB if web else EMPTY, raw)
    return raw


def set_dpi(config, dpi):
    # Bottles' custom_dpi field alone doesn't change the Windows control panel.
    # Ask Bottles to set this one value and check that Wine flushed it to disk.
    subprocess.run(["/usr/bin/flatpak", "run", "--env=LOG_LEVEL=CRITICAL", "--command=bottles-cli",
                    BOTTLES, "reg", "-b", NAME, "add", "-k", r"HKEY_CURRENT_USER\Control Panel\Desktop",
                    "-v", "LogPixels", "-d", str(dpi), "-t", "REG_DWORD"],
                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   check=True, timeout=45)
    marker = f'"LogPixels"=dword:{dpi:08x}'.encode()
    for _ in range(24):
        data = small(config.with_name("user.reg"), 16 * 1024 * 1024)
        section = data.partition(b"[Control Panel\\\\Desktop]")[2].partition(b"\n[")[0]
        if marker in section.splitlines():
            return
        time.sleep(0.25)
    raise ValueError("Display change was not saved")


@contextmanager
def bottle_lock(directory, *, wait_for_setup=False):
    """Lock a stable directory. Bottles replaces individual settings files."""
    import fcntl

    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        # A shortcut often catches just the tail of a settings write. Check
        # sooner in the first quarter second, keeping the one-minute limit.
        delays = (0, 0.03, 0.07, 0.15) + (0.25,) * 239 if wait_for_setup else (0,)
        for delay in delays:
            if delay:
                time.sleep(delay)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            yield True
            return
        yield False
    finally:
        os.close(fd)


def finish(home, apps, reviewed, browser, *, dpi=0, web=None, dedicated=None):
    """Runs off the UI thread after confirmation. Never quit running apps."""
    try:
        with bottle_lock(bottle(home) / "drive_c") as acquired:
            if not acquired:
                return "busy"
            result = save_settings(home, apps, reviewed, browser, dpi, web, dedicated)
    except OSError:
        return "failed"
    if result == "ready":
        try:
            subprocess.run(["update-desktop-database", str(apps)], check=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return "refresh"
    return result


def save_settings(home, apps, reviewed, browser, dpi, web, dedicated):
    written = []
    restore_dpi = None
    failure = "failed"
    try:
        running = subprocess.check_output(["flatpak", "ps", "--columns=application"], text=True, timeout=5)
        if BOTTLES in running.split():
            return "busy"
        found = plan(home)
        settings, previous = review(found, apps)
        if settings["fingerprint"] != reviewed:
            return "changed"
        config, raw, updated, launcher, identity, icon, _ = found
        automatic = settings["automatic"] if dedicated is None else dedicated == "automatic"
        if dedicated == "automatic":
            if settings["dedicated"] is None:
                return "changed"
            dedicated = None  # The manual preference remains in Bottles.
        updated = tuned(updated, dpi, web, dedicated=dedicated)
        files = [(apps / APP, shortcut(launcher, icon, automatic=automatic), previous)]
        if browser:
            if previous or browser_handler() or (apps / IDENTITY).exists():
                return "handler"
            files.append((apps / IDENTITY, shortcut(identity, icon, identity=True), None))
        apps.mkdir(parents=True, exist_ok=True)
        if updated != raw:
            suffix = "before-monet-display" if previous else "before-monet-fusion"
            backup = config.with_name(f"bottle.yml.{suffix}")
            if not backup.exists():
                save(backup, raw)
            if small(backup) != raw and not previous:
                return "changed"
            files.append((config, updated, raw))
        if small(config) != raw:
            return "changed"
        if dpi and dpi != settings["dpi"]:
            restore_dpi = settings["dpi"]
            set_dpi(config, dpi)
            # The registry helper can take several seconds. A deployment
            # during that wait invalidates the shortcuts the user reviewed.
            if options(home, apps).get("fingerprint") != reviewed:
                failure = "changed"
                raise ValueError("Fusion changed while setting the display size")
        for path, content, before in files:
            if before is not None and small(path) != before:
                raise ValueError("File changed during setup")
            if content != before:
                save(path, content, replace=before is not None)
                written.append((path, content, before))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, ImportError):
        for path, data, before in reversed(written):
            try:
                if small(path) == data:
                    if before is None:
                        path.unlink()
                    else:
                        save(path, before, replace=True)
            except (OSError, ValueError):
                pass
        if restore_dpi:
            try:
                set_dpi(config, restore_dpi)
            except (OSError, ValueError, subprocess.SubprocessError):
                return "display"
        return failure
    return "ready"


def client_program(pid, root):
    if os.stat(pid).st_uid != os.getuid():
        return None
    with open(f"{pid}/cmdline", "rb") as stream:
        exe = stream.read(192).partition(b"\0")[0].replace(b"\\", b"/").lower()
    match = re.fullmatch(rb"c:/program files/autodesk/webdeploy/production/[a-f0-9]{32,64}/"
                         rb"fusion(360|launcher)\.exe", exe)
    if not match:
        return None
    prefix = os.fsencode("WINEPREFIX=" + str(root))
    if prefix in (Path(pid) / "environ").read_bytes().split(b"\0"):
        return match[1]
    return None


def fusion_clients(root, server, proc=Path("/proc")):
    """Window PIDs are local to the Bottles sandbox. Wine can rename its main thread."""
    clients = {}
    if not server:
        return clients
    guests = proc / server / "root/proc"
    try:
        if guests.samefile(proc):
            return clients  # Never enumerate command lines outside the sandbox.
        # Handoff checks revisit many unrelated Wine helpers. Build paths
        # only for matching clients, never cache a PID between checks.
        candidates = os.listdir(guests)
    except OSError:
        return clients
    for number in candidates:
        if not number.isdecimal():
            continue
        try:
            program_name = client_program(f"{guests}/{number}", root)
            if not program_name:
                continue
            pid = guests / number
            if program_name == b"launcher":
                # Don't let an orphaned updater prevent a later cold start.
                ticks = int((pid / "stat").read_bytes().rsplit(b") ", 1)[1].split()[19])
                if time.clock_gettime(time.CLOCK_BOOTTIME) - ticks / os.sysconf("SC_CLK_TCK") > 120:
                    continue
            try:
                namespace = os.readlink(pid / "ns/pid")
            except OSError:
                namespace = None  # Keep a running instance even if procfs is restricted.
            clients[namespace, number] = program_name
        except (OSError, ValueError, IndexError):
            continue  # Exited during the check.
    return clients


def owns_fusion_window(home, apps, pid, proc=Path("/proc")):
    """Only associate the main CAD process with a Monet-managed shortcut."""
    if not re.fullmatch(r"[1-9][0-9]{0,9}", pid):
        return False
    folder = proc / pid
    root = bottle(home)
    try:
        return (client_program(folder, root) == b"360"
                and f"name={BOTTLES}" in (folder / "root/.flatpak-info").read_text().splitlines()
                and direct_entry(root, small(apps / APP)))
    except (OSError, ValueError):
        return False


def window_display():
    """Open X11 lazily, using the install-time cache only in the isolated worker."""
    def connect():
        from Xlib import display, error
        try:
            # The isolated, single-threaded helper only uses core X11 and
            # XRes. Skip initializing unrelated extensions on each start.
            # Leave the Store and other Xlib versions on their defaults.
            ext = getattr(display, "ext", None)
            modules = getattr(ext, "__extensions__", None)
            if (__name__ == "__main__" and sys.flags.isolated and isinstance(modules, list)
                    and ("X-Resource", "res") in modules):
                try:
                    ext.__extensions__ = [("X-Resource", "res")]
                    return display.Display()
                finally:
                    ext.__extensions__ = modules
            return display.Display()
        except (error.DisplayError, error.ConnectionClosedError, error.XError) as exc:
            raise OSError("X11 is unavailable") from exc

    cache = Path(__file__).parent / "__pycache__" / "window" / sys.implementation.cache_tag
    if __name__ == "__main__" and sys.flags.isolated and cache.is_dir():
        # Use the normal standard library caches before redirecting Xlib
        # imports. Never change interpreter settings in the running Store.
        import platform, socket, traceback
        previous = sys.pycache_prefix, sys.dont_write_bytecode
        try:
            sys.pycache_prefix, sys.dont_write_bytecode = str(cache), True
            return connect()
        except (EOFError, ImportError, ValueError):
            pass  # A truncated cache can have a valid header. Try the source.
        finally:
            sys.pycache_prefix, sys.dont_write_bytecode = previous
    return connect()


def fusion_windows(display, match):
    """Return normal Wine windows whose XRes host owner matches a Fusion process."""
    from Xlib import X, Xatom, error
    from Xlib.ext import res
    if not display.has_extension(res.extname):
        return
    atom = display.intern_atom
    clients = display.screen().root.get_property(atom("_NET_CLIENT_LIST"), Xatom.WINDOW, 0, 4096)
    if not clients:
        return
    desktop = atom("_KDE_NET_WM_DESKTOP_FILE")
    kind, normal = atom("_NET_WM_WINDOW_TYPE"), atom("_NET_WM_WINDOW_TYPE_NORMAL")
    state, skip = atom("_NET_WM_STATE"), atom("_NET_WM_STATE_SKIP_TASKBAR")
    for xid in clients.value:
        try:
            owners = display.res_query_client_ids([{"client": xid, "mask": res.LocalClientPIDMask}]).ids
            if len(owners) != 1 or len(owners[0].value) != 1:
                continue
            program_name = match(owners[0].value[0])
            if not program_name:
                continue
            window = display.create_resource_object("window", xid)
            identity = window.get_property(desktop, X.AnyPropertyType, 0, 64)
            if identity is not None and identity.value != APP.removesuffix(".desktop").encode():
                continue
            cls = tuple(s.lower() for s in window.get_wm_class() or ())
            if cls not in (("steam_proton", "steam_proton"), ("fusion360.exe", "fusion360.exe")):
                continue
            types = window.get_property(kind, Xatom.ATOM, 0, 1)
            if not types or list(types.value) != [normal] or window.get_wm_transient_for():
                continue
            flags = window.get_property(state, Xatom.ATOM, 0, 64)
            if flags and skip in flags.value:
                continue
            yield window, program_name, identity is None
        except error.XError:
            continue  # Closed during discovery.


def identify_windows(display, pid):
    for window, _, unnamed in fusion_windows(display, lambda owner: owner == pid):
        if unnamed:
            window.change_property(display.intern_atom("_KDE_NET_WM_DESKTOP_FILE"),
                                   display.intern_atom("UTF8_STRING"), 8, APP.removesuffix(".desktop").encode())
    display.sync()


def identify(home, apps, pid, updates=None):
    """Share X11 setup across a burst of windows from one Fusion process."""
    import select
    if not owns_fusion_window(home, apps, pid):
        return 0
    connection = window_display()
    try:
        # Each byte represents an additional window notification. The first
        # scan covers all notifications that arrived during interpreter startup.
        covered = 1
        if updates is not None and select.select([updates], [], [], 0)[0]:
            covered += len(os.read(updates.fileno(), 4096))
        identify_windows(connection, int(pid))
        # Wait briefly for late windows without delaying the first scan.
        # Work also enforces a hard deadline on the whole helper.
        while updates is not None and select.select([updates], [], [], 0.18)[0]:
            batch = os.read(updates.fileno(), 4096)
            if not batch or not owns_fusion_window(home, apps, pid):
                break
            identify_windows(connection, int(pid))
            covered += len(batch)
        return covered
    finally:
        connection.close()


def helper_threads(root, pid, proc=Path("/proc"), groups=Path("/sys/fs/cgroup")):
    """Limit timer changes to this bottle's server and selected secondary
    workers. Never touch editor, graphics, sync or browser threads."""
    app = proc / pid
    group = (app / "cgroup").read_text().strip()
    uid = os.getuid()
    base = f"0::/user.slice/user-{uid}.slice/user@{uid}.service/app.slice/"
    if not group.startswith(base) or not re.fullmatch(
            rf"app-flatpak-{re.escape(BOTTLES)}-[0-9]+\.scope", group[len(base):]):
        return
    namespace = (app / "ns/pid").readlink()
    members = (groups / group[4:] / "cgroup.procs").read_text().split()
    if pid not in members or len(members) > 256:
        return
    servers = []
    for number in members:
        if number == pid or not number.isdecimal():
            continue
        folder = proc / number
        try:
            if folder.stat().st_uid != uid or (folder / "ns/pid").readlink() != namespace:
                continue
            with (folder / "cmdline").open("rb") as stream:
                exe = stream.read(192).partition(b"\0")[0].replace(b"\\", b"/").lower()
            server = exe.endswith(b"/bin/wineserver")
            if not server and exe != b"c:/windows/system32/winedevice.exe" and not re.fullmatch(
                    rb"c:/program files/autodesk/webdeploy/production/[a-f0-9]{32,64}/"
                    rb"autodesk identity manager/adskidentitymanager\.exe", exe):
                continue
            if os.fsencode("WINEPREFIX=" + str(root)) not in (folder / "environ").read_bytes().split(b"\0"):
                continue
            if server:
                # The server is shared by this bottle. Require the actual
                # Bottles runner executable and an unambiguous owner.
                binary = (folder / "exe").readlink()
                if (binary.parent.parent.parent == root.parent.parent / "runners"
                        and binary.parts[-2:] == ("bin", "wineserver")
                        and (folder / "comm").read_text().strip() == "wineserver"
                        and f"name={BOTTLES}" in (folder / "root/.flatpak-info").read_text().splitlines()):
                    servers.append(folder)
                continue
            for task in (folder / "task").iterdir():
                if task.name != number and task.name.isdecimal():
                    yield task, proc / task.name / "timerslack_ns", MINIMIZED_SLACK_NS
        except OSError:
            continue
    if len(servers) == 1:
        yield servers[0], servers[0] / "timerslack_ns", SERVER_SLACK_NS


DEFAULT_SLACK_NS = b"50000"
SERVER_SLACK_NS = b"2000000"
SHARED_SERVER_SLACK_NS = b"8000000"
MINIMIZED_SLACK_NS = b"16000000"
# Stagger the samples across Identity Manager's roughly 30-second cycle.
# Catch early handoffs and keep one check for workers quiet for 40 seconds.
IDLE_RECHECK_SECONDS = (8, 24, 45)


def timer_value(handle):
    handle.seek(0)
    return handle.read(32).strip()


def restore_timer(handle, expected):
    try:
        # Keep a later change by the application or another power manager.
        if timer_value(handle) == expected:
            handle.seek(0)
            handle.write(DEFAULT_SLACK_NS)
    except OSError:
        pass  # The original thread exited. Never reopen a recycled ID.


def idle_workers(threads, stack, cancelled, selected, *, editors=1):
    """Find frequent sleepers without changing any timer or opening X11."""
    samples = []
    start = time.monotonic()
    for index, (task, timer, slack) in enumerate(threads):
        if index >= 64:
            break
        # If the app reset one of our timers to the default during the
        # delay, respect that decision even if the worker is still busy.
        if task in selected:
            continue
        handle = None
        try:
            # Pin the kernel file before sampling. The task path disappears
            # if this thread exits or no longer belongs to the helper.
            handle = stack.enter_context(timer.open("r+b", buffering=0))
            if timer_value(handle) != DEFAULT_SLACK_NS:
                handle.close()
                continue
            used, _, count = map(int, (task / "schedstat").read_bytes().split())
            samples.append((task, handle, used, count, slack))
        except (OSError, ValueError):
            if handle is not None:
                handle.close()
    # Identity Manager alternates bursts between workers. A shorter
    # snapshot misses one even when it wakes hundreds of times a second.
    # Closing the pipe still cancels the wait immediately.
    if not samples:
        return []
    elapsed = 0 if cancelled(1.0) else time.monotonic() - start
    if not 0 < elapsed <= 2:
        # A property event can cancel just this sample. Don't hold the
        # entire batch open for the rest of the minimized session.
        for _, handle, _, _, _ in samples:
            handle.close()
        return []
    workers = []
    for task, handle, used, count, slack in samples:
        try:
            now, _, turns = map(int, (task / "schedstat").read_bytes().split())
            # Ignore sustained work and infrequent wakeups. The shared
            # server must be waking much more frequently to qualify.
            rate, limit = 300, 100_000_000
            if slack == SERVER_SLACK_NS:
                # Both processes share one server. Bound its combined CPU
                # budget and require twice the wakeups with two editors.
                rate, limit = (2000, 300_000_000) if editors > 1 else (1000, 200_000_000)
                if editors > 1:
                    slack = SHARED_SERVER_SLACK_NS
            if turns - count >= rate * elapsed and 0 <= now - used < limit * elapsed:
                workers.append((handle, slack))
                selected.add(task)
                continue
        except (OSError, ValueError):
            pass
        handle.close()
    return workers


def quiet_workers(workers, stack):
    """Group frequent timer requests only while the window is hidden."""
    changed = False
    for handle, slack in workers:
        try:
            if timer_value(handle) != DEFAULT_SLACK_NS:
                continue
            stack.callback(restore_timer, handle, slack)
            handle.seek(0)
            handle.write(slack)
            changed = True
        except (OSError, ValueError):
            continue
    return changed


def design_windows(connection, owners):
    """Require every requested editor to have an identified window."""
    matches = list(fusion_windows(connection, lambda owner: owner if owner in owners else None))
    if {pid for _, pid, _ in matches} != owners or any(unnamed for _, _, unnamed in matches):
        return frozenset()
    return frozenset(w for w, _, _ in matches)


def session_threads(root, pids):
    # Multiple windows can share a process and multiple processes can
    # share a scope. Sample each task once, including the shared server.
    seen = set()
    for pid in pids:
        for task, timer, slack in helper_threads(root, pid):
            if task not in seen:
                seen.add(task)
                yield task, timer, slack


def fusion_idle(home, apps, request):
    """Watch for early handoffs, then sleep until a window or Work event."""
    pids = request.split(" ", 8)
    if len(pids) > 8 or len(set(pids)) != len(pids):
        return

    def owned():
        if not all(owns_fusion_window(home, apps, pid) for pid in pids):
            return False
        return len(pids) == 1 or len({Path("/proc", pid, "ns/pid").readlink() for pid in pids}) == 1

    if not owned():
        return
    owners = set(map(int, pids))
    from contextlib import ExitStack
    import select
    import signal

    def stop(*_):
        raise SystemExit

    def cancelled(timeout):
        # Work closes the pipe when a design window becomes visible.
        return bool(select.select([sys.stdin], [], [], timeout)[0])

    signal.signal(signal.SIGTERM, stop)
    with ExitStack() as stack:
        selected = set()
        workers = idle_workers(session_threads(bottle(home), pids), stack, cancelled, selected, editors=len(pids))
        if not workers:
            return
        # Opening a display loads all the X extensions. Defer that cost
        # until there is work to do, then prove ownership before writing.
        connection = window_display()
        stack.callback(connection.close)
        from Xlib import X, Xatom

        windows = design_windows(connection, owners)
        if not windows:
            return
        state = connection.intern_atom("_NET_WM_STATE")
        minimized = connection.intern_atom("_NET_WM_STATE_HIDDEN")
        for window in windows:
            window.change_attributes(event_mask=X.PropertyChangeMask | X.StructureNotifyMask)

        def hidden():
            for window in windows:
                flags = window.get_property(state, Xatom.ATOM, 0, 64)
                if not flags or minimized not in flags.value or window.get_attributes().map_state != X.IsUnmapped:
                    return False
            return True

        def stop_before(deadline):
            # A title or progress update must not cancel the one-second
            # sample. Use the same restore checks during and between samples.
            while True:
                if not connection.pending_events():
                    timeout = None if deadline is None else max(0, deadline - time.monotonic())
                    ready, _, _ = select.select([connection, sys.stdin], [], [], timeout)
                    if sys.stdin in ready:
                        return True
                    if not ready:
                        return False
                    continue
                event = connection.next_event()
                if event.type in (X.MapNotify, X.DestroyNotify):
                    return True
                if event.type == X.PropertyNotify and event.atom == state and not hidden():
                    return True
                if cancelled(0):
                    return True

        stopped = False

        def interrupted(timeout):
            nonlocal stopped
            stopped = stop_before(time.monotonic() + timeout)
            return stopped

        if not hidden() or cancelled(0) or not quiet_workers(workers, stack):
            return
        # Identity Manager can keep one worker quiet for 40 seconds before
        # handing work back. Bound the checks to the first minute, using
        # absolute deadlines so window events cannot restart the schedule.
        started = time.monotonic()
        checks = iter(started + delay for delay in IDLE_RECHECK_SECONDS)
        recheck = next(checks, None)
        while not stop_before(recheck):
            recheck = next(checks, None)
            if not owned():
                return
            late = idle_workers(session_threads(bottle(home), pids), stack, interrupted, selected, editors=len(pids))
            if stopped or design_windows(connection, owners) != windows or not hidden() or cancelled(0):
                return
            if late:
                quiet_workers(late, stack)


def owner_program(pid, clients, proc=Path("/proc")):
    """A guest PID alone may also belong to a game in a different sandbox."""
    folder = proc / str(pid)
    try:
        namespace = os.readlink(folder / "ns/pid")
        if not any(ns == namespace for ns, _ in clients):
            return None
        with (folder / "status").open("rb") as stream:
            for line in stream:
                if line.startswith(b"NSpid:"):
                    return clients.get((namespace, line.split()[-1].decode("ascii")))
    except (OSError, ValueError):
        pass  # The window owner exited.
    return None


def front_design(connection, designs):
    """Choose among verified editor windows using KWin's bottom-to-top order."""
    from Xlib import Xatom
    atom = connection.intern_atom
    root = connection.screen().root
    current = root.get_property(atom("_NET_CURRENT_DESKTOP"), Xatom.CARDINAL, 0, 1)
    order = root.get_property(atom("_NET_CLIENT_LIST_STACKING"), Xatom.WINDOW, 0, 4096)
    if (not current or len(current.value) != 1 or current.bytes_after
            or not order or order.bytes_after or not designs.keys() <= set(order.value)):
        return None
    desktop = atom("_NET_WM_DESKTOP")
    state, hidden = atom("_NET_WM_STATE"), atom("_NET_WM_STATE_HIDDEN")
    minimized = None
    for xid in reversed(order.value):
        window = designs.get(xid)
        if window is None:
            continue
        location = window.get_property(desktop, Xatom.CARDINAL, 0, 1)
        if not location or len(location.value) != 1 or location.bytes_after:
            return None
        if location.value[0] not in (current.value[0], 0xffffffff):
            continue  # Another virtual desktop.
        flags = window.get_property(state, Xatom.ATOM, 0, 64)
        if flags is None or hidden not in flags.value:
            return window
        if minimized is None:
            minimized = window
    return minimized


def owned_targets(clients):
    """None means XRes is unavailable. An empty list means no verified match."""
    if not any(ns for ns, _ in clients):
        return None
    try:
        connection = window_display()
    except ImportError:
        return None
    except OSError:
        return []
    try:
        from Xlib import error
        from Xlib.ext import res
        try:
            if not connection.has_extension(res.extname):
                return None
            matches = list(fusion_windows(connection, lambda pid: owner_program(pid, clients)))
            designs = {window.id: window for window, program, _ in matches if program == b"360"}
            if len(designs) > 1:
                preferred = front_design(connection, designs)
                if preferred is not None:
                    return [(hex(preferred.id), b"360")]
            return [(hex(window.id), program) for window, program, _ in matches]
        except (OSError, error.DisplayError, error.ConnectionClosedError, error.XError):
            return []
    except ImportError:
        return None
    finally:
        connection.close()


def wine_windows():
    try:
        rows = subprocess.check_output(["/usr/bin/wmctrl", "-lxp"], text=True, errors="replace",
                                       stderr=subprocess.DEVNULL, timeout=1)
    except (OSError, subprocess.SubprocessError):
        return None
    windows = []
    for line in rows.splitlines():
        parts = line.split(None, 5)
        if (len(parts) >= 5 and re.fullmatch("0x[0-9a-fA-F]+", parts[0])
                and parts[3].lower() in ("steam_proton.steam_proton", "fusion360.exe.fusion360.exe")):
            windows.append((parts[0], parts[2], parts[5] if len(parts) == 6 else ""))
    return windows


def focus_targets(clients):
    """Observation only. The startup handoff must never activate a window."""
    return matching_windows(clients, wine_windows())


def matching_windows(clients, windows):
    if windows is None:
        return owned_targets(clients) or []
    if not windows:
        return []
    by_number = {number: program for (_, number), program in clients.items()}
    can_verify = any(ns for ns, _ in clients)
    candidates = [(xid, by_number[pid], title) for xid, pid, title in windows if pid in by_number]
    # Wine can publish a missing, stale or host PID. In a mixed list we must
    # verify ownership even when one window has the expected guest PID.
    unknown_owner = len(windows) != len(candidates)
    # In the usual case KWin has already verified the sole main window.
    # Avoid loading the X11 modules afresh on each click of the shortcut.
    main = [xid for xid, program, _ in candidates if program == b"360"]
    if len(main) == 1 and not unknown_owner and can_verify:
        try:
            prop = subprocess.check_output(["/usr/bin/xprop", "-id", main[0], "_KDE_NET_WM_DESKTOP_FILE"],
                                           stderr=subprocess.DEVNULL, timeout=0.25)
            if prop.strip() == b'_KDE_NET_WM_DESKTOP_FILE(UTF8_STRING) = "monet-autodesk-fusion"':
                return [(main[0], b"360")]
        except (OSError, subprocess.SubprocessError):
            pass
    matches = owned_targets(clients)
    if matches is not None:
        return matches
    if unknown_owner and can_verify:
        return []  # An ambiguous snapshot lost XRes. Do not guess from a title.
    # Older desktops without XRes only report the guest PID.
    return [(xid, program) for xid, program, title in candidates
            if re.search(r"(?:^|\s[-–—]\s)Autodesk Fusion(?: 360)?\b", title, re.I)]


def focus_desktop(clients):
    """Let KWin pick among the verified editors in this Wine session."""
    editors = [ns for (ns, _), program in clients.items() if program == b"360"]
    if not 1 <= len(editors) <= 8 or not all(editors) or len(set(editors)) != 1:
        return None
    owners = []
    for pid in bottle_pids(application_scopes()):
        if owner_program(pid, clients) != b"360" or pid in owners:
            continue
        owners.append(pid)
        if len(owners) < len(editors):
            continue
        try:
            answer = subprocess.check_output(
                ["/usr/bin/busctl", "--user", "--auto-start=no", "call", "org.monet.Work",
                 "/org/monet/Work", "org.monet.Work", "ActivateFusion", "s", " ".join(owners)],
                stderr=subprocess.DEVNULL, timeout=1)
        except (OSError, subprocess.SubprocessError):
            return None
        return {b"i 1": True, b"i -1": False}.get(answer.strip())
    return None


def focus_running(clients):
    snapshot = wine_windows()
    # A sole window needs no desktop selection. Keep the existing quick
    # check for it and reuse this list if the desktop service is unavailable.
    if snapshot is None or len(snapshot) > 1:
        result = focus_desktop(clients)
        if result is not None:
            return result
    try:
        main, splash = [], []
        for xid, program in matching_windows(clients, snapshot):
            target = main if program == b"360" else splash
            target.append(xid)
        # Prefer the CAD window over a leftover splash, and don't guess
        # between indistinguishable windows on different desktops.
        windows = main or splash
        if len(windows) == 1:
            return subprocess.run(["/usr/bin/wmctrl", "-ia", windows[0]], timeout=1).returncode == 0
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def application_scopes():
    uid = os.getuid()
    return Path(f"/sys/fs/cgroup/user.slice/user-{uid}.slice/user@{uid}.service/app.slice")


def bottle_pids(apps):
    for scope in apps.glob(f"app-flatpak-{BOTTLES}-*.scope"):
        try:
            for pid in (scope / "cgroup.procs").read_bytes().split():
                if pid.isdigit():
                    yield pid.decode("ascii")
        except OSError:
            continue


def server_candidates(proc, apps):
    """Look in the account's Bottles scopes first on a warm launch."""
    if apps is None and proc == Path("/proc"):
        apps = application_scopes()
    if apps is not None:
        yield from bottle_pids(apps)
    # Other launchers, nested processes or an app that just changed scopes.
    yield from os.listdir(proc)


def wine_session(root, proc=Path("/proc"), *, apps=None):
    """Find only this account's live Bottles server for this exact prefix."""
    prefix = os.fsencode("WINEPREFIX=" + str(root))
    uid = os.getuid()
    for number in server_candidates(proc, apps):
        if not number.isdecimal():
            continue
        try:
            # The cold path visits every PID. Defer creating Path objects
            # and reading metadata until the short process name matches.
            folder = f"{proc}/{number}"
            if os.stat(folder).st_uid != uid:
                continue
            with open(f"{folder}/comm", "rb", buffering=0) as name:
                if name.read(32).rstrip(b"\n") != b"wineserver":
                    continue
            pid = proc / number
            info = (pid / "root/.flatpak-info").read_text().splitlines()
            if f"name={BOTTLES}" not in info or prefix not in (pid / "environ").read_bytes().split(b"\0"):
                continue
            return number
        except (OSError, ValueError):
            continue  # Unrelated process or a server that just exited.
    return None


def use_existing(clients):
    if not clients:
        return False
    if not focus_running(clients):
        subprocess.run(["/usr/bin/notify-send", "Autodesk Fusion",
                        "Fusion is already running. Use Alt+Tab to switch to it or wait for it to open."],
                       check=False, timeout=2)
    return True


def on_external_power(supplies=Path("/sys/class/power_supply")):
    """Only choose integrated graphics on a confirmed battery-powered laptop."""
    battery = False
    offline = False
    uncertain = False
    for supply in supplies.glob("*"):
        try:
            scope = supply / "scope"
            if scope.exists() and scope.read_text().strip() == "Device":
                continue
            kind = (supply / "type").read_text().strip()
            if kind == "Battery":
                present = supply / "present"
                if not present.exists() or present.read_text().strip() == "1":
                    battery = True
            elif kind == "Mains" or kind.startswith("USB"):
                online = (supply / "online").read_text().strip()
                if online == "1":
                    return True
                if online == "0":
                    offline = True
                else:
                    uncertain = True
        except OSError:
            uncertain = True
    return False if battery and offline and not uncertain else None


def launch_graphics(root, apps, *, new_session=True):
    """Choose rendering for a new editor. Only switch GPUs on a cold start."""
    try:
        entry = small(apps / APP)
        if not direct_entry(root, entry):
            return None
        raw = small(root / "bottle.yml")
        profile(raw)
        settings = controls(raw)
        mode = "saved"
        if new_session and entry.endswith(AUTO_GRAPHICS) and settings["dedicated"] is not None:
            desired = on_external_power()
            if desired is not None and desired != settings["dedicated"]:
                mode = "dedicated" if desired else "integrated"
        # Respect custom environments and DXVK config files. Restrict these
        # defaults to the verified X11/DXVK 3 path, independent of GPU choice.
        params = parameters(raw)
        versions = re.findall(rb"(?m)^DXVK:(.*)$", raw)
        render = (settings["canWeb"] and len(versions) == 1
                  and re.fullmatch(rb" dxvk-3(?:\.[0-9]+)+", versions[0]) is not None
                  and len(re.findall(rb"(?m)^Parameters:", raw)) == 1
                  and re.findall(rb"(?m)^    dxvk:(.*)$", params) == [b" true"]
                  and re.findall(rb"(?m)^    wayland:(.*)$", params) == [b" false"]
                  and not os.path.lexists(root / "dxvk.conf")
                  and not os.path.lexists(root / "drive_c/dxvk.conf")
                  and not any((root / PRODUCTION).glob("*/dxvk.conf")))
        if render or mode != "saved":
            return mode, render
    except (OSError, ValueError):
        pass
    return None


# Runs inside the Bottles Flatpak. Its Application profile normally filters
# inherited GPU variables. Use the same executor as bottles-cli, on a private
# copy of the profile. Never persist an AC/battery switch in bottle.yml.
GPU_LAUNCH = """
import os, sys
mode, name, path = sys.argv[-3:]
try:
    sys.path.insert(0, "/app/share/bottles")
    import gi
    gi.require_version("Gtk", "4.0")
    from gi.repository import Gio
    from bottles.backend.managers.manager import Manager
    from bottles.backend.wine.executor import WineExecutor
    from bottles.frontend.params import APP_ID
    manager = Manager(g_settings=Gio.Settings.new(APP_ID), is_cli=True)
    manager.checks()
    original = manager.local_bottles[name]
    config = original.copy()
    params = original.Parameters.copy()
    if (config is original or params is original.Parameters or
            not isinstance(params.discrete_gpu, bool)):
        raise ValueError("Unsupported graphics setting")
    config.Parameters = params
    if mode != "saved":
        config.Parameters.discrete_gpu = mode == "dedicated"
    overrides = {}
    if sys.argv[1:-3] == ["--render"]:
        web = {"WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": "--disable-gpu"}
        # Recheck the actual configuration loaded by Bottles before overriding it.
        if (params.dxvk is True and params.wayland is False and config.DXVK.startswith("dxvk-3.")
                and config.Environment_Variables in ({}, web)
                and not any(k in os.environ for k in ("DXVK_CONFIG", "DXVK_CONFIG_FILE"))):
            # Multiple D3D11 devices each create a compiler pool. Keep CPU
            # headroom for the UI and prefer mailbox presentation with a
            # short queue for interactive CAD. Leave web rendering alone.
            workers = min(4, max(1, (os.cpu_count() or 2) // 2))
            overrides["environment"] = {
                "DXVK_CONFIG": f"dxvk.numCompilerThreads={workers};dxvk.tearFree=True;dxgi.maxFrameLatency=1"
            }
    executor = WineExecutor(config, exec_path=path, args="", **overrides)
    launch = executor.run_cli
except Exception:
    # Older Bottles versions can still open the app with its saved choice.
    os.execv("/app/bin/bottles-cli", ["bottles-cli", "run", "-b", name, "-e", path])
# A failure after dispatch must never execute the same launcher twice.
if getattr(launch(), "ok", None) is False:
    sys.exit(1)
"""


def bottles_command(root, executable, *, returning=False, apps=None, second=None):
    # Flatpak shares /tmp between Bottles invocations. With a *different*
    # PID namespace the new Wine client can evict a live server and leave
    # Fusion frozen. Join only the matching server, never a game or another
    # Flatpak. A sign-in callback must never boot a new Wine session.
    pid = wine_session(root)
    if returning and not pid:
        raise ValueError("No active Fusion session")
    # Check the clients of the same server we would join. A window may
    # have appeared while the updater was replacing files.
    if second is not None:
        # A second launch must join the exact original session. Never turn
        # a failed check into a cold start or a sign-in handoff.
        if not pid or returning or (pid, fusion_clients(root, pid)) != second:
            raise ValueError("Fusion session changed")
    elif not returning and pid and use_existing(fusion_clients(root, pid)):
        return None
    args = ["/usr/bin/flatpak", "run"]
    if pid:
        args += ["--parent-pid=" + pid, "--parent-share-pids"]
    # Autodesk background services can outlive the editor. A reopened editor
    # still needs the render settings when joining that Wine namespace.
    if not returning and apps is not None:
        choice = launch_graphics(root, apps, new_session=not pid)
        if choice is not None:
            mode, render = choice
            return [*args, "--env=LOG_LEVEL=CRITICAL", "--command=python3", BOTTLES, "-I", "-c",
                    GPU_LAUNCH, *(["--render"] if render else []), mode, NAME, str(executable)]
    return [*args, "--env=LOG_LEVEL=CRITICAL", "--command=bottles-cli", BOTTLES,
            "run", "-b", NAME, "-e", str(executable)]


def launch_command(home, *, apps=None):
    """Prepare a stable launch or sign-in handoff. Never retry dispatch."""
    returning = apps is None
    # A short gap should be cheap. Give slower updates about three seconds.
    for delay in (0, 0.08, 0.2, 0.4, 0.8, 1.6):
        if delay:
            time.sleep(delay)
        try:
            files = installation(home)
        except (OSError, ValueError):
            continue
        config, launcher, executable, identity, _ = files
        if not returning:
            refresh_shortcuts(apps, config.parent, launcher, identity, fusion_icon(config.parent, executable.parent))
        command = bottles_command(config.parent, identity if returning else launcher, returning=returning, apps=apps)
        if command is None:
            return None
        # A deployment can finish during shortcut maintenance or the Wine
        # lookup. Only hand off to the same build we just checked.
        try:
            if installation(home) == files:
                return command
        except (OSError, ValueError):
            continue
    raise ValueError("No stable Fusion installation")


def return_to_fusion(home, uri):
    if not uri.lower().startswith("adskidmgr:") or any(c in uri for c in "\r\n\0"):
        raise ValueError("Unexpected scheme")
    args = launch_command(home)
    # No shell, retry, saved link or diagnostic output containing the URI.
    with open(os.devnull, "wb") as silent:
        os.dup2(silent.fileno(), 1)
        os.dup2(silent.fileno(), 2)
    os.execv(args[0], [*args, "--", uri])


def handoff_status(root):
    """Observe only. The user may already be in another app."""
    clients = fusion_clients(root, wine_session(root))
    if not clients:
        return "empty"
    if b"360" in clients.values():
        try:
            if any(program == b"360" for _, program in focus_targets(clients)):
                return "ready"
        except (OSError, subprocess.SubprocessError):
            pass  # The window manager may still be starting.
    return "starting"


def startup_diagnostic(window_seen, status):
    """Opt-in test output. Never include the launch command or application data."""
    if os.environ.get("MONET_FUSION_STARTUP_DIAGNOSTICS") != "1":
        return
    window = "seen" if window_seen else "unseen"
    code = str(status) if type(status) is int else "pending"
    try:
        os.write(2, f"Monet Fusion launcher: window={window} status={code}\n".encode("ascii"))
    except OSError:
        pass  # A closed test terminal must not interrupt a launch.


def wait_for_handoff(root, process, deadline):
    """Return whether a window was observed. The CLI may exit before Wine starts."""
    detached = False
    until = deadline
    delay = 0.1
    while (remaining := until - time.monotonic()) > 0:
        interval = min(delay, remaining)
        delay = min(delay * 2, 1.5)
        if detached:
            time.sleep(interval)
        else:
            try:
                status = process.wait(timeout=interval)
            except subprocess.TimeoutExpired:
                pass
            else:
                startup_diagnostic(False, status)
                if status:
                    raise OSError("Fusion launch failed")
                detached = True
                delay = 0.1  # Start checking promptly after a late handoff.

        if time.monotonic() >= deadline:
            return False
        state = handoff_status(root)
        if state == "ready":
            return True
        # Allow a gap even if the updater changes Wine servers. If nothing
        # starts, release the lock for a manual retry. Never replay a launch.
        if detached and state == "empty":
            until = min(until, time.monotonic() + 4)
        else:
            until = deadline
    # Only the shorter, empty-session grace period means Bottles exited
    # without handing off. An updater still running at the deadline is fine.
    if until < deadline:
        raise OSError("No Fusion process appeared after the launcher exited")
    return False


def launch_problem():
    """Offer the existing Store review after releasing both launcher locks."""
    try:
        result = subprocess.run(
            ["/usr/bin/notify-send", "--app-name=Autodesk Fusion", "--action=store=Open Store",
             "--wait", "Autodesk Fusion", "Monet couldn’t confirm Fusion opened. "
             "Check your installation or try Fusion online in the Store."],
            stdout=subprocess.PIPE, text=True, timeout=30, check=False)
        if result.returncode == 0 and result.stdout.strip() == "store":
            # Use the Store paired with this image or account preview.
            store = Path(__file__).absolute().parents[3] / "libexec/monet-store"
            if not os.access(store, os.X_OK):
                store = Path("/usr/libexec/monet-store")
            subprocess.Popen([str(store), "search:Autodesk Fusion"], stdin=subprocess.DEVNULL,
                             start_new_session=True)
    except (OSError, subprocess.SubprocessError):
        pass  # The notification service may disappear during logout.


def open_second_window(home, apps):
    """Explicit Store action only. Leave Autodesk's confirmation in place."""
    root = bottle(home)
    with bottle_lock(root) as acquired, bottle_lock(root / "drive_c") as ready:
        if not acquired or not ready:
            return "Fusion is busy. Wait for the current launch or setup to finish."
        server = wine_session(root)
        clients = fusion_clients(root, server)
        editors = sum(program == b"360" for program in clients.values())
        if editors > 1:
            return "Two Fusion editors are already running. Use Alt+Tab to switch between them."
        if not editors or len(clients) != 1 or not direct_entry(root, small(apps / APP)):
            return "Open Fusion from Monet first and wait for it to finish starting."
        files = installation(home)
        targets = owned_targets(clients)
        if not targets or len(targets) != 1 or targets[0][1] != b"360":
            return "Wait for the first Fusion window to finish opening and try again."
        command = bottles_command(root, files[1], second=(server, clients))
        if installation(home) != files:
            return "Fusion updated. Check the first window and try again."
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
        # The first window would immediately satisfy normal handoff checks.
        # Keep duplicate clicks out until a new launcher or editor appears.
        for _ in range(50):
            time.sleep(0.25)
            if fusion_clients(root, server) != clients:
                return
            if process.poll() not in (None, 0):
                break
        return "Monet couldn’t confirm a second window. Check Fusion for a message."


def startup_editor(root, previous):
    """Look only for the editor in this bottle, never the updater or its helpers."""
    def editor(pid):
        try:
            return client_program(Path("/proc") / pid, root) == b"360"
        except OSError:
            return False  # The process can exit while procfs is being read.

    if previous and editor(previous):
        return previous
    return next((pid for pid in bottle_pids(application_scopes()) if pid != previous and editor(pid)), None)


def startup_power(cancel, deadline, root=None):
    """Borrow Performance during loading only. Never set the user's power profile."""
    try:
        import dbus
    except ImportError:
        return
    name = "net.hadess.PowerProfiles"
    props = "org.freedesktop.DBus.Properties"
    bus = None
    try:
        if cancel.is_set() or on_external_power() is not True:
            return
        # Pin the service owner and use a private connection. Even if a call
        # times out or the launcher dies the service can release our hold.
        bus = dbus.SystemBus(private=True)
        profiles = bus.get_object(bus.get_name_owner(name), "/net/hadess/PowerProfiles", introspect=False)
        power = bus.get_object(bus.get_name_owner("org.freedesktop.UPower"),
                               "/org/freedesktop/UPower", introspect=False)

        def available(profile):
            state = profiles.GetAll(name, dbus_interface=props, timeout=1)
            return (state.get("ActiveProfile") == profile
                    and state.get("PerformanceDegraded") == "" and not state.get("PerformanceInhibited")
                    and (profile != "balanced" or state.get("ActiveProfileHolds") == [])
                    and any(p.get("Profile") == "performance" for p in state.get("Profiles", ()))
                    and not power.Get("org.freedesktop.UPower", "OnBattery", dbus_interface=props, timeout=1)
                    and on_external_power() is True)

        if not available("balanced") or cancel.is_set() or time.monotonic() >= deadline:
            return
        cookie = profiles.HoldProfile("performance", "Starting Autodesk Fusion", "monet-autodesk-fusion",
                                      dbus_interface=name, timeout=3)
        try:
            editor = None
            missing = False
            while (remaining := deadline - time.monotonic()) > 0:
                if cancel.wait(min(1, remaining)) or not available("performance"):
                    break  # Unplug, thermal limit or manual switch. Never reacquire.
                if root is not None:
                    # The splash can satisfy the launcher handoff and then exit.
                    # Allow slow starts and one missed poll during a PID handoff.
                    current = startup_editor(root, editor)
                    if current:
                        editor, missing = current, False
                    elif editor:
                        if missing:
                            break
                        missing = True
        finally:
            profiles.ReleaseProfile(cookie, dbus_interface=name, timeout=3)
    except (dbus.DBusException, OSError):
        pass  # Optional. Bottles has already been dispatched.
    finally:
        if bus is not None:
            bus.close()


def open_fusion(home, apps):
    root = bottle(home)
    # One launcher owns the request even if it has to wait for setup.
    # Other clicks can still raise a window, but never queue a second start.
    with bottle_lock(root) as acquired:
        # The CLI may exit before a window appears. Conversely a running
        # window can be ready while the original launcher still holds the lock.
        server = wine_session(root)
        clients = fusion_clients(root, server)
        if (clients and focus_running(clients)) or not acquired:
            return
        if server:
            # The updater may have exited just before Fusion appears. Wine
            # itself can restart at this point, so refresh both process IDs.
            time.sleep(0.08)
            clients = fusion_clients(root, wine_session(root))
            if clients and focus_running(clients):
                return
            time.sleep(0.27)
            if use_existing(fusion_clients(root, wine_session(root))):
                return
        # A display change can take up to 51 seconds. Only the standalone
        # launcher waits. The Store and repeat clicks never block on a lock.
        with bottle_lock(root / "drive_c", wait_for_setup=True) as ready:
            if not ready:
                subprocess.run(["/usr/bin/notify-send", "Autodesk Fusion",
                                "Fusion settings are still busy. Open Fusion again when setup finishes."],
                               check=False, timeout=2)
                return
            command = launch_command(home, apps=apps)
            if command is None:
                return
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL)
            deadline = time.monotonic() + 25
            cancel = None
            if "--render" in command and command[-3] != "integrated":
                # The window appears well before add-ins and the UI are ready.
                # Keep the optional hold off the launch path and out of both locks.
                import threading
                cancel = threading.Event()
                try:
                    threading.Thread(target=startup_power, args=(cancel, time.monotonic() + 40, root),
                                     name="Fusion startup power", daemon=False).start()
                except RuntimeError:
                    pass
            try:
                window_seen = wait_for_handoff(root, process, deadline)
            except Exception:
                if cancel is not None:
                    cancel.set()
                raise
    # A mapped window owns subsequent clicks. Reap a long-lived CLI within
    # the original startup budget without blocking settings or a new launch.
    if process.returncode is None:
        try:
            status = process.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            startup_diagnostic(window_seen, None)
            return
        startup_diagnostic(window_seen, status)
        # A splash can complete the handoff before Bottles reports a failure.
        # Allow the same updater gap as wait_for_handoff, outside both locks.
        # A normal close, surviving editor or replacement launcher needs no alert.
        if status and handoff_status(root) == "empty":
            remaining = deadline - time.monotonic()
            if remaining > 0:
                time.sleep(min(4, remaining))
            if handoff_status(root) == "empty":
                if cancel is not None:
                    cancel.set()
                raise OSError("Fusion launch failed after the first window appeared")


def refresh_shortcuts(apps, root, launcher, identity, icon):
    # A cold launch has validated the new build. Only refresh shortcuts
    # that still match our templates. Never create an association on launch.
    for name, program_path in ((APP, launcher), (IDENTITY, identity)):
        path = apps / name
        try:
            entry = small(path)
            if direct_entry(root, entry, identity=name == IDENTITY):
                updated = shortcut(program_path, icon, identity=name == IDENTITY,
                                   automatic=entry.endswith(AUTO_GRAPHICS))
            elif name == IDENTITY:
                updated = migrated_identity(entry, root, identity, icon)
            else:
                continue  # Older app commands are upgraded in the Store after review.
            if updated and updated != entry and small(path) == entry:
                save(path, updated, replace=True)
        except (OSError, ValueError, RuntimeError):
            continue  # Optional shortcut maintenance must never prevent an ordinary open.


def migrated_identity(entry, root, identity, icon):
    """Upgrade an existing opt-in, retaining any personal icon from early previews."""
    build = re.search(rb'/production/([a-f0-9]{32,64})/Autodesk Identity Manager/AdskIdentityManager.exe"', entry)
    if not build:
        return None
    old = root / PRODUCTION / build[1].decode() / identity.parent.name / identity.name
    previous, = re.findall(rb"(?m)^Icon=(.+)$", entry)
    if managed(entry, shortcut(old, previous.decode(), identity=True, legacy=True),
               b"Comment=Return to Autodesk Fusion in Bottles"):
        return shortcut(identity, icon if generated_icon(root, entry) else previous.decode(), identity=True)
    return None


if __name__ == "__main__":
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    if len(sys.argv) == 3 and sys.argv[1] == "--idle":
        fusion_idle(Path.home(), data / "applications", sys.argv[2])
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == "--identify":
        # Optional desktop metadata. Never launch, focus or notify on this path.
        updates = sys.stdin if sys.stdin and not sys.stdin.isatty() else None
        print(identify(Path.home(), data / "applications", sys.argv[2], updates))
        sys.exit(0)


# Only the Store and launcher start other programs. Keep this import off
# the two short-lived Monet Work paths above.
import subprocess


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--open"]:
            open_fusion(Path.home(), data / "applications")
        elif sys.argv[1:] == ["--new-window"]:
            message = open_second_window(Path.home(), data / "applications")
            if message:
                subprocess.run(["/usr/bin/notify-send", "Autodesk Fusion", message], check=False, timeout=2)
        elif len(sys.argv) == 3 and sys.argv[1] == "--return":
            return_to_fusion(Path.home(), sys.argv[2])
        else:
            sys.exit(2)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        if sys.argv[1] == "--return":
            subprocess.run(["/usr/bin/notify-send", "Autodesk Fusion", "Open Fusion and sign in again."],
                           check=False)
        else:
            launch_problem()
        sys.exit(1)

"""Small read-only checks shared by the Settings workers and monet-quick."""

import json
import math
import os
from pathlib import Path
import re
import stat


def _marker(path, *, limit=1024):
    # Never leave a desktop worker blocked on a pipe or reading an unbounded
    # settings file. Only the preferences JSON needs more than a KiB.
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            return ""
        data = stream.read(limit + 1)
        return data.decode().strip() if len(data) <= limit else ""


def light_state(config):
    try:
        mode = _marker(config / "monet/light")
    except (OSError, ValueError):
        return "hours"
    return mode if mode in ("mist", "smoke") else "hours"


def drawn_by_processor(run):
    """Nothing but the processor draws the screen (a virtual machine, or no graphics driver)."""
    info = run("busctl", "--user", "call", "org.kde.KWin", "/KWin", "org.kde.KWin",
               "supportInformation", timeout=5) or ""
    return bool(re.search(r"OpenGL renderer string: (llvmpipe|softpipe)|Compositing Type: QPainter", info))


# Monet's paintings, each in four lights (wallpapers/Monet/contents/), one for each season (monet-light),
# or a photo of yours painted in the same four lights (monet-paint).
SERIES = ("hours", "lilies", "haystacks", "magpie", "seasons", "photo")

# Settings' Glass slider, from none to clear (monet-light dresses the desktop in each).
GLASS = ("solid", "matte", "frosted", "clear")


def glass_level(chosen, processor):
    """The glass someone chose (0.9.3 kept true or false), or until they have, solid where
    blurring would make everything lag (as monet-light does)."""
    if chosen in GLASS:
        return chosen
    if isinstance(chosen, bool):
        return "clear" if chosen else "solid"
    return "solid" if processor() else "clear"


def preferences(path, processor):
    """Keep unknown or damaged fields out of the window's JSON reply."""
    try:
        saved = json.loads(_marker(path, limit=65536))
    except (OSError, ValueError, RecursionError):
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    glass = glass_level(saved.get("glass"), processor)
    series = saved.get("series") if saved.get("series") in SERIES else "hours"
    switches = ("hours", "placard", "weather", "dodge", "snap", "titles")
    return {"glass": glass, "series": series,
            **{key: saved[key] if isinstance(saved.get(key), bool) else True for key in switches}}


def paint_state(paintings, run):
    """{"state": "painting" (with "percent"), "ready" (with "preview", a file URL) or "", and
    "failed" when the last photo couldn't be painted}."""
    painting = (run("systemctl", "--user", "is-active", "monet-paint.service") or "").strip() in ("active", "activating")
    found = {"failed": (paintings / "failed").exists() and not painting}
    if painting:
        try:
            percent = int(_marker(paintings / "photo-new/progress") or 0)
        except (OSError, ValueError):
            percent = 0
        return {**found, "state": "painting", "percent": percent}
    preview = paintings / "photo/preview.png"
    if preview.is_file() and (paintings / "photo/night.jpg").is_file():
        # The time it was made, so a new painting isn't the cached old one.
        try:
            # Path.as_uri can load the entire HTTP client on the first preview.
            from urllib.parse import quote_from_bytes
            if not preview.is_absolute():
                raise ValueError("A local preview needs an absolute path")
            url = "file://" + quote_from_bytes(os.fsencode(preview))
            return {**found, "state": "ready", "preview": f"{url}?{int(preview.stat().st_mtime)}"}
        except OSError:
            pass  # The painter may replace the whole directory between checks.
    return {**found, "state": ""}


def ready_state(user_file, apps_off, username):
    try:
        owner = _marker(user_file)
        on = bool(owner) and owner == username()
    except (OSError, ValueError, KeyError):
        on = False
    return {"on": on, "apps": not apps_off.exists()}


def battery_care(supplies=Path("/sys/class/power_supply")):
    for bat in sorted(supplies.glob("BAT*")):
        try:
            return {"supported": True, "limit": int((bat / "charge_control_end_threshold").read_text().strip())}
        except (OSError, ValueError):
            continue
    return {"supported": False, "limit": 100}


UPOWER_CHARGING, UPOWER_DISCHARGING = 1, 2
UPOWER_DISPLAY = ("--system", "call", "org.freedesktop.UPower", "/org/freedesktop/UPower/devices/DisplayDevice",
                  "org.freedesktop.DBus.Properties", "GetAll", "s", "org.freedesktop.UPower.Device")


def mains_state(supplies=Path("/sys/class/power_supply")):
    """Actual charger connection, independent of a full or charge-limited battery."""
    states = []
    for supply in supplies.iterdir() if supplies.is_dir() else ():
        try:
            kind = (supply / "type").read_text().strip()
            if kind != "Mains" and not kind.startswith("USB"):
                continue
            if (supply / "scope").exists() and (supply / "scope").read_text().strip() == "Device":
                continue
            online = (supply / "online").read_text().strip()
            if online in ("0", "1"):
                states.append(online == "1")
        except OSError:
            continue
    return any(states) if states else None


def battery_state(upower, plugged=None, supplies=Path("/sys/class/power_supply")):
    """The battery, from UPower's display device (every battery together, as KDE shows it):
    {battery: percent, charging, plugged (charging, full or held at a charge limit), minutes
    (left on battery, or until full)}, or the first battery the kernel lists, or no battery."""
    props = {k: v.get("data") for k, v in (upower or {}).items() if isinstance(v, dict)}
    def number(value, minimum=0):
        return type(value) in (int, float) and math.isfinite(value) and value >= minimum
    if (props.get("IsPresent") and props.get("Type") == 2
            and number(props.get("Percentage")) and props["Percentage"] <= 100):
        state = props.get("State")
        connected = plugged if plugged is not None else state != UPOWER_DISCHARGING
        # UPower can still report the previous direction just after a charger change.
        charging = connected and state == UPOWER_CHARGING
        discharging = not connected and state == UPOWER_DISCHARGING
        seconds = props.get("TimeToFull") if charging else props.get("TimeToEmpty") if discharging else None
        watts = props.get("EnergyRate")
        return {"battery": round(props["Percentage"]), "charging": charging,
                "plugged": connected, "minutes": max(1, round(seconds / 60)) if number(seconds, 1) else None,
                "watts": round(watts, 1) if discharging and number(watts, .01) else None,
                "energyWh": round(props["Energy"], 1) if number(props.get("Energy")) else None,
                "fullWh": round(props["EnergyFull"], 1) if number(props.get("EnergyFull"), .01) else None}
    for bat in sorted(supplies.glob("BAT*")):
        try:
            level, text = int((bat / "capacity").read_text()), (bat / "status").read_text().strip()
        except (OSError, ValueError):
            continue
        connected = plugged if plugged is not None else text != "Discharging"
        return {"battery": level, "charging": connected and text == "Charging",
                "plugged": connected, "minutes": None}
    return {"battery": None, "charging": False, "plugged": True, "minutes": None}


def battery_health(supplies=Path("/sys/class/power_supply")):
    """Current usable capacity against design, across physical system batteries.

    The display device deliberately omits health. Read cached kernel attributes
    for this detail; do not wake hardware or infer health from today's charge.
    """
    full = design = 0.0
    for bat in supplies.iterdir() if supplies.is_dir() else ():
        try:
            if (bat / "type").read_text().strip() != "Battery":
                continue
            if (bat / "scope").exists() and (bat / "scope").read_text().strip() == "Device":
                continue
            if (bat / "present").exists() and (bat / "present").read_text().strip() == "0":
                continue
            if (bat / "energy_full").exists():
                now = float((bat / "energy_full").read_text()) / 1e6
                original = float((bat / "energy_full_design").read_text()) / 1e6
            else:
                voltage = float((bat / "voltage_min_design").read_text()) / 1e6
                now = float((bat / "charge_full").read_text()) * voltage / 1e6
                original = float((bat / "charge_full_design").read_text()) * voltage / 1e6
            if not all(math.isfinite(n) and n > 0 for n in (now, original)):
                return None
            full += now; design += original
        except (OSError, ValueError):
            return None  # An incomplete multi-battery sum would misstate health.
    return round(min(100, full / design * 100), 1) if design else None


def _upower_command():
    """Compatibility path for installations without Python D-Bus bindings."""
    import subprocess
    try:
        raw = subprocess.check_output(["busctl", "--json=short", *UPOWER_DISPLAY],
                                      stderr=subprocess.DEVNULL, timeout=5)
        props, = json.loads(raw)["data"]
        return props if isinstance(props, dict) else None
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        return None


def _upower_properties():
    """Read one display-device snapshot without starting a process for each poll."""
    try:
        import dbus
    except ImportError:
        return _upower_command()
    from contextlib import closing

    # Each Settings worker owns its connection. Avoid introspection and
    # never share a bus object with the UI or a later worker thread.
    _, _, service, path, interface, method, signature, device = UPOWER_DISPLAY
    try:
        with closing(dbus.SystemBus(private=True)) as bus:
            values = bus.call_blocking(service, path, interface, method, signature, (device,), timeout=5)
        if not isinstance(values, dict):
            return None
        # Match busctl's plain types for the numeric checks in battery_state.
        props = {}
        for key, value in values.items():
            if isinstance(value, (bool, dbus.Boolean)):
                props[key] = {"data": bool(value)}
            elif isinstance(value, (int, float)):
                props[key] = {"data": float(value) if isinstance(value, float) else int(value)}
        return props
    except (dbus.DBusException, OSError, TypeError, ValueError):
        # Fall straight through to the kernel after a service failure.
        # Retrying via busctl could double the wait for an unresponsive bus.
        return None


def power_snapshot(supplies=Path("/sys/class/power_supply")):
    """Fresh Power & Sleep telemetry for the Settings worker thread."""
    result = battery_state(_upower_properties(), plugged=mains_state(supplies), supplies=supplies)
    result["batteryHealth"] = battery_health(supplies)
    return result

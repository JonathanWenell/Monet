"""One reviewed, enable-only BIOS change through the system's fwupd service.

No raw firmware writes or password handling. fwupd owns policy and authorization.
A successful request is not evidence that the next boot will enforce Secure Boot.
"""
import json
import os
from pathlib import Path
import re
import ssl
import struct
import subprocess


FWUPD = "/usr/bin/fwupdmgr"
ATTRIBUTES = Path("/sys/class/firmware-attributes")
LENOVO_CA = "com.thinklmi.Allow3rdPartyUEFICA"
LENOVO_BOOT = "com.thinklmi.SecureBoot"
DELL_BOOT = "com.dell-wmi-sysman.SecureBoot"
BOOT_SETTINGS = (LENOVO_BOOT, DELL_BOOT)


def firmware_settings():
    # CLI JSON normally omits protected current values without authentication.
    # This read must never trigger the authorization dialog on page load.
    try:
        result = subprocess.run(
            [FWUPD, "--json", "--no-authenticate", "get-bios-settings", "SecureBoot", "Allow3rdPartyUEFICA"],
            capture_output=True, timeout=5, stdin=subprocess.DEVNULL, check=True)
        payload = json.loads(result.stdout)
        if isinstance(payload, dict) and "Error" not in payload and isinstance(payload.get("BiosSettings"), list):
            return payload["BiosSettings"]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return []


def setting_choice(settings, third_party_ca):
    """Match exact fwupd IDs and enumeration values, never translated labels."""
    known = {}
    for item in settings:
        if not isinstance(item, dict):
            return None
        name = item.get("BiosSettingId")
        if name not in (*BOOT_SETTINGS, LENOVO_CA):
            continue
        if name in known or item.get("BiosSettingType") != 1:
            return None
        known[name] = item
    ids = [name for name in BOOT_SETTINGS if name in known]
    if len(ids) != 1 or third_party_ca is None:
        return None
    boot = ids[0]
    if third_party_ca is False:
        # fwupd marks SecureBoot read-only on ThinkLMI until the Linux shim
        # certificate is allowed. Never attempt both writes together.
        if boot != LENOVO_BOOT or LENOVO_CA not in known:
            return None
        target, stage = LENOVO_CA, "certificate"
    elif third_party_ca is True:
        target, stage = boot, "enable"
    else:
        return None
    item = known[target]
    if item.get("BiosSettingReadOnly") is not False:
        return None
    for off, on in (("Disable", "Enable"), ("Disabled", "Enabled")):
        values = item.get("BiosSettingPossibleValues")
        if values in ([off, on], [on, off]) and item.get("BiosSettingCurrentValue", off) == off:
            return stage, target, on
    return None


def pending(target, attributes=ATTRIBUTES):
    driver = target.split(".")[1]
    root = attributes / driver
    try:
        value = (root / "attributes/pending_reboot").read_text().strip()
        if value == "1":
            return True
        if value != "0":
            return None
        # Do not interfere with a management tool's bulk transaction or
        # request BIOS passwords from users on managed ThinkPads.
        if driver == "thinklmi":
            if (root / "attributes/save_settings").read_text().strip() != "single":
                return None
            if (root / "authentication/Admin/is_enabled").read_text().strip() != "0":
                return None
        return False
    except (OSError, UnicodeError):
        return None


def boots_shim(entries):
    """Require the active, default Fedora shim entry used by Monet."""
    current = re.search(r"^BootCurrent: ([0-9A-Fa-f]{4})$", entries, re.M)
    first = re.search(r"^BootOrder: ([0-9A-Fa-f]{4})(?:,|$)", entries, re.M)
    if not current or not first or current[1] != first[1] or "BootNext:" in entries:
        return False
    return bool(re.search(r"^Boot" + current[1] + r"\* [^\n]*HD\([^\n]*\)/\\EFI\\fedora\\shimx64\.efi$",
                          entries, re.M | re.I))


def preview_shim(efivars, guid):
    """Recognize only the standard active GPT short-form entry for the read-only UI.

    Listing every boot option can take a second on ThinkPads. More complex
    layouts and all approvals use efibootmgr. Never cache firmware state.
    """
    def variable(name):
        # Linux efivarfs prefixes the UEFI data with four attribute bytes.
        return (efivars / f"{name}-{guid}").read_bytes()[4:]

    try:
        current = variable("BootCurrent")
        order = variable("BootOrder")
        if len(current) != 2 or current != order[:2] or len(order) % 2:
            return False
        entry = variable(f"Boot{int.from_bytes(current, 'little'):04X}")
        # UEFI 2.10 §3.1.3 and §10.3. Short form HD(GPT), one File Path
        # node, End Entire, no additional paths or optional data.
        filename = "\\EFI\\fedora\\shimx64.efi\0".encode("utf-16-le")
        tail = struct.pack("<BBH", 4, 4, 4 + len(filename)) + filename + b"\x7f\xff\x04\x00"
        size = 42 + len(tail)
        if len(entry) < 8 + size or entry[:6] != struct.pack("<IH", 1, size):
            return False
        label = entry[6:-size].decode("utf-16-le")
        path = entry[-size:]
        return (label.endswith("\0") and "\0" not in label[:-1]
                and path[:4] == b"\x04\x01\x2a\x00" and path[40:] == b"\x02\x02" + tail)
    except (OSError, UnicodeError):
        return False


def boot_chain(efivars, guid, key, kernel_dir=Path("/boot/ostree"), *, preview=False):
    """Fail closed on setup mode, shim validation opt-out, or an unverified kernel."""
    try:
        mode = (efivars / f"SetupMode-{guid}").read_bytes()
        if len(mode) != 5 or mode[-1] != 0 or (efivars / f"PK-{guid}").stat().st_size <= 4:
            return False
        if any(p.name.startswith(("MokSBStateRT-", "MokDel-", "MokNew-", "BootNext-")) for p in efivars.iterdir()):
            return False
        if not preview or not preview_shim(efivars, guid):
            entries = subprocess.run(["/usr/bin/efibootmgr"], text=True, capture_output=True,
                                     timeout=5, check=True, env=dict(os.environ, LC_ALL="C")).stdout
            if not boots_shim(entries):
                return False
        release = os.uname().release
        kernels = list(kernel_dir.glob("*/vmlinuz-" + release))
        if not kernels:
            return False
        pem = ssl.DER_cert_to_PEM_cert(key.read_bytes()).encode("ascii")
        for kernel in kernels:
            # The initramfs can be root-readable only. Check its presence
            # and size without opening it or requesting higher privileges.
            initramfs = kernel.with_name(f"initramfs-{release}.img")
            if not initramfs.is_file() or not initramfs.stat().st_size:
                return False
            subprocess.run(["/usr/bin/sbverify", "--cert", "/dev/stdin", str(kernel)],
                           input=pem, capture_output=True, timeout=6, check=True)
        return True
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def plan(third_party_ca, efivars, guid, key, *, preview=False):
    """Distinguish unavailable controls from a failed prerequisite check."""
    settings = firmware_settings()
    reported = [item for item in settings if isinstance(item, dict)
                and item.get("BiosSettingId") in BOOT_SETTINGS]
    if not reported:
        # A slow or unavailable fwupd service can return no records even
        # on supported hardware. Directory presence is only a reason to
        # retry discovery. It never authorizes or supplies a setting.
        if any((ATTRIBUTES / name.split(".")[1] / "attributes/SecureBoot").is_dir()
               for name in BOOT_SETTINGS):
            return ("check-controls", None, None)
    elif len(reported) != 1:
        return ("check-controls", None, None)
    else:
        # A staged change can make the control read-only before the next boot.
        waiting = pending(reported[0]["BiosSettingId"])
        if waiting is True:
            return ("pending", None, None)
        if waiting is not False:
            return ("check-firmware", None, None)
    if third_party_ca is None:
        return ("check-certificate", None, None)
    # Manual instructions have no later approval through this helper. Always
    # check the full boot listing before showing them.
    choice = setting_choice(settings, third_party_ca)
    if not boot_chain(efivars, guid, key, preview=preview and choice is not None):
        return ("check-boot", None, None)
    return choice


def apply(choice):
    """Request exactly one change. Never request a reboot, even on success."""
    stage, target, value = choice
    if not ((stage == "certificate" and target == LENOVO_CA) or (stage == "enable" and target in BOOT_SETTINGS)):
        return False
    if value not in ("Enable", "Enabled") or pending(target) is not False:
        return False
    try:
        subprocess.run([FWUPD, "--json", "--no-reboot-check", "set-bios-setting", target, value],
                       stdin=subprocess.DEVNULL, capture_output=True, timeout=150, check=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False

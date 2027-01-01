# Monet desktop startup lab

Use the branch `experiment/0.9.9-6-fast-start-vm` on an x86-64 Linux host.
This is a test tool for the AMD/Intel 0.9.9-6 beta 1 image. It changes no host
boot entries, Secure Boot keys, swap settings, login policy or installed OS.
Run it as a regular user. An accessible /dev/kvm is needed for useful timings.

## Cloud test

The [software-emulated run](benchmarks/0.9.9-6-desktop-vm.json) reached
[masked input](benchmarks/desktop-vm/login.png) after **708.592 seconds**
and signed into the [full Plasma desktop](benchmarks/desktop-vm/desktop.png).
This run used virtio-vga. A serial getty interrupted the observer log, so
the desktop was checked visually and the lock shortcut sent through QMP.
The kernel confirmed ACPI S3 entry and resume. QEMU reported running CPUs
after 0.133 seconds, but the display stayed inactive and the virtual GPU
reported repeated errors. Plasma Shell crashed during a console switch
attempt. There is **no valid wake-to-input time** from this run.

The next version reserves the diagnostic console, uses the same standard
VGA configuration as `tools/bench-boot.py` and allows more time for
emulated rendering. Neither version changes a device or service on the
physical computer.

The isolated boot also reported failures in login brightness, bootloader
update, Greenboot health checks, app setup, malware signature updates and
hardware setup. This machine is offline and lacks a deployed bootc system.
Check those services separately on an installed, networked image before
drawing conclusions about release readiness.

## Run

Allow 40 GiB of free space on a local disk, 8 GiB of available RAM, and a
6 GB public download from GHCR. Required tools include Python 3.11+ with
Pillow, skopeo, gzip, OpenSSL, a C compiler, libext2fs and libselinux headers
and libraries, e2fsprogs with tar input support for mke2fs (tested with
1.47.2), dosfstools, mtools, virt-fw-vars, OVMF, qemu-img and
qemu-system-x86_64 with standard VGA, SMM, LUKS and seccomp support.

From the checkout on Fedora, use a fresh output directory for each run.

```sh
python3 tools/desktop-vm/run.py target/startup-01 \
  --code /usr/share/edk2/ovmf/OVMF_CODE.secboot.fd \
  --vars /usr/share/edk2/ovmf/OVMF_VARS.secboot.fd
```

On Debian 13 use the matching firmware pair below. Add `--tcg` only for
functional checks when KVM is unavailable. CPU emulation can take many
minutes and the guest gets longer service startup timeouts in this mode.

```sh
python3 tools/desktop-vm/run.py target/startup-02 \
  --code /usr/share/OVMF/OVMF_CODE_4M.secboot.fd \
  --vars /usr/share/OVMF/OVMF_VARS_4M.ms.fd --tcg
```

Keep the Microsoft-enrolled firmware template. The tool copies it into
a private store with the image's Universal Blue MOK for Fedora shim.
If the firmware layout or screen differs, inspect the output instead of
disabling signing or authentication. A timeout leaves a partial result.
The default `target/desktop-vm-cache` stores only the public OCI image.
An existing cache must contain the pinned skopeo directory format image.

## What to compare

Read `result.json`, the PNGs and `serial.log`. Use at least three runs on
an idle host and report the median and range separately for each phase.

* `cold_to_input_seconds` starts with QEMU releasing the virtual CPUs
  before UEFI. It ends on the first masked character in the login field.
* `authentication_to_shell_seconds` starts at Enter and ends when the
  signed-in Plasma shell answers D-Bus with KWin running and the session
  unlocked. Review the desktop screenshot for first-run dialogs.
* `wake_to_input_seconds` starts at QEMU system_wakeup after actual guest
  suspend. It includes a fresh locked-session check, a focused password
  field and visible input. The guest must remain locked after that probe.
  Sleep uses power and preserves RAM, including secrets. Keep normal shutdown
  available for travel and other situations requiring power-off.

A VM wake under ten seconds would only establish that specific wake result.
The recorded [ThinkPad P16s boot](benchmarks/p16s-cold-boot-20261127.json)
spent 13.565 seconds in firmware alone. Measure that phase independently
before setting an end-to-end cold startup target on hardware.

## Scope and safeguards

All 288 layers are checked against the pinned OCI manifest. The test flattens
the image onto ext4 and applies the distribution's SELinux file contexts and
file capabilities offline. It boots Fedora shim, GRUB, the release kernel and
its initramfs with integrity lockdown and enforcing SELinux. It uses a direct
root mount, serial boot output and a test-only guest observer. The VM has
no NIC, shared directories or physical disks. Its temporary non-admin
account has a random password and uses the normal login flow. Only a
confirmed lock from logind and the screen saver can request guest suspend.

The writable qcow2 overlay uses LUKS with a disposable key passed through a
Linux memory file descriptor. The public image,
synthetic account hash and EFI partition are on the unencrypted test base.
This setup does not exercise a bootc deployment, TPM unlock, guest LUKS
prompt, dual boot or physical device initialization. The VM's private
disks and firmware variables are removed on normal exit. Use a
trusted, private local filesystem. No hibernation image is created.

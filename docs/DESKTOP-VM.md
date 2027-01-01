# Monet desktop startup lab

Use the branch `experiment/0.9.9-6-fast-start-vm` on an x86-64 Linux host.
This is a test tool for the AMD/Intel 0.9.9-6 beta 1 image. It changes no host
boot entries, Secure Boot keys, swap settings, login policy or installed OS.
Run it as a regular user. An accessible /dev/kvm is needed for useful timings.

## Testing the proposed changes

### Keyboard and wake

The previous lock screen could lose the first letter typed at the clock.
Qt had already picked the clock as the key's destination when Monet moved
focus. The new handler focuses the native password field during Qt's
shortcut check, before the original printable key is delivered. Monet
does not copy, filter repeated letters or replay the password. Escape,
Return, authentication delays and the consent button retain their normal
behavior.

At suspend, the lock screen prepares to open the password sheet without
a slide, fade, full-screen blur or drop shadows. This covers pointer
activity that starts opening the sheet before KDE announces resume.
The resume handler also sets this mode for a newly created lock screen.
A stronger tint keeps the sheet readable over the lock wallpaper. This
lasts until the clock returns, so typing and retrying do not bring back
expensive effects mid-entry. The idle clock and ordinary sign-in keep
their usual appearance.

On a Monet test machine with Xvfb, libXtst, PySide6 and the KDE greeter
installed, run the focused keyboard tests without suspending the machine.
These use a disposable home, private display and the greeter's testing mode.

```sh
python3 tools/test.py tests.test_lock_screen
```

Check the summary for seven checks with zero skips. A missing native
greeter or a passwordless test account can skip keyboard coverage.

In the [native greeter trials](benchmarks/0.9.9-6-keyboard-wake.json), one
letter at the clock produced zero characters before the fix and one masked
character after it. Two sets of six simulated resume signals per version
gave the following frame timings on a shared cloud host.

| Version | Median to masked frame | Range |
| --- | ---: | ---: |
| Previous lock screen | 479 ms | 437–533 ms |
| Early focus and immediate wake prompt | 75 ms | 45–499 ms |

A separate set of six trials per version opened the sheet just before
the resume signal. The slide and fade kept running if they had already
started. Preparing the lighter presentation at suspend brought the
median time to a masked frame from 454 ms to 48 ms in this case.
The final version also passed six ordinary simulated resumes with a
95 ms median and a range of 42–181 ms.

These are UI timings only. The test waits for a fully visible, focused
field, types one synthetic character and observes a frame with one
masked character. This excludes real sleep, display power-up and kernel
resume. Use the full VM and PC checks below for the ten-second goal.

### Full desktop check of the first-key fix

**The ten-second target remains unverified on hardware.** None of six
S3 wakes met it under QEMU software emulation. This run used the
first-key fix and disabled effects at resume. The later change to
prepare at suspend has only been measured in the native greeter.

| Wake | Fresh lock | Focused prompt | First masked character |
| --- | ---: | ---: | ---: |
| Initial, 60 Shift presses | 8.382 s | 136.074 s | 143.532 s |
| Repeat 1 | 5.280 s | 12.209 s | Timed out |
| Repeat 2 | 4.326 s | 14.616 s | 19.151 s |
| Repeat 3 | 11.794 s | 24.102 s | 31.400 s |
| Repeat 4 | 8.495 s | 20.136 s | Timed out |
| Repeat 5 | 23.023 s | 23.105 s | 29.530 s |

Each column measures host time from wake. The test continued in the
same guest after a missed idle clock and input timeouts. Each repeat
started at the clock, with one key and no assistance during the timed
wake. The first timeout left a dot visible when the blank display was
awakened later. On repeat 4 a single dot appeared 13.551 seconds after
the input deadline with no further keypress. Both remain failures.
Some screen saver queries also timed out. The guest confirmed the lock
on every wake. The lab entered the disposable password once after the
last wake and verified that the original visible desktop returned.
The offline, flattened guest reported failures in bootloader update,
Greenboot, app setup, malware signature updates and hardware setup.
These require a separate check on an installed, networked PC. See the
[measured results and limitations](benchmarks/0.9.9-6-keyboard-wake.json).

### Laptop panel and Bluetooth recovery

KWin can assign a new output ID to the built-in panel while a wake
request is pending. Monet now sends the new panel its own request.
When the Wayland socket is busy, Monet waits for it to become writable,
then flushes the request without waiting for the next retry timer.
Closing the lid or losing the active session discards pending writes.
The existing 1.75-second recovery window and internal-panel limit remain.

With **Restore Bluetooth on wake** enabled, Monet refreshes the device
list after powering the adapter. A trusted keyboard can reappear before
BlueZ advertises its input service. Monet rechecks after a 40 ms delay
when the missing properties arrive, combining bursts of events.
This only covers previously connected, paired, trusted and unblocked
input devices. There is no scanning or pairing. The listener stops
when recovery completes, at the next sleep or when the ten-second
attempt window expires. The feature remains off by default.

The VM has neither a real laptop panel nor a Bluetooth controller.
These tests use simulated outputs, a local socket pair and a private
D-Bus service. They never suspend the host or connect to its devices.

```sh
python3 tools/test.py tests.test_panel_wake tests.test_bluetooth_sleep
```

### Background activity during wake

The shared desktop monitor now checks the current lock state before
restarting optional widget work after an unlocked session sleeps.
An already confirmed lock needs no extra query. Display discovery sends
Wayland requests immediately, even when the desktop event loop is busy.
This observer never changes display power or asks KDE to unlock.

The [native monitor test](../image/activity/tests/activity-test.cpp)
`repeatedWakesWithDelayedLockSignals` runs ten simulated wakes with two
views in separate QML engines. It withholds both lock notifications and
query replies for 120 ms on each wake. The totals below come from private
D-Bus and Wayland services with Qt 6.8.2.

| Across ten simulated wakes | Before (`2d53c3b9`) | With the fix |
| --- | ---: | ---: |
| Views active before lock confirmation | 20 | 0 |
| UPower device scans before lock confirmation | 10 | 0 |
| UPower property reads before lock confirmation | 40 | 0 |
| UPower device scans after unlock | 10 | 10 |

These counts measure background work. They do not measure keyboard latency
or time to the first masked character. Follow the [native test instructions](../image/activity/README.md)
to reproduce the checks. Use `ctest --test-dir build -V` to see the totals.

**Build a fresh image from this branch to test the widget changes.**
`--local-startup` keeps the pinned image's desktop widgets and native
module. The normal image build compiles the module against the matching
Qt and KWayland libraries. On the rebuilt image, include sleep from an
unlocked session and check that battery readings refresh after unlock.

### Greeter power policy

On a fresh system, systemd-tmpfiles copies the sign-in screen’s power
policy into the greeter account. An existing file is preserved. When DRM
reports only external connectors, no backlight is present and the policy
file exists, systemd can skip the brightness helper. It still runs if there
are no connectors yet, an internal panel or backlight exists, the policy
is missing, or the system lacks the image’s tmpfiles rule. The helper
checks file type, size and user ownership before reading saved brightness
and display profiles. It avoids unnecessary imports and retains its
five-second service deadline.

When KDE reports resume to an already locked Monet screen, the screen
opens the password prompt on the active display. Clearing a password
also turns off password reveal. The field can receive focus as the sheet
appears, and keyboard focus keeps a partially typed password from fading
when the pointer is elsewhere. The untouched, masked prompt has up to
25 seconds on resume because the compositor can take most of the usual
10 seconds just to paint it. This timer returns the UI to the clock.
Escape, authentication retry delay, cleaning mode and KDE fallback stay in place. The code
does not change who can unlock, when KDE locks or which power action runs.

For a comparison, run the lab once with the pinned beta and once with
`--local-startup` in a new output directory. Both runs use the same release
kernel and desktop. The second run stages the lock screen, brightness
helper, systemd unit, tmpfiles rule, policy template and both recovery
modules in the temporary guest. It records the SHA-256 of each in
`local_startup_sha256`. Use a trusted checkout. The helper runs as root
inside the guest. The public image cache remains unchanged.

## Earlier candidate results

**Keep this experimental.** The [candidate run](benchmarks/0.9.9-6-startup-candidate.json)
missed the ten-second goal and had an intermittent input timeout.
The cloud host used QEMU software emulation. These times include guest
and display delays and cannot predict performance on a PC.

| Test on the full beta desktop | Observed time |
| --- | --- |
| Cold power-on to masked input at sign-in | 681.751 s |
| Password submission to a responsive Plasma shell | 219.198 s |
| First wake after KDE locked the session, with Shift assistance | 117.297 s |
| Three wakes from the lock clock, one key each | 26.429 s, 30.272 s, 30.230 s |
| Sleep key from the unlocked desktop, with Shift assistance on wake | 106.939 s |

KDE locked before the first full desktop frame, so the initial time to
a visible desktop is unknown. All three controlled repeats accepted
[masked input](benchmarks/desktop-vm/candidate-locked.png) without a
reveal key. The temporary password restored the
[original desktop](benchmarks/desktop-vm/candidate-unlocked.png).

In the additional Sleep key test the observer confirmed a locked session
after wake, but did not capture a lock sample between the keypress and
suspension. The first repeat accepted input at 21.043 seconds. The next
showed a focused field at 15.525 seconds with no visible mask dot in the
following 15 seconds. The test failed. The evidence cannot distinguish
delayed rendering from lost input. Screen saver checks later timed out
intermittently while logind continued reporting a locked session.
A further repeat, after waking the blank display and returning to the
idle clock, accepted input in 23.339 seconds. Across both sequences,
five of six repeats passed the single-key check.

On the subsequent unlock, the VM displayed 15 dots for the 14-character
lab password and rejected the submission. In a separate recovery check,
waiting for each dot before typing the next key restored the same visible
desktop. The runner now checks for one new dot per key and aborts on an
unexpected count before pressing Enter. This check is outside the timed
wake and changes no KDE behavior.

An earlier version with a shorter prompt timer reached 9.520 seconds
once and also had timeouts. Neither version met the target consistently.
The candidate applied the greeter defaults and skipped the brightness
helper as expected on this external-only VM. Bootloader update, Greenboot,
app setup, malware signature updates and hardware setup still failed.
Retest these on an installed, networked image.

## Earlier cloud tests

The [software-emulated run](benchmarks/0.9.9-6-desktop-vm.json) reached
[masked input](benchmarks/desktop-vm/login.png) after **708.592 seconds**
and signed into the [full Plasma desktop](benchmarks/desktop-vm/desktop.png).
This run used virtio-vga. A serial getty interrupted the observer log, so
the desktop was checked visually and the lock shortcut sent through QMP.
The kernel confirmed ACPI S3 entry and resume. QEMU reported running CPUs
after 0.133 seconds, but the display stayed inactive and the virtual GPU
reported repeated errors. Plasma Shell crashed during a console switch
attempt. There is **no valid wake-to-input time** from this run.

With standard VGA and the serial console reserved for diagnostics, the
[second guest](benchmarks/0.9.9-6-desktop-vga.json) returned to a
[locked input field](benchmarks/desktop-vm/lock-input.png). The fastest
repeat was **10.398 seconds**. The first three repeats took 31.141, 10.398
and 50.054 seconds. Sending Shift earlier in the next three tests took
70.965, 46.886 and 21.637 seconds. Neither series met the target. Several
samples included manual input retries, so these are observed upper bounds.
The last repeat using the revised detector and original sequence took
13.803 seconds with one keypress. The password then restored the
[same desktop session](benchmarks/desktop-vm/unlocked.png). All eight S3
resumes had a confirmed lock. The initial wake has no exact input time
because the first detector missed the visible character. The runner
keeps the normal sequence and counts retries from the same start time.
Results from a shared emulator do not predict PC timings.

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
python3 tools/desktop-vm/run.py target/startup-01 --repeat-wakes 3 --verify-unlock \
  --code /usr/share/edk2/ovmf/OVMF_CODE.secboot.fd \
  --vars /usr/share/edk2/ovmf/OVMF_VARS.secboot.fd

python3 tools/desktop-vm/run.py target/candidate-01 --local-startup --repeat-wakes 3 \
  --require-auto-prompt --verify-unlock \
  --code /usr/share/edk2/ovmf/OVMF_CODE.secboot.fd \
  --vars /usr/share/edk2/ovmf/OVMF_VARS.secboot.fd
```

For a strict check on a Fedora KVM host use this command.

```sh
python3 tools/desktop-vm/run.py target/wake-01 --local-startup --check-10s \
  --code /usr/share/edk2/ovmf/OVMF_CODE.secboot.fd \
  --vars /usr/share/edk2/ovmf/OVMF_VARS.secboot.fd
```

The first wake and all five repeats must each take less than ten seconds
to show exactly one masked character from one key, with no Shift, retries
or intervening unlock. The probe must clear, and the same desktop must
unlock with the lab password at the end. Use `--repeat-wakes N` to select
one to nine repeats. Add `--repeat-wakes 9` for ten wakes in total.
The command exits unsuccessfully on a miss.
Check `wake_target_met` in `result.json` even if `complete` is true.
The timing stops at the first visible mask. The checks that follow
validate the result without extending the measured interval.

On Debian 13 use the matching firmware pair below. Add `--tcg` only for
functional checks when KVM is unavailable. CPU emulation can take many
minutes and the guest gets longer service startup timeouts in this mode.

```sh
python3 tools/desktop-vm/run.py target/startup-02 --repeat-wakes 3 \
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
In a fresh external-only guest, look for `MONET brightness` with
`ConditionResult=no` and `MONET greeter power defaults plasmalogin plasmalogin 600`.
A timeout or failure is a regression even if the desktop eventually loads.

* `cold_to_input_seconds` starts with QEMU releasing the virtual CPUs
  before UEFI. It ends on the first masked character in the login field.
* `authentication_to_shell_seconds` starts at Enter and ends when the
  signed-in Plasma shell answers D-Bus with KWin running and the session
  unlocked. `authentication_to_visible_desktop_seconds` also waits for
  the default desktop clock, dock icons and status area. Inspect the screenshot for
  first-run dialogs. The image checks expect the default 1280×800 layout.
  If KDE locks before that frame, the duration is null. The lab tests
  the resulting sleep and requires a visible desktop after authentication
  with `--verify-unlock` to finish successfully.
* `wake_to_input_seconds` starts at QEMU system_wakeup after actual guest
  suspend. It includes a fresh locked-session check, a focused password
  field and visible input. The guest must remain locked after that probe.
  Each optional `repeat_wakes` entry covers another guest Sleep key
  and wake cycle in the same locked session. Report these separately
  from the first wake. Check `wake_input_attempts` for retries.
  `wake_reveal_presses` counts Shift presses to reveal the initial field.
  Zero means the prompt was already visible at the first check after
  lock confirmation. A repeat can inherit a prompt from the last cycle.
* Use `--require-auto-prompt` on a candidate to start every repeat at
  the [idle lock clock](benchmarks/desktop-vm/idle-lock.png). The lab
  waits for both a fresh lock and the automatic prompt before typing
  a single test character. No Shift or input retries are allowed in
  these repeats. A timeout preserves partial timings for diagnosis.
  If the probe times out after focus, look for `wake_input_timed_out`
  and compare `lock.png` with `probe-timeout.png` in the same directory.
  On an automatic wake the lab observes for another 25 seconds after
  the 15-second input deadline without sending another key. If a dot
  appears, `probe-late.png` and `wake_late_mask_seconds` record the late
  frame and its time from wake. The test still fails. No dot in that
  window leaves the cause unresolved.
  The initial wake allows recovery keys unless `--check-10s` is set.
  QEMU queues key-down and key-up together to avoid a virtual release
  timer. Compare `wake_mask_count` with `wake_input_attempts` and check
  `wake_probe_cleared` before using a sample.
* With `--verify-unlock`, the lab looks for the same locked session through
  the final input probe. It checks the mask count as it types, submits
  the temporary password at most once and sets
  `same_session_unlocked` only after observing both the original unlocked
  session and the visible desktop. The unlock is outside the wake time.

Sleep uses power and preserves RAM, including secrets. Keep normal shutdown
available for travel and other situations requiring power-off.

A VM wake under ten seconds would only establish that specific wake result.
The recorded [ThinkPad P16s boot](benchmarks/p16s-cold-boot-20261127.json)
spent 13.565 seconds in firmware alone. Measure that phase independently
before setting an end-to-end cold startup target on hardware.

## Release checks on a physical PC

Use a test installation with the beta changes baked into the image.
Keep disk encryption, Secure Boot, SELinux, the normal login flow and
**Ask for the password after sleep** enabled. Verify the setting in **Power & Sleep**.
Run the following checks on AC and battery where available.

1. From an unlocked session, use the normal **Sleep** action. On a
   laptop, repeat by closing and opening the lid. Confirm that waking
   never exposes the unlocked desktop. Measure from the wake action to
   the first visible masked character. Include any extra keypresses or
   retries, and record the time to a usable desktop after authentication
   separately. The standard VM runner starts sleep from a locked session.
   The separate Sleep key experiment cannot validate the hardware's
   automatic locking path.
2. Lock manually, enter a few throwaway characters, turn on password
   reveal and sleep again. Check for an empty, masked field on resume.
   Check Escape, a failed password, then a successful sign-in to the same
   session. Repeat with a dock and the pointer on another screen.
   At the idle clock, type a single letter without a preliminary click
   or keypress. Confirm one dot, repeat the letter, then press Backspace.
   Confirm one dot remains. Press Escape to discard the test and confirm
   the next prompt is empty. Never record a real password during testing.
3. At cold boot, verify the internal panel brightness, external displays,
   the disk unlock flow and login. Check the brightness service result
   and failed units with the release agent. Record firmware, loader,
   kernel and login times separately. Keep power-on and wake results apart.

## Diagnosing a slow wake

After a slow wake, read the current boot's kernel markers and suspend
service completions. The command needs journal read access. It never
requests sleep, monitors input or records the screen. Only timing fields,
sleep mode, exit status and broad driver categories appear in the report.

```sh
python3 tools/desktop-vm/wake_report.py
```

The VM runner writes the same kernel breakdown to `guest_kernel_wakes`
in `result.json`. To replay an older VM capture, run this command.

```sh
python3 tools/desktop-vm/wake_report.py --log target/wake-01/serial.log
```

| Field | How to interpret it |
| --- | --- |
| `exit_seen` | The kernel logged suspend exit. An aborted suspend can also produce this marker. |
| `devices_ms` | Kernel-reported device resume time. If high, check `slowest_reported_callback` when available. |
| `kernel_after_low_level_ms` | Time from low-level resume completion to kernel suspend exit. Often absent with s2idle. |
| `kernel_after_devices_ms` | Time from the end of device resume to kernel exit. Check task restart and EFI timings here. |
| `task_restart_ms`, `efi_resync_ms` | Time spent restarting tasks and resynchronizing EFI variables. |
| `service_after_kernel_ms` | Time from kernel exit to the successful systemd suspend job completion. A long gap warrants checking sleep hooks and scheduling. Available only from the journal. |

These intervals overlap. Never add them together or subtract guest
timestamps from host stopwatch results. A missing marker is `null`.
The [33 archived VM sleeps](benchmarks/0.9.9-6-wake-phases.json)
had a median device time of 50 ms and a median EFI resync of 407 ms.
They predate the panel and Bluetooth fixes. No individual driver timing
was available. If kernel times are short on a PC, check display power,
keyboard readiness and the KDE prompt separately. Keep the physical
wake-to-first-masked-character measurement as the release criterion.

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

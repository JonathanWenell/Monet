# Monet fast startup experiment

For the full Plasma desktop and locked suspend test, see [Desktop startup lab](DESKTOP-VM.md).

## Minimal hibernation guest

This VM answers a narrow question. Can the kernel shipped in **Monet
0.9.9-6 beta 1** write its state to a disk, power off, and recover that state
on a new boot? The guest has the release kernel, original initramfs,
`os-release`, and Monet CLI from the x86-64 AMD/Intel image. It uses a small
BusyBox test root with no real user accounts, display manager or desktop.
The workload is deliberately synthetic. This experiment performs Linux
hibernation after reaching a minimal userspace. Windows Fast Startup signs
users out and saves the kernel session. The VM does not implement that
Windows feature or measure a full desktop startup.

## Observations on the cloud computer

In the [recorded run](benchmarks/0.9.9-6-fast-start-vm.json), QEMU 10.0.13
used software emulation, two virtual CPUs, 2,560 MiB RAM and an isolated
OVMF store. The first boot took **78.325 seconds** to reach the CLI. The
next boot recovered the original boot ID, verified the memory sample
and ran the CLI in **31.757 seconds**. The private virtual swap file had
about 385 MiB allocated after shutdown. This is a single diagnostic pair
on a shared cloud host, with other activity during the cold start. It
cannot predict a physical speedup. It did not reach ten seconds.

Secure Boot was reported enabled on both boots. This kernel reported
lockdown off by default in that VM. The log also contained eleven
module key rejection messages and a failed module-loading service.
The test exercised only the drivers needed for its virtual disks and
serial console. Do not infer that a complete desktop would work in this
firmware configuration. The control explicitly requests integrity lockdown
without changing firmware or lowering any security setting. In that run,
the kernel explicitly denied hibernation and offered only freeze and RAM
sleep. The control powered off without writing a hibernation image.

## Run on a Linux computer

Use an unprivileged x86-64 Linux account with Python 3.11 or newer,
`qemu-system-x86_64` with its standard firmware, `mke2fs`, `mkswap` and
`ar`. Leave about 4 GiB of RAM available and 5 GiB of free disk space per
run. The first run downloads about 580 MB via HTTPS. It verifies the two
Monet OCI layers, the Debian BusyBox package and the five extracted
components against pinned SHA-256 digests. Later runs reuse the checked
component cache. No root privileges or host reboots are needed.

Run from the root of the checkout or extracted kit. Choose a new output
directory for each test. The first command uses KVM when available and
falls back to software emulation. The second explicitly requests Linux
integrity lockdown in the guest.

```sh
python3 tools/fast-start-vm.py baseline
python3 tools/fast-start-vm.py lockdown --integrity
```

The optional Secure Boot test also uses OVMF, `virt-fw-vars`, `openssl`,
`sbattach` and `sbverify`. Point `--ovmf` at the directory containing
`OVMF_CODE_4M.secboot.fd` and `OVMF_VARS_4M.fd`. The following paths match the
Debian 13 lab. Run with `--tcg` to force software emulation.

```sh
python3 tools/fast-start-vm.py secure --ovmf /usr/share/OVMF
python3 tools/fast-start-vm.py secure-locked --ovmf /usr/share/OVMF --integrity
```

The runner writes two virtual disks into the new private directory. The
root disk is 256 MiB and the swap disk is 3 GiB. Both are sparse regular
files. A host `mkswap` warning about holes applies to host swap files. The
guest sees a virtual block device. No swap is enabled on the host. The
guest has no network, shared folders or access to host drives. For the
UEFI test, the runner creates a private copy of the variable store with
the release kernel's public signer enrolled. The host firmware and keys
stay untouched. It boots the signed EFI kernel directly, so it does not
test the full shim, GRUB, MOK or TPM path.

## Read the result

- `cold.log` records the first boot. The guest runs `monet --version`,
  generates 8 MiB of random bytes in memory, records a checksum and asks
  the kernel to hibernate. A real disk image must carry the suspend
  signature after the first QEMU process exits.
- `restore.log` records a second QEMU process with the same virtual disks.
  The original boot ID must return, the in-memory sample must match, and
  the CLI must run again. A new login or a silent fallback to a fresh boot
  fails the check. No QEMU snapshot or live migration is used.
- `result.json` reports the acceleration, kernel policy, outcome and times.
  If Linux excludes disk sleep, the test reports that state and skips
  restore. Inspect the serial logs for driver and module errors.
- Each elapsed time starts when the host launches QEMU. Cold timing ends
  at the first successful CLI probe. Resume timing ends after checking the
  sample and running the CLI again. Neither includes the time spent
  writing the hibernation image. The guest's own clock can jump on resume,
  so this test uses the host monotonic clock.

After a run, the output directory contains the disposable VM. Its virtual
swap is unencrypted and can contain test memory. Keep the directory
private. Only share the result and reviewed logs. The verified download
cache defaults to `~/.cache/monet/fast-start-vm-beta1`.

## Release boundary

This is a research utility. Keep normal shutdown available and preserve
the device's existing Secure Boot, lockdown and encryption policies. This
experiment does not test encrypted or authenticated resume storage,
rollback protection, power loss during save, rejection after an OS update,
dual-boot disk ownership, session locking, graphics recovery or real
battery use. All are relevant before considering release integration.

Compare full power-on to a responsive login in the existing desktop boot
benchmark separately. A hibernation result does not remove physical
firmware initialization time. For a sub-ten-second daily return on machines
whose firmware alone takes longer than ten seconds, also test suspend to
RAM with automatic screen locking and battery-drain measurements.

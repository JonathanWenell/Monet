# Download protection for Monet 0.9.9-6 beta

## Integration

Merge `feature/0.9.9-6-download-protection` into the beta build branch.
It includes `feature/0.9.9-6-appimage-compatibility` through `bf77f7c4`.
Use the regular image build for both GPU variants. The beta version, release
workflow and signing keys are unchanged. The portable desktop installer keeps
the AppImage and local Polkit fixes without enabling a system antivirus service
on another distribution.

## What users see

- **Settings → Security → Download protection** shows definition age, last
  sweep, files pending or incomplete, and up to 20 recent events with
  quarantined files first. **Scan now** starts the next batch. **Check again**
  refreshes the status. New detections also trigger a desktop notification.
- A detection blocks the requested action. Monet moves eligible Downloads
  files into private quarantine. **Restore** requires confirmation and
  returns a non-executable file with a unique `.blocked` suffix. **Delete**
  requires separate confirmation. Restoring is risky and never launches
  the file. A file outside Downloads or one Monet cannot safely move may
  remain in place. The history distinguishes this from quarantine.
- Missing or stale definitions, a failed engine, or a file the engine cannot
  fully inspect require explicit confirmation on supported launch paths.
  Cancel if you do not know the source. A scan result cannot establish that
  a publisher is trustworthy. Administrator prompts still apply.

## Coverage and boundaries

The image enables FreshClam under the dedicated `monet-av` system account.
System tmpfiles creates its database directory before the service starts.
On an SELinux-enforcing installation, verify that the directory has the
`antivirus_db_t` label and that the service reaches the update check.
It downloads and tests upstream signatures in `/var/lib/clamav/monet` at boot
and every two hours. Definitions older than 72 hours are reported as stale
using the daily database build time. First use needs network access. The
updater cannot read home directories. Each graphical session runs its own
low-priority user service after login. A GIO watcher requests a scan four
seconds after a file is created, closed or renamed in the top-level Downloads
folder. It follows changes to the XDG download location. A timer requests a
sweep about 45 seconds after the last run to catch missed events and subfolders.
There is no always-resident ClamAV daemon.

The scanner runs in Bubblewrap with private process and network namespaces,
read-only system files, definitions and open input descriptors, and temporary
scratch space. No download is sent to a scanning service. Separately, Zen's
browser defaults enable its phishing, malware and dangerous-download
protections. Individual browser choices and remote lookup policy are preserved.

Checks run before AppImage installation, launches via Monet's registered
native shortcuts, executable AppImages opened from Monet search, reviewed
Windows installers passed to Proton or shared with Windows, local Flatpak
bundles and external references passed to Bazaar, and extraction requests
through Monet's Files dialog. The scan covers the selected file. It cannot
vouch for other files an app loads, remote software fetched later, or code
inside an encrypted archive.

The background sweep uses the account's XDG Downloads folder. It inspects
up to 8,192 entries, four levels deep, on the same filesystem and batches up
to 64 stable files at a time. Hidden directories, links, zero-length files and
partial download suffixes are skipped. A 512 MiB input limit, 768 MiB
expanded scan limit and 120-second engine deadline bound each invocation.
The cache uses device, inode, size, change and modification times, plus
engine and definition revisions. During a sweep a launch can reuse a clean
result for that exact revision. Monet rechecks the file and definitions,
honors prior detections and still asks for confirmation if the definitions
have aged. A cache miss waits for the scanner. Only one engine runs per
account. The sweep reads cached results in pages and commits a batch of
new results together. Quarantine requires a single-link,
user-owned file and a same-filesystem move. The private database and
quarantine live under `$XDG_STATE_HOME/monet/download-protection` (by default
`~/.local/state/monet/download-protection`). Protect this folder like other
account data. Deleting it also deletes quarantined items.

This is signature-based, user-session download protection. It has a delay
between sweeps. It cannot intercept every file open, shell command,
third-party launcher or script, prevent tampering by code already running
as the user, or guarantee protection against new malware or ransomware.

## Release checks

Run the following from the checkout with ClamAV and the desktop test
dependencies installed. The engine fixture uses a harmless local signature
and files created in a temporary directory, including a ZIP member. On a
booted image set `MONET_TEST_DOWNLOAD_SANDBOX=1` to exercise the production
Bubblewrap command. The default engine test also works in containers where
nested user namespaces are disabled.

```sh
python3 tools/test.py tests.test_download_protection tests.test_polkit_actions \
  tests.test_appimage_install tests.test_downloaded_apps tests.test_store_installers \
  tests.test_settings_feedback.LookFeedback.test_download_review_requires_confirmation_and_scan_has_its_own_status
```

Before distributing the beta, exercise a fresh install and an upgrade from
0.9.9-5 in a disposable, SELinux-enforcing Monet VM.

1. Complete [AppImage and local authorization checks](TESTING.md#appimage-installation-and-local-authorization).
   Verify both timers and the download watcher are active after login. Inspect the services with
   `journalctl -u monet-signatures.service` and
   `journalctl --user -u monet-download-scan.service`. Check for SELinux
   denials. Verify automatic updates and signature readability by a second
   unprivileged user. Check the first boot offline followed by reconnect.
2. Visit **Settings → Security**. A missing database must show waiting.
   Once definitions arrive, download a harmless text file and a test ZIP.
   Verify the last check advances, both files remain, and a repeated
   check reuses the cache. Confirm that downloads in progress are left alone.
3. Test a harmless detection in the disposable VM using an isolated test
   database and the fixture in `tests/test_download_protection.py`. Check
   the notification, blocked launch, cancellation, restore, and permanent
   removal. Never add test signatures to a user's live database.
4. Check an encrypted archive, an oversized file, a changed installer, a
   disabled timer, an unavailable sandbox and a Downloads folder on a
   separate volume. Verify status, consent and cancellation. Measure scan
   memory use, battery impact and first-launch latency on target hardware.
5. Check browser warnings using the browser vendor's safe test pages in a
   fresh profile. Confirm an existing profile keeps its explicit choices.

## Next priorities

1. Measure detection latency on removable media and very large folders.
   Prioritize a bounded retry queue for files missed during other scans.
2. Add publisher and signature provenance to the installer review. Prioritize
   unverified native downloads and third-party Flatpak sources.
3. Exercise restore from versioned backups and ransomware recovery. Evaluate
   broader file-open enforcement separately, with measured latency and an
   audited recovery path.

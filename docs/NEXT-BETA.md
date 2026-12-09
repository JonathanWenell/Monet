# Next beta: complete and verifiable app updates

Development record, 9 December 2026. Branch:
`codex/next-beta-update-reliability`, based on `ffc5fa3f`.
This work is not in the published 0.9.9-2 downloads. No new release number or
public update channel has been selected or advanced.

## Why this comes first

The system updater runs as root. Its Flatpak installation cannot see apps
installed only for an ordinary account. Monet also disabled the base image's
personal Flatpak update timer without replacing it. As a result, Settings could
say that apps were current while an account-only app still had an update.

A disposable repository reproduced this with the installed updater: it reported
zero app updates while the user's installation had an available update. The new
updater found and installed that exact update. This closes a delivery gap for
application and runtime fixes without adding another setting.

## Changes

- **Include personal apps in ordinary updates.** Settings and non-root
  `monet update --check` combine system and personal Flatpak update counts.
  `monet update` updates the system through the existing privileged helper,
  then updates personal apps under the caller's own account. Denied system
  authorization does not start an app transaction.
- **Cover personal apps automatically.** A user timer updates that account's
  apps and runtimes. It honors the existing automatic-update switch, requires
  a known unmetered connection and uses the existing battery/power-saver gate.
  These conditions are checked again before each retry. Failures retry after
  30 minutes, with at most three starts in six hours. The daily timer has a
  randomized delay and a delayed session-start check.
- **Verify the result.** Real Flatpak can return success after treating an
  unreachable remote as a warning. Both update scopes now refresh available
  updates after the transaction. An unsuccessful refresh or updates still
  pending keeps the operation unsuccessful and retryable. System runtime
  cleanup runs only after a confirmed app update.
- **Show what is happening.** Settings distinguishes personal updates that
  are running, waiting to retry, skipped, failed or completed. It refreshes
  active and retry states while Updates is visible, and pauses polling when
  hidden. Running personal updates disable conflicting update/restart actions.
  Failed personal apps do not erase a system update already waiting to restart.
  The new status messages are included in the translation catalogs, with
  Swedish translations and an English fallback for untranslated languages.
- **Keep the account boundary.** A per-account advisory lock prevents overlapping
  Monet app operations. Personal updates run without elevation, hold a sleep
  inhibitor, preserve permissions and data, and do not remove unused personal
  runtimes. `monet update --user-apps` provides the same operation independently;
  running it as root is rejected.

Explicit beta installation continues through its existing system-image path.
The ordinary update path and the personal timer cover apps separately. This
change does not introduce automatic restarts, alter signing requirements or
change saved-system/rollback selection.

## Verification completed locally

| Check | Result and scope |
| --- | --- |
| Rust workspace | 162 tests passed with pinned Rust 1.97.0; Clippy passed with warnings denied. Includes ordinary-user CLI tests, permission denial, partial reports, offline failures, overlapping operations, lock safety and restart feedback. |
| Python and native Qt | 139 tests passed across personal update policy, scheduling, recovery, Settings feedback/polling and power policy. Five opt-in scheduling tests were run separately against disposable user services, rather than counted as untested skips. |
| Real Flatpak | Private ordinary-user installation and HTTP repository: baseline misses the update; candidate updates the app and shared runtime; an offline attempt fails without losing the installed app; retry succeeds; saved app files and a denied network permission remain intact. Only the privileged OS phase and sleep inhibitor are replaced in this fixture. |
| Native user services | Six temporary-service scenarios passed: success, retry recovery, three-attempt failure limit, automatic updates turned off between attempts, metered network between attempts, and power saver. Actual policy helpers use fixture settings; the update worker counts attempts instead of changing installed apps. |
| Rendered Settings | Actual QML in private light/dark Monet profiles. Personal update status fits a 760-pixel-wide window, including dark mode at a 14-point system font and 520-pixel height. |
| Source/package checks | Installer and uninstaller shell syntax, Python compilation and diff whitespace checks passed. Both image and live-install paths include the new user units. |
| Release pipeline | 75 staged-release, publication, refresh and beta-workflow checks passed after the build-container source repair below. |
| Catalog and timer integration | 28 catalog and Rest timer tests passed after refreshing the catalogs and the existing shared-timer installation expectation; both new Settings interaction tests also passed in Swedish. |

Evidence is saved locally in `target/next-beta-update-reliability/`, including
`rust-final.log`, `desktop-rerun.json`, `settings.json`, `system-retry.log`,
`service.json`, `flatpak-final.json` and the rendered Settings captures.
The first scheduling run exposed an outdated exact-response assertion after
adding the personal status field; the expectation was updated and that entire
module passed again. Native service fixture corrections handled user journal
field names and transient-unit lifetime; they did not relax the required outcomes.

The first hosted run passed all 162 Rust tests but exposed two setup problems.
Fedora's previously used registry returned a TLS client-certificate error before desktop
tests could start. Desktop and installer build containers now use the Fedora
Project's [published Quay source](https://fedoraproject.org/misc/), retaining the
same Fedora version selectors and TLS verification. This changes build tools,
not the installed OS image source. Ubuntu's Flatpak also required a reachable
bus for its optional account-service probe: the fixture now supplies its empty
private bus instead of an unreachable address. The full real-app/runtime,
offline and retry fixture then passed in a disposable Ubuntu 24.04 container,
as well as on the Fedora host. No host account service or app installation is
exposed to either fixture.

Reproduce the native checks as an ordinary account:

```sh
cargo test --locked --workspace
cargo clippy --locked --workspace --all-targets -- -D warnings
python3 tools/test.py tests.test_user_updates tests.test_update_schedule tests.test_update_recovery tests.test_settings_feedback tests.test_settings_polling tests.test_on_power
MONET_NATIVE_SYSTEMD_TESTS=1 python3 -m unittest tests.test_update_schedule.NativeRetry
python3 tests/fixtures/user-app-update-service.py --output target/user-service.json
python3 tests/fixtures/user-app-updates-flatpak.py --binary target/debug/monet --output target/user-app-updates.json
```

CI now runs the real Flatpak fixture and retains its result artifact. The
native user-service fixture requires a running user systemd manager; it does
not start the machine's installed Monet updater or change its preferences.

## Hosted qualification

[Build #312](https://github.com/JonathanWenell/Monet/actions/runs/48405978385)
passed for source commit `ebd277f39fac35c384b98091be4577c0e0206ef0`:

- Rust workspace, lint, real Flatpak updates, publication interruption/retry
  and the installer suite passed.
- Required native desktop testing completed 3,370 checks with 19 documented
  skips and no failed modules. The 95 JavaScript tests and 11 browser form
  checks also passed. The separate local service checks above cover the opt-in
  automatic-update cases.
- The complete Electron dependency audit and isolated restore, VPN, printing
  and scanning service checks passed.
- Linux and Windows packages built successfully.

The subsequent qualification-note commit changes documentation only. This run
did not build or publish OS images or advance a release channel; its packages
are development artifacts, not a qualified downloadable beta.

## Before a downloadable beta

Build the candidate images and installers, then qualify a fresh installation
and an update from the current 0.9.9-2 release. Confirm that the installed user
timer starts after sign-in, honors the shared switch, and displays actual
success/failure in Settings. Repeat the two-boot update and rollback checks
with the final image digests before publishing the beta channel.

The existing [hardware and accessibility qualification limits](STABLE-0.9.9-2.md)
still apply. Local application fixtures do not qualify physical sleep/wake,
battery drain, Wi-Fi/Bluetooth reconnection, GPU variants or mixed-monitor scaling.

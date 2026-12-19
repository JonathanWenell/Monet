# Monet 0.9.9-3 development record

This page records work in progress on 15 December 2026. Monet subsequently
published [beta 3](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-3-beta.3)
and the [full release](RELEASE-0.9.9-3.md). The release record covers final
qualification and the public upgrade path.

## Desktop changes

- **Steam shaders** can compile ahead of launch. The sign-in check sets
  Steam's background processing preference once when the native client is
  closed and its existing config has no choice saved. It respects disabled
  pre-caching and saves the original as `config.vdf.before-monet-shaders`.
  The compiler leaves some CPU capacity for the desktop. Steam still decides
  when shaders need rebuilding. No caches or launch options are removed.
- **Spotify Home** tracks the main viewport and the compact header threshold.
  Carousel scrolling skips the header entirely. New Home shelves get their
  local controls and visibility tracking without another pass over the whole
  application. Background loading yields to gestures and short idle periods.
  A visible end of the feed can still load one more shelf immediately.
  Short rows scroll without changing inherited visibility. Tall recommendation
  cards isolate their hover controls from grid layout and no longer start a
  height animation and a cover zoom as each one crosses the pointer.
  Changes in rendering quality wait until input has settled for 250 ms.
  Home releases permanent rendering layers on idle play buttons and covers.
  Idle image preparation gives the first photo of each recommendation
  priority, including cards appended after the shelf first appeared.
  At full quality, each idle turn can prepare that card's small cover at
  low priority. Reduced quality, Data Saver and connections reported as
  3G or slower leave thumbnail loading to Spotify.
- **Spotify navigation and artwork** keep one history entry per artist visit,
  including native changes between release filters. Personal and Discover
  playlist headers use a cover while loading. Wide views reuse the most
  featured artist's photo when available. The playlist counter processes a
  page at a time and discards results after navigation. The collapsed Library
  follows the native menu's axis across client zoom changes. Mist adds
  contrast behind the three white dots.
- **Lyrics** keeps a close button in the small window when Spotify removes the
  microphone. Escape closes a focused popup. A drag or resize takes priority.
- **Notch** installs its Keep awake service alongside the toggle. Switching
  power profiles preserves both active manual holds and their deadline, and
  retries a pending request. Power-only automation still follows the charger.
  Calendar shows the selected day's shared note beside the month. Narrow
  layouts keep the note below it. Upcoming events opens the separate agenda.
- **Task Manager** starts with open applications, including minimized windows
  and windows on other desktops. **Show background processes** reveals the
  full table and the System and Other totals. Searching includes hidden rows,
  window titles and desktop IDs. The filter leaves the resource model intact.
  If the window list is unavailable, the full list remains visible.
  Processes keeps executable names visible alongside the new everyday names.
- **Files** separates folders, drives and any personal extras in This PC.
  Details supports expanding nested folders. Up, Home and New Folder sit
  alongside the breadcrumb bar. Up stops at This PC. No personal files or
  folders move. Existing user preferences take precedence over defaults.
- **Office files** open in a compatible app. PowerPoint presentations, Word
  documents and Excel workbooks can share ZIP's internal structure. Their
  own file associations now take priority over extraction. If no editor is
  installed, Files offers the LibreOffice page in the Store.
- **Artist stats** align World ranking with both edges of Top listener cities.
  Monthly listeners and Followers split the remaining width evenly. All three
  become full-width rows in narrow windows. Home prepares already fetched gallery
  images one at a time during idle periods, pausing during gestures.
- **This PC** shows free space and folder and drive counts. The folder tree
  starts at Home when This PC is open. F7 and F11 toggle the same panels as
  the toolbar buttons. Extra folder actions live under **Advanced**.
- **Quick preview** shows PDF pages, simplified slides and the upper left
  40 rows and 12 columns of each visible worksheet. Previous and Next
  follow document order. Left and Right turn pages or slides. Formulas use
  cached values when available. External links and macros are never run.
- **Default Apps** links Office searches to the matching rows, displays the
  formats each editor declares and checks the desktop's answer after a save.
  A missing Office editor links directly to LibreOffice in Monet Store.
- **Notifications** filters the list of apps by name or desktop ID. Settings
  search can jump to app controls, Do Not Disturb, sounds or the volume slider.
  Refreshing unchanged preferences keeps keyboard focus on the same switch.
- **Desktop** repairs retired Task Manager shortcut groups, keeps original
  application names searchable and uses matching utility labels in Processes.
  Settings, Store and Games have matching popup timing and hover feedback.
  A slow Settings page gives feedback after 120 ms. Extraction failures
  within 12 seconds update the same notification while retaining each job.

## Local checks

The account preview passed 90 priority, library, memory and preview checks.
With a real Linux process standing in for Steam's compiler, the installed
helper left four of this laptop's 20 logical CPUs free for other work. The
unrelated control process retained all 20. Both priority checks passed and
the original closed Steam config matched its backup byte for byte. CS2 was
absent on this laptop, so repeat launch times and cache reuse remain open.

The paused Spotify client passed Back and Forward after switching native
artist filters and opening an album. Discover Weekly, a mix and an editorial
playlist showed photos, titles, tracks and actions with the Library open
and collapsed. Both dock fixtures built with KDE Frameworks 6.32 and passed
18 motion and launcher checks.

The earlier workspace checks covered 162 Rust tests and 90 release and
version checks. The desktop follow-up passed 334 focused Python and Qt
checks across 18 suites and selections, plus 101 Spotify JavaScript tests.
The prepared-beta fixture now derives its candidate tag from `VERSION`,
so it reaches the signature failure check after a version change.
The Spotify adapter prepared successfully
against the installed 1.2.95.453 resources. Isolated Qt WebEngine tests passed
69 layout checks, 16 playlist checks, 95 lyrics checks and the 400-shelf
observer fixture.
The playlist fixture uses local artwork and simulated metadata.

In five runs on a synthetic 50-shelf page, 250 scroll updates made 1,250
selector calls in the previous header handler and zero in the new one.
Median total time for that loop fell from 22.8 to 3.2 ms. The fixture
invokes the callbacks synchronously. These numbers measure handler work
and cannot predict frame presentation or input latency in the signed-in client.

The signed-in Spotify 1.2.95.453 client was profiled separately on battery
at 3840 × 2400 and 60 Hz. The tall grid had 20 cards and 113 images.
Scripted mouse scrolling went from 2,200 to 5,200 CSS pixels and back at
1,650 px/s. In two warm runs the previous styles spent 2,505 and 3,190 ms
on layout. A trial isolating the card controls took 20 and 16 ms. The
installed build measured 267 ms on its first pass and 12 ms on the repeat.
Renderer frame intervals at the 95th percentile were 384–467 ms before,
117 ms on the installed first pass and 66 ms warm. The shorter Home rows
still had long frames. The refreshed feed differed slightly between launches.
These are animation callback intervals, not a count of presented frames.
The native carousel advanced, the card menu passed hit testing and the
grid stayed 2,774 CSS pixels tall. See `target/0993/feed/` for local results.

The patched Dolphin 26.08.3 build passed all three native suites. A private
desktop with the Monet light theme showed the grouped This PC page, nested
folder expansion and working Home and Up navigation. The Downloads test
passed with a private AT-SPI bus using `ATSPI_DBUS_IMPLEMENTATION=dbus-daemon`.
KDE's real sort/filter proxy passed the background switch and search checks.
A private KWin session verified window discovery, other desktops and outputs,
minimize/restore and closing one of two windows with shared process identity.
Local evidence is under `target/0993/`.

The account-local installation was checked against the laptop's running KDE
session. PowerDevil confirmed both manual holds and released them on request.
The saved power and lock settings were unchanged. A private bus exercised
both AC and battery profile changes with two notch observers. The installed
Files launcher loaded the matching private library and passed the navigation
checks in a disposable profile.

The installed Settings preview loaded the matching Swedish catalog. In
English and Swedish, the first data requests ran once after the first
frame. In the private desktop, filtering notifications for Task Manager
left its popup and badge controls available. The volume search opened
the Sound slider. The private desktop had no audio server, so the real
session's notification level was checked separately without changing it.

In a disposable desktop, double-clicking samples in the installed Files
opened a two-slide `.pptx` in Impress, a `.docx` in Writer, an `.xlsx` in Calc
and a `.zip` in Extract. All four checksums stayed the same. A second profile
without Office offered LibreOffice for each Office file. A test Store launcher
received only `appstream://org.libreoffice.LibreOffice`. The beta keeps the
suite optional.

The follow-up build passed all three native Files suites including the drive
meter test. Opening the installed application on a disposable desktop showed
the tree, details pane and folder menu. On this laptop the root snapshot
reported zero available bytes. Both the installed meter and Drive space
helper correctly reported 15.2 GiB available on the writable system volume
at the time of the check. The desktop registry listed all six repaired or
renamed launchers. The installed Settings search highlighted Presentations.
The installed preview opened both slides, returned to the first slide
and skipped a hidden worksheet while showing two visible sheets. In a
private account the desktop returned the expected presentation viewer
after switching to a test viewer and back to Impress.
The Spotify client loaded the updated assets through the
normal launcher. The About fixture passed 128 checks, including alignment of World ranking
with the cities panel at seven widths, with and without a follower count. The gallery test verified that
input pauses image preparation and duplicate events schedule one decode.

With image preparation enabled, another pair of runs on AC compared
switching rendering quality during the gesture with waiting until it ended.
The first pass through the tall cards measured 101 ms and 87 ms respectively
at the 95th percentile. The repeat measured 62 ms and 51 ms. The upper
rows measured 83 ms and 67 ms. The longest first-pass interval increased
from 158 ms to 333 ms. These single runs show remaining stalls and variation
between launches. The test kept the app paused and restored the normal
launcher afterwards.

An earlier Home comparison used the same feed in one paused Spotify session
on AC. Three warm passes per style alternated the previous and current CSS,
keeping the new image preparation code fixed. The 20-card grid stayed 2,774
CSS pixels tall. The median number of animation callbacks per round trip
rose from 108 to 126. Median renderer task time fell from 3,742 to 3,390 ms.
The median 95th-percentile interval was essentially unchanged at 66.7 and
66.8 ms. A separate first pass still had a 361 ms gap, with 328 ms attributed
to forced layout in a native scroll callback. The horizontal carousel and
card menu passed the installed-client checks. Evidence is in
`target/0993/candidate/pairedRelease.log` and `shipping.log`.

The follow-up found a 357 ms first-pass gap with 291 ms spent in layout.
Forcing compact rows back into layout as they approached the viewport
added over two seconds of layout work in one round trip. That experiment
was discarded. Across four untraced launches on AC, the original first-pass
maxima were 133 and 117 ms. A trial preparing all 20 thumbnails up front
measured 129 and 101 ms. The installed version instead prepares one
thumbnail per idle turn. It prepared 19 in three seconds and left the other
rows untouched. Its first pass measured 83 ms at the 95th percentile and
118 ms maximum. The repeat measured 68 ms and 102 ms. The grid remained
2,774 CSS pixels tall and the carousel and menu checks passed. These runs
show that work moved out of scrolling. The frame timings still vary and
do not establish a consistent speedup.

On this laptop at 3840 × 2400, the collapsed Library icon missed the
menu by 30.3 physical pixels at 144% client zoom. The theme had applied
the offset to a hidden sizing element. With the visible rail targeted,
the measured horizontal error stayed below 0.3 physical pixels at 83%,
100%, 120% and 144% zoom. Artwork stayed 48 CSS pixels wide. Sampled
contrast between the white dots and Mist improved from 1.3 to 4.95.
The test restored the original zoom and 280-pixel Library. The normal
launcher reopened the updated skin. Evidence is in `target/0993/smooth/`.

The follow-up passed 102 JavaScript tests and 30 theme and lyrics helper
checks. The isolated renderer passed 72 layout, 16 playlist, 128 About
and 95 lyrics checks, plus the 400-shelf fixture. The Settings preview
now reads the checkout's release notes. The account helper returned eight
0.9.9-3 highlights on the 0.9.9-1 host.

## Local release packages

The static Linux CLI and calculator, Windows bridge, setup checker and USB
maker were built with Rust 1.97.0. Clippy passed with warnings denied.
The 448 focused release, installer and desktop checks include five opt-in
systemd cases run separately. PowerShell parsed all nine Windows scripts.
The local Windows executables were cross-compiled with MinGW. The Windows
release job still needs to build and exercise them on Windows.

The Linux archive, Windows ZIP, USB maker and SHA-256 checksums are in
`target/0993/candidate/local-build/`. The archives matched the staged
packages, including Linux file permissions and wallpaper symlinks. The
Linux archive was refreshed with the Spotify and release note changes
after the VM trials. It passed the offline package upgrade again. These
are development builds. A bootable installer and OS image require separate
builds and qualification.

An offline image check now runs after QML compilation. It checks the Office
and ZIP handlers, turns a slide using the installed Files launcher, validates
the bundled Spotify source revision and verifies Settings release notes and
the personal app update timer.

The local installation trial ran in a disposable, offline Monet 0.9.9-1
container. It installed the checksum-verified 0.9.9-2 archive, then the
0.9.9-3 archive with the image installer. A sample user's preferred file
handler survived. Both Office previews, the included Windows helpers,
764 compiled QML and JavaScript files, all three desktop editor entry points
and the new offline check passed. The installer reported the Monet firewall
zone was already set. This trial covers package installation only.

In the private Flatpak test the verified
0.9.9-2 binary missed an available personal app update. The candidate updated
the app and runtime, kept the installed app through a simulated outage, then
retried successfully while preserving files and permissions.

## Local boot and update trials

The local trial adds the current package and Files build to the 9 December
0.9.9-2 runtime. It retains the existing kernel, drivers and other native
components. The Files check compared the installed pair with the previous
manifest, verified the new source and binaries, and checked dependencies
and exported symbols against that runtime. The two runtime package changes
from the local preview build were fontconfig and libcurl.

The AMD/Intel VM started on the 7 December 0.9.9-2 deployment
(`8d390fb75d6e`). The guest staged the local OCI image
(`e6e0d8471991`) offline. This tests a local system upgrade. The release
pipeline still needs to build and sign the final images and test delivery
through the beta channel.

Both local variants passed the offline desktop and editor checks, compiled
765 QML and JavaScript files, and passed 14 bootc lint checks with one
skipped. Only the AMD/Intel image ran in KVM. Secure Boot stayed enabled
and SELinux stayed enforcing across two candidate boots. Both sign-ins
started Plasma and the new user timer with no failed system or user units.
The session kept the disabled system timer, bookmarks, startup preferences,
shortcuts, Flatpak permissions, printer, VPN settings and saved layouts.
The presentation MIME type resolved to `monet-office.desktop` in the
account without a presentation editor.

Two requests to Monet's rollback helper selected the same original
deployment. The next boot returned to the starting 0.9.9-2 digest and
passed sign-in, preservation and migration checks again. The disabled
update setting and the account's original file associations matched the
baseline. Local evidence is in `target/0993/boot/roundtrip.json`.

The trial exposed a first-sign-in status bug. Before the first attempt,
systemd reported `ConditionResult=no` with a zero condition timestamp
and no journal events. Settings now treats that as idle. A real condition
skip still reports skipped, and an exhausted retry limit reports failure.
The rebuilt Linux archive includes the fix. On the second boot, the check
loaded the corrected helper from this archive in a private mount namespace.
It verified the installed page's messages for idle, skipped, completed,
retrying and failed updates. Holding the account's update lock caused the
failures, and manually restarting the service exercised the retry limit
without waiting for each 30-minute delay. The boot image digest above
predates this helper change.

In the marked test VM, run `tests/fixtures/release-settings-updates.py` as
the signed-in `beta` user with `MONET_RELEASE_VM=1` and the expected states,
for example `off skipped` or `on done`. The probe checks the actual user
timer and reads the installed Settings page offscreen. The update attempt
is a separate step, so inspecting the result cannot start another update.

## Setup and first sign-in

The installer now keeps download counts and time estimates on screen when
new diagnostic lines arrive. During unpacking, it shows the selected
partition's measured write speed in place of a repeated heading. Readings
use the kernel's sector counter and the time between samples. If the
counter is missing or resets, Setup leaves the reading blank. Disk activity
does not advance the progress bar. On this laptop, three five-second
samples agreed with independent reads of the partition counter within 0.01%.

The drive picker uses the model, vendor or a translated disk label when
hardware reports only a numeric vendor ID. The path, capacity, identity
checks and explicit confirmation remain in place. Setup uses local decimal
separators for memory, downloads and write speed. The Swedish catalogs
include 69 previously untranslated messages covering drive selection,
resume, installation and recovery. Long translated actions take priority
over the progress dots in the footer.

The VM walkthrough follows keyboard focus through the account fields and
checks the active step before accepting each Setup screen. This caught a
Swedish heading that wrapped and moved the fields below the old click
positions. The walkthrough now waits for Welcome before opening Terminal.
It checks the first account's live update timer, Settings status, screenshot
service and PowerPoint association before it accepts the desktop tour.
The first-login report must come from the installed boot. An unevaluated
condition with a zero timestamp must show idle. The observer only queries
the account and never starts an update or opens a document.

The verified 0.9.9-2 Setup USB installed the AMD/Intel trial image
(`cae32cd566dc`) on a blank virtual disk from a private TLS registry.
Setup downloaded all 291 layers. Skipping Secure Boot enrollment once
brought the prompt back on the next boot. After enrollment the installed
digest matched, Secure Boot was enabled and SELinux was enforcing.
The account timer was active, personal updates showed idle and PowerPoint
resolved to `monet-office.desktop`. Welcome took focus during the first
walkthrough. The revised walkthrough resumed on that desktop and verified
Files, Settings, the app menu, locking and unlocking.

On the first boot Spectacle tried to start before the display was ready
and crashed. It now waits for the graphical session. On a second boot with
an intentional display delay, the timer fired at 47.93 seconds, the session
started at 62.28 seconds and Spectacle began starting at 62.36 seconds.
It was active by 67.71 seconds. This service change and the Setup changes
postdate the trial image. The service was tested with an override on that
second boot. The revised Swedish Setup reached drive review in a separate
VM and stopped before erasing anything. The isolated network prevented
optional app downloads from Flathub. Local evidence is in
`target/0993/fresh/qualification.json`.

## Remaining desktop checks

Check a physical charger disconnect and reconnect with Keep awake on.
Repeat the scroll comparison with physical touchpad and wheel gestures.
Investigate the remaining first-pass image and scroll-handler stalls.
Repeat the menu alignment checks at other desktop display scales.
Compare personal playlists, Discover Weekly and mixes with both
sidebars open and closed. Check real mounting and removal of external drives
in the final image. The image, installer and rollback checks below still apply.

## Personal app updates

Development record, 9 December 2026. Branch:
`codex/next-beta-update-reliability`, based on `ffc5fa3f`.
This work is separate from the published 0.9.9-2 downloads.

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

Build the final images and installers with the Setup and first-sign-in
fixes. Run a fresh install and desktop walkthrough without interruption
using the signed media, including optional app downloads with network access.
Qualify an update from the refreshed 0.9.9-2 release.
Repeat the two-boot, Settings and rollback checks against the final signed
image digests before publishing the beta channel.

The existing [hardware and accessibility qualification limits](STABLE-0.9.9-2.md)
still apply. Local application fixtures do not qualify physical sleep/wake,
battery drain, Wi-Fi/Bluetooth reconnection, GPU variants or mixed-monitor scaling.

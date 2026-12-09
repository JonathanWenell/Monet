# Monet 0.9.9-2 release qualification

## Refreshed full release — 9 December 2026

The existing [Monet 0.9.9-2 full release](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-2)
has refreshed downloads and signed update images. The version and release page
are unchanged. This refresh adds complete Spotify credits, remembered shuffle,
and migration from Monet's former registry account for regular updates. It retains
the previously disclosed preview compatibility scope.

Spotify now reads all native credit groups, contributor roles and sources, with
pagination and explicit retry on failure. Installed-client checks for “I'm Yours”
verified Artist, Composition & Lyrics, Production & Engineering, and Performers,
including five production/engineering contributors and eight performers. The
light layout at 1100×950 and dark layout at 700×750 passed, with the source footer
reachable and no underlying artist heading leaking through the view.

Shuffle remembers the account's on/off choice across music contexts and restarts,
while preserving a specifically selected track. Installed Spotify checks verified
shuffle across two playlists. Isolated regressions additionally cover artists,
albums, saved on/off preferences, explicit track selection and playback state that
arrives after theme startup. The live artist/restart sequence was stopped when
playback moved to a connected phone; that live scope remains unqualified.
The final-source lyrics UI suite passed 92 checks.

Source: `c0b2102f5f0e11615a343636b0224c813c05e755`.
[Preparation build](https://github.com/JonathanWenell/Monet/actions/runs/48344685612)
and [image publication](https://github.com/JonathanWenell/Monet/actions/runs/48384259005)
passed. The Python desktop suite reported 3,363 cases: 3,344 executed and
19 expected environment/opt-in skips.
Required JavaScript checks also passed. There were no failed modules and zero
dependency-audit vulnerabilities. Device-service tests,
both installer builds and the fresh Setup desktop walkthrough passed. Installer
screenshots were reviewed, including Files, Settings and lock/unlock.

A disposable Secure Boot VM upgraded from the original public 0.9.9-2 image to
the signed refresh, verified 114 installed files on two boots, and used the
installed rollback helper to return to the exact original image. Repeating the
rollback request selected the same deployment. Files and saved settings survived.
Before publication, the original installed updater offered no OS update while
the candidate was staged. After publication, it offered and installed the
refreshed image through its normal channel despite the unchanged version. The
rebooted desktop passed the same 114-file verification and preservation checks,
with the original image retained for rollback. Secure Boot remained enabled and
SELinux enforcing throughout; the host OS was not updated by these tests.

All five public downloads were fetched anonymously and fully hashed against the
new SHA256SUMS.txt. The public source archive contains the refreshed Spotify and
updater code. Both versioned and normal update channels match the qualified
digests, and both signatures were verified after publication:

| Graphics variant | Qualified and published digest |
| --- | --- |
| NVIDIA | `sha256:37d36abe66fabba2a415c6831b2303f826ebba8595022c4cd0c3480e157b49ee` |
| AMD / Intel | `sha256:72571c0178b2882f988f2a1ba5f7f7c6cd3ee04e5d5b4a922e65b5089ace61c8` |

The previous source and images were preserved under archive tags ending in
`before-1609ad57c00f`. Local evidence is retained in
`target/release0992-refresh-20261209/`; the refreshed
[qualification receipt](https://github.com/JonathanWenell/Monet/releases/download/v0.9.9-2/qualification.json)
and [publication/update verification](https://github.com/JonathanWenell/Monet/releases/download/v0.9.9-2/release-verification.json)
are attached to the existing full release. The records below describe earlier
images and their historical test scopes.

## Original full release — 8 December 2026

[Monet 0.9.9-2](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-2) is available as the regular full release, including
all accumulated beta changes and the newer Spotify scrolling/artwork and Task
Manager memory explanations. At that publication, both normal update channels
identified the exact qualified images below. This release retains Monet's
**preview compatibility scope**;
physical-hardware coverage and a successful current Windows roundtrip remain
unqualified, as disclosed on the download page.

Source: `1609ad57c00f84cde010d70aebfdc1ac08eadc85`.
[Candidate qualification](https://github.com/JonathanWenell/Monet/actions/runs/47923564892)
and [regular release build](https://github.com/JonathanWenell/Monet/actions/runs/47951240844) passed. Each desktop suite ran
3,355 checks with 19 expected environment/opt-in skips and no failed
modules. Nine isolated recovery/device-service checks and the complete dependency
audit passed. Both installers and the fresh Setup desktop walkthrough completed.

The local Secure Boot VM upgraded from the signed public 0.9.9-1 image, verified
110 installed files, completed two boots, and rolled back to the exact baseline
with files and migration fixtures preserved. Installed checks covered native
Files/import dialogs, UI regressions, recovery failures, update retries, keyboard
and Orca flows, doubled-font Settings, Task Manager's memory explanation and
mouse/Tab navigation fixes, and the
actual Bambu Studio AppImage's window controls and repeated Task Manager restores.
Draft qualification used signature-enforced bootc after confirming that the
normal updater refused an unpublished offer. After publication, the actual
installed 0.9.9-1 updater offered and installed the regular release through its
normal channel; the rebooted desktop passed source and preservation checks while
retaining 0.9.9-1 for rollback. Secure Boot remained enabled and SELinux enforcing.

All five public downloads were fetched anonymously and fully hashed against
SHA256SUMS.txt. Both versioned and normal-channel image digests match the qualified
images, and both signatures were verified again:

| Graphics variant | Qualified and published digest |
| --- | --- |
| NVIDIA | `sha256:f7cbbf083cfdb1cf58a7867f50bc3fce144586b8c430ddf88dc7b71d15dce137` |
| AMD / Intel | `sha256:8d390fb75d6e014a5c2798cf52a7495da0e951d0a8ca048fea5109802996bc16` |

Local receipts and screenshots: `target/release0992-20261207/`.
The original qualification and publication receipts remain in that local evidence
folder. The public attachments now describe the 9 December refresh above.
The earlier beta records below describe their own historical images.

## Earlier beta.11 baseline

Updated 7 December 2026. The earlier published testing release was
[0.9.9-2 beta.11](https://github.com/JonathanWenell/Monet/tree/v0.9.9-2-beta.11),
from `d2979aeb85db0d4be1e33693fdf62352395b180b`.
[Build 47736338337](https://github.com/JonathanWenell/Monet/actions/runs/47736338337)
prepared both signed graphics variants and installers;
[publication 47770723932](https://github.com/JonathanWenell/Monet/actions/runs/47770723932)
published those exact images and advanced only the beta channels.
All seven public assets were downloaded without authentication and fully hashed;
their SHA-256 values matched. Both stable image channels, the latest stable release
and its downloads remained unchanged at 0.9.9-1. The actual installed 0.9.9-1 updater
then offered beta.11 in a disposable guest, with no system update or installation.
The release's immutable `qualification.json` has SHA-256
`2856ef81f8307f784fabf71bfc8136bb41c1f0658f8dec20789582411f50420c`.

## Artwork and memory explanations

The release fixes mismatched Spotify artwork corners that exposed grey or
coloured placeholders around album covers, playlists and library pictures. Images
now retain Spotify's matching image/container geometry, including circular artist
photos. The installed Spotify client passed visual checks on Home, an album, a
playlist and an artist page; these checks used an account-local theme preview.

Task Manager's System row now explains that its memory total includes memory
outside the listed apps: services, other users, kernel memory and temporary files
stored in RAM. The explanation is available to assistive technology and expands
with the row. Keyboard expansion and wrapping passed at two window widths, and
the actual Task Manager exposed the description through its accessibility tree.
The focused Spotify and Task Manager suites passed 60 checks with no skips.

The reported 16.3 GiB System total on the development PC was largely caused by an
obsolete test VM disk left in RAM-backed `/tmp`. After verifying that no running
VM or retained disk depended on it, removing that disposable disk recovered
12.1 GiB of available RAM; the observed System row fell to about 4.4 GiB. This was
test-artifact cleanup, not a change to memory accounting or a normal OS baseline.

These changes were absent from beta.11. They are included and verified in the
regular release described above.

## Spotify Home rendering

Home scrolling exposed two avoidable sources of style work. Compact headers now
use a distinct attribute on the header itself: reusing the root scroll attribute
still merged Chromium's invalidation sets, even with narrower CSS selectors.
Offscreen shelves retain their measured height when revealed, only rewrite it
after a real size change, and no longer inherit that value through every card.
Native scrolling, carousel controls, adaptive effects and feed loading remain.

A trace of the installed Spotify 1.2.95.453 client, crossing the scroll threshold
in both directions, reduced header-state invalidations from 9,230 to 2 and
style-attribute invalidations from 2,294 to 20. These are rendering-work counts,
not an FPS result. Repeated real Home scrolls still exhibit frame-time spikes;
this follow-up does **not** close the smoothness qualification requirement.
The local evidence is retained in `target/spotify-home-smooth-20261207/`.

The adaptive effects monitor also now combines nearby short scroll/keyboard
bursts. Previously, it discarded each burst below its observation window and
could miss repeated short stutters. Idle gaps are excluded, and incomplete
samples expire after five seconds without input. Regression tests distinguish
stuttering bursts from healthy interactions separated by pauses. This corrects
quality adaptation; the remaining Home layout spikes still require work.

A subsequent measured fix keeps Home shelves' real geometry while suppressing
offscreen painting. Both visible and offscreen shelves use the same intrinsic
sizing rule, including the large recommendation grid. This removes repeated
whole-feed layouts during scrolling without freezing heights or removing cards.
Fresh-load checks ensure that all recommendation rows fit inside their shelf,
while carousel arrows remain reachable. On the local Iris Xe PC, three alternating
comparisons reduced p95 renderer frame intervals from 49.0–66.8 ms to 17.8–32.1 ms.
A separate compositor trace reduced median scroll-update latency from 38.8 to
10.5 ms and trace-reported smoothness-affecting dropped frames from 106 to 35.
Normal hardware settings also recovered full effects during continued scrolling.
These are local improvements,
not a zero-stutter guarantee; see [test scope and results](TESTING.md#local-spotify-home-scroll-geometry--7-december-2026).

This change was absent from beta.11. Its exact source is included in the newly
qualified regular images; the performance measurements above were made on the
local PC before image publication.

## Beta.11: accessibility fixes and stable-readiness checks

Real keyboard and Orca testing found and fixed three defects: Settings switch
states, Startup focus after a save, and Escape entering app-menu search. All three
passed on the installed beta.11 image without source previews. Beta.10 was an
unpublished intermediate candidate; beta.11 supersedes it and public beta.9.

The desktop suite completed 3,353 checks with 19 expected environment/opt-in skips
and no failed modules. Nine device-service checks, both image/installer builds and
the fresh Setup tour passed. The full Electron dependency audit reported zero
vulnerabilities. The tour verified Terminal, the app menu, Files, Settings and
lock/unlock; installer and desktop screenshots were reviewed.

The [stable-readiness checks](STABLE-0.9.9-2.md) passed a direct signed 0.9.9-1 →
published beta.9 update through the installed updater, a second boot and protected
rollback. The final beta.11 separately passed signature-enforced installation from
0.9.9-1, two boots and rollback to the exact stable digest, with saved data intact,
Secure Boot enabled and SELinux enforcing. That draft installation used bootc
because the old updater correctly refused an unpublished offer; the later public
offer check installed nothing.

The final installed image also passed six UI checks, twelve recovery cases, five
native update-retry cases, actual Orca and doubled-font flows, Files/import-picker
rendering and actual Bambu Studio controls. Bambu remained full height, its own
maximize/minimize/close worked, and Task Manager restored the same window three
times and removed it after close. Both signatures were reverified before
publication. Physical GPU/laptop, scanner and broader accessibility checks remain
open; beta publication is not stable sign-off.

The first publication attempt stopped before any channel change because a draft
notes update left GitHub reporting a temporary tag. The explicit beta.11 identity
was restored with every asset unchanged; retrying the same workflow succeeded.
Publication evidence is under `target/beta0992-beta11/`; the earlier exact-image
qualification is under `target/stable0992-final/`. Original receipts are unchanged.

The earlier beta.9 qualification covered actual Zen, Discord and Settings,
Bambu model import/slicing, Flatpak permissions and app restore/retry, and 22
native/Flatpak Electron scenarios. Its build completed 3,350 desktop checks
(19 expected skips), nine device-service checks, 151 Rust tests, 85 JavaScript
checks and 11 browser form checks. Its signed beta.8 → beta.9 → beta.8 roundtrip
also passed. These historical scopes are retained below rather than attributed
to a new run. Bambu's own Restore behavior and duplicate Ctrl+P Preferences also
reproduced with stock Breeze and remain application limitations.

Later sections preserve the development record begun on 5 December from
`536c9b2d`, on branch `codex/0.9.9-2-beta`. Historical local-preview results and
their then-outstanding work remain distinct from the final image qualification.

## Beta.9: Task Manager, accessibility and recovery

Application searches hide aggregate System and Other rows while keeping resource
accounting intact. Clearing the search restores those groups. The group expanders
accept Return, keypad Enter, Space and the accessibility press action.

Long Applications and Startup lists explicitly move keyboard focus into rows
beyond the current viewport. Tab, Shift+Tab and arrow keys keep the focused action
visible; startup navigation skips unavailable apps and managed components. Window
actions include their window title in the accessible name, and minimized windows
explain that Switch to restores them. Startup actions describe when a change takes
effect. Native tests traverse 20 windows/40 actions and 21 startup entries in both
directions. The startup fixture also runs with the actual system font doubled.

Recovery tests now terminate a real worker after its second staging-file flush and
exhaust a private destination tmpfs after preview. Both preserve the current file
and the first completed conflicting copy, remove incomplete staging files, and
retry without duplicating completed work. The Flatpak fixture uses a loopback HTTP
repository to exercise missing apps, an offline source, cancellation during a
stalled download, and retry from persisted status in a new process.

The Electron SDK now pins `@deltachat/dbus-next` 1.0.1. Its filesystem-session-bus
transport removes the optional native `usocket` build chain responsible for the
29 open dependency alerts observed during this review. A fresh complete lockfile
audit reports zero vulnerabilities, down from 11 affected npm packages, including
three critical packages. CI audits the full graph, including optional packages,
and fails on any reported vulnerability. The dependency-only fix also landed on
`main` through [PR #1](https://github.com/JonathanWenell/Monet/pull/1), merge
`c8265e1a35047efec912e68c19ae83c1cffdab76`. GitHub's rescan marked all 29
alerts fixed, leaving zero open alerts; no alerts were dismissed. The backport
keeps VERSION at the already-published 0.9.9-1 and does not publish an OS release.
The SDK does not require the removed abstract-socket or Unix-file-descriptor support.

Before the image build, source `0c35e9d1f7b9f72f73231d3619934bc4952ce57d` passed
[Build 47684500043](https://github.com/JonathanWenell/Monet/actions/runs/47684500043)
with a freshly built native desktop test runtime:

- 3,350 desktop checks, with 19 expected environment/opt-in skips and no failed
  modules; 85 JavaScript checks and 11 browser form checks.
- Nine isolated restore, VPN, printing and scanning checks; 151 Rust tests;
  Linux and Windows builds, lint, script and translation-catalog checks.
- A complete Electron SDK audit reporting zero vulnerabilities, retained with
  the desktop and service results in the run's `desktop-test-results` artifact.

Separate source qualification passed eight real Wayland window-list checks,
normal and doubled-font Startup navigation, Settings and desktop accessibility
fixtures, and the real full-disk/interrupted-worker recovery cases. Those local
receipts remain under `target/beta0992-next/`. Initial reused-runtime fixture
failures and their passing reruns are retained; the fresh CI build passed without
those runtime replacements.

The new image was then qualified independently in a disposable KVM guest. All
evidence below is under `target/beta0992-beta9/`, bound to the exact beta.9 source
and AMD/Intel image. The test guest used installed production modules under
`/usr/share`; 61 installed source files were checked, with no account-local
preview shadows. The native bundles and their source/ABI seals also matched.

- `upgrade/vm/candidate-ui-regressions.json`: five installed Task Manager checks
  passed without skips, covering search groups, keyboard and accessibility
  activation, long lists and doubled system-font Startup navigation.
- `upgrade/vm/candidate-recovery-regressions.json`: 12 installed checks passed
  without skips, including a real killed worker and real destination ENOSPC in a
  private tmpfs. Current and completed files survived, staging files were cleaned
  up and retry did not duplicate completed work.
- `upgrade/vm/installed-flatpak-checks.json`: actual network isolation,
  read-only/writable folder access, revocation and override preservation passed.
  The loopback HTTP app repository exercised missing refs, offline access,
  stalled-download cancellation and persisted retry; all three fixture apps
  launched after recovery.
- `upgrade/vm/candidate-electron-regressions.json`: all 22 native and actual
  Flatpak Electron scenarios passed against the installed SDK's default transport.
  Two local harness attempts exposed a missing fixture import and executable/HOME
  setup errors. Their raw failures are retained; the corrected harness passed
  against the unchanged production image. This is SDK integration coverage, not
  a complete desktop screen-reader qualification.
- `final-installed-ui-result.json`: actual Bambu Studio 2.9.2.62 AppImage controls,
  dialog controls, a 20 mm model import and 100-layer slice, Startup icon/toggle,
  Task Manager controls and one-click Downloads navigation passed. Five actual
  minimize-and-Switch-to cycles restored the same Bambu window. Search hid the
  aggregate groups and closing Bambu removed its row.
- `upgrade/vm/installed-zen/result.json`, `upgrade/vm/installed-settings.json` and
  `upgrade/vm/installed-discord.json`: actual controls worked on both sides of the notch
  with full-height windows. Zen also passed cold-start geometry, compact hover,
  address-entry and temporary notch-hide checks. Installed native Files and
  import dialogs passed metadata, default-view and thumbnail checks.
- `upgrade/vm/roundtrip.json`: signed beta.8 → beta.9 → beta.8 passed. Rollback
  used the installed Settings helper and its observed authorization prompt,
  cleared a pending deployment and remained idempotent on a repeated request.
  Documents, Flatpak permissions, layouts, restored files, preferences, printer
  and VPN fixtures, bookmarks and the Startup entry/icon survived both candidate
  boots and rollback. No failed units were reported; the guest was shut down.
- `ci/setup-screens/desktop-tour.json`, `installer-visual-review.json` and
  `published-beta.json`: the separate fresh-install walkthrough and reviewed
  screenshots passed, followed by public download and channel verification.

Both image signatures were independently verified before publication. AMD/Intel:
`sha256:13024978fb55d9ab515f1ece708be65b7ded361bd880b8f205a67c075faa1fa5`.
NVIDIA: `sha256:12e47b09b4220abcb49a118975d701506f3ee1a52c5778392875244ff6ac4024`.
Previous published qualification receipts remain unchanged. Physical laptop,
printer/scanner, broader assistive-technology and additional Bambu packaging tests
remain open; the VM results do not certify them.

## Project map and scope

Monet combines a Bazzite/bootc image, a Plasma desktop, QML Settings and widgets,
Python account/system helpers, native Qt extensions and Rust boot/game tools.
`linux/install.sh` installs desktop defaults into the image; `image/Containerfile`
and `image/setup` produce the OS and installer. `tools/test.py` runs each module
in its own process with a disposable home and private session bus.

| Requested area | Current source work | Remaining qualification or implementation |
| --- | --- | --- |
| Consistent updates | Beta.9 completed candidate staging, both installers, signature verification, public downloads, direct stable upgrade and rollback; real private-registry interruption/retry checks passed | Repeat installed qualification for the new accessibility candidate and verify final stable delivery |
| First boot | Beta.9 fresh-install walkthrough, apps/Files/Settings and lock/unlock passed; Steam default disabled | Repeat on future candidates and physical hardware |
| Smoothness and laptops | Opt-in Spotify frame/input timing report; existing adaptive effects retained | Matched laptop traces; native notch/window-switch timing; sleep, wireless, displays and battery matrix below |
| App permissions | Folder grants with read-only/read-write/removal; combined audio access; confirmation and accessible labels; installed permission and reboot/update/rollback preservation checks | Named/system installations and portal-specific permission controls |
| Restore apps | Beta.9 installed restore/retry, interrupted-worker, full-destination and HTTP repository failure checks passed | Additional system-source authentication flows |
| Utilities and accessibility | Multipage feeder PDFs, device-reported source/duplex controls, bounded atomic output; keyboard, named controls and large-text checks | Flatbed add-page/reorder workflow; physical feeder/duplex hardware and broader assistive-technology qualification |
| Desktop consistency | Beta.9 installed checks passed for Files, Settings, Zen, Discord, actual Bambu and Task Manager keyboard/search/Startup behavior | Additional Bambu packaging and hardware variants |

## Files, Task Manager and window controls

The reported Downloads problem was reproduced in the account's configuration:
XDG correctly selected `~/Downloads`, but KDE's built-in Downloads bookmark still
pointed to Desktop. The repair updates only that system bookmark's location,
preserving custom bookmarks, translated names, IDs, hidden state and other
metadata. It follows later Settings changes, runs at sign-in and on Places/user
directory changes, and retries a concurrent KDE save. Malformed files are left
unchanged. No personal files are moved.

New Files profiles get a native Details view with Name, Size, Type and Modified
columns, folders first, flat rows and breadcrumb navigation. Existing chosen
views survive ordinary login. `monet-files details-layout` explicitly applies the
preset to an existing profile. The reported account's bookmark and view were
repaired with backups under `~/.local/state/monet/files-navigation/`; reopen Files
to pick up the view preferences. Task Manager, title controls and Settings have
also been installed as account-local previews, described below.

Startup now separates editable apps from managed desktop components, shows
enabled/disabled/unavailable counts and filters, and places a visible status
beside each compact row. Application icons appear beside the names in both the
startup list and Add an app picker, with a generic fallback for missing icons.
The icon update is installed locally; the existing native interaction check and
the actual Task Manager's wide/narrow layouts pass (`target/0992-startup-icons*`).
An app's additional startup condition cannot hide a
disabled status. Adding/toggling retains the existing revision checks and user
override behavior. Session restoration remains separate from XDG autostart.
`NoDisplay=true` only hides an app from menus; an ordinary background app remains
editable in Startup. Identified desktop infrastructure and early session phases
stay protected. A minimal `Hidden=true` suppression entry is skipped without a
false unreadable-entry warning or a fallback to the enabled system copy. Complete
disabled app entries remain visible and can be re-enabled.

Startup protection identifies Monet's session and preview components explicitly.
Ordinary `monet-*` launchers, including the `monet-local-*` shortcuts created by
Add an app/AppImage installation and programs installed through Run in Monet,
remain available to add, enable and disable. Previously the broad prefix rule
mistook those personal applications for protected desktop infrastructure. The
regression check creates a real native shortcut, adds it to Startup and toggles
it without executing the application; its icon and command are retained.

Applications supplements KDE's cgroup resource table with compositor window
records for apps without their own row. This covers terminal-launched programs
and AppImages, including minimized windows, without inventing independent CPU or
memory figures. Existing accounting remains authoritative. Additional windows
support search, Switch to and graceful Close, using stable window identities
instead of saved row positions or PIDs. A late native app row removes the
supplemental duplicate. An unrelated child app's title no longer labels its
parent terminal. App/window titles render as plain text.
Unrelated apps with the same display name, and instances outside a represented
process group, remain visible. Matching names alone cannot hide a window.
The System and Other process rows now inherit the labels' KDE theme background;
this fixes dark backgrounds with unreadable dark text in the light palette.

Monet Titles now rejects client-side/undecorated windows explicitly. Bambu
Studio's mainframe supplies its own controls even with a server-side frame, so
that window is excluded; settings/transient dialogs retain Monet's controls.
The distinction follows Bambu's
[mainframe and settings-dialog implementation](https://github.com/bambulab/BambuStudio/blob/master/src/slic3r/GUI/MainFrame.cpp).
The official [Bambu Studio 2.9.2.62 Ubuntu 24 AppImage](https://github.com/bambulab/BambuStudio/releases/tag/v02.09.02.62)
was downloaded and checked against its release SHA-256, then run in a disposable
KWin Wayland/XWayland session with the candidate title script and actual Task
Manager. Fourteen checks passed: no duplicate bar while floating or maximized;
Bambu's maximize, minimize and close buttons; Monet controls on Preferences and
the file picker; closing either dialog while preserving the main window; and
Task Manager listing, retaining and restoring the minimized Bambu window.
Evidence, actions, screenshots and source hashes are in
`target/beta0992/bambu-controls/result.json` and adjacent files. Optional usage
reporting and the network plug-in were disabled; no account or printer was used.

Bambu's own restore-from-maximized button did not restore the window in this
build. The same behavior reproduced after unloading Monet Titles and changing
to stock Breeze decorations; KWin's Restore button did work. This is a known
limitation of the tested application/session, not a passing restore-button
check. Flatpak packaging, printing and the final candidate-image session are
separate qualification scopes.

Native verification includes one physical sidebar click in disposable Dolphin,
actual checked Details/column actions, and screenshots. Task Manager fixtures
exercise missing/late rows, minimized windows, filtering, keyboard activation,
reordered/closed windows and unchanged resource totals. Startup renders at wide
and narrow widths and tests disabled conditions, missing apps and protected
components. Host `QT_STYLE_OVERRIDE` is excluded from private test sessions so
the host's widget-style choice cannot break isolated QML fixtures.
Private fixtures also isolate `TMPDIR`: native single-instance Qt applications
use temporary sockets independently of their D-Bus and runtime directories.
The harness checks that two sessions with the same Qt server name cannot connect.

`tests/fixtures/task-manager-wayland.py` runs actual Qt clients and a private KWin
compositor. It verifies separate stable window identities, another desktop and
output, minimizing/restoring, late/removed resource rows, search, closing one of
two sibling windows, and rejecting a closed window's stale ID. Real KWin objects
also exercise ordinary frames, client-side frames and Bambu-like main/dialog
identities. Resource rows are injected for that fixture; it is not an actual
Bambu Studio run or a complete systemd application-accounting qualification.

## Installed local preview — 5 December

The account now has the Task Manager, title-control and Settings previews.
Settings includes the folder-permission controls, app-reinstall restore flow and
multipage scanning controls. The installer preserves system helper dependencies,
supplies the matching Downloads module, resolves QML helper paths and removes
stale adjacent QML bytecode. Native binaries remain the installed versions.

`target/0992-local-preview-verified.json` records 219 verified source files or
resource/helper links and six rollback receipts. The startup helper reads all
24 current entries without unreadable-entry warnings. The already-enabled title
script was reloaded under its normal identity using a fresh source URL. Reopen
Task Manager and Settings from the application menu to load their previews;
already-open windows retain their original code.

The actual installed Task Manager binary and preview Settings launcher passed
in private native Wayland sessions with Monet's light and dark palettes. Checks
include Applications discovery, the actual Switch to/Close buttons, preserving
a sibling window, hidden-menu/disabled Startup entries, and the Privacy, Backups
and Printers pages. Screenshots and results are in
`target/0992-beta-installed-final-light/` and `target/0992-beta-installed-final-dark/`.
These sessions have isolated homes, buses and temporary sockets. Hardware-backed
restore/printing operations were not performed against the account.

Backups are under `~/.local/state/monet/desktop-preview/`. To undo this batch, use
`tools/install-desktop-preview.py --restore RECEIPT` for its recorded receipts in
reverse order; later personal edits are preserved. Reopening apps/signing in
again loads the restored code. The earlier Files preference/bookmark backup is
separate under `~/.local/state/monet/files-navigation/`.

This is a local UI preview, not a new bootable OS image. The installed OS version,
selected next-boot image and retained recovery deployments are unchanged. The
full candidate build, installer/update roundtrip and beta publication remain.

### Dropdown-control reload repair

The earlier title-preview reload registered the script but did not start its
controls. KWin assigns script IDs from the current script count, so unloading
and reloading a script can reuse another script's numeric D-Bus path. Calling
that path's `run()` can succeed without starting the replacement. See the
[KWin scripting implementation](https://github.com/KDE/kwin/blob/master/src/scripting/scripting.cpp).
The earlier registration-only receipt was insufficient evidence of working
dropdown controls.

`tools/install-desktop-preview.py --reload-titles` now waits for removal and
starts the replacement through the scripting manager. It preserves an inactive
title script and existing preferences. This repair has been applied to the
running account without restarting or repositioning Task Manager.

`tests/fixtures/task-manager-titles-wayland.py` reproduces the reload conditions
in a private native Wayland session and checks actual Task Manager hover,
minimize, maximize, restore and close controls. All passed, along with 25 preview
installer checks. Evidence is in `target/0992-task-manager-title-final/`,
`target/0992-title-reload-tests.json` and `target/0992-title-reload-local.json`.
Button clicks were confined to the private session.

### Follow-up consistency audit

The same numeric-script-path problem was present in the production checkpoint,
memory-management window observer, app-based Keep awake rules and favorites-wheel
placement. A private native KWin session reproduced a checkpoint timeout, a
missing window list, an undetected selected app and incorrect wheel placement.
All four helpers now start through the scripting manager. The VM focus observer
and Files timing observer use the same corrected entry point. Existing reply
deadlines and cleanup remain in place; loading a script is not treated as proof
that it executed.

`tests/fixtures/kwin-script-reuse.py` keeps a later script alive while removing an
earlier one, then exercises three consecutive checkpoint, window-observation and
wheel-placement operations. Wheel positions are checked through the compositor;
Wayland does not return global positions to `QWidget`. The Keep awake native
fixture now uses the same ID-reuse setup before checking an already-open app,
minimized windows, closing and reopening. Both fixtures pass with software
rendering and are included in the regular test modules.

Dropdown controls now reevaluate a stationary pointer when hover controls are
reenabled or the virtual desktop changes. The script no longer listens for the
nonexistent `stackingOrderChanged` signal; KWin's actual window lifecycle and
activation signals remain responsible for window changes. The
[Workspace API](https://github.com/KDE/kwin/blob/master/src/scripting/workspace_wrapper.h)
exposes `stackingOrder` without a notification signal. Native Task Manager checks
cover preference toggling and returning from another desktop without moving the
pointer, followed by minimize, maximize, restore and close.

Privacy previously accepted an `ok` response even if the helper exited with an
error. It now requires both successful execution and a successful response for
inventory, review and permission edits. Failed network, audio and folder edits
retain the last confirmed state and offer Refresh. Missing or invalid inventory
arrays leave the page recoverable instead of breaking the list or claiming that
no apps are installed. The native QML regressions reproduce the old false
confirmation and verify the repaired failure/retry paths.

The updated dropdown and Privacy page are installed in the account preview;
219 planned files and resource links match. Dropdown changes are active now;
reopen Settings to load its new page. Checkpoint, memory, Keep awake and wheel
helper fixes are source changes for the next image, not claims that the running
system helpers were replaced. Rollback receipts for this installation are in
`target/0992-audit-installed-files.json`.

Verification for this pass:

- `target/0992-audit-verified.json`: 364 distinct Python checks across 23 modules,
  with no failures or skips. This combines the latest passing result per module;
  the initial host pass skipped the Files accessibility fixture, which then
  passed in the existing desktop-test container.
- `target/0992-spotify-audit.log`: all 84 Spotify JavaScript checks passed.
- `target/0992-title-edge-native/` and `target/0992-applications-audit/`: real
  Task Manager controls, window discovery, other desktops/outputs, sibling-window
  safety, stale identities and Bambu-like main/dialog eligibility. This still
  uses a Bambu identity fixture, not the actual Bambu application.
- `target/0992-audit-installed/`: actual installed preview launchers open Task
  Manager and Settings in a private desktop. Applications Switch to/Close,
  sibling preservation, Startup entries and Privacy/Backups/Printers entry
  points pass. Startup, Privacy and dropdown screenshots were visually inspected.
- `target/0992-script-reuse-before/`, `target/0992-script-reuse-after/` and
  `target/0992-awake-reuse-before.log`: failure reproductions and repaired native
  behavior; the final software-rendered fixture passes in
  `target/0992-resume-final.json` and the Keep awake result is in
  `target/0992-script-helper-regressions.json`.
- `target/0992-permissions-audit-native.log` and
  `target/0992-restore-audit-native.log`: real Flatpak network isolation across an
  app update, folder read-only/write/revoke, and partial app restoration followed
  by persisted retry and launching both restored apps. Installations are disposable.
- The three actual SANE worker checks pass in the combined report: completed
  multipage PDF, short feeder with no partial output, and cancellation cleanup.

These are component and private-session checks. The new signed candidate image,
full installer/update/rollback tour, actual Bambu package, physical scanner and
laptop power/reconnection/display matrix remain unqualified.

## Release consistency

`tools/push-image.sh` uploads ordinary builds to a unique
`candidate-RUN_ID-RUN_ATTEMPT` tag and records their digest. An existing candidate
is never replaced. Numbered beta tags remain immutable staging references;
the beta update channel only moves after the complete prerelease is published.
Reusing a tested beta initially records its digest without advancing any tag.

Both installer jobs now run for weekly rebuilds too. Missing bootc settings,
failed Setup builds, failed Secure Boot recovery and incomplete desktop tours
are blocking failures. Diagnostic screenshots remain available on failure.
Both stable and beta release jobs require nonempty Setup ISO, fallback installer
ISO, USB maker, Linux package and Windows package before publication.
Downloads and checksums are uploaded into a draft first. A failed or incomplete
upload leaves the draft unpublished; a retry may replace only draft assets for
the exact same source commit. Published assets are not overwritten. The helper
uses the documented [release list](https://cli.github.com/manual/gh_release_list),
[release view](https://cli.github.com/manual/gh_release_view) and
[draft publication](https://cli.github.com/manual/gh_release_edit) interfaces.

`tools/release-images.py` preflights both targets and verifies both signatures
before changing either target. Version tags cannot overwrite a different digest.
The complete public release, including downloads, must exist before `latest`
moves. A newer published release prevents an older candidate from taking over.
Stable, beta, weekly and locally qualified publication jobs share a concurrency
group. Reusable image workflows defer publication to their caller, including
when the caller was manually triggered.

The export-based qualified workflow now stages by default. Its explicit
promotion path also requires the complete public release before and after
signature verification. A plain beta promotion no longer moves `latest`.

Registry updates across two repositories are not atomic. A network failure
after the first copy can leave one channel ahead of the other, but both sources
have already passed qualification. Retrying the same final publication operation
repairs the second tag without replacing version tags. This limitation is not
represented as an all-or-nothing transaction.

Before enabling delivery, run a new beta workflow against the exact candidate
source. Retain the staged digests, download checksums, VM screenshots and
`desktop-tour.json`. Exercise second-image failure, installer failure and tour
failure, confirming that neither update channel advances. Then complete a run,
install its pinned digest and verify the updater offers that same release.

## First boot and evidence

The image installs a disabled system Steam startup entry before desktop autostart
generation and removes the base image's skeleton startup entry. This avoids
Steam's first-launch updater taking focus during a new account's first session.
The normal Steam launcher remains available. A personal startup entry has XDG
precedence; Startup apps can still enable it explicitly. Delaying Steam or passing
`-silent` alone does not reliably suppress its first-launch updater.

The VM tour verifies Terminal, application-menu search, Files and Settings by
window identity. Lock/unlock now requires fresh `GetActive` state transitions
from the session's screen-lock service. An old reading, a failed read or a similar
looking screenshot cannot qualify an unlock. The observer remains a read-only,
VM-only firmware-injected diagnostic. Exit 10 means the desktop tour failed or
was incomplete; the install workflow retains its diagnostic artifacts and stops.

Fresh-account checks must include offline/slow app downloads, default Steam
startup off, explicit startup on, the first manual Steam launch, app-menu typing,
Files and Settings keyboard navigation, lock/wake/unlock and a subsequent login.

## Permission controls

`monet_runtime/app_permissions.py` extends the existing reviewed-token and
readback model. Each operation changes only the chosen user override, affecting
all installed copies of the app for this account. Stale reviews, failed writes
and unconfirmed readback do not report success. The page retains confirmed state
until a response arrives and tells the person to restart the app.

Folder selection initially grants read-only access. Existing individual grants
can be made read-only, writable or removed. Symbolic grants such as `home` are
editable only if already in the reviewed configuration. The UI explains that
other grants and file-picker portals can still provide access. It does not
represent removal of one grant as a universal folder block. Sound-server access
is one combined playback/microphone switch.

These distinctions follow Flatpak's
[sandbox permissions](https://docs.flatpak.org/en/latest/sandbox-permissions.html)
and [override semantics](https://docs.flatpak.org/en/latest/flatpak-command-reference.html#flatpak-override).
Portal grants, independent microphone control and native-app sandboxing are not
implemented by these changes.

## Smoothness measurements

Spotify already selects lighter effects on constrained hardware and can reduce
effects after sustained interactive frame pressure. Strong/unknown hardware
starts with full effects and can recover quality after sustained healthy input.
The new `window.MonetPerformance.measure` API adds bounded, opt-in measurement;
it creates no recording timer or observer until explicitly invoked.

From the prepared Spotify client's DevTools, start a recording with a brief delay
to return focus to the app. Use the actual display refresh rate:

```js
setTimeout(async () => {
    window.monetMeasurement = await MonetPerformance.measure("Home scrolling", {
        durationMs: 15000,
        refreshHz: 60
    });
}, 3000);
```

After the run, use DevTools' `copy(JSON.stringify(window.monetMeasurement, null, 2))`
to save the report. Record the source/image digest, laptop CPU/GPU/RAM, driver,
display refresh/scaling, power source/profile and scenario beside it. Repeat Home
scrolling, artist navigation and lyrics interactions with the same content and
cache state. Alternate old/new builds across at least five samples per scenario;
keep raw reports and compare p50/p95/p99, long-frame counts and mode transitions.

The report measures renderer animation-frame intervals, not compositor-presented
frames. Event Timing, when supported, reports discrete events at its 16ms minimum
duration threshold; it does not measure continuous wheel/scroll latency. Missing
input observations are null, not zero. Losing focus, hiding the app or exceeding
the timer deadline marks the run interrupted. Do not mix those runs with complete
ones or infer a laptop performance improvement from the synthetic tests.

Native notch expansion and window switching need a separate presentation/input
trace or high-speed input-to-display recording. Include integrated graphics,
lower-memory hardware and stronger hardware, on AC and battery. Keep refresh
rate, scaling, workload and power profile fixed for each comparison. Prefer
scenario-specific measured reductions in expensive effects over blanket CPU caps.

| Laptop qualification | Evidence to retain |
| --- | --- |
| Sleep/wake, repeated cycles | Wake success, time to usable input, journal and resumed app state |
| Wi-Fi and Bluetooth | Reconnection time, access-point/device identity, playback and input recovery |
| External displays and mixed scaling | Dock/hotplug, lid changes, scale/refresh combinations, window placement and screenshots |
| Battery | Energy decrease over a fixed workload/time, brightness, radios, refresh rate, thermal state and power profile; real discharge rather than time-remaining estimates |
| Accessibility | Keyboard-only traversal, named controls and focus visibility, screen-reader announcements, large text, narrow windows and contrast in each appearance mode |

## App reinstallation from backups

New backups atomically save a format-2 inventory with app ID, name, installation,
origin, branch and architecture. Guided restore validates the inventory separately
from personal files; an invalid, changed or oversized app list does not block file
recovery. Limits are 1 MiB and 500 entries, with duplicates removed and malformed
entries reported. App selection starts empty and the UI presents 20 entries at a
time, with an explicit Show more control.

`monet_runtime/app_restore.py` resolves sources from current local Flatpak
configuration. It displays the selected source URL, branch, architecture and
installation scope before installation. It preserves the saved scope when that
source exists there, otherwise uses another configured copy of the same source.
A format-1 inventory explicitly offers Flathub stable for the current architecture;
it does not claim that this recreates the original source/version. Unknown sources,
unsupported architectures and already-installed IDs are not selectable. No source
URLs, executables, account tokens or permission overrides are imported from backup.

The account-local restore worker serializes app and file jobs. It rechecks each
source before installation, uses Flatpak transactions for apps and required
runtimes, and reuses system runtimes where available. New repository requests are
rejected; dependencies may use existing configured sources. An app's existing
installation is kept even if it appeared after preview or a prior commit lost its
receipt. Progress, individual failures and job identity persist outside Settings.
Cancellation leaves completed apps installed. Retry submits only unfinished apps
and rejects an outdated job identity, including a race with another Settings
process. Changed sources require a new review. Installation has a 30-minute bound
per app and remains cancellable during resolution/download.

The transaction and dependency behavior uses the documented
[libflatpak APIs](https://docs.flatpak.org/en/latest/libflatpak-api-reference.html).
No app availability is claimed by the local preview: the remote may be offline,
filtered, require authentication, or no longer carry that branch. Those cases are
reported per app. Automatic addition of missing sources, source remapping and
restoring login sessions remain outside this flow.

The real Flatpak fixture builds a local repository and uses a disposable account.
One app installs while a second ref is missing. A new process then reads the saved
job, retries only that app after it becomes available, and successfully launches
both apps. Unit/native tests also cover old inventories, malformed entries,
changed sources, cancellation, interruption after commit, stale retries and
keyboard-operated selection. Candidate-image recovery, system-source authorization
and slow/offline remote behavior still need qualification.

## Document scanning and accessibility

`monet_runtime/scan_document.py` adds PDF output and explicit feeder batches of
1–50 pages. The original single-page PNG path remains available. Read scanner
options obtains source values from the device; selecting a source rechecks whether
a separate duplex switch is active. Duplex sources can also be chosen directly.
Unreported options are not invented. Source selection precedes setting resolution,
and the worker rechecks the selected source before acquiring pages. This uses
[SANE's documented scanimage source and batch options](https://sane-project.gitlab.io/website/man/scanimage.1.html).

Users choose the page count, counting both sides for duplex scanning. Pages remain
in the order delivered by the backend. A short feed, jam, invalid PNG, cancellation
or size/time failure publishes no document. The UI explains that the paper must be
reloaded for another attempt. This pass does not implement automatic end-of-feeder
acceptance, partial-document acceptance, flatbed add-page sessions or page
preview/reordering; those remain the next scanning workflow work.

Pages are acquired in a private job directory. Both PNG and PDF paths validate chunk checksums and decode pixel data before
publication. Each page is limited to 256 MiB and 30 million decoded pixels; documents are limited to 2 GiB and acquisition to at
most 30 minutes. Qt writes the PDF one decoded page at a time, retaining physical
page dimensions from the selected resolution and portrait/landscape orientation.
The finished output is flushed and linked atomically into the chosen directory
without replacing existing files. Cancellation stops the scanner process group;
interruption cleanup is restricted to Monet's staging files and private job pages.

Tests exercise an actual detached worker with SANE's test backend: a three-page
PDF, an eleven-page request against a ten-page feeder, and cancellation. The PDF
is parsed and all three pages are rendered with Poppler and inspected. Separate
fixtures verify mixed page orientation, dimensions, color/page order, corrupt
images, fast-output limits, source validation, destination replacement and failed
flushes. Test-container dependencies now explicitly include Poppler utilities.
Physical flatbed/feeder/duplex devices still need paper-size, ordering, unplugging,
empty-tray, jam, repeated-scan and mixed-device qualification.

The restore and scan pages announce job state changes without announcing every
progress update. App selection, retry, source choices and page counts remain
keyboard operable; accessible names/check states and 150% text are checked in the
native QML runtime. A full desktop screen-reader session, large-text review across
all pages and the light/dark contrast matrix remain release qualification work.

## Source verification

Local receipts are under `target/0992-*` (ignored build artifacts): release and
installer regressions, native Settings/accessibility/update regressions, Spotify
Node regressions and the disposable Flatpak sandbox fixture. The native Privacy
page was rendered and inspected. No new signed OS image, full installation tour,
physical battery run or multi-laptop comparison is claimed here.

- Desktop consistency: `0992-desktop-verified.json` merges the latest passing
  receipts for 165 distinct focused checks. `0992-desktop-final.json`
  contains 106 desktop/profile checks; `0992-applications-final.json` reruns the
  35 application checks after the last search/title refinements. `0992-files-final.json`
  contains 13 Files checks, including actual Dolphin navigation; the 46 title-bar
  checks passed in `0992-desktop-consistency.json` before the test-harness fixes.
  `0992-files-navigation/result.json` and `0992-desktop/*.png` retain native
  navigation and UI evidence. The final focused sets have no failures or skips.

- Local-preview follow-up: `0992-local-followup-tests.json` combines 80 distinct
  passing checks: 14 Startup backend, 36 app identity/accounting/action, 23 preview
  installer/rollback and seven test-harness checks. It uses the final receipts
  for each module. `0992-task-manager-wayland-verified/result.json` retains the
  native compositor checks; the installed native sessions are listed above.

- `0992-publication-verified.json`: 79 release, installer-publication, Steam
  startup and VM-tour checks; no failures or skips.
- `0992-integration.json`: 190 Settings, accessibility, restore/scanner, Spotify
  integration and update checks; no failures or skips.
- `0992-final-refinements.json`: 17 startup, lock-evidence and native permission
  UI checks after the final control refinements; no failures or skips.
- `0992-spotify.log`: 84 Node tests, including the measurement collector; all pass.
  The separate live-client DevTools scripts were not qualified in this pass.
- `0992-flatpak.log`: real network isolation, persistence across an app update,
  read-only folder access, writable access and revocation in a disposable user
  installation, preserving unrelated permissions.
- `0992-recovery-verification.json`: 165 recovery, scanning, backup, native Settings
  navigation, accessibility and polling checks; no failures or skips.
- `0992-large-text.json`: focused rerun with actual rendered text enlarged to 150%,
  including accessible names/check states and narrow-window captures. This checks
  control layout, not a physical screen-reader or OS text-size-setting session.
- `0992-scan-validation.json`: 38 checks after the final PNG pixel-decoding fix,
  including the real SANE worker and the original single-page PNG path.
- `0992-app-restore-flatpak.log`: real app installation, partial failure, saved-job
  retry from a new process and launching both restored apps in a disposable account.
- `0992-scan-sane/`: three-page PDF, Poppler renders and real-worker receipt.
  `0992-controls/` contains the inspected native Settings captures.

Workflow YAML parsing, Python compilation, shell syntax and whitespace checks
also pass. These results establish source behavior under the tested fixtures;
the new GitHub workflow and OS installation still require a candidate run.
The version, first-login stamp and release notes now identify 0.9.9-2. Build's
manual `prepare_beta` option runs the release gates and retains the complete
downloads as a draft without advancing either public update channel. The full
desktop run also exposed two fixture issues: nested TMPDIR paths violated the
native launcher's isolation assertion, and Qt's test wait could starve the
Python AppImage worker. Both fixtures are corrected; the launcher checks pass
and five consecutive AppImage modules pass (35 checks, no skips).

Candidate qualification found missing search shortcuts after Files closed.
KRunner's desktop definition lives in KDE's `kglobalaccel` directory, which the
default-key reader had missed. Its default shortcuts are now read correctly and
restored for unchanged Monet-owned bindings. Newer Screenshot defaults also
claim Super+R: Monet keeps its other recording shortcuts while freeing Super+R
for the Command Bar. Custom search and recording bindings remain unchanged.
The walkthrough now exercises Super+R and verifies the active application before
typing or capturing Settings. An incomplete walkthrough still blocks the draft.

The signed `0.9.9-2-beta.2` AMD/Intel candidate completed an upgrade from the public
`0.9.9-1-beta.2`, a second boot, and a rollback through Settings in an isolated
Secure Boot VM with SELinux enforcing. Downloads navigation, editable Startup
entries and icons, Task Manager controls, real Flatpak permission changes and app
restore/retry were checked on the installed image. Bambu Studio's official
2.9.2.62 AppImage opened and sliced a local cube; its main window did not receive
duplicate Monet controls, its dialogs retained controls, and Task Manager found
and restored its minimized window. Bambu's own restore-from-maximized button did
not restore the window; Alt+F3's Maximize toggle did. The same limitation occurred
without Monet's title script and with Breeze, so it remains a documented app
compatibility limitation. These candidate results do not replace the required
fresh-install walkthrough or physical hardware qualification.

The `0.9.9-2-beta.3` candidate passed the complete fresh-install walkthrough,
including Terminal, the app menu, Files, Settings, locking and unlocking. Testing
the real Bambu app then exposed an intermittent Task Manager click loss: a live
window-state refresh recreated the supplemental app rows between mouse press and
release. Those rows now retain their window identity and update in place. Native
tests cover a window/resource refresh during a mouse click and keyboard focus
across a title change; repeated minimize-and-switch checks with the actual Bambu
app pass with the correction. The final candidate must include this correction
and repeat the release gates before publication.

### Notch dismissal correction — 6 December

The expanded notch now closes when its clock, heading or blank outer frame is
clicked. The frame targets exclude page content and are disabled during layout
editing. Explicit dismissal also survives the pointer transfer from the closing
popup to the compact panel, preventing hover from immediately reopening it.

Native Wayland checks reproduce the previous clock failure and cover dismissal
at 100% and 150% scaling, including hover opening, a pinned notch, and working
media, navigation and timer controls. Preview lifecycle, gestures and popup
regressions also pass. The account-local correction preserves the existing notch
preferences and removes adjacent compiled QML before Plasma is reloaded.

This correction follows the qualified beta.4 draft and must be included in the
next candidate build before publishing the updated source.

### Preserve the screen around the notch — 6 December

Maximized applications must continue to fill the screen to the left and right
of the compact notch, with no wallpaper strip below it. The window-placement
preview that lowered whole windows has been withdrawn; it did not satisfy that
requirement. Its account-local scripts were removed and affected maximized
windows restored to their full height without changing their maximize state or
the user's notch settings. The dismissal correction above is retained.

The real-panel tests now enable Monet Work, Monet Snap and Monet Titles together
and assert both the compositor work area and the maximized app frame fill the
screen. They check before and after notch metadata and popup changes, including
the user's 190% display scale. App-drawn controls covered by the compact notch
remain an open issue; do not describe the withdrawn placement approach as a fix
or reintroduce a full-width inset to address it.

### Place Monet's window controls beside the notch — 6 December

Monet Titles now keeps its dropdown controls in the exposed parts of a window's
top edge. It uses the right side when there is room, moves the buttons to the
left when needed, and shares them across both sides on narrower windows. The
order remains minimize, maximize/restore, close through window and notch size
changes. Both the painted title surfaces and their input regions leave the
notch clear; the application frame and compositor work area stay unchanged.

If the visible space cannot fit three usable buttons, an ellipsis opens KWin's
window menu. A completely covered title exposes that menu beside the notch,
reachable from the application's edge just below it. There is no extra title
row underneath the notch and no reserved wallpaper strip.

Tests cover the layout transitions and real pointer clicks at 100% and 190%
scaling with the actual Plasma notch, including maximize/restore, minimize,
close, the small-window menu and its pointer route. The existing compact
controls, dismissal and full-height window checks also pass at 100%, 150% and
190%. Wayland/XWayland drag checks and the actual Task Manager's dropdown and
script-reload checks pass. Screenshots of the left, right, split and menu
layouts are retained with the native test evidence.

This changes Monet's dropdown title bars. Third-party applications that draw
their own headers still own that layout: clipping their pixels would conceal
controls, not rearrange them. The existing exclusion for Bambu Studio's main
window is preserved. These changes and the dismissal correction still require
a replacement candidate build and release qualification before publication.

### Zen header layout and temporary notch hiding — 6 December

Zen's original header controls now fit into the visible portions of the top row.
The address field can become narrower and window buttons move beside the notch;
web content, window frames, and the compositor work area retain their full height.
The layout follows each actual Wayland window, including two windows belonging to
one browser process. It restores Zen's normal styles when the window moves away,
enters fullscreen, or loses the geometry service. The helper reconnects after a
restart. Layout updates settle when idle rather than running continuously.

The notch's context menu also offers **Hide notch for 15 seconds**. The default
keyboard shortcut is **Super+Shift+N**; pressing it again restores the notch early.
The binding is editable in Notch & Tools and shortcut settings. Hiding collapses
an open notch and unmaps its native input surface, so applications underneath
receive clicks. It restores automatically, does not reserve a strip, and is
available for a standalone top-edge notch rather than a shared panel.

The Zen integration is a fixed local browser-chrome AutoConfig installed through
Zen Flatpak's `systemconfig` extension. Only AutoConfig's chrome sandbox is disabled
for this trusted local module; web-content isolation and add-on verification are
unchanged. No profile scripts or remote code are evaluated. A same-user Unix socket
exposes geometry through the narrowly scoped `xdg-run/monet-notch:ro` permission.
The helper authenticates the compositor publishing geometry and resolves the
browser's Wayland surface with kernel peer credentials. It does not publish window
titles, pages, or other applications' geometry. Existing administrator extension
installations and Flatpak overrides are preserved; an incompatible administrator
configuration keeps the temporary-hide fallback available.

Qualification used the actual installed Zen 1.25b Flatpak in disposable profiles
with real KWin, Plasma, and pointer input at 100% and 190% scaling. Both runs pass
15 checks, including original address-field input, minimize/maximize/restore/close,
left/right overlap, independent windows, toolbar modes, fullscreen, service loss
and reconnection, and unchanged full-height geometry. The real-panel fixture also
passes Super+Shift+N registration and physical-key dispatch, clicks through the
hidden panel, early restoration, and the full 15-second timeout. The 46 component,
protocol, permission-preservation, installer-preview, and shortcut checks pass
without skips. Screenshots were inspected at both scales.

This qualification covers the supported Zen Flatpak on Wayland, with its normal
single- and separate-toolbar layouts. XWayland, custom browser chrome, unusually
narrow windows with insufficient exposed room, and other apps use temporary hide;
there is no claim of general third-party UI reflow. The account preview is
reversible and does not edit browser profiles. Zen loads its integration on the
next normal browser restart. These source changes still need a replacement image
build and release qualification before beta publication.

#### Compact-mode correction

The first qualification missed Zen's default auto-hidden window controls. With
compact mode, a left-half window and 190% scaling, the hover bar appeared but its
minimize, maximize and close controls stayed behind the notch. The original
integration watched other toolbar containers; it did not observe the hover
attributes or the wrapper that expands from almost zero height.

The integration now follows those reveal and hide transitions, measures the
expanded wrapper, and reruns layout when sidebar translations finish. It ignores
controls in fully transparent ancestors and restores the original styles when
the bar hides. No browser preference, page margin, window frame or work area is
changed. There is still no periodic layout loop while idle.

`tests/fixtures/zen-notch-wayland.py --compact` reproduces the reported geometry
with the installed Zen Flatpak, Monet's browser stylesheet, a private desktop and
real pointer input. At 100% and 190%, it checks repeated reveal/hide cycles,
native hit testing and minimize/maximize/restore/close clicks, growing and shrinking
media titles, both screen halves, moving away, and a right-side compact sidebar.
It also verifies that page content stays at its original full-height position.
The standard toolbar fixture continues to cover address input, fullscreen,
independent browser windows and helper reconnection. These browser fixtures use
disposable profiles; the personal browser session is never attached to a debugger.

The expanded address field is checked separately: Firefox's top-layer popup does
not inherit its toolbar container's translation. When it intersects the notch,
the original input and suggestions use the container's exposed slot. Actual
pointer and keyboard input, both scales, and idle layout settling are verified.

Installed-image qualification also exposed a first-launch race: Flatpak omits
the notch directory from Zen's sandbox if the geometry service has not created
it yet. A user tmpfiles rule now creates that private directory before apps
start. The service remains on demand, and its restarts preserve the directory
already mounted by the browser. The real-browser fixtures deliberately start
Zen before the service, in addition to checking reconnects and native controls.

#### Hover reliability follow-up after beta 6

With zero page padding, Zen's hidden single-toolbar controls had a reveal area
only 0.1 CSS pixels high. The previous pointer tests always aimed at exactly
the top edge, missing the failure when the pointer stopped slightly below it.
The integration now gives Zen's existing hover handler a transparent six-pixel
target over the page. It stays present through the opening animation so the
pointer cannot fall out before the toolbar expands. No space is reserved and
the page and window keep their full height. Fullscreen, customization and an
explicit preference to remove window controls exclude this target.

The real-browser compact fixture now enters at different horizontal positions
and at zero, two and four pixels below the top, then checks that the toolbar
settles and the page does not move. A point below the narrow target must leave
the toolbar hidden. Both 100% and 190% runs pass these checks alongside the
existing native buttons, notch resizing, left/right placement and sidebar tests.
The `--compact --hover-lifecycle` mode additionally covers repeated focus and
minimize/restore cycles, fullscreen and preference exclusions, and button hit
testing along the top edge. The focused component suite also exercises the
preview installer's full command path, including runtime-directory preparation;
this caught and corrected a missing import after the files had been installed.
This follow-up was newer than beta.6 when first tested locally. It is included
in the subsequently qualified and published beta.8.

#### Publishing the qualified draft

The existing **Publish qualified images** workflow can publish a prepared beta
without rebuilding its images. Dispatch it at the candidate commit with the
successful Build run ID and the SHA-256 of `qualification.json` attached to the
draft. The receipt must report completed qualification for that exact commit,
run, beta tag and both image digests, with no pending checks.

The publisher checks the completed preparation run, all download hashes, the
reserved tag, the pinned receipt, and both image signatures before opening the
prerelease. It checks again after signature verification, then advances only the
beta channels. A retry can finish channel publication without replacing public
downloads. Stable updates are unaffected.

#### Native settings qualification follow-up

The native desktop gate caught an obsolete shortcut-list expectation after the
temporary-hide action was added, and an intermittent invalid Qt popup wrapper
while opening Cleaning settings. The shortcut check now verifies the complete
action identities, including temporary hide. Settings grouping transfers each
existing widget layout item into its card, with explicit widget reparenting,
instead of creating another item for the same control and abandoning the old one.
The grouped-page, shortcut and settings-navigation suites pass 42 checks without
skips. A separate 500-cycle Cleaning-page creation/disposal stress check retains
valid native popup views. The replacement candidate still goes through the full
native gate before image creation.

A subsequent build stopped when wallet development dependencies updated GnuTLS
after the native runtime had been captured. The shared desktop test runtime now
refreshes before native compilation, and the OS runtime refresh includes the ELF
dependency closure of both wallet prompt owners. The existing before/after ABI
checks remain enforced; development headers cannot silently replace the runtime
used by the tests or the shipped image.

#### Own-window controls, Downloads and import dialogs after beta 6

Settings and the shared Monet window frame now move their title buttons beside
the notch when those buttons overlap it. The native Notch & Tools window follows
the same geometry. Titles use an exposed part of the header; the window and app
content keep their full height, without a reserved strip. Geometry identifies
each Wayland surface separately, including multiple windows from one process.
Clients clear stale geometry when hidden or disconnected and reconnect with
bounded backoff. An unavailable optional geometry module does not prevent an app
from opening.

Downloads now defaults to modification date, newest first, even when Files uses
one shared view for other folders. Its subsequent explicit sort choices are kept
separately, without writing view metadata into personal Downloads. Other folders
retain their existing shared sort preferences.

The Open/Import dialog's Size and Date columns could truncate their values even
in a wide window: the theme's size calculation discarded margins that the native
KIO painter subsequently subtracted. The matching KIO delegate now includes those
margins in its metadata size hints. File dialogs also default to inline previews
with recognizable thumbnail sizes, while retaining explicit preview and zoom
preferences. These defaults apply to KDE file dialogs, including the KDE portal;
applications with their own file chooser retain that chooser's behavior.

Qualification used actual KWin/Plasma, the native Settings view and pointer input
at 100% and 190% scaling. Checks cover left-half and wider windows, changing notch
width, full-height maximization, native button actions, fullscreen, service
reconnection and independent surfaces in one process. The installed Zen compact
and hover-lifecycle regression also passes. Native Files tests check actual item
order, a custom XDG Downloads location, isolated preferences and saved sort choices.
Native picker tests reproduce the original clipping before the patch and verify
the actual painted text and image-thumbnail pixels afterward, including dark
mode, large text, Swedish locale formatting and 190% scaling. The focused frame
suite passes 32 checks without skips; the 53-check settings/navigation/preview
suite has one expected skip for the unavailable host Files accessibility runtime.

The reversible account preview was tested through actual Settings, Store, Games
and portal launches, runtime-library validation and rollback before installation.
Its native replacements are scoped to guarded launchers, not a global login
library override. The idle KDE portal was reloaded and its patched library
verified; existing personal app windows were preserved. Other affected apps load
their changes at their next normal process start. This follow-up was subsequently
included in the qualified and published beta.8.

#### Custom app controls behind the notch

Discord exposed a separate gap: the dropdown-title policy excludes apps that
draw their own controls, so those apps had no reachable replacement when a
title-button corner fell behind the notch. The compositor now offers a compact
group of window actions beside the notch when the pointer reaches an exposed
top edge of such a window. This uses native minimize, maximize and close actions;
it does not modify Discord or require an app-specific plugin. Normal controls
remain unduplicated when neither corner is obstructed. Zen and the adapted Monet
frames retain their original integration. Window and work-area geometry do not
change, and fullscreen windows, menus and desktop surfaces remain excluded.

This is a fallback for window actions, not general rearrangement of arbitrary
app content. For a field or toolbar button beneath the notch, Super+Shift+N still
hides the notch temporarily. Geometry changes, including a growing media title,
recheck the fallback without requiring another pointer movement.

The reusable `csd-notch-wayland.py` fixture reproduces the old failure in the
installed Discord Flatpak and an ordinary GTK header window, using disposable
profiles and a private desktop. Qualification checks actual pointer actions,
both screen halves, full-height maximization, fullscreen exclusion and no
duplicate controls away from the notch at 100% and 190% scaling. Discord's test
profile is signed out; it does not exercise messaging or the personal account.
The native Task Manager hover/reload regression and the focused title/temporary
hide suites also run against this shared change. This follow-up was not in beta.6;
it was subsequently included and checked in the published beta.8 image.

The first image preparation for these follow-ups stopped at the file-dialog
build: its hand-maintained dependency list omitted required I18n headers.
The builder now obtains the full dependency set from the verified, matching
Fedora source spec and checks that installing it leaves the captured runtime
unchanged. A failed preparation does not advance either public beta channel.

# 0.9.9-2 stable readiness

## Refreshed full release — 9 December 2026

The existing 0.9.9-2 release now includes complete Spotify credits, remembered
shuffle and the registry-address migration fix. The refreshed source is
`c0b2102f5f0e11615a343636b0224c813c05e755`.
Both signed images and all five downloads were verified;
the desktop suite, fresh installer walkthrough, same-version VM upgrade and
rollback, and the original installed updater's normal-channel update passed.
See the [refresh qualification record](RELEASE-0.9.9-2.md#refreshed-full-release--9-december-2026)
for the exact digests, evidence and limits.

This publication retains Monet's preview compatibility scope. It does not close
the physical-hardware or Windows-roundtrip qualification gaps listed below.
The following records describe the earlier images and their test coverage.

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

## Earlier beta.11 readiness record

Updated 7 December 2026. **Beta.11 passed the documented software and VM checks;
hardware compatibility sign-off remained open.** Accessibility testing found and fixed Settings
switch states, Startup focus and app-menu Escape handling. All three fixes passed
on the installed beta.11 image, with actual keyboard input and Orca. Physical
hardware qualification and a current successful Windows roundtrip remain open.
At that point beta.11 was published for that testing, while both stable channels
and the latest stable release remained unchanged at 0.9.9-1.

The later [artwork and memory-explanation fixes](RELEASE-0.9.9-2.md#artwork-and-memory-explanations)
and [Spotify Home rendering changes](RELEASE-0.9.9-2.md#spotify-home-rendering)
initially had local preview coverage only. They are now included in the new
qualification and published images recorded above. Home still has measurable
frame-time spikes; the newer evidence does not imply zero stutter.

## Earlier beta.11 candidate

[Build 47736338337](https://github.com/JonathanWenell/Monet/actions/runs/47736338337)
completed successfully for source `d2979aeb85db0d4be1e33693fdf62352395b180b`.
Its preparation manifest originally recorded **beta.11, unpublished**, with these independently
verified signed images:

| Variant | Image digest |
| --- | --- |
| AMD/Intel | `sha256:b4faa6056c716e5a62ea1c80a36fe98a9abbd3460221a9a7a31d4d43237d1a9c` |
| NVIDIA | `sha256:0e7e71c01e960a882e896df50bdda57222830d846fe8d93b24ec6b8db9b2400a` |

The desktop suite completed 3,353 checks with 19 expected environment/opt-in skips
and no failed modules. Nine isolated device-service checks, Linux and Windows
builds, both image builds, both installer builds and the fresh Setup walkthrough
passed.
The full Electron dependency audit reported zero vulnerabilities. The walkthrough
verified Terminal, the app menu, Files, Settings and lock/unlock; the completion,
Files, Settings, lock and unlocked-desktop screenshots were reviewed. Five real
registry-transfer publication tests also passed. Skipped desktop cases are not
counted as executed checks; installed and separate integration coverage is
described below and in the beta.9 report.

The installed final AMD/Intel image verified 77 source files and native source/ABI
seals, without account-local preview overrides. Six UI regressions, twelve recovery
checks and five native update-retry checks passed with zero skips. The recovery
checks include a real terminated worker and a full private destination filesystem;
existing and completed files survived, staging files were cleaned up and retry
did not duplicate completed work.

The retry checks used the installed service template and helper with real isolated
user-systemd services. They covered recovery after a temporary failure, stopping
after three failures, cancelling retries on metered networks or when automatic
updates are disabled, and correct success/failure/skip events. They did not invoke
the privileged updater. The service comparison accounts for the documented
install-time path substitutions; the initial observer failure is retained.

Both graphics variants have build and signature coverage. Installed desktop and
rollback results here cover the AMD/Intel image in KVM, not physical GPU behavior.

[Publication 47770723932](https://github.com/JonathanWenell/Monet/actions/runs/47770723932)
subsequently published these exact images as beta.11 for hardware testing. All
seven release assets were downloaded anonymously and fully hashed, both beta
channels matched the qualified digests, and both stable channels and the stable
release/downloads were unchanged. A new disposable overlay of 0.9.9-1 confirmed
that the actual installed updater offers beta.11; its check-only command staged
nothing and left the deployments unchanged.

## Direct upgrade from the published stable release

A disposable rootless KVM guest started from the actual signed 0.9.9-1 AMD/Intel
image, with its normal `latest` update source. Its image digest was
`sha256:a2cbc0748d5c01984c3bd56eb032357779a41438d67f59182286bb8d993b0170`.
The installed 0.9.9-1 updater installed the published beta.9 through
`monet helper update --beta 0.9.9-2-beta.9`. This tests direct stable-user migration
to the candidate; it does not claim that an unpublished stable update was offered.

The exact candidate was source `d52fb5c18591361f29e798ea7df12e130cae0b14`, digest
`sha256:13024978fb55d9ab515f1ece708be65b7ded361bd880b8f205a67c075faa1fa5`.
Both candidate boots passed with Secure Boot enabled, SELinux enforcing and no
failed system units. Sixty-one installed source files matched the qualified image,
without account-local preview overrides. Native source/ABI seals were checked in
the separate beta.9 image qualification and again on the final candidate.

Checks preserved personal files and ownership, selected preferences, saved
layouts, restored files, user and system Flatpak restrictions, unrelated
permissions, and printer/VPN fixtures. New stable-migration fixtures also verified:

- Repair of the built-in Downloads bookmark while keeping a custom Desktop link.
- Migration of Monet's old search shortcut while preserving a custom shortcut.
- Preservation of a disabled personal Startup entry, its icon and executable.
- Preservation of Unicode filenames and separate Downloads/Desktop sentinels.

Rollback used the installed Settings helper and its observed authorization dialog.
It cleared a pending deployment, selected the retained stable image, and remained
idempotent when requested twice. Automatic and manual updates were rejected while
rollback awaited restart; Settings showed the same pending state. The guest then
booted the exact 0.9.9-1 digest with Secure Boot, SELinux and preservation checks
still passing. Test previews and test preference changes were removed before the
second candidate boot and rollback. The user's host installation was untouched.

The final beta.11 was then qualified separately from the same published 0.9.9-1
image. The old updater correctly refused the unpublished beta.11 offer, without
staging a deployment. The test guest installed the draft using `bootc switch
--enforce-container-sigpolicy`; the production trust policy was retained. This
proves signed draft migration, not delivery through the public stable updater.
The earlier published-beta.9 roundtrip is the native updater evidence.

Beta.11 passed two boots and the same protected, authenticated Settings rollback
to the exact 0.9.9-1 digest. Pending-deployment cleanup, repeated rollback and
queued-update protection passed. Per-boot preservation and migration assertions
passed with Secure Boot enabled, SELinux enforcing and no failed system units.
The disposable guest was shut down after the final checks.

## Accessibility findings and source fixes

Actual Orca and physical keyboard input exposed two issues in beta.9:

- Settings announced several switches as buttons without their current state,
  plus an unnamed visual checkbox. The named row now owns the checkbox state and
  action; its visual switch is excluded from the accessibility tree. Previously
  missing state bindings were added across the affected Settings pages.
- Saving a Startup change recreated and reordered rows, losing keyboard focus.
  Focus now follows the saved app's identity. A delayed save respects focus that
  the user has moved to search.

The source fixes first passed isolated QML previews, then passed again on the
installed beta.11 without source previews. Orca announced checked/unchecked
transitions and the updated Startup action after repeated enable/disable
reordering. The real screen-reader setting started and stopped Orca. Files
announced Downloads, filenames and metadata; keyboard location entry and inline
rename/cancel passed. The desktop app menu announced its search field and an
application reached with an arrow key.

Settings was visually checked at its minimum 760-logical-pixel width with the
actual system font changed from 12 to 24 points, in Mist and Smoke. Focused controls
remained visible and descriptions wrapped. Some sidebar labels elide visually at
this size; Orca exposes their complete names. Physical Tab navigation reached all
three accessibility controls, including those below the initial viewport. These
are focused accessibility checks, not a whole-desktop, comprehensive contrast or
third-party-app certification. Braille and additional assistive-technology/device
combinations remain unqualified. Test preferences were restored before reboot.

The final relevant native module results cover 148 checks with no skips or
failures, including Settings navigation, feedback, accessible actions, Startup
reordering and delayed replies, doubled-font lists, and rendered notch-settings
contrast checks.
Earlier test-harness and intermediate implementation failures are retained beside
their passing reruns. The fixes are not retroactively attributed to beta.9.

The subsequent installed draft beta.10 checks verified 76 changed files, native
library seals and picker rendering, six UI regressions and twelve recovery checks.
Real Orca start/stop, switch announcements and Startup focus passed without source
previews. The same keyboard walkthrough exposed an additional app-menu defect:
Escape from an app list was treated as the U+001B search character. Control
characters now remain available to navigation. A native regression reproduced
the failure in pinned apps, recent files and All apps; all 48 menu-navigation and
search checks pass with the fix. On the final installed beta.11, one Escape closed
the pinned list, Escape from All apps returned to the pinned view and a second
Escape closed it, and ordinary typing still searched with Escape clearing the
query first. Compositor window disappearance confirmed dismissal; cached
accessibility-tree visibility was not used as the close oracle. Beta.10 is
superseded by beta.11 and is not the final candidate.

The upgraded test profile retained an explicit personal Steam autostart entry.
That login window and Task Manager's restored Applications page interrupted an
initial Startup observation. The test closed the observed Steam window and opened
Startup before repeating the same checks successfully. The personal startup entry
remained byte-for-byte unchanged; the separate fresh-install walkthrough passed.

## Actual applications and file dialogs

The final image's native Files and import-picker tests passed Downloads date
sorting without changing other folders, painted size/date metadata and image
thumbnails. Keyboard navigation and rename cancellation also passed with Orca.

Actual Bambu Studio 2.9.2.62, using the official Ubuntu 24 AppImage, passed its own
maximize, minimize and close controls. The maximized window remained full height
without an empty top band or duplicate Monet header. Task Manager displayed the
minimized window with its icon, restored the same window on three successive
Switch to actions, and removed it after close. The AppImage SHA-256 was
`01a9d25179df6495ecb3d402628232b31a10cff1f8991f052988383adf680eea`.

This final smoke test covers window controls and Task Manager. The earlier beta.9
qualification separately covered model import and slicing, Zen, Discord, Flatpak
permissions/app-restore integration and the Electron SDK. Bambu's own Restore
issue, reproduced with stock Breeze, remains an application limitation. Its
network plugin, account/printer connections and Flatpak packaging were not
qualified here.

## Publication interruption and retry

All 67 existing release regression tests passed. A new fixture also passed five
scenarios using real Skopeo transfers to a private loopback HTTP registry. It
rejects rolling publication without a complete release, stages version tags first,
injects a failure on the second rolling tag, repairs only that tag on retry, and
does not rewrite completed tags when repeated. CI now runs this fixture and retains
its receipt. Its tiny unsigned fixtures test transport and retry behavior;
production signatures are qualified separately. No public image tags are changed
by the fixture.

## Open compatibility checks and publication status

| Gate | State |
| --- | --- |
| Image containing all three accessibility fixes | Passed on the current installed release; earlier beta.11 results remain recorded above |
| Actual Windows roundtrip | Missing-loader recovery and cancellation passed on beta.11 in KVM; a successful Windows boot, Bridge launch and return remain unverified on the current release |
| Physical AMD/Intel and NVIDIA systems | Not qualified by the KVM guest |
| Sleep/wake and Wi-Fi/Bluetooth reconnection | Requires actual laptop/radio hardware |
| External displays, docks and mixed scaling | Requires the physical display combinations |
| Battery drain and performance traces | Requires measured hardware workloads, on AC and battery |
| Scanner feeders and duplex | Software/device-service tests exist; physical scanner compatibility remains open |
| Broader assistive technology and third-party apps | Focused Orca flows passed; coverage is not comprehensive |
| Regular release publication | Passed for the exact newly qualified images, all public downloads and both normal channels; the actual stable updater offered and installed 0.9.9-2. Hardware compatibility gaps remain open. |

The automatic beta-to-stable path compares the complete Git tree. Documentation
commits can therefore prevent reuse of an earlier candidate. Do not silently
substitute a rebuild: either qualify that build or use the verified-digest
publication path with a matching release manifest.

## Local Windows-switching checks — 7 December 2026

A fresh rootless KVM overlay on the development PC booted the exact published
beta.11 AMD/Intel digest above. Secure Boot remained enabled, SELinux enforcing,
and there were no failed system units. Only file-backed guest storage and a copy
of OVMF variables were writable; the qualified backing disk was mounted read-only.
The host was not rebooted and its boot-variable hashes were checked before/after.

The installed helper rejected eight cases without changing guest firmware or
creating a pending trip: an unguarded request, invalid checkpoint, invalid game,
invalid task, absent Windows, absent desktop-account identity, EOF while waiting
for apps to save, and explicit refusal at that handshake.

A deliberately missing Windows loader then exercised real UEFI `BootNext`
failure. The installed switch helper armed the request in a private fixture state
directory; only the guest restarted. Firmware returned to Monet. Invoking the
installed recovery helper against that same private state cleared the request and
pending trip, recorded the correct departure/return checkpoint, and rejected the
failed entry on retry. A sentinel file survived, the fixture entry was removed,
and the tested guest boot variables matched their original bytes. This checks
firmware fallback and recovery logic; it does not execute Windows or Monet Bridge,
or establish automatic session restoration from a real Windows trip.

The focused trip-lifetime, app-resume, Windows partition/retry and WinPE-handoff
suite passed 82 checks; one PowerShell check was skipped because that runtime was
unavailable. The initial direct sandbox run failed on socket/private-session
restrictions and an unisolated state path; the rerun used the project's disposable
home and private D-Bus runner and had zero failed modules. Both logs are retained.

No reusable Windows guest or installation media was found. The host had about
9 GiB free, insufficient for a fresh Windows guest plus installation media and a
safe reserve. Removing six reproducible old OCI exports did not reclaim physical
free space; their retained image IDs and recreation commands were recorded. No
snapshots, qualified backing disks or local container images were removed. The
historical successful 0.9.7 Windows trip is not a beta.11 result. A successful
Monet → Windows → Monet trip with the current Bridge remains an open compatibility
qualification item, disclosed in the regular preview release.

## Earlier beta.11 evidence and publication state

Local evidence is retained in separate directories:

- `target/stable0992/`: direct installed-updater 0.9.9-1 → published beta.9 →
  0.9.9-1, per-boot preservation/migration receipts, initial accessibility findings,
  screenshots, Orca logs and publication-fixture results.
- `target/stable0992-candidate/`: superseded beta.10 build and installed results,
  including the actual Escape failure that required the final fix.
- `target/stable0992-final/`: exact-source CI artifacts and download receipts,
  signed image verification, installed beta.11 checks and roundtrip, screenshots,
  Orca logs, installer visual review and prepublication channel/security checks.
- `target/beta0992-beta11/`: publication preflight, draft-metadata correction,
  public download hashes, before/after channels, installed stable updater offer
  check and the separate beta-only `qualification.json`.
- `target/beta0992-beta11-switching/`: local guest cancellation and missing-loader
  firmware recovery, focused tests and skips, storage limitation, and host
  preservation evidence. No successful Windows boot is claimed.

The beta.11 `target/stable0992-final/readiness.json` records completed software
checks while explicitly leaving stable sign-off false. Its SHA-256 is
`2db3024e9c351903a3a35bfc13807bd1abe1b47b75db700b678fb05b6da138b0`.
It binds the source, image digests, build and individual evidence hashes.

The prepublication public-state check found zero open dependency alerts and
unchanged channels. The later beta-only publication uses a separate
`qualification.json`, SHA-256
`2856ef81f8307f784fabf71bfc8136bb41c1f0658f8dec20789582411f50420c`.
Its readiness applies to beta testing; stable sign-off remains false and the
hardware gaps are retained. Earlier qualification receipts remain byte-for-byte
unchanged. The publication and historical actual-app scopes are documented in
[the release report](RELEASE-0.9.9-2.md).

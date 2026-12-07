# 0.9.9-2 stable readiness

Updated 7 December 2026. **Stable is not signed off yet.** The direct upgrade and
rollback checks passed. Accessibility testing found defects in switch states,
Startup focus and app-menu Escape handling. The first two fixes passed installed
checks in draft beta.10; the additional menu fix requires a final candidate.
Physical hardware qualification remains open. Stable channels have not been
advanced by this work.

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
failed system units. Sixty-one installed source files and native source/ABI seals
matched the qualified image, without account-local preview overrides.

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

## Accessibility findings and source fixes

Actual Orca and physical keyboard input exposed two issues in beta.9:

- Settings announced several switches as buttons without their current state,
  plus an unnamed visual checkbox. The named row now owns the checkbox state and
  action; its visual switch is excluded from the accessibility tree. Previously
  missing state bindings were added across the affected Settings pages.
- Saving a Startup change recreated and reordered rows, losing keyboard focus.
  Focus now follows the saved app's identity. A delayed save respects focus that
  the user has moved to search.

The source fixes were tested using installed helpers and executables with isolated
QML previews. Orca announced checked/unchecked transitions and the updated Startup
action after repeated enable/disable reordering. The real screen-reader setting
started and stopped Orca. Files announced Downloads, filenames and metadata;
keyboard location entry and inline rename/cancel passed. The desktop app menu
announced its search field and a pinned application reached with an arrow key.

Settings was visually checked at its minimum 760-logical-pixel width with the
actual system font changed from 12 to 24 points, in Mist and Smoke. Focused controls
remained visible and descriptions wrapped. Some sidebar labels elide visually at
this size; Orca exposes their complete names. These are focused accessibility
checks, not a whole-desktop or third-party-app certification. Braille and additional
assistive-technology/device combinations remain unqualified.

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
search checks pass with the fix. Final installed qualification of this additional
change remains required.

## Publication interruption and retry

All 67 existing release regression tests passed. A new fixture also passed five
scenarios using real Skopeo transfers to a private loopback HTTP registry. It
rejects rolling publication without a complete release, stages version tags first,
injects a failure on the second rolling tag, repairs only that tag on retry, and
does not rewrite completed tags when repeated. CI now runs this fixture and retains
its receipt. Its tiny unsigned fixtures test transport and retry behavior;
production signatures are qualified separately. No public image tags are changed
by the fixture.

## Remaining release gates

| Gate | State |
| --- | --- |
| New image containing the accessibility fixes | Must be built and qualified; beta.9's image does not contain them |
| Physical AMD/Intel and NVIDIA systems | Not qualified by the KVM guest |
| Sleep/wake and Wi-Fi/Bluetooth reconnection | Requires actual laptop/radio hardware |
| External displays, docks and mixed scaling | Requires the physical display combinations |
| Battery drain and performance traces | Requires measured hardware workloads, on AC and battery |
| Scanner feeders and duplex | Software/device-service tests exist; physical scanner compatibility remains open |
| Broader assistive technology and third-party apps | Focused Orca flows passed; coverage is not comprehensive |
| Stable promotion | Promote the exact newly qualified images, verify complete public downloads and both stable channels, then check the stable update offer |

The automatic beta-to-stable path compares the complete Git tree. Documentation
commits can therefore prevent reuse of an earlier candidate. Do not silently
substitute a rebuild: either qualify that build or use the verified-digest
publication path with a matching release manifest.

Local evidence is under `target/stable0992/`: `upgrade/vm/roundtrip.json`, per-boot
migration/preservation receipts, `accessibility-result.json`, screenshots and Orca
logs, native test receipts, and `publication-registry.json`. Published beta
qualification receipts remain byte-for-byte unchanged. The earlier fresh-install,
Zen, Discord and Bambu scopes remain documented in [the release report](RELEASE-0.9.9-2.md).

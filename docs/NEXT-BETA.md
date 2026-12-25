# Monet 0.9.9-5 beta development

This beta builds on the [0.9.9-4 beta 5 build](https://github.com/JonathanWenell/Monet/actions/runs/51220259094).
When the [beta downloads](https://github.com/JonathanWenell/Monet/releases) are available,
open **Settings → Updates**, enable **Show beta versions** and choose **Install beta**.

## Getting to Windows from Games

**Install Windows…** opens the setup page even on a Monet-only install.
Without an installer reservation, the drive check can offer a suitable
unallocated extent at the end of the Monet disk. Preparation requires the
updated OS helper, administrator approval and matching drive and partition
identities. Existing partitions are never resized. When a possible Windows
volume is present, **Find Windows…** offers the existing boot repair and
restart flow with confirmation.

Games finds **ROB RUN** by name before it is in the user's Steam library.
The store and download actions stay in Monet. **Restart & Install** passes
the game ID to Windows Steam through Monet Bridge. Shared-library guidance
explains how to reuse an existing download.

Testing covers the Settings and Games flows with simulated system actions
and a real GPT append on a disposable sparse file. A physical Windows
installation, restart and ROB RUN session still need verification.

## Downloads and protected games

The desktop file handler now opens a separate review for each Windows
download without waiting for the Store catalog. The selected file's identity
is rechecked before launching the program and again inside its service.
Missing Quick Settings no longer means automatic execution. Proton uses
UMU's standalone ID for both programs and the uninstaller. Successful
launches permit reuse of the installed runtime for 24 hours. Reuse does
not extend that period.

**More options…** and **Open in Windows…** now check the shared drive in
the same file's review. Back and Close cancel the check. **Windows settings**
opens the setup page without passing it the download. When Windows is ready,
**Restart in Windows** checks the file and drive again. Concurrent transfers
reserve separate names, including for long filenames and nested folders that
would otherwise share a Windows Bridge identifier. A changed download or an
ambiguous existing identifier stops the handoff. Tests used temporary files
and simulated Windows restarts. A real Windows handoff still needs testing.

The installed desktop entries were exercised on this laptop in a private
session with inert files. The double-click route offered **Run in Monet**.
The Files context menu offered **Windows settings** when the shared drive
was unavailable and **Game setup** for the Epic installer. The default focus
stayed on **Close**. English and Swedish reviews fit at 125% scaling.

The development laptop reproduced an exception in ProtonFixes when given
the previous ID. The same small x86-64 Windows test program created a
marker inside a disposable prefix through **Run in Monet** after the fix.
Runtime installation and updates can still delay startup. The first run
that updated Steam Runtime took about 51 seconds. Repeat launches took
roughly 9–11 seconds, including the test's confirmation delay.

Games reads compatibility marks locally and refreshes them alongside
the Steam library. Failed requests keep the last good copy and wait 15
minutes before retrying. The startup undo uses Bazzite's own recipe on
the next boot. The tests simulated approval and boot changes. This PC had
Secure Boot off, so a protected Fortnite match remains unverified.

The FACEIT shortcut now opens the Secure Boot row without starting a
change. Game setup reviews both applying and restoring startup options.
If the next boot has changed enough to affect whether Monet can restore
the previous options, the helper returns a fresh review. In the installed
preview, opening a review at 760 × 600 could scroll **Restore** under a
second click. The fix passed 42 repeat-click cases in English and Swedish
and six simulated certificate, Secure Boot and firmware restart cases.
The tests used disposable profiles and simulated changes.

Games now keeps saves alive when the page closes. A slow device scan
cannot replace a newer switch value. The overlay checks what was saved
and keeps existing MangoHud preferences. Function keys and replay return
their own state without rescanning game libraries. In seven paired runs
on the development laptop, the median function-key helper time fell
from 237 ms to 106 ms in a disposable profile.

New **Performance overlay** setups target games launched through Monet’s
native Steam helper or its local Windows game shortcuts. A managed game
reads the switch at launch, including while Steam is open. Games without
the helper may need a fresh Steam start for setup. Existing launch options
and older session-wide overlay preferences are preserved. **Include other
Vulkan apps** applies to the wider desktop session from the next sign-in.

On 24 December a software-rendered Vulkan test window added 22.2 seconds
to the RTX A500’s active time with the session-wide overlay, including
the wait for suspend. Without the overlay it added zero. The installed
preview passed nine launch checks with a disposable Steam profile and the
real Vulkan layer. The unrelated window again added zero in games-only
mode. These are device residency checks. CS2 frame rates and battery
energy were not measured.

The installed switches passed keyboard checks in five languages at
608 × 402 and 760 × 730 at 125% scale. A Direct3D 11 probe through
UMU-Proton passed all four GPU readbacks in a disposable profile with
a stand-in for the service launcher. The Vulkan device layer loaded for
the game in Files and Games with the switch on. It stayed out of the
Applications launch with the switch off and an unregistered copy with
the switch on. All four selected the RTX A500, which suspended again
after the test.

Power & Sleep keeps one write active at a time for KDE settings and keeps
the latest queued choice for each timer or action. A late refresh cannot
replace a newer choice. Monet checks the affected keys and asks KDE to
reload them. When a write or reload fails, it tries to restore the previous
values. Protect the battery checks the charging limit reported by the
battery after a change. The tests used disposable KDE profiles, simulated
reload failures and simulated charging responses.

On 24 December the installed preview kept the selected switch in view
at 608 × 402 and 760 × 730 in English and Swedish at 125% scale. A delayed
search result left focus on the new selection. A late status read after
retry left the confirmed switch alone. Six quick timer and lid edits made
four writes and one final status request in each run. The charging control
stayed available without a battery percentage.

Settings now separates kernel key enrollment from the ThinkPad firmware
certificate needed for Linux. It asks for confirmation of offline recovery
before a firmware restart on encrypted systems. The separate recovery window
uses the system’s cryptenroll tool with TPM unlock, adds one key only after
approval and never sends its output to Settings. **Check key** uses
`cryptsetup open --test-passphrase` with external tokens disabled so a
TPM unlock cannot substitute for the typed key. The window passed both
the setup key and an additional key on a disposable LUKS2 image and rejected
an unrelated key. The image was byte-identical after all three checks.
The fixture ran without administrator prompts and used a test key file for
enrollment. Live authentication, TPM enrollment and a firmware restart still
need testing on hardware. The official Epic launcher reached first-run setup.

**Security → Secure Boot** now requests individual changes through fwupd
on compatible ThinkLMI and Dell systems. Monet checks the current and default
boot entry, enrolled kernel key, kernel signature, matching startup image
and pending deployment first. The same startup checks guard the manual
firmware instructions. With the laptop's signed kernel and a temporary
startup folder, both routes stopped when its initramfs was missing or
empty. The check reads the size without opening the initramfs.
The [fwupd ThinkLMI rule](https://github.com/fwupd/fwupd/blob/2.1.10/libfwupdplugin/fu-bios-settings.c#L379-L397)
keeps Secure Boot read-only while the third-party certificate is disabled.
Monet offers the certificate separately and checks the firmware again after
a normal restart. Only the EFI SecureBoot variable confirms activation.
The development ThinkPad passed the read-only checks for the certificate step.
Hardware writes, restarts and the Dell path have only been simulated.

The installed helper and packaged fwupdmgr also passed a private D-Bus
test. The simulated service received one setting per approval, reported
a cancellation and saw no write on a read-only control. A separate
regression test covers a pending OS change between review and approval.
When the first deployment omits its booted flag and another deployment
is running, Monet now blocks the firmware request until after restart.

Both desktop image builds now require the firmware and boot verification
tools. The offline package check loads the installed helper, checks for
the required executables and options listed by `fwupdmgr --help` and
verifies that the sign-in check is enabled. It also checks for a matching
initramfs and verifies the image's kernel signature with its bundled
certificate. On 24 December these checks passed on the development laptop
and in disposable containers using the cached NVIDIA and AMD/Intel bases
with the preview helper and services staged. An unrelated public certificate
failed verification in a temporary test root. Hardware activation is still
untested.

The NVIDIA build also verifies the driver's kernel version and signatures
before accepting the image. All five modules on the development laptop
and all five in the NVIDIA base passed. In both tests, changing a byte
in a scratch copy of the display module caused verification to fail.
Loading that driver on hardware with Secure Boot enabled remains untested.

On 24 December, the AMD/Intel runtime and NVIDIA base passed five
isolated KVM boot tests each. With the kernel key enrolled, the
default OVMF certificate set and separate tests of Microsoft's 2011
and 2023 third-party certificates all reached systemd in the initramfs
with Secure Boot enabled. With Windows certificates alone, firmware
rejected shim. Without the kernel key, GRUB rejected the kernel.
These trials used temporary firmware files and stopped before the
desktop. The manual setup instructions now separate allowing the
certificate from enabling Secure Boot. The installed Settings preview
passed 30 checks across five firmware states, three window sizes and
English and Swedish at 125% scaling.

Security checks the driver's restart flag even when a pending change makes
the control read-only. The overview explains the two restarts required on
this ThinkPad. The Secure Boot row identifies a certificate or activation
request made by this account on the current boot. Other pending changes
get a general restart message. All five states fit in the installed
preview at 760 × 730 and 125% scaling in English and Swedish.

After Settings submits a successful request, Monet saves the step and
current boot ID privately in the user's account. Signing out and back in
on the same boot leaves the request pending. On a later boot, a sign-in
notification checks the result and offers **Open Security**. It reports
activation only if the current EFI status is on. The follow-up never
submits a second request or restarts the PC. Dismissing it clears the
reminder. Settings still checks the current state whenever you return.

If Settings reopens during approval, the Security overview and the
Secure Boot row show that setup is in progress. **Check again** reads
the result without sending another request. A failed temporary write
after approval no longer discards the sign-in reminder or reports a
refusal. If the boot ID cannot be verified, Monet leaves the reminder
intact and withholds new requests.

On 24 December, two separate processes using the installed preview
tested simulated approval and cancellation. The second could read the
status during approval and could not submit another request. English
and Swedish previews passed 12 layout and retry checks at 125% scale
from 608 × 402 to 1060 × 824. No firmware changes were made.

On 24 December the installed preview sent the English and Swedish notices
to a private desktop notification service with simulated boot states.
The same boot produced no notice. Without a pending request, the user
service skipped launching the helper. The captured **Open Security** target
opened Settings at the Secure Boot row in a 760 × 704 test window with
no firmware confirmation open. No real firmware request was submitted.

When a deployment is waiting for restart, **View update** points to the
pending update in Security. Failed startup, disk or firmware readiness
checks offer **Check again** and suppress the manual firmware shortcut.
Refreshing the page also clears any open firmware confirmation.

If fwupd returns no controls on a PC with a recognized Secure Boot
attribute, Settings offers **Check again**. The same action retries
an unreadable EFI status, kernel key or boot certificate. The hardware
attribute alone cannot enable a firmware change. In a private 760 × 730
preview at 125% scale, four simulated failures followed by certificate
setup kept the explanation visible in English and Swedish. A delayed
result left keyboard focus in Search when the user moved there.

The Secure Boot row now shows the request, status check and any refusal
where the user started. It keeps focus on the row when the confirmation
button disappears. A failed status read offers a fresh check without
repeating the request. The installed preview kept all six simulated
states in view at 760 × 730 and 608 × 402 in English and Swedish at 125%
scale. The tests used a stand-in for firmware changes and restarts.

On encrypted PCs, the Secure Boot review now puts the recovery checkbox
above the actions. Tab moves from Cancel through the checkbox to the
enabled action, then on to the recovery tools. Unchecking the box skips
the disabled action. The review and search links use the page's final
position even during the opening animation. On 24 December the installed
preview passed 24 keyboard and layout cases in English and Swedish at
125% scale, down to 608 × 402. No firmware or disk changes were made.

Searching for **Disk recovery key** in Settings or Applications now goes
straight to the key controls. The highlight waits for the security check.
If the recovery row is hidden, it points to the encryption status.
English and Swedish searches through both installed search commands
reached the correct row in a private Settings window. Neither search
opened a key dialog or a firmware confirmation. After an unsuccessful
key check, **Try again** opens a blank field with no undo history.
Both languages passed seven installed dialog checks with synthetic input
and a stand-in process. The tests did not access the laptop's disk keys.

The optional Applications preview now uses the same search helper as
Settings. In a private Plasma session the installed menu sent “disk
recovery key” and “säker start” to the expected Settings controls, both
when choosing a result and with Enter pending before the results arrived.
The test recorded the launch destination and left the live panel running.

Security now reads active zones, ports, services and the default zone from
the running firewall over D-Bus. Incomplete replies fall back to the existing
command line client. A local comparison on 24 December found the same nine
network fields and default-zone result. Across four runs per version, the
median time for the complete `monet-quick security` command went from
3.32 to 2.08 seconds. This measures the helper on this laptop, including
the boot checks, and excludes rendering and firmware update discovery.

On this ThinkPad, listing every firmware boot entry took 0.8–0.9 seconds.
The read-only page now recognizes an active default GPT entry for the
standard Fedora shim by reading three EFI variables. Other layouts,
manual firmware guidance and every approval still use the full listing.
The kernel signature and startup image checks run on both paths.
Security also reads the saved backup destination without scanning USB
drives or snapshots and checks network controls alongside startup.
Across six paired runs on battery, the installed helper's median fell
from 1.96 to 0.86 seconds. All 22 output fields matched in every pair.
These measurements exclude window rendering.
In four alternating launches of the installed Settings preview at 125%
scaling, the median time to a usable **Set up…** button fell from 3.57 to
2.79 seconds. The private window received the laptop's read-only status
through a test pipe. No confirmation opened.

**Install Epic** also adds Epic Games Launcher to Applications. Earlier
installs can use **Add shortcut**. The launcher handles Epic links directly
when no other handler is selected. An isolated desktop test delivered a
sample URI and the Fortnite setup action to stand-ins for Epic and Settings.
It did not use an Epic account.

## Games and calls

The priority service listens for app launches during games, Steam
downloads and voice chat. It groups events for 150 ms before checking
new app instances. Active audio and foreground apps remain exempt.
The ordinary checks still run if a launch event is missed. A failed
CPU quota restore gets another attempt at the next app check, subject
to the original group identity and unchanged quota.

In three local runs per version on 24 December, two temporary systemd
services started together just after a simulated game settled. The
median delay from starting the pair to observing higher voice priority
fell from 1,981 to 303 ms. The background job's median fell from 9,947
to 303 ms. All six pairs returned to their original CPU and disk weights.
The services ran idle processes. The test simulated game focus and
voice identification. It did not measure call quality or frame times.

The Steam launch watch stays active when a voice app is already open.
In an isolated session a simulated native launch took 5,091 ms and a
Flatpak launch took 4,998 ms to start the fast worker checks on the
previous service. Across three runs of the installed preview, the
native PID file took 98–109 ms and the Flatpak scope took 154–164 ms.
An inactive startup entry alone did not trigger a scan.

The first changes target frame pacing during Steam downloads. The priority
service uses the same 250 ms timer as the shader checks while playing or
using a voice app. It checks new Steam threads and revisits them after they
have had time to set their names. It distributes checks of established threads
across that timer. Only recognized download workers in this account’s Steam
client get the smaller CPU pool. Games keep their resolution and CPU access.

When a launcher moves a known shader compiler outside the Steam and game
groups, the same timer now checks it for newly created threads. The service
checks the kernel's current descendant count before listing a group, so
it can skip leaf directories and still detect new runtimes on the next
pass. A missing count falls back to walking the directory.

On 24 December the installed preview detected ten new threads in a
disposable compiler outside Steam's group in a median 167 ms, down from
1,324 ms. The longest waits were 228 ms and 2,064 ms respectively.
Each version ran twice with a simulated call and real worker timers.
All six threads per run regained their usual 16 CPUs when the call ended.
Across 12 batches per version, the median CPU time to find the processes
in this account's 21 app groups fell from 2.57 to 1.80 ms per pass.
These timings cover worker placement and group discovery only.

The priority service saves temporary Steam CPU assignments in a private
session file before each changed batch. A restart can restore a batch
interrupted during a resize. Each restore checks the executable, account,
thread start time and current CPU assignment. A failed restore stays on
the retry list. Stable checks do not rewrite the file.

On 24 December the previous controller left eight disposable workers
on two CPUs after an abrupt exit, failed scan or failed restore. In a
private session on this ThinkPad the installed preview restored the two
download workers to 20 CPUs and the six shader workers to their usual
16. The same test interrupted a resize just after the first write.
Two manually changed CPU assignments also survived a separate restart.

With 26 idle test workers, the median regular check took 0.212 ms before
and 0.211 ms after. Entering gaming mode took 0.84 ms before and 3.06 ms
after, including the recovery writes. Each version ran ten times with
80 checks per run. In a separate 100-cycle test with simulated games
and calls, all 26 workers regained their starting CPUs on every exit
and no recovery file remained. These figures measure the controller on this laptop.
Steam download speed and CS2 frame times still need a live comparison.

When a background browser starts a call or playback during a game, the
priority service checks the new streams and restores the app's CPU and disk
weights and any CPU quota it changed. The service groups related audio
events and discards late results after a focus change. A failed stream
check releases the limits. This uses stream metadata only.

Game boost checks the combined CPU use of busy background apps over the
existing two-second sample. New jobs must each use more than one CPU and
more than a tenth of the PC's logical CPUs. If their total exceeds a
quarter of the PC, eligible jobs share the existing budget. Apps playing
or recording sound, other games and custom CPU quotas are excluded from
that total. Apps near an existing limit keep it until they quiet down.

On systems with at least eight available CPUs, Game boost also watches
Plasma's file indexer while a game is in front. If a scan uses at least
half a core across a sampling interval, Monet temporarily limits that
service to 12% of one core. Search stays enabled. The limit lifts when
indexing quiets down, the game loses focus or Game boost ends. Custom
quotas take precedence and recovery checks the service instance.

On 24 December a large batch of build files coincided with three
four-second samples of 159–177 MiB/s of writes attributed to the
indexer. In a separate test the installed controller limited a disposable
worker from 99% to 12% of one core. Simulated controller recovery and a
normal game exit each returned that worker to 99%. The test measured
CPU time. A live CS2 comparison is still pending.

**Settings → Games & Controllers → Last game** summarizes the most recent
game that stayed in front for at least two seconds. Only the priority service
keeps the observations, in memory. Settings reads them on opening the page
or returning to it. No game names, audio, process IDs or paths are sent to
Settings. Select **Show details** to see background limits and voice priority.
A confirmed power hold counts as Game boost. Heat requires a new
CPU package throttle reading during play. The absence of a heat message
doesn't establish that the hardware stayed cool.

## Switching into and out of games on 24 December 2026

The priority service uses the user's systemd session directly where
available. It saves the original CPU and disk priorities before applying
the first change. Restoration checks each control independently, leaves
new app instances alone and retries failed requests on the existing timer.

On this laptop, ten disposable apps ran in real systemd services. The
median time to lower their priorities went from 225 to 96 ms, and to
restore them from 161 to 56 ms. Each version ran 12 times in groups of
six, in previous, preview, preview, previous order. A separate run with
one scope and nine services preserved a CPU priority changed during the
test. Simulating an interruption after three writes and restarting the
controller restored all three. These tests measure service work only.
Game frame times and voice quality still need a live comparison.

The installed service also checks audio activity off the main thread
at game entry and when the one-minute snapshot expires. A simulated
750 ms delay in the first audio query previously left gaps of 820 and
931 ms between Steam checks. The preview ran three checks during each
delay, with maximum gaps of 252 and 263 ms. The timers were real, while
Steam, the game and stream data were simulated. Eight separate reads
from the laptop's audio server returned complete metadata in a median
78 ms. Neither test recorded audio.

If an audio event arrives while background apps have limits and a fresh
answer takes longer than 750 ms, the service releases those limits.
Switching away invalidates late replies. A normal refresh with the same
streams leaves the existing weights in place.

## Browser priority on 24 December 2026

On the 20-thread development laptop, an isolated game session sent six
recording notifications together just after focus settled. The previous
service restored the browser's weights after 9.64 and 10.00 seconds.
The installed preview took 77–83 ms across four runs, with one stream
check per burst. The test used the real service timers with simulated
applications, stream replies and systemd calls.

A separate check used real temporary Linux control groups for two idle
processes, with simulated CPU counters and audio events. At four CPUs of
reported use each, both received a two-CPU quota. The simulated caller
recovered its original CPU and disk settings in 98 ms. The second process
kept its quota until the session ended. All controls returned to their
original values. Live frame times and call quality remain unmeasured.

## Local comparison on 23 December 2026

On the 20-thread development laptop, an isolated session ran the real
priority timers against a disposable Steam stand-in with 140 unrelated
threads. The test simulated a voice app being open and started new
download threads at four offsets from a full check. It ran two rounds
per version in baseline, preview, preview, baseline order. Each of the
eight workers per version moved from 20 CPUs to eight. All 20 returned
after the test. The main thread and unrelated workers retained all 20.

| Measurement | 0.9.9-4 beta 5 | 0.9.9-5 preview |
| --- | ---: | ---: |
| Median time to limit a new worker | 1,120 ms | 114 ms |
| Longest wait in the sample | 2,067 ms | 226 ms |
| Mean CPU time per check after startup, averaged across rounds | 0.70 ms | 1.30 ms |
| Highest CPU time for one check after startup | 8.97 ms | 2.99 ms |

The shorter peak costs about 0.6 ms extra CPU time per check on average.
These measurements cover worker detection and CPU placement. They do
not measure CS2 frame times, network saturation or call quality. See
[the test procedure](TESTING.md#games-and-voice-chat-in-099-5).

## CS2, background load and graphics

On this laptop, foreground CS2 with a confirmed Performance hold now
shares four logical CPUs between Steam download and shader workers.
A new package throttle reading during boosted play reduces the pool to
two for 30 seconds. On other machines the limits scale with available CPUs.
When a voice app is open and compilation overlaps a download, the download
uses half the usual voice pool unless the boost limits already apply.
Busy background apps also share a CPU allowance, with a minimum of one
CPU each. Audio, capture, game and custom limits retain their exemptions.

The local CPU test ran four rounds at each pool size, interleaved. Each
round used 150 simulated frames targeting 8.33 ms alongside 16 shader
compiler threads. These are medians across rounds. No thermal events
occurred in the benchmark.

| Worker CPUs | Frame work p95 | Frame work p99 | Shader jobs/s |
| ---: | ---: | ---: | ---: |
| 8 | 6.98 ms | 7.45 ms | 549 |
| 4 | 5.51 ms | 6.62 ms | 292 |
| 2 | 5.34 ms | 5.65 ms | 146 |

This tests contention on the CPU. CS2 frame times and actual call quality
still need a live comparison. Isolated processes verified the installed
worker limits and restoration through simulated focus and heat changes.

Last game checks for a graphics device for about two minutes during slow
starts. It takes up to three driver samples per settled game window.
The label stays hidden if two games overlap or the counters are inconclusive.
On 24 December the installed sampler identified Intel Iris Xe Graphics at
14 seconds and the NVIDIA RTX A500 Laptop GPU at 16 seconds in separate
Vulkan tests that delayed initialization for nine seconds. The earlier
sampler missed the Intel workload. These tests used simulated window tracking.

## Game launches on 24 December 2026

The Games library already selected graphics for recognized Windows games.
Opening the same executable through Files or its Applications shortcut
missed that choice. Those entry points now check the selected file against
registered games and the installed game layout. The check avoids a full
library scan and preserves the download review and file identity checks.

**Power & Sleep → Integrated graphics for Windows apps** appears on
CardWire laptops with Intel as the default GPU, one NVIDIA offload target
and both x86-64 and i686 Intel Vulkan drivers. **Power saver** follows the
active profile, including automatic battery saver. **On** requests Intel
at every app launch. **Off** leaves the choice to the app and system.
Monet passes explicit GPU selections through its service launcher, and
recognized games keep their separate policy. A second file check after
GPU discovery stops an installer replaced while the service was starting.

On this ThinkPad the default CardWire environment alone still let DXVK
choose NVIDIA. The app launcher now also uses the Vulkan loader’s
[driver filter](https://github.com/KhronosGroup/Vulkan-Loader/blob/main/docs/LoaderDriverInterface.md#driver-filtering)
for the Intel preference. In a private display without hardware acceleration,
the installed preview ran the same Direct3D probe through UMU-Proton.
The balanced run added 22.4 seconds of NVIDIA runtime active time, including
the delay before suspend. The Intel run added zero. The test read back
the expected pixel on both GPUs. Battery use and game performance were
outside the scope of this measurement.

The installed helper also launched through transient user services
with a disposable home and Proton prefix. A manual NVIDIA choice took
priority over **On**. In a separate Wayland session both **On** and a
simulated active Power saver profile used Iris Xe while the RTX stayed
asleep. Registering the same program in Games switched its next launch
to the RTX A500. The laptop stayed plugged in throughout. All three preference
buttons kept keyboard focus after saving at 125% scaling in English,
Swedish, Finnish, German and Arabic.

The installed UMU-Proton 11.0-2e runner also failed in ProtonFixes when
Steam supplied a plain numeric ID. Monet's per-game launcher now supplies
the matching UMU ID when Steam directly invokes that runner. Existing UMU
choices and Steam's own IDs stay intact. The workaround requires the
per-game launcher. A title newly added while Steam is open can inherit
the client's graphics preference before it has that launcher.

The following checks used the installed preview, private displays and
disposable game profiles. The Steam test simulated a client starting on
battery, added manifests after startup and launched on external power
through Valve's wrapper. The standalone tests captured the service
handoff and ran the resulting command privately. The probe checked the
color read back from a Direct3D render target.

| Launch path | Observed adapter | Result |
| --- | --- | --- |
| New native title, no launch option | RTX A500 | 120 Vulkan frames |
| Steam helper, UMU-Proton and Steam Runtime 4 | RTX A500 | Direct3D readback passed |
| Same helper, explicit Intel choice | Iris Xe | Direct3D readback passed |
| Files, Applications and Games via umu-run | RTX A500 | All three readbacks passed |

The NVIDIA GPU suspended after the runs. A physical cable change, a
signed-in Steam client and a first launch through Valve's own Proton
still need verification. See [the procedure](TESTING.md#game-graphics-on-a-hybrid-laptop).

## Laptop and desktop

- The account preview now starts the Settings helper with the same
  source-checked Python cache as the OS image. In seven paired runs
  on battery with the build active, the median time for the What’s New
  command fell from 753 ms to 292 ms. The responses matched byte for
  byte. This measures the helper in the local preview only.
- Applications now releases its private process columns while hidden.
  Task Manager also coalesces repeated changes to a cell in its native
  process table. A local stress test sent a million changes to two
  processes, stopped one and reopened the table. The pending refresh
  fell from 594 ms in list view and 1,285 ms in tree view to under 1 ms
  in both. The selected process and parent survived. These timings
  measure the queue drain only. The system KDE library stays unchanged.
  The installed preview kept the selected process through six page
  switches in an isolated session. A second run without the private
  library successfully used the system copy.
- Task Manager now pauses sampling on another virtual desktop and
  behind a focused fullscreen app that covers the entire window. When
  the last visible table stops listening, the private process library
  gives the next table 750 ms to take over before it releases the
  external providers. On 24 December, the installed Applications and
  Processes pages each stopped their graphics helper in both hidden
  states and restarted it on a visible second display and on return.
  The selected process survived both transitions. These checks used
  two virtual displays in an isolated Wayland session. CPU readings
  varied across runs. Battery life and in-game FPS are unmeasured.
  Both native build tests now exercise the final listener disconnect
  with a provider watching for changes, including the case that froze
  an earlier local build.
- In **Task Manager → Performance → Graphics**, the graph and app list
  now follow the same card. The list ignores samples that finish after
  changing devices or pausing. The laptop's summary GPU is preferred
  until the user picks a card. Applications and Processes still show
  overall use.
- On 24 December a single sample with the previous app list helper
  added 22,206 ms to the RTX A500's runtime active counter, including
  the wait for it to sleep again. Five Intel-only samples with the
  installed helper added 0 ms. The installed page also kept the card
  asleep while reading Intel use and opening the device menu with live
  KDE sensors. The counter measures GPU wake time. Energy use was
  not measured.
- Separate Vulkan workloads ran together on the Intel Iris Xe and
  NVIDIA RTX A500. The installed page showed the matching test app on
  each of three selections (NVIDIA, Intel, NVIDIA) in a private window.
  The dedicated GPU suspended afterward. Multiple NVIDIA cards and
  different driver numbering were tested with simulated reports.
- The Graphics column discards idle readings immediately and drops
  expired entries. A simulation of 4,000 short-lived clients alongside
  one persistent client left zero entries after expiry, down from 4,001.
  The installed helper recorded both Vulkan test processes and cleared
  both on the next poll after they exited.
- The native process provider used to wake the RTX A500 for its startup
  inventory even with the native GPU column hidden. Opening Applications
  for six seconds added 22,230 ms of GPU active time including the wait
  for suspension. With the installed preview, opening Applications and
  Processes separately for six seconds each added 0 ms. Five automatic
  app samples also added 0 ms. Under an NVIDIA Vulkan load, the same
  Applications window passed inventory and live sampling to the driver.
  The windows used a private desktop session on AC power.
- The Graphics column remembers graphics descriptor numbers and their
  type in memory. It checks every known graphics handle each poll and
  rotates full scans of stable processes. Replacing an unrelated handle
  with a graphics handle at the same count can take up to three polls
  to detect. Changing owners starts a new counter sample.
  On the development ThinkPad, 18 pairs of scans two seconds apart
  found the same 15 clients each time. Median CPU time per scan fell
  from 44 to 26 ms. Six paired Intel app list samples went from 91 to
  47 ms, with 0 ms of NVIDIA active time. The installed helper also
  matched full scans across 4,800 simulated process lifetimes. These
  measurements cover only the helper's CPU time.
- The first two retries for an unresponsive laptop panel are at 90 and
  300 ms. The final retry is still at 1.4 seconds. Session activation can
  accelerate a pending wake. Tests used simulated events and a read-only
  check of the awake display.
- Where Steam and app launch events are available, idle safety checks
  run every 30 seconds instead of every five. The five-second fallback
  remains available. In a 33-second comparison on a private session bus,
  the old service checked six times after startup and the preview checked
  once. A simulated app launch triggered another check in 98 ms.
  Battery runtime and physical wake latency are unmeasured.
- **Find files** searches names on demand from the launcher, Settings or
  **Find files here…** in Files. Filters use the same file types as desktop
  groups. On longer scans the first 200 matches are available while
  the rest load. Search stops after 60,000 entries, four seconds of
  scanning or 8 MiB of matching paths. Click Size or Modified to see the
  largest or newest matches first. Click again to reverse, then once
  more to restore nearby matches first. Sorting keeps the selected path.
  F5 rescans the folder. Back and Forward restore the query,
  filters, selection and scroll position within this window. Ctrl+Shift+C
  copies the selected path. **Show in Files** reveals the item without
  running it. Searches skip hidden entries and links, stay on the selected
  filesystem and report incomplete results.
- In **Find files** and **Disk Usage**, Ctrl+C copies the selected item
  for pasting into Files. Dragging a result offers a copy and leaves the
  original in place. Both actions use the selected path even if a scan
  changes the order later. Copying text in the search field still works.
  On 24 December the installed English and Swedish previews passed eight
  transfers into Dolphin and eight drags to a test window on private X11
  displays. These included folders and filenames with accents, spaces,
  percent signs and other punctuation. All originals stayed intact.
- On 24 December a test folder contained 6,202 matches with the largest
  file in a subfolder. The previous window stopped at 200 and missed
  that file. Across three runs per version the median time to sort by
  Size fell from 233 ms to 8 ms. The initial scan took 224 ms for all
  6,202 matches, compared with 136 ms for the previous 200. Rapid Back,
  Forward and Back kept the selection and scroll position in all three
  preview runs. With 60,015 files the installed Settings launcher showed
  the limit message at 60,000 results.
- When you narrow a search, **Find files** filters the last results in
  short batches while it checks the folder again. This first page can
  briefly include files that have moved. If the selected file disappears,
  its context menu closes. Changing folders, clearing the field or pressing
  F5 discards the previous matches. No filename index is saved to disk.
- In four paired tests on 24 December, refining **Report** to **Report cafe**
  found **Report Café final.pdf** among 6,201 temporary files in a median
  of 13 ms, down from 329 ms. With 55,001 files it took 48 ms, down from
  576 ms. The full refresh finished in 312 ms and 426 ms respectively.
  The timings run from the edit to the first result in the Qt model and
  to the end of the scan, including the typing delay. These were local
  offscreen tests with the files already in memory.
- Press Space on a result or choose **Preview** from its context menu.
  Space and Escape return to the selected item. Both installed launchers
  previewed a two-slide PowerPoint in a private KWin session at 125%
  scale. The English and Swedish checks advanced to the second slide
  and returned to the file list with arrow-key navigation intact. The
  presentation stayed byte-identical.
- The notch adjusts resize timing to the distance remaining. A delayed
  frame advances at most a sixth of the transition before easing, with
  a deadline to finish after a stall. Only the curved edges of the open
  panel need the curve renderer. The Settings selection now settles in
  sync with the incoming page.
- **Disk Usage** keeps separate filters, selected paths and scroll
  positions for all three tabs. Alt+Left, Alt+Right and Refresh restore
  the view. Refresh also drops cached sizes for related folders. The
  drive capacity check runs with the scan. Cleanup ideas exclude
  unfinished downloads and hard-linked files. Folders containing a
  standard personal folder or another mount are protected from Trash.
- Choose **Preview** or press Space in **Disk Usage** to check an item
  before moving it to Trash. Space and Escape return to the selection.
  At 625 × 451 and 125% scale, both installed launchers showed the full
  reason for an old download in English and Swedish. Both displayed a
  two-slide PowerPoint from Cleanup ideas, kept the filter and selection
  after closing, and left the test file byte-identical.
- On 24 December, filtering 24,000 temporary files and repainting
  the list took 19 ms per edit in the installed preview, down from
  94 ms. These are medians of three runs per version using 14 filter
  edits and an offscreen Qt window. Initial scan times varied from
  495 to 852 ms. Both installed launchers passed Cancel, Move to
  Trash and a check of the recovered contents in disposable homes
  in English and Swedish.
- In **Disk Usage**, a long path no longer sets the window's minimum
  width. Select the location to copy the complete path. **Find files**
  makes room for dates and sizes and restores the preferred Name column
  width when space returns. If a late resize leaves either window larger
  than the current display, it checks the available space after 150 ms
  of quiet. Smaller windows keep their size. Both lists keep a visible
  selection in view as the window shrinks. Scrolling away from the
  selected file first leaves the view where you put it.
- On a private 1280 × 900 Wayland display, the installed Files windows
  kept their filters, selection and 130 results through 100%, 150%,
  200% and back to 100%. Settings kept keyboard focus on the Security
  page. At 608 × 402 the simulated certificate review showed the warning,
  buttons and recovery acknowledgement together in English and Swedish.
  No firmware changes or physical screen changes were made.
- The notch now recovers its configured width when Plasma sends an
  earlier size after a change of scale. The private popup passed 20
  navigation steps including 640 → 624 → 640 pixels at 100% → 200% →
  100% with both system OpenGL and two-thread software rendering.
  At steady 200% scaling, the software comparison showed 6–8 distinct
  heights across the seven full music transitions, up from 4–6.
  In a separate pixel check of the installed background, five shapes
  at 11 scales from 100% to 200% showed no gaps in the opaque fill.
  A few pixels on the antialiased corners differed at fractional scales.
  The motion-off runs at 150% and during rescaling did no animated resizing.
- Spotify uses Ember in dark mode and keeps Mist in light mode. An
  isolated renderer compared the previous and installed styles on a
  sample artist page at 860, 1280, 1536 and 1920 pixels wide. All 72
  measured elements retained their positions and sizes at each width
  after the entrance animation finished.

## Image builds

The builders now retry Fedora repository discovery before package
installation. Each native builder starts with the same repository
metadata as the desktop. On 24 December the Wallet source RPM was
missing at its usual signed URL. When Koji returns a 404, Monet can
combine the same build's RPM and stored signature header in a temporary
directory. Both paths require RPM digest and signature verification and
an exact match for the installed build and signer. All ten source and
development packages used in the test passed these checks locally.

The desktop builders now ask RPM which packages own all resolved
dependencies in one batch per component. The text editor still checks
the library architecture separately. An incomplete lookup stops the
build before package versions are recorded.

On 24 December, the 17 component records matched the previous versions
in three runs on the same local AMD/Intel runtime. The number of RPM
ownership queries fell from 3,837 to 18. Gathering those records took
190.5 seconds before the change and 11.1, 10.2 and 9.7 seconds after it.
These measurements exclude downloads, compilation and installation.

On 24 December the first complete local AMD/Intel image passed the
desktop checks and kernel signature verification. All 150 sampled files
matched the build snapshot. Five simulated firmware requests and five
isolated Secure Boot scenarios passed against this image. The snapshot
predates the latest Settings, Task Manager and Game boost changes.

The image checker found files created by RPM triggers in the runtime
layer, including a systemd random seed. The seed was absent from the
startup archive. Both package installation steps now use temporary
mounts for this state so each installation can create its own. The
final image check treats warnings as errors after the mounts are gone.
It rejected the original local image. Replaying the file creation in
both steps on each clean base passed 14 image checks with one skip and
no warnings. The startup rules recreated the TPM keystore with its
expected owner and permissions. Both complete images still need a
fresh build with these changes.

## Local checks on 24 December

The desktop run reported 3,784 Python checks, 19 skips and two failures.
The bookmark review test now waits for its reply. The two-display panel
test waits for both panels to appear before checking their locations and
sizes. Both passed in a separate run of 134 checks on the updated snapshot.
A complete rerun of that snapshot is still pending.

The skipped cases ran separately. The notification suite runs eight
cases inside its own private bus. Five update retries used temporary
user services. Partition discovery was read-only. PowerShell 7.7.1
passed both Windows script checks in an offline container. The three
Flatpak form tests passed in a disposable KVM guest with no external
network or host drives. A second boot tested app permissions, recovery
after a cancelled or interrupted download, Store extension repair and
app updates against local Flatpak repositories. All four passed.

## Suggested next checks

- Compare CS2 frame times and voice quality during an actual Steam download,
  both plugged in and on battery. Keep the same map, resolution and frame cap.
- Check the GPU used by newly installed native and Proton games after plugging
  in with Steam already open. Distinguish the GPU actually rendering from
  the one selected at launch.
- Recheck Settings, Files and the notch after physical sleep, lid wake
  and docking. Check keyboard focus and the laptop's high display scale.
- Before a downloadable beta, verify both signed OS images, upgrades,
  rollback and the optional Windows flow on matching media.

# Monet 0.9.9-4 beta development history

The following checks cover the work based on the [0.9.9-3 release](RELEASE-0.9.9-3.md)
that led to the signed 0.9.9-4 beta 5 draft.

## Optional Windows setup

Clean installs use the drive for Monet unless the user chooses **Save room for
Windows**. Setup records the reserved size in MiB and the state `reserved`.
Settings can start the Microsoft download or accept a Windows 11 ISO. Earlier
`waiting` installations also need an explicit request. Setup checks the free
extent again before writing and keeps the existing partition ownership checks
for retries. No upgrade resizes an installed system.

New reservations allow 10 GiB for setup files in addition to the selected
100–128 GiB for Windows. The December Windows 11 Pro image and boot files
alone exceeded 8 GiB. Home also exceeded that limit with the ThinkPad
driver bundle. The preparer checks the selected edition and applicable
drivers before partitioning. An older 8 GiB reservation keeps its size.

On an offline first sign-in, setup leaves **Install Steam** on the desktop
when there is no cached installer or newly imported Wi-Fi profile. Cached
installers still require a valid Valve signature. A new Wi-Fi profile gets
the usual time to connect.

The downloader uses the Windows 11 consumer catalog packaged with Monet.
It checks the size and SHA-256 before opening the image. Settings asks
for 17 GiB free to cover the compressed download and temporary files.
The [download and sign-in tests](TESTING.md#windows-choices-in-099-4)
verified complete US English and Swedish downloads, including a resumed
transfer. An offline VM installed Windows 11 Pro build 26300.10251 from
the English download without a Microsoft account. The separate ISO tests
covered Home and Pro.

Fresh Windows installations now offer **Save password** on first sign-in.
Windows handles the change locally before Bridge finishes setup. **Set
later** requires confirmation because a blank password can open the desktop
on the next boot. The Windows password is never transferred through Monet
or stored in the answer file. The Pro VM required and accepted the new
password on the next boot. Fresh connected Home and Pro installations on
the same build also reached the local desktop without a Microsoft account,
installed Steam and returned to Monet. These checks do not cover activation.

Play on Windows shows preparation progress and keeps the restart action
below the instructions on narrow windows. On the first desktop, the
password dialog checks which window owns the keyboard before showing
either password field. If the taskbar keeps focus, click the prompt or
press Alt+Tab to enter a password. Switching away deliberately preserves
the selected field. A progress window covers Bridge, Steam and the Game
Profile without asking for terminal input.

## Desktop checks

- **Disk Usage** opens from the launcher, Files and Settings. It measures
  allocated space on demand and shows estimates during the scan. The home
  scan produced its first results in 0.35 seconds on the development laptop.
  The full scan of nearly eight million entries took several minutes.
  Disposable folders covered filtering, navigation, cancellation, Trash,
  changed files, protected folders, hard links and cleanup suggestions.
- Spotify's playlist banners grow with the available space and keep the
  full image visible. Album and EP banners retain their previous sizes.
  Release tabs preload artist art. Grids fit cards
  beside the photo, and lists start immediately. The isolated renderer passed
  65 collection, 85 layout, 27 release and 16 play-order checks. Plays switches
  from descending to ascending, and # or Title restores the original order.
  A delayed fetch cannot replace a reset list. C418's profile image retained
  all four characters in both Mist and Smoke. A wide artist photo kept the
  same framing on Overview and About and faded behind the first songs without
  moving the track list. Artist Overview also matches
  cropped banners to fuller versions of the same photo. The local renderer
  recovered the full cap and shoulders from 50 Cent's gallery. Late gallery
  results leave an already visible banner alone.
- In an isolated renderer using the installed Spotify styles, the playlist
  header held at 336 CSS pixels high in a 1920-pixel window and 229 in a
  1140-pixel window. Visiting two playlists and returning to the first used
  two playlist reads and two banner decodes. Late images, playlist edits,
  large playlists and cache eviction are covered with simulated data.
- The right sidebar slide and **Settings → Monet → Full efficiency** were
  checked in an isolated renderer with the prepared client theme. Coverage
  includes quick reopening, focus, reduced motion, narrow settings, late
  artwork, returning to normal mode and opening lyrics. Local preference
  tests cover restarting the renderer and unavailable storage.
- On the 3840 × 2400 laptop, Spotify was maximized on Home and running
  on battery. With renderer focus held and a playing indicator visible,
  Spotify used 9.41% of Intel render time with Full efficiency off and
  0.31% with it on using the static indicator. Whole-laptop draw averaged
  26.0 W and 20.7 W respectively. These were two 29-second samples on the
  same song after 18 seconds to settle. A run that lost focus was excluded.
  Scrolling Home while paused used 22.7% and 20.2% of Intel render time
  over 40 seconds per mode, with both averaging 25.5 W. The power readings
  include the active NVIDIA GPU and other apps. They do not predict runtime.
- The battery follow-up on the same laptop used UPower and the installed
  Task Manager preview. With Applications open, the NVIDIA device suspended
  after startup. A detailed NVIDIA sensor subscription started its reader
  and releasing it stopped the reader. A previous subscription was cleared
  by restarting the user statistics service once. Paused and minimized, the
  laptop averaged 23.8 W before the changes and 19.6 W after, over 45 seconds
  each. The reading just after Task Manager startup included an active GPU
  and averaged 22.2 W.
- On the same song, with the audio stream muted at the OS, battery automation
  off and on used 10.52% and 0.30% of Intel render time. Total draw was
  20.4 W and 18.0 W over 31 seconds each after 18 seconds to settle. Playing
  minimized for 40 seconds with automation off used 0.00% Intel render time
  and averaged 19.7 W. NVIDIA stayed suspended in all three playback samples.
  The live client recognized battery power. Twenty simulated cable changes
  on an isolated UPower bus and five worker shutdowns passed. A physical
  plug and unplug during playback remains untested.
- The artist overview, artwork colors, transport and side panel passed 17
  isolated checks, including rapid track changes and sidebar resizing. With
  the installed client's styles, the two lists shared a row at 1480 pixels
  and stacked at 850 pixels. The lyrics renderer passed 101 checks, including
  popup focus, idle controls and preserving the reading position.
- Spotify's personal track picker, lyrics placement and album marker passed
  21 isolated interaction checks. Settings passed 15 checks for contrast,
  responsive layout and preset changes. The EQ menu was also inspected open
  with the installed client stylesheet in both themes. The signed-in Flatpak
  showed 14 settings groups without overflow, a bounded square playlist cover
  and writable destinations in the personal track picker. The test cancelled
  without adding any tracks. Allow time for startup on the development laptop.
  The client spent about 75 seconds starting the session before loading the
  main page. On a copy of 13 signed-in album rows, simulated playlist playback
  marked exactly the matching row. The album's own Play control remained
  available and switching to the album context cleared the extra marker.
  The album photo loaded after decoding. The isolated renderer uses simulated
  playback and playlist saves.
- The notch gear opens four switches backed by the same preferences as the
  full editor. Right-click settings and **More settings** open the editor.
  The Wayland resize fixture covers 20 steps including rapid reversals, Back
  and Escape. It passed at regular width, at 340 pixels with 125% scaling
  and with animations disabled. The compact panel tests also passed at
  190% scaling. The live editor now uses the session token to recognize
  an active edit. In all three resize configurations, **Done** restored
  the pinned page even before the first preview state arrived.
- With a simulated compiler on the development laptop, the installed
  scheduling code allowed 16 of 20 logical CPUs for background compilation
  and 8 during play. Both the original process and a helper started during
  play returned to 16. An unrelated process retained access to all 20.
  These checks measure CPU affinity. CS2 frame times and shader reuse
  still need a real game test.
- The Files preview passed the paired binary and library checks. An isolated
  desktop verified Up from Documents to Home and then This PC, Back through
  the history and Alt+Home to the default start location. Native tests
  cover custom start folders and remote URLs as well.

The first preview passed 386 Python checks across 46 modules, 162 Rust
tests and three native Files tests, including the rerun after fixing
page readiness.

## Laptop wake and function keys

The development ThinkPad's lid and internal keyboard both had wake enabled.
Two lid openings resumed the machine, but KWin logged display configuration
errors on both resumes. The preview now checks the built-in panel after
resume and lid opening. A private D-Bus session verified the two event
orders, a missed first request, closed lid, lock screen, inactive session,
remote session and timeout. The real Wayland session correctly left an
already lit display alone. Physical key-to-screen and lid-to-screen times
still need testing.

Game-only top-row reversal now requires an explicit opt-in. With Fn Lock
off, Fn+F1 and Fn+F2 send the voting keys while F1 and F2 alone keep
their normal speaker controls.

## Gaming and Files follow-up

Game boost is on by default for supported PCs in Automatic power mode.
While plugged in, a game in front or full screen can request Performance.
The user can disable it under **Settings → Games & Controllers**. A switch
to the Steam library now releases game priority even when a minimized game
shares its process group. Switching power profiles runs asynchronously.

On the development laptop, two synthetic processes competed on one
logical CPU. The simulated game received 49.9% of their combined CPU time
before focus, 83.1% in front and 49.9% after switching away. The other
process's CPU weight went from 100 to 20 and back. The laptop switched
from Balanced to Performance and back. Quitting during a pending power
request also left no hold. This exercises the complete policy, including
existing resource weights. It does not measure a gain over 0.9.9-3 or a
game's frame rate. Physical unplugging remains untested.

Files separates navigation from file actions. On an isolated desktop,
the installed preview pinned the open folder once despite a selected
child and repeated clicks. Filter narrowed the list and restored it.
The tree, narrow toolbar, parent navigation and history were also checked.
With a 1,000-file local listing, the median time until both the window
and listing were ready was 1.04 seconds for the installed OS, 1.05 seconds
for the new native pair and 1.18 seconds through the account preview
launcher. These were three trials per variant on a private Wayland display.

This follow-up passed 284 Python checks across 16 modules, using the
latest run for each module, and all three native Files tests.

## Graphics, Steam and pinned folders

On 20 December, the account preview added GPU selection for Windows
games launched directly from Games with Wine or Proton. On external
power, Game boost uses the system's offload settings when there is one
integrated default GPU and one discrete GPU. An explicit selector wins.
Power Saver, manual Balanced mode, disabled boost and unknown power
states leave the GPU choice alone. The process keeps its GPU until
exit, even if the laptop is unplugged. The Games preview now uses the same
helper as Settings. Steam support is described below.

On this laptop, the installed helper selected the RTX A500 for OpenGL
and Vulkan. A 1280 × 720 offscreen shader test took 3.46 ms on Iris Xe
and 0.48 ms on the A500, using the median of three run medians per GPU
with 12 warmup and 48 measured draws per run. A separate probe launched
through the Proton launcher’s systemd unit also used NVIDIA and was
recognized as a game. The probe replaced the game executable. These
measurements cover a synthetic draw and launch policy only.

With 553 processes at the median, the Steam shader scan used 4.82 ms
of CPU time per pass, down from 11.05 ms across 60 interleaved pairs.
The installed service recognized a simulated Flatpak Steam scope without
a native Steam client. A stand-in compiler went from nice 0 to 5 and
from 20 to 16 logical CPUs. An unrelated process retained all 20.

The installed Files preview followed bookmark additions, renames and
removals while running. Opening the pinned folder from This PC, jumping
to an ancestor with the Up menu and returning with Back worked in a
disposable profile. The 1,000-file check took 1.14 seconds through
the preview launcher and 1.05 seconds for the native pair, compared with
1.18 seconds for the installed OS (three trials each).

The latest runs passed 297 targeted Python checks and three native Files
tests. A disposable account also verified installation, launch and rollback
with the current system activity module and file picker.

## Steam graphics and game startup

The Steam shortcut, Big Picture, the optional system startup entry and
Games now use the same GPU policy. The client keeps its initial selection
in the tray and may keep the GPU awake. Native Steam games with the
Monet launch option check again at Play. The temporary Performance power
profile still follows focus.

On the development laptop, an isolated launch test used the installed
desktop entry, the optional startup template and the Games request for
app 730. It ran the image's
Bazzite Steam launcher and Valve's `steam-launch-wrapper` with a stand-in
client and no network access. All three paths rendered 120 Vulkan frames
on the RTX A500 on a private Wayland display. The OpenGL workload also
used the A500. With Game boost off or an explicit integrated graphics
selection, the OpenGL workload stayed on Iris Xe.

In a separate private session, a simulated game coming to the front
reduced a new compiler worker's CPU allowance from 20 to 8, then back
to its normal 16 when the game lost focus. The game and an unrelated
process retained all 20. This test exercised the installed policy and
real process affinity with simulated window events.

## Frame timing during Steam shader work

The local preview checks for late shader workers in Steam and the foreground
game every 250 ms. It keeps the two-second system-wide scan as a fallback.
Alt+Tab back to the last game and Game boost can request Performance again
as soon as KWin reports focus. The original delay still applies to new games
and to changing other apps' CPU and disk shares.

On the RTX A500 laptop, a private session simulated CS2 focus and Steam
process groups with real Linux processes and the laptop's power service.
For workers started 40 ms after a scan, median time to the eight-CPU pool
fell from 2.05 s to 0.20 s across four trials per version. From the return
focus event to an active Performance hold took 2.35 s before and 0.50 s
after, using three returns per version. Balanced mode returned after exit.

A separate stress test compared the previous preview (`292c23a1`) with
the installed change. It combined nine CPU threads, an offscreen 1280 × 720
Vulkan compute dispatch and 16 concurrent GLSL-to-SPIR-V compiler threads.
Each compiler burst deliberately began just after a scan, when the old
delay was longest. We measured the first 1.75 s of six bursts per version
in two blocks each, alternating which version ran first.

| Median across bursts | Previous preview | Updated preview |
| --- | ---: | ---: |
| 95th percentile CPU + GPU iteration time | 21.6 ms | 6.7 ms |
| Shaders compiled during the burst | 6,770 | 4,132 |

This trades some background compilation throughput during that short
window for steadier rendering. After detection both versions use the same
CPU allowance. Restricting the game to performance cores helped some
lighter workloads and hurt heavier ones, so games keep their full CPU
selection. CS2 match performance and a Windows comparison remain unmeasured.

## Gameplay with no shader compilation

Game boost now gives a busy background app a temporary CPU budget on
external power. On the development laptop an eligible app averaging more
than five CPUs over two seconds can use four while the game stays in front.
Heavy background work can take longer. Leaving the game, unplugging or
turning off Game boost releases the budget. The game keeps all 20 CPUs.

The test compared `6059d421` and the installed preview using the RTX A500,
nine CPU threads and a 1280 × 720 offscreen Vulkan compute workload.
Steam app ID 730, focus and the Steam scope were simulated. The GPU,
power service and app CPU controls were real. We repeated the tests after
restarting TuneD and checked both the laptop platform profile and the CPU
energy preference on every run. Results are medians of six 1.7-second
samples per version and condition, reversing the run order for the second
pair. No shader compiler ran during sampling.

| With a ten-thread background job | Previous preview | Updated preview |
| --- | ---: | ---: |
| Workload iterations per second | 98.7 | 104.8 |
| 95th percentile iteration time | 12.4 ms | 10.6 ms |
| 99th percentile iteration time | 14.3 ms | 11.3 ms |
| Background CPU equivalents in use | 9.9 | 4.0 |

With the background job idle, rates were similar at 159.2 and 159.8
iterations per second. The 95th percentile increased from 6.8 to 7.2 ms.
There was no clear gain on a quiet desktop. The load test varied between
runs, and the laptop's package throttling counter increased during testing.

These are short synthetic tests. They do not measure displayed frames,
input latency or in-match CS2 FPS. Each run restored Balanced power,
the original CPU weight and unlimited background CPU time.

Monet also spreads the process checks across its existing timers. Across
80 paired sweeps of the live process list (median 585 processes), median
CPU time for the busiest check dropped from 4.68 ms to 1.21 ms. Total CPU
time per two-second sweep rose from 4.70 ms to 5.17 ms. Main-thread CPU
pinning and restricting simulated Steam web workers to efficiency cores
gave mixed results, so neither change is enabled.

## Quiet desktop and CS2 timing

The native Steam helper requests tighter sleep timing for the CS2 client
when Game boost automatically selects dedicated graphics on external power.
It preserves the game's resolution, graphics options and frame limit.
The installed helper and the version from `f701bc45` each launched a test
program through Steam's `steam-launch-wrapper` four times. The runs used
the order ABBA then BAAB, with app ID 730 and a stand-in game command.
The parent kept its original timer slack. A new thread in the probe
inherited the launch setting.

A disposable Steam profile also exercised the installed shortcut and
launch option with a stand-in client. Simulating battery, AC and battery
again selected tighter timing only for the middle launch. Game boost off,
a manual GPU selection, tools and dedicated servers kept the default.
The profile stayed unchanged during play.

| Quiet desktop test | Previous preview | Updated preview |
| --- | ---: | ---: |
| Short waits, median wake-up delay | 68 µs | 17 µs |
| Short waits, 95th percentile delay | 92 µs | 40 µs |
| Short waits, 99th percentile delay | 190 µs | 119 µs |
| Paced CPU and GPU cycle, 95th percentile | 16.938 ms | 16.897 ms |
| Paced CPU and GPU cycle, 99th percentile | 17.004 ms | 16.952 ms |

The first three rows pool 4,800 sleeps per version, alternating 0.25,
0.5 and 1 ms. The last two pool 512 cycles per version after warm-up.
Each cycle ran nine CPU threads and a 3840 × 2400 offscreen Vulkan
compute workload on the RTX A500, then waited for the rest of a 60 Hz
interval. Only the test used that interval. Both previews ran on
Performance and the laptop returned to Balanced. The CPU package
throttling counter rose from 330 to 440 across the combined test.
The cycle-time gain was small. CS2 was unavailable for a live match,
so displayed frame times and any FPS change remain unverified.

In a separate test, 32 paired checks of unchanged audio activity took
a median 35.6 ms with two direct queries and 0.056 ms reusing the list.
This measures time spent in the priority service. It does not translate
directly into time saved per frame. Silent playback starting and ending
invalidated the list. Simulated recording events did too. The installed
listener stopped after each of 12 rapid returns to a game and stayed
off through 48 brief focus changes.

## Thermal checks during play

Game boost now reacts to two signals. A new increase in CPU package
throttling time halves the allowance of eligible busy background apps
for 30 seconds, down to a minimum of two CPU equivalents. The ThinkPad's
usual allowance is four. A restriction from the power service cancels
Monet's Performance request, including a request still being processed.
The installed helper was tested against a disposable ten-thread app
with a simulated counter advance and power warning. The real CPU quota
went from unlimited to four, two, four and back to unlimited. The test
advanced the cooling deadline for the return to four. The foreground
process retained all 20 logical CPUs.

On this laptop, eight three-second samples alternated four and two CPU
equivalents for that background workload, reversing the order halfway
through. The foreground test used nine CPU threads and offscreen Vulkan
compute at 3840 × 2400 on the RTX A500. These are medians across the
four samples per setting. The test applied both budgets directly and saw
no new thermal events during those samples.

| With a busy background app | Four CPUs | Two CPUs |
| --- | ---: | ---: |
| Workload iterations per second | 93.1 | 96.3 |
| 95th percentile iteration time | 11.62 ms | 11.16 ms |
| 99th percentile iteration time | 12.16 ms | 11.90 ms |

A separate temporary test compared stock boost to performance-core
ceilings of 4.5 and 4.7 GHz on cores rated for 5.0 and 5.2 GHz. The
efficiency cores stayed unchanged. Across four three-second samples per
setting, the continuous workload ran at 97.7 and 97.1 iterations per
second respectively. Neither setting recorded new throttling.

Repeated launches through Steam's wrapper reproduced the spikes. Four
launches at each setting, with an app 730 stand-in and a 60 Hz target,
recorded 264 ms of package throttling at stock and 109 ms with lower
ceilings. Across 512 paced cycles per setting, the 95th percentile was
16.87 ms in both cases. The thermal counter includes launcher work
outside the measured cycles. The test restored and verified the original
CPU limits, Balanced profile and automatic fan control. No frequency
ceiling or game CPU restriction ships. These checks do not establish
an FPS change in CS2 or a temperature improvement in a live match.

## Power profile reliability

During repeated switches, TuneD's device subscription worker failed while
the desktop still reported Performance. A separate local monitor reproduced
a registration failure after 56 cycles of block, network and SCSI device
subscriptions. The image fix installed just three filters across 1,000
cycles in the same test. The installed package remained unchanged. A
temporary read-only service mount applied the fix on the development laptop
until reboot. A live test verified the Performance and Balanced transitions
in the platform profile and CPU energy preference, with no remaining hold.

During the thermal comparison, a second issue left Performance saved
after a temporary request ended. The laptop was returned to Balanced.
The image now filters matching ACPI notifications in the affected
TuneD profile bridge. Replaying a matching notification against the
vendor method cancelled 1,000 of 1,000 simulated holds. The patched
method retained all 1,000 and respected subsequent power-saver requests.
A separate read-only mount previews this change until reboot. The base
profile stayed Balanced across subsequent live holds and releases.

On this ThinkPad, `tuned-adm verify` still reports differences from the
Balanced preset for the conservative governor module, SATA power management,
the boost attribute and energy bias. These were also present before the
temporary mount. Intel P-state reported `no_turbo=0`. The complete image
still needs an upgrade and hotplug test.

## Changing power while Steam stays open

With Game boost enabled in Automatic mode, start Steam from Monet.
You can install a game, plug in and press Play without editing launch
options or restarting Steam. On supported hybrid laptops the client
starts with a dedicated graphics preference, including on battery.
New games inherit it immediately. This can shorten battery life.
Turn off **Settings → Games & Controllers → Steam on battery** to limit
that preference to clients started on external power. The switch takes
effect the next time Steam starts. Flatpak uses this client preference
throughout the session. A running game keeps its GPU.

When native Steam starts, Monet adds a launch option for installed games
with empty options in the last active local profile. It saves the original
as `localconfig.vdf.before-monet-graphics` with owner-only permissions.
It skips active clients, ambiguous profiles and custom options. These
configured games recheck power at Play, so plugging in or unplugging
before the next game launch can change GPUs with Steam still open.

Offline tests started a stand-in client on simulated battery through
both the installed Steam shortcut and Games. A new game manifest appeared
after startup. With simulated external power, a test workload launched
through Valve's wrapper without any per-game option used the RTX A500 for
OpenGL and 120 Vulkan frames. The client PID and profile stayed unchanged.
A configured game used Iris Xe on battery before and after that launch.
A separate first-install test started with no profile or game manifests.
On simulated battery the new workload used the RTX A500 for both APIs.

With Steam on battery disabled, the new game's OpenGL test used Iris Xe
when the client started on battery and the RTX A500 when it started on
external power. Vulkan applications could still select their own device.
Physical cable changes and the full signed-in Steam client with CS2 still
need testing.

### Steam Flatpak and foreground apps, 20 December

The development laptop launched the Flathub Steam client through Monet
in a disposable profile on external power. Steam kept the NVIDIA offload
variables after its own update. Two separate Vulkan launches through
the same Flatpak used the RTX A500 for 120 frames each on a private
Wayland display. The client was signed out. Neither run launched CS2.

On the same laptop, four launches through Valve's native wrapper used
a 3840 × 2400 offscreen Vulkan and CPU workload paced at 60 Hz. The
95th percentile cycle time was 16.77 ms without compilation and
16.81 ms with concurrent shader compilation (256 cycles each).
In a second comparison of 512 cycles per setting, reducing the compiler
pool from eight to four logical CPUs cut the 95th percentile by 0.07 ms
but completed about 43% fewer shader jobs. Package throttling varied
between runs. The pool stays at eight on this CPU. Both trials restored
Balanced power.

Fusion's Wine server had triggered Game boost, lowering the scheduling
weights of 17 other apps. The foreground check now recognizes Bottles
Application profiles and still honors explicit game markers. The live
Fusion process passed the new check and retained memory protection.

## Drive navigation in Files

With the default start location, Up returns to This PC from Home, the
system drive and mounted drives listed in This PC. The parent menu shows
the same drive labels as This PC, including suffixes for duplicate names.
It stops at the nearest drive. The shortcut watcher publishes the labels
in a private session file, so opening the menu requires no mount probes.
Custom start folders keep normal parent navigation.

The local address bar now decodes explicit `file:///` links once on
Enter. Previously a link to `USB #1/Hämtningar` looked for a folder
with literal escape codes in its name. The regression check also opens
a folder literally named `100%20` using an ordinary path.

The [desktop checks](TESTING.md#files-navigation-in-099-4) use a disposable
profile with a simulated USB drive. They cover a folder named Hämtningar,
an ampersand in the drive name, changing the drive list while Files is
open, Back, Forward, middle-clicking Up into a new tab and Alt+Up with
Up removed from the toolbar. A separate delayed WebDAV test covers
navigation and cancellation during a remote request.

All three native Files suites passed. The targeted Python run covered
158 checks, including two transfer tests run separately in the local
launcher test image. The What's New check also passed. Installation and
rollback were exercised in a disposable account.

## App downloads and installers

Open a downloaded installer from Files or choose **Open installer…** in
the Store. A Flathub reference opens the matching catalog entry for
review. Only the catalog's own app and branch go into the existing
download queue after an Install click. Monet ignores keys, suggested
remotes and runtime URLs in the file. Other HTTPS repositories and
standalone Flatpak bundles have a separate review step through Bazaar.
Pasting a Flathub link or a simple Flatpak install command in search looks
up the app without executing the text.

Recognized Windows installer names can suggest a matching app. The name
doesn't establish the publisher's identity. Other Windows programs keep
the existing program chooser. Searching for Fusion 360 offers Autodesk's
Windows installer, [browser access for eligible accounts](https://www.autodesk.com/support/technical/article/caas/tsarticles/ts/4GAYwrd9SV4MJlh68wUATv.html)
and the [community installer in Bottles](https://github.com/bottlesdevs/programs/blob/main/Software/fusion.yml).

On the development PC, the Store opened a VLC reference from Flathub
through both the desktop file association and the file picker. In an
isolated user installation, the installed Store worker installed and
removed a test app from a temporary local repository. A temporary
download of Autodesk's installer was identified as a Windows executable.

The Store previously downloaded related Flatpak components but could skip
them during offline installation. On this PC, Bottles 67.12 reported
success while both Wine runners failed to create a bottle. The 32-bit
loader was missing. The worker now carries the runtime references and
language subpaths from the download plan into deployment and checks the
result. **Repair** resolves missing components against the installed
Flathub app commit. It leaves the app and its settings in place.

The [isolated extension check](TESTING.md#store-installation-and-repair-in-099-4)
reproduced the omission with the previous worker. The new worker passed
both fresh installation and repair. On the laptop, Repair restored the
Wine components, and Bottles created an Application bottle using
Soda 11.0-10. The community installer under **Bottles → Autodesk
Fusion 360 → Install Programs…** installed WebView2 and Fusion.

On 20 December, the community shortcut exited during startup. The
development PC reached **Welcome to Fusion → Sign In** using the
`FusionLauncher.exe` next to `FusionLauncher.exe.ini` in
`C:\Program Files\Autodesk\webdeploy\production`, with launch arguments
cleared and **Settings → DLL Overrides → bcp47langs** set to **Disabled**
in this bottle. The other copy of the launcher sits in the build
directory alongside `Fusion360.exe`.

The desktop portal timed out and the fallback shortcut stayed inside
the Flatpak. The icon download contained an HTML redirect. This account
has a local Applications shortcut using the bundled Fusion icon and a
separate, hidden browser return handler for Autodesk Identity Manager.
The experimental **Finish Fusion setup…** action offers the same changes
after a review. It checks for the dedicated Application bottle, the
launcher and its target again when the user confirms. It refuses to edit
a running bottle or replace another browser handler. Browser return is
off by default. Existing Fusion shortcuts are rechecked before launch.

The installed Store completed the review in a disposable profile with
the original bottle settings and a copy of the launcher layout. The
test verified the backup byte for byte, the compatibility setting, the
shortcut and its icon fallback. It left browser return disabled and did
not start Wine. The real installation remains at Autodesk sign-in.

Before calling this a complete setup, repeat the install on a fresh
account. Verify the browser return after Autodesk sign-in, opening
and saving a design, relaunching, and the shortcuts after a Fusion
update. The identity manager path contains a build identifier.

## Package checks

The local Linux and Windows packages passed archive and checksum checks.
An offline container installed the 0.9.9-3 Linux package and upgraded to
the 0.9.9-4 candidate. The existing MIME preferences survived, the editor
entry points resolved and 767 QML and JavaScript files compiled. This
exercise covers the application packages only.

On 21 December, both archives matched their source packages, including
2,266 Linux files and 22 Windows files. The USB utility passed its checksum
check. The upgrade also verified Disk Usage, the Task Manager history
defaults, Spotify's Full efficiency setting and the local account dialog.
All 29 language catalogs include the numbered graphics device label.

Notch Settings keeps the minimize, maximize and close buttons clickable
when the header moves around a screen cutout. The resize handles follow
the new button positions even if the window size stays the same.

The Games library registered WineMine in a disposable Wine prefix on the
development laptop. Two launches on external power requested NVIDIA
offload. Both accepted input and closed normally. Monet detected both
game processes for Game boost and memory protection. The private display
test checks the launch settings and game detection. It does not measure
3D performance.

## Before publishing a beta

- Verify the signed draft, boot the installer and test a full OS upgrade
  from 0.9.9-3. Check both image variants and the Windows tools.
- Repeat rapid notch navigation with a touchpad and time lid and keyboard
  wake on the laptop.
- Launch CS2 twice through signed-in Flatpak Steam. Compare frame times
  with and without concurrent compilation and with Windows at matching
  settings. Change power sources with Steam already running.
- Repeat the Files checks with a real removable drive and the upgraded
  account's own toolbar and language settings.

---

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

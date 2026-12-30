# Monet 0.9.9-6 beta development

This beta builds on [0.9.9-5](https://github.com/JonathanWenell/Monet/releases/tag/v0.9.9-5). To update an existing Monet installation, turn on **Settings → Updates → Show beta versions**, choose **Install beta**, then restart.

[What changed](../RELEASE_NOTES.md) · [Windows recovery](INSTALL.md#repair-or-reinstall-windows-without-a-usb-stick-in-the-099-6-beta) · [Test procedures](TESTING.md)

## What to try

- Back up your Windows files. Restart into the beta, open **Settings → Play on Windows** and try **Repair Windows…** if startup is broken. Once Windows is available, choose **Restart in Windows**. Check that you can sign in and use **Back to Monet** to return. **Reinstall Windows…** is a separate, destructive option. It erases the Windows partition and clears the reserved setup partition. Test it only on a backed-up installation you intend to replace.
- In Files, use both layouts. Narrow the window, switch tabs and transfer a file to another drive. Check the download destination after restarting Files.
- In Zen, save a file outside Downloads. Minimize Files and click the folder beside the download. Check that Files comes forward with the saved file selected.
- Use a trusted AppImage in a temporary folder. Cancel the installation review first. Confirm the original is unchanged, then install it and open the copy from Applications.
- On the OS image, open **Settings → Security → Download protection**. Check the definition date, save a text file and a ZIP in Downloads and choose **Scan now**. Check the last scan time and review any incomplete files. Try reopening the same installed AppImage during another scan. Follow the [download protection checks](DOWNLOAD-PROTECTION.md#release-checks) for the full test.
- In Disk Usage, scan a drive, add a file, then refresh. Check **Changes**, **Space details** and **Cleanup ideas**. Review the selected file before confirming anything.
- Start an app from **Pinned** and open the menu again while it loads. Check that only the starting app has a spinner. Switch to **All apps**, then search for a file and close the menu. Check that the spinner disappears after the app opens.
- With a saved test design in Fusion, close the last floating tool, change focus and restore the window. Try restoring at a different size. Record whether the entire window goes dark or the toolbar stays visible. Check that the original model returns without moving it.
- Resize Fusion with and without Measure open. Record whether the toolbar stays visible, how long the canvas takes to return and whether every body matches the design browser. Reopen a local archive and check that its solid bodies appear alongside imported meshes.
- After a normal exit, reopen Fusion while its background services are still running. Check for one responsive editor. On AC, verify that Monet releases its temporary performance request after startup or an early editor exit.
- Move Settings, Store and the applications menu between displays with different scales. Check the title bar and search field stay reachable. Disconnect the second display and check again.
- On battery, click **Keep awake** in the notch. Wait for the desktop to confirm it. Open **Time**, choose the arrow beside **Keep awake** and set a 30-minute timer. Check the same countdown in **Settings → Power & Sleep**. End it and check that normal dimming resumes. See [battery and display checks](TESTING.md#keep-awake-on-battery).
- Search for **Monet Health** in Settings. Run the check, review the report, then run it again in the same window to see the change in used space. Follow the links to the detailed pages. Check that unavailable readings are clearly labeled.

## Known Fusion display issue

After a long session, a design can show a black canvas or a leftover Home view even when the toolbar works. In a laptop test, reopening the file in the same session did not help. Quitting Fusion normally and reopening the saved design restored the model. **Save your work and confirm it is saved before quitting.** If you cannot confirm a save, keep the editor open. Avoid force-quitting Fusion or stopping Wine. See [how to record a redraw problem](TESTING.md#live-fusion-redraws).

---

# Monet 0.9.9-5 beta development

This beta builds on [0.9.9-5 beta 7](https://github.com/JonathanWenell/Monet/actions/runs/52353706576).
When the [beta downloads](https://github.com/JonathanWenell/Monet/releases) are available,
open **Settings → Updates**, enable **Show beta versions** and choose **Install beta**.

## Fusion local preview after Beta 8

The Monet shortcut limits shader compilation to four workers per graphics
device at most and requests a short, synchronized frame queue. This applies
to the standard X11 and DXVK 3 setup. Custom rendering settings and the
saved Bottles profile stay intact.

On AC power the launcher can request Performance for up to 40 seconds
while Fusion loads. It starts only from Balanced with no other profile
hold. Unplugging, a thermal warning or a manual power change ends the
request. Opening an existing window or returning from sign-in skips it.

On 29 December 2026 the full interface took 54.5 seconds before tuning,
59.9 seconds in the first graphics trial and 32.7 seconds with the revised
graphics settings and temporary boost. Sign-in time also varied between
runs. These were individual launches on one laptop.

When floating tools are in use, Monet asks Wine to repaint the visible
editor after a window change, including a restore or a tool closing.
The live window responded to repaint requests. The intermittent black
window during editing still needs confirmation with a real design.

## Beta 8 storage changes on 29 December 2026

Files, Disk Usage and Settings use one decimal place for drive capacities
in GB and TB. A folder scan reads the snapshot list once for both the
dates and the search exclusion status. Opening a measured subfolder in
Disk Usage reuses the scan results.

Both OS images use the same hourly backup job. It skips the desktop search
database, app caches and Trash for every account. This also covers a busy
index during an upgrade and accounts with file search turned off. There is
no migration command to run. The job leaves old recovery points intact
and uses the existing retention schedule.

After the first hourly copy, **Settings → Backups** confirms which data
the new version skipped. **Settings → Storage** still counts any search
index blocks held by older versions. These can take up to nine weeks to
expire. Reducing the live index is a separate, optional action.

The image build checks the installed backup helper against sample
documents, app data, settings and disposable files. It also checks the
hourly timer and Baloo startup hook in the assembled image.

On 29 December, the image installer passed these checks in disposable
AMD/Intel and NVIDIA containers using the local 0.9.9-5 binaries. Both
copies of Settings showed the backup change under What’s New. All 173
targeted tests passed. A separate Btrfs VM verified that after remounting,
the new version was read-only and the original files and older version
still held their data. These checks cover the candidate package. The
signed beta images still need release qualification.

## Beta 7 candidate checks on 28 December 2026

The Store now releases its busy state if a download or Fusion settings
worker cannot start. A failed CPU inventory no longer drops Steam's
background limits. With disposable workers on a 20-thread machine, the
shader and download workers kept their four-thread limits through the
failed read and recovered their original affinities on exit. Both Intel
and NVIDIA returned a rendered frame. CS2 frame times and voice quality
during a download still need a live game and call.

In private KWin sessions, minimized Settings and Store each used less than
one millisecond of process CPU in separate 12-second samples and reopened
successfully. Two minimized Fusion editors together averaged 90% of one
logical CPU over 60 seconds during testing. WebView2 accounted for 36
percentage points. This measurement includes Wine and Autodesk helpers
and does not establish a performance improvement or a battery saving.

The Windows download paths now verify complete transfers even if the
connection closes with an error after the last byte. The USB maker passed
31 Windows-target tests under Wine and nine simulated download cases.
On a 16 GB virtual USB drive, the current writer booted the verified beta 6
Setup ISO to Hello with Secure Boot enabled. A separate Windows 11 drive
reached language selection. Both trials recorded zero failed USB reads.
Repeat the Setup check with the signed beta 7 ISO before publication.

## Getting to Windows from Games

**Install Windows…** opens the setup page even on a Monet-only install.
Without an installer reservation, the drive check can offer a suitable
unallocated extent at the end of the Monet disk. Preparation requires the
updated OS helper, administrator approval and matching drive and partition
identities. Existing partitions are never resized. When a possible Windows
volume is present, **Find Windows…** offers the existing boot repair and
restart flow with confirmation.

After a setup request, Settings waits for a new status before offering
another install. A failed check keeps the last progress and retries after
one second. During preparation, Settings reads progress on a worker thread
while the installer holds its lock. An incomplete record, a released lock
or a terminal percentage sends Settings back to the full status check.

On the development laptop, 24 paired checks of a simulated installation
with a private lock and progress file took a median 159 ms per full helper
request and 0.72 ms per progress read. The measurement covers the Settings
request and reply. Download and installation times remain unmeasured.

Games finds **ROB RUN** by name before it is in the user's Steam library.
The store and download actions stay in Monet. **Restart & Install** passes
the game ID to Windows Steam through Monet Bridge. Shared-library guidance
explains how to reuse an existing download.

Testing covers the Settings and Games flows with simulated system actions
and a real GPT append on a disposable sparse file. A physical Windows
installation, restart and ROB RUN session still need verification.

## App startup and idle checks on 28 December 2026

Find files keeps the current path visible while it waits for the user to
choose a location. It reuses the folder list until the bookmarks or
standard folders change. In five offscreen folder changes with 3,000
synthetic pins, median time fell from 298 ms to 1.6 ms. With 15 pins
it fell from 5.3 ms to 1.6 ms. Search and disk traversal are separate.

In six paired launches per case on a private KWin display at 190% scale,
the search field first painted in a median 1,073 ms instead of 1,179 ms
with 15 pins. With 300 pins it took 1,158 ms instead of 1,114 ms. Other
tests were running, and the startup difference was inconsistent. Opening
the location menu for the first time now includes loading the pins.
That call took 11 ms instead of 4 ms with 15 pins and 42 ms instead
of 9 ms with 300 pins.

Now Playing stops the progress timer while the session is locked or
the display is off. In a private Plasma session near the end of a track,
each 3.2-second hidden interval issued zero position requests, down
from three. On return the player caught up within 86 ms in both tests.
Playback continued throughout.

When the last voice app closed during shader compilation, Game boost
made 902 executable checks instead of 1,804 in a 902-process replay.
If a game appears before Steam assigns its process group, Monet retries
once after 150 ms. It checks the original process identity and waits
the full two seconds before boosting. In a simulated CS2 launch the
compiler and download workers used four of 20 CPUs, Discord kept its
priority and the helper restored its changes at the end. A separate
launch test kept one Steam environment across simulated battery, AC
and battery states. It selected the default, dedicated and default GPU
in order and preserved a manual override. Physical GPU selection and
frame times still need testing.

Opening Storage directly now starts the drive inventory and space reads
after the first window frame, while the page is still loading. A queue
containing any other request, including a drive change, waits as before.
Each run made one inventory request and one grouped space request.

| Median time to the populated Storage page | Previous preview | Installed preview |
|---|---:|---:|
| From controls ready, warm cache | 245 ms | 130 ms |
| From launch, warm cache | 1,290 ms | 1,235 ms |
| From controls ready, empty app cache | 259 ms | 129 ms |
| From launch, empty app cache | 1,967 ms | 1,554 ms |

These were alternating fresh launches in a private KWin session with a
test drive service returning an empty inventory. The wait after the
controls appeared fell in all nine warm and five empty-cache pairs.
First-frame times varied. Real drives and cloud services can take longer.

The Store now waits for the active catalog view to update and submit a
frame before saving a rebuilt cache. With Home deliberately delayed, an
earlier swap used to release the writer 189 ms too soon. Four fresh
catalogs in the installed preview all drew first and all four second
launches reused the cache. Opening Installed directly skips the wait for
Home. A two-second fallback still releases the worker if rendering stalls.

Weather created no hidden forecast rows at startup or across three
simulated lock and wake cycles, down from 13 and 39 respectively. In
one panel run the first opening took 41 ms instead of 21 ms. Subsequent
openings took a median of 5 ms, up from 4 ms. Weather still refreshes
its shared data while the detailed view is closed.

When an unrelated editor inherited an old Steam process number in a
simulation, executable checks per cycle fell from 901 to zero on the
desktop and from 922 to zero during a call. Starting Steam still enabled
the fast checks. Game performance was outside the scope of this test.

When one saved Files window matches the owner and active folder of the
only returning window, both restore paths allow about six seconds for
its tabs to load. They still verify the complete layout. Both installed
helpers kept one window at five seconds of simulated delay and rejected
an unrelated folder. If the tab state never arrives, recovery can still
open another copy. Separate tests with the installed Dolphin in a private
session matched paths containing accents, spaces, a hash and a percent sign.

Applications now checks each window title once as search results arrive
and once when it sorts them. Six task changes during a search with only
folder results caused zero extra sorts, down from six. Pressing Enter
as a matching window appeared or disappeared opened the correct result
in both tests. Separate English and Swedish Plasma sessions each launched
a test shortcut exactly once.

The table gives median elapsed time from the first incoming result
to the menu sending the launch request with Enter already pressed.
Each version ran ten times per case with 80 simulated windows, 20
existing folder results and one incoming installed app. The busy case
also inserted 40 window matches ahead of the app.

| Incoming results | Previous menu | Installed preview | Window title reads |
|---|---:|---:|---:|
| App alone | 8.24 ms | 7.45 ms | 0 in both |
| Window matches and app | 42.85 ms | 15.62 ms | 12,800 → 160 |

These tests used the menu's Qt filters and synthetic task metadata.
They exclude the time the app itself takes to open.

With individual app volumes hidden, 12 volume changes on a private
PipeWire stream produced zero hidden mixer updates, down from 12.
Speaker and microphone changes still arrived. The Sound panel also
passed checks with the mixer missing, the screen locked and the
display asleep.

When eight PDFs took three extra checks to appear among 160 simulated
processes, Monet scanned the process list 12 times, down from 40.
Command line reads fell from 6,400 to 1,952. Each launch still checks
for duplicates independently. During recovery each window must still
match the live process, session and documents.

In 490 simulated Steam startup cases with 70 threads, the median wait
for a second check of a worker's name fell from 2 seconds to 1 second.
The longest wait fell from 3.5 seconds to 1.75 seconds. This change uses
the existing timer during games and calls. Game frame times and
whole-system battery use remain unmeasured in these checks.

Settings keeps all sidebar labels and keyboard targets available. It
loads artwork within one row of the viewport and keeps it for the life
of that list. Loading all swatches asynchronously left 25 images
unfinished at the first paint in one test, so the final version still
loads nearby artwork synchronously. Direct launches of Light & Wallpaper
and Updates both drew 15 sidebar images instead of 24 at 190% scale.
All 15 were ready before the first paint in four starts per page.
The installed sidebar matched the previous version pixel for pixel in
the scroll area, excluding the moving scrollbar, at 15 positions each
at 100%, 125%, 150%, 175%, 190% and 200% scale. The 200% test used
right-to-left layout.

With the other suites stopped, fresh Settings processes in private
KWin at 190% scale and warm caches produced the following medians.
The timing ends at a frame after the initial page data settled.

| Page | Previous | Installed | Faster launches |
|---|---:|---:|---:|
| Light & Wallpaper | 1,127 ms | 1,071 ms | 7 of 9 |
| Updates | 1,090 ms | 1,026 ms | 3 of 6 |

Light & Wallpaper's first frame took 840 ms, down from 924 ms.
Updates used about 1% more instructions through the first frame and
about 1.4% fewer through the populated frame. The timing advantage
on Updates varied too much to call it consistent.

The standalone Brightness and Night Light controls keep their
30-second refresh while closed. In private Plasma, each requested
only its own status. With simulated services, Brightness started
five utility commands and Night Light started two, down from 14
each. Opening Brightness still checks the keyboard backlight. These
counts do not measure total idle power.

Games reuses the download queue state until the library changes.
For 2,400 simulated entries, including 120 installed games, returning
to the window and receiving an unchanged answer used a median 4.24 ms
of GUI thread CPU time, down from 7.63 ms. With a download, the
medians were 3.89 and 4.90 ms respectively. Each return still read
the library once. These are medians of three runs of 23 returns.
The test excludes time in the launcher and in games themselves.

At sign-in, Kate and KWrite can share a window check with other apps
before examining their documents. In both installed previews a pair
of editor windows recovered after one missed window-manager reply.
Two missed replies left the saved session available for Retry. Retry
also recognizes a matching launcher while the editor starts. Only
verified windows and document state count as restored.

Settings reads update history while it checks the installed OS. If
the list of recovery builds is incomplete, the running version label
can use the same replies. Restart and rollback still require validated
data. The next visit checks again.

In 15 alternating pairs, the installed helper returned all five answers
in a median 140 ms, down from 182 ms, with identical data. In nine
fresh windows with warm caches on private Wayland at 190% scale, the
median first frame took 1,090 ms versus 1,080 ms before. The first
frame with complete data took 1,309 ms versus 1,371 ms and improved
in four pairs. With 300 ms delays on both the journal and OS status
requests, complete data appeared sooner in all six pairs, in a median
1,294 ms versus 1,606 ms. Compare timings within each test only.

With an empty app cache for each launch, the median time to the
complete page went from 1,891 to 1,809 ms. Only three of six pairs
were faster. In a separate four-pair test, removing the Settings
sidebar artwork saved about 4% of user-space instructions through
the first frame. The installed version keeps the artwork.

While Bluetooth detail is open, Quick Settings reads Bluetooth alone.
In 6.4 seconds on private Plasma, both versions requested two refreshes.
Replaying the requests with simulated services reduced utility calls
from 28 to two. Live device updates and the three-second retry remain
active. This measures background work with the panel open. Whole-PC
power use still needs measurement.

Files keeps the saved tabs pending while a matching launcher starts
Dolphin. Both installed previews retained the session past the first
400 ms check with a delayed launcher. A launcher alone cannot confirm
that a window and its tabs were restored.

During simulated Fusion startup with 49 Wine processes, the ten
window checks used a median 10.6 ms of CPU time in total, down from
19.3 ms. Their timing and choice of window stayed the same. This
test excludes startup of the Autodesk editor itself.

Disk Usage wakes for capacity, progress or completion and keeps a
deadline for unresponsive drives. A simulated 1.5-second stall fired
the old timer 47 times. Both local previews fired it zero times.
When a reader finishes after cancellation it can free a slot for
the newest scan. Stopping a scan preserves a pending check of
whether the selected item can go to Trash.

The scanner now checks cleanup rules once per directory. In 11
alternating pairs on a generated tree of 48,324 entries, median
scanner CPU time fell from 327 to 249 ms. All 11 pairs returned
identical reports with lower CPU time. In nine pairs of fresh processes
on private Wayland at 190% scale, median time to paint the completed
list fell from 1,222 to 1,163 ms on this tree but rose from 803 to
843 ms for 23 files. The faster run varied across pairs. Starting
the scan before Qt initialized gave no consistent improvement in
six more pairs, so the window still starts its own scan.

With the window already open on the same 23 files, the median time
from pressing **Refresh** to painting the populated table fell from
43.7 ms to 21.2 ms in Files and 18.6 ms in Settings. The test ran
25 times on each installed copy between two batches of 25 on the
previous version. It measures the widget paint event on the private
desktop and excludes the final display refresh.

The Store suspends its waiting animation and defers download list
updates while minimized or hidden. An unfocused window that is still
on screen keeps updating. In a private Qt session, the minimized
meter moved 75 times in 1.17 seconds before the change and zero times
after it. The restored meter moved 75 times. With 100 simulated jobs,
the hidden list skipped 40 intermediate updates and caught up on
restore. These measurements cover the interface. Downloads continue.

New PDF windows share the desktop window check with Files at sign-in.
Restoring eight PDF windows plus Files took two compositor snapshots
instead of ten in a simulated session. Each PDF still needed an
independent document and page check. With three PDFs and one missed
reply, all three recovered. Two missed replies kept each window
available for Retry.

In a 20-CPU simulation with thermal limits active, a temporary read
error let a renamed shader compiler use 16 CPUs instead of two. A
separate missed Steam read briefly let a download use all 20. The
installed helper kept each worker on its original two CPUs through
ten checks spaced 250 ms apart. It made no extra scheduling changes
or recovery writes. Live CS2 frame times and battery use are unmeasured.

Games can receive separate focus and visibility events when its window
returns during a download. It starts the first check immediately and
lets the matching event share that work for 150 ms. In a private Qt
session with a simulated download, three restores and two hide/show
cycles requested 15 helper calls, down from 25. A manual refresh or
another focus change still starts a fresh check.

Storage keeps listening for drive changes while hidden. A change
immediately disables the old list and clears the previous USB result.
The inventory waits until the page is visible again. A real Settings
window with simulated devices made one initial request instead of two.
Four separated mount changes while hidden triggered zero scans, down
from four. Restoring the window triggered one scan. A second hide and
restore with no changes triggered none.

Files starts the isolated preview reader as the dialog opens. It creates
the view needed for the result, and the reader skips desktop theme
plugins. Folders show names even when the listing contains no file
sizes. A folder with exactly 250 visible children no longer reports
that the preview was shortened.

The following times run from starting the command to the first paint
of the content widget. The test launched fresh processes in a private
Wayland session at 190% scale on four logical CPUs. These are medians
of nine pairs in alternating order with temporary files. They exclude
the shortcut dispatch in Dolphin and the final display refresh.

| Space preview | Previous | Installed | Faster pairs |
| --- | ---: | ---: | ---: |
| JPEG | 1,110 ms | 670 ms | 9 of 9 |
| PDF | 1,214 ms | 736 ms | 9 of 9 |
| Plain text | 748 ms | 685 ms | 9 of 9 |
| Spreadsheet | 788 ms | 636 ms | 7 of 9 |

The reader returned identical data for the test photo, PDF,
presentation, spreadsheet and text document in Files and Settings.
The blank dialog sometimes appeared later, particularly for PDF
previews. The measurements above track the first usable content.

The previous local Files preview fell back to the system version
after a library update. In a clean profile, Selection Mode intercepted
Space. The saved shortcuts on the development PC hid this conflict.
The rebuilt Dolphin 26.12.0 preview passed with both profiles, including
opening a folder with Space and renaming a file with spaces. The test
checked the loaded executable and library.

The refreshed Activity plugin matches this PC's installed plugin.
When the file picker library also matches the OS byte for byte,
the preview launcher uses the system copy and avoids restarting
Python. In 22 alternating pairs the Settings launch step through
window reservation and preview validation took a median 72 ms,
compared with 144 ms with an identical private library. This measures
the preview launcher before Qt starts. The comparison excludes window
rendering and applies only to account previews.

Fusion's Wine runner already selects ntsync here. In an isolated
Windows wait test, the client and Wine server together used 15.64%
of one CPU core with the default, 15.75% with fsync and 16.55%
with server waits. The test simulated a mix of timers and signals.
Other patterns gave mixed results. Fusion's synchronization settings
remain unchanged and its minimized CPU usage still needs attention.

The upgrade dry runs now finish with the older mixed preview receipts
on this PC. They skip three runtime cache entries and preserve a
directory that replaced an old link. Removal and rollback were tested
only in disposable profiles.

An expired timer on a hidden copy of the notch produced 99 clock
updates in a one-second test. The installed preview produced zero.
An active hidden timer still finished once. The test replaced the
ring command and checked the visible countdown and stopwatch separately.

During a simulated 1.6-second burst of stream changes at game launch,
audio list commands fell from 28 to 8. The first retry still runs
after 75 ms. Repeated stale responses can now delay the next check
by half a second before background limits are applied. In this test,
the final answer arrived 204 ms after the burst, up from 72 ms. The
deadline for releasing existing limits during a call is unchanged.

Zen recovery accepts one confirmed profile window after the user
switches to normal startup. In a simulated two-window retry, the
check finished at 0.4 seconds instead of timing out at 25.2 seconds.
An unreadable preference or partial tab restore still allows retry.

The desktop launcher shares one pass over Plasma's window list among
apps that are still opening. It stops scheduling these checks when all
launches settle. While waiting for Wayland activation it can discover
an existing window or a launch from elsewhere. It raises the window
or follows that launch. Repeated requests for a single-window app
share one job, even from **New Window**. Apps that allow another
window still honor that request.

On the development PC, two release builds ran in private sessions
with real KDE launch jobs and a simulated task model. Each run used
96 unrelated windows and one or two unmapped app windows. After 100
warm-up updates, each run averaged 1,800 model resets. These are
median update costs across 11 alternating pairs. App startup and
first frame times are outside this measurement.

| Apps opening | Previous | Updated | Faster pairs |
| --- | ---: | ---: | ---: |
| One | 109 µs | 83 µs | 10 of 11 |
| Two | 227 µs | 84 µs | 11 of 11 |

When the first of two windows appeared, the launcher read 98 desktop
IDs, down from 194. With the optional microphone and Keep awake tiles
enabled, Quick Settings launched no helpers for the hidden tiles
during 6.4 seconds on Night Light, down from four. Returning to the
tiles refreshed both controls.

The Steam worker checks also cover reused process IDs and a restart
midway through a thermal change. In the simulated recovery test a
replacement worker received its intended eight CPUs, and the user's
two-CPU choice survived recovery. Zen now checks the save time against
the current browser's start with clock-tick precision. A two-window
save 100 ms before startup was rejected and one 250 ms after passed.

Games reads the boot report when the Windows drive is closed. Open
drives and uncertain reports still use the separate reader with a timeout.
This saved one process at launch on the development laptop. Apps skips
unneeded translations in large launchers. It reads the current files
and respects changes to the language, names and visibility. Reading 263
launchers with a fixed, empty activity history took a median 49 ms, down
from 54 ms across 19 pairs. The six locale tests produced identical lists.

The next comparison measured fresh windows through the first frame with
a populated grid. Both versions used the same preview icon, four logical
CPUs, warm caches and a private Wayland desktop at 190% scale. The test
used the local drive report, simulated firmware and ownership responses
and disabled remote artwork. Each row covers ten alternating pairs.

| Library | Previous median | Installed median | Faster pairs | Fewer user-space instructions |
| --- | ---: | ---: | ---: | ---: |
| Games with 260 test manifests | 1,259 ms | 1,134 ms | 8 of 10 | 4.9% |
| Apps with 69 entries | 1,131 ms | 1,118 ms | 5 of 10 | 1.2% |

Both apps executed fewer instructions in all ten pairs. Apps still showed
no consistent improvement in overall launch time. Preloading image plugins
on a second thread made Games slower in a separate eight-pair test, so
the beta keeps the normal image loader.

The notch now requests cover art only for the visible Music tab. Ten
simulated changes requested ten images, down from twenty. Both hidden
tabs together requested zero. The compact cover also skips updates while
disabled, asleep or hidden and picks up the current track when shown.

Steam worker checks still run every 250 ms during monitoring. With two
nested process groups the installed preview used 299 µs of CPU per check,
down from 473 µs. With six it used 508 µs, down from 855 µs. These medians
cover 14 pairs with simulated workers. Game frame rates were unmeasured.
Zen recovery can now find a profile lock within the first 4,096 open
descriptors and stops at a verified match. A two-window test with the
lock at descriptor 603 previously skipped the session and now saves it.

Apps and Games keep one verified library per window. On a refresh they
compare blocks of 64 records, decode changed blocks and check IDs across
the entire result. They still accept the original JSON format. A broken
reply leaves the current selection and last working list available. A
local favorite edit invalidates reuse. Apps also keeps its tiles when the
count stays the same and cancels a held click if the data changes.

With 2,400 generated titles and one changed entry, median UI thread CPU
time fell from 98–114 to 39–41 ms in Apps and from 81–95 to 42–44 ms in
Games. With 260 entries it fell from 35–40 to 6 ms and from about 13 to
9–11 ms respectively. The ranges cover two runs of seven refreshes per
version in opposite orders on one logical CPU. These timings include
processing the helper's reply, excluding scans and rendering. Large
refreshes can still take more than one frame.

Full startup includes the scan and first populated frame. With 69 apps
on private Wayland at 190% scale, the installed preview opened sooner in
two sets of paired trials and later in the other. The ten-pair run saw
about 0.5% fewer instructions through the populated frame. With 260 test
Steam manifests and remote lookups disabled, the quieter eight-pair run
took a median 1,048 ms for Games, compared with 1,067 ms before. The
timing variation is too large to claim consistently faster startup.

When a download grows, the notch keeps the same controls and updates
their size labels. It still checks older files for completion and for
partial downloads with empty placeholders. In private Plasma, 40 size
changes rebuilt zero cards, down from 480. Median process CPU over the
sequence fell from 1,377 to 12 ms across three runs with Downloads open.

Zen window recovery rechecks the last matching process and profile lock
on each successful poll, falling back to a search if ownership changes.
In a two-window fixture with 384 processes and the owner last, 14 polls
needed 397 process inspections instead of 5,376. Switching windows also
uses less CPU to recognize games. In 14 paired trials with 96 simulated
browser processes, median focus-check CPU fell from 4.64 to 2.86 ms and
the game scan from 4.96 to 2.98 ms. These checks do not measure FPS.

Settings → Updates starts one helper for five local checks. The version
and history share the current deployment snapshot when it's valid. If a
damaged recovery entry prevents that check, the version can still use the
running system's identity. Each result appears independently. Changing
the reset choice invalidates pending reads and blocks repeat clicks until
the helper returns. Installation, reset and rollback keep separate commands.

On the development laptop, the median time to the first populated Updates
frame fell from 1,302 to 1,136 ms. Combined process and child CPU time fell
from 1,657 to 1,203 ms. The installed preview finished sooner in eight of
nine alternating pairs after warmup. These were fresh processes on four
logical CPUs with separate warm caches, private KWin at 190% scale and
isolated services. This measures opening the page, excluding network
update checks, downloads and installation.

With the grouped Quick Settings button closed after its initial load,
unlocking started zero helpers in private Plasma, down from two. Reopening
still refreshed both system status and audio outputs. The Wi-Fi page
checks the radio separately and falls back to the full check on failure.
Five isolated runs used a median 211 ms of CPU per radio check compared
with 296 ms for full status. The hidden mixer releases its subscriptions.

Apps and Games now check duplicate string IDs in a lookup table. Games
also reuses visible tiles and ranks each title once when sorting. With
2,400 generated entries, the installed preview used a median 95 ms of UI
thread CPU time for an Apps refresh, down from 167 ms. In Games, sorting
by recent activity fell from 116 to 12 ms and a full progress refresh
from 195 to 73 ms. Each comparison used seven operations on one logical
CPU. Running the previous version first in a separate staged test also
showed a reduction. Full refreshes can still interrupt scrolling. These
measurements exclude the library scan, painting, Steam and gameplay.

Editor recovery validates each window snapshot once for all tabs. The
installed placement helper checked three tabs and their cursors in a
median 270 ms in Kate and 339 ms in KWrite, down from 610 and 597 ms
respectively in six private trials per version. A simulated retry for
149 files needed 14 layout validations, down from 1,054. Turning off
Reopen during confirmation stops pending window placement and subsequent
tab launches.

The Store now looks for both catalogs in the same Flatpak locations
as its list of installed apps. It keeps both paths until the final
merge, even when they match. If Flatpak switches one copy during
comparison, apps in the other copy remain available. Eight offline
launches of the installed preview checked a custom data folder, a
separate personal installation and two installations with identical
or different catalogs. All four cases showed the expected listings
on the first and second launch without requesting a metadata refresh.

On a cache miss the Store picks screenshot sizes in one pass, skips
unrelated keyword translations and checks cached icon paths with
fewer allocations. Ten alternating pairs in private KWin at 190% scale
loaded the same 3,397 apps with empty caches after a warmup pair.
While other checks ran, median time to populated Home fell from
4,328 to 4,111 ms. Eight pairs were faster. The updated process used
fewer instructions in every pair. First frame times were similar at
1,326 and 1,338 ms. These measurements exclude network downloads.

When the notch cannot match playback to a live audio signal, its
small decorative wave updates every 32 ms. Three paired offscreen
Qt runs measured a median of 31 phase changes per second, down from
63. CPU time for that test fell from 44 to 25 ms per second, with no
redraws on pause. The live audio meter still follows the stream.

The Store validates cached entries in a single pass through each field.
It rejects a snapshot that contains an excluded app even when the file
identity matches. A cache hit skips loading the XML parser. Reading the
catalog still starts after the first frame. In a separate trial, starting
that work earlier delayed the first frame, so the trial was discarded.

On this laptop, 24 alternating pairs with 3,397 saved listings took a
median of 75 ms of CPU time to validate before and 39 ms after during
other tests. The new validator used fewer instructions in all 24 pairs.
Both versions agreed on 2,000 deliberately altered entries and 15
searches. A separate check verified that an excluded app forces a rebuild.

With the same saved catalog and no pending downloads, 10 paired launches
in private KWin at 190% scale compared the previous and installed versions.
Each started a new Store process with warm caches. The median first frame
arrived in 1,085 ms, down from 1,131 ms. A populated Home frame took
1,463 ms, down from 1,503 ms. Six pairs were faster for each measure.
The installed version used fewer instructions through Home in nine pairs.
These results exclude network refreshes and first-time catalog generation.

With empty caches in five isolated sessions and the other tests
stopped, the installed Store showed its first frame in a median 1.37 s
and populated Home in 4.50 s. Two runs alongside the test suites took
6.49 and 7.27 s to populate Home. All seven read the same 3,397 apps
from the local catalog without downloading anything. Parsing the XML
was the largest single cost. Three alternative readers returned the
same entries but showed no consistent speedup, so the reader is unchanged.

The This PC watcher loads the HTML entity table only when editing a
Downloads bookmark. It skips rewriting an identical drive list if its
owner, permissions and link count are still correct. In five paired
private sessions the median private memory fell by 508 KiB. Six edits
to Places caused zero drive index replacements, down from six. Pinned
links still updated, and a missing index was recreated.

Quick Settings checks the requested page before loading the other
controls. It passes the activation token and page directly to a running
Settings window. Startup, stale sockets and older installations still
use the normal launcher. A partial write is never replayed.

On this laptop, 16 alternating pairs in a private session compared the
previous and installed shortcuts. The median time from launching the
helper to receiving a request at the Settings socket fell from 128 to
56 ms. With Settings closed, dispatch to a stand-in for systemd-run
took 118 and 111 ms respectively. These timings exclude systemd scope
creation and drawing the page. The inactive Keep awake check went from
136 to 120 ms. It loads temporary file support only when writing state.
The timer reader ignores symlinks, pipes and oversized records.

The startup probe now requires a scene graph sync after the page data
settles, followed by a frame swap. Earlier runs could count a queued
swap from a previous frame. Recheck both versions with the same probe
before comparing time to visible content.

With the native mixer and audio service connected, Sound listens for
device changes while open. In a private Plasma session with PipeWire,
an unchanged panel started one extra device check in 13 seconds, down
from four. Both runs excluded the initial check. Changes such as device
aliases may take up to the next 12-second check to appear. A missing
watcher or a failed read keeps the three-second retry.

The Store keeps the download count, progress and announcements current
without building history rows until Downloads is visible. Downloads
starts with a screenful and adds up to three more rows per timer tick.
Leaving stops the timer. Pressing End during loading follows the last
row until you move away. Returning to a Fusion search with Forward
restores focus to the same action if it is still available.

The Store builds suggested app controls only for matching searches.
Home creates image layers and shadows as cards approach the viewport.
The cards keep their size, keyboard position and previously loaded
artwork when you scroll away.

The timing probe now waits for deferred Home content. The old probe
could finish when the catalog arrived, before the cards appeared.
In private KWin at 190% scale, ten warm pairs per history size
alternated the previous and installed versions. Both read a cached
catalog. The measurements include the launcher and end at a populated
Home frame with the expected queue length, excluding remote artwork.

| Completed downloads | Median first frame | Median populated Home | Faster Home launches |
|---|---:|---:|---:|
| 100 | 1,115 → 858 ms | 1,420 → 1,108 ms | 8 of 10 |
| 0 | 1,032 → 991 ms | 1,384 → 1,319 ms | 6 of 10 |

With 100 downloads, median peak resident memory through that frame
fell by 29 MiB and process CPU time by 395 ms. With no history,
median peak memory rose by 3.3 MiB, with each version using less
in five pairs. The installed preview used fewer instructions in
every pair for both history sizes.

In two separate trials per version, delivering 100 finished jobs
while Downloads was hidden took 342–398 ms before and 11–15 ms after.
The first switch to Downloads took 44 ms, up from 8–9 ms when every
row was built in advance. These times measure the synchronous calls.
The rest of the history fills in while the first rows are usable.

The Transfers panel resets its periodic check after a fresh read.
A watched extraction without percentage progress needs a fallback
every three seconds while running or paused. Downloads, commands,
failed reads and missing watchers keep the one-second fallback.
During six seconds with a paused extraction, helper calls fell from
six to two and helper CPU time from 472 to 152 ms. Nine progress
changes in a mixed queue took nine reads instead of 16. In the test,
all nine appeared within 265 ms. If every notification is lost when
only quiet extractions are visible, a new download can take up to
three seconds plus a helper read to appear.

The Applications menu now ranks changing windows only while an open
search needs the results. Twelve simulated task changes used to trigger
12 passes with the menu closed and another 12 with an empty query.
Both counts fell to zero. An active search still updated 12 times,
including after closing and reopening the menu.

Transfers now reads completed jobs without preparing a new download or
loading an HTTP client to format file URLs. Storage keeps the 30 largest
older downloads during its scan and builds links only for those entries.
Across 12 alternating pairs of private processes on this laptop, median
time to read an empty queue fell from 114 to 88 ms. With one completed
extraction it fell from 210 to 122 ms and with 100 from 224 to 138 ms.
Scanning a folder of 5,001 older files took 132 ms instead of 292 ms.
The installed helpers returned the same results, including order and
the 5,000-entry scan limit. These times include process startup.

The Store also waits until it needs the boot ID to read it. Across
eight warm launch pairs at 190% scale, median first frame took 1,126
vs 1,138 ms and cached listings took 1,502 vs 1,473 ms. First frames
used fewer instructions in every pair. The timings do not establish
a further improvement in how soon the catalog appears.

The Store can show cached listings, icons and local installer reviews
without loading Python's HTTP client. It loads the XML reader on the
catalog worker and the download queue tools when they are needed.
The timing probe now blocks optional requests without preloading the
HTTP client itself.

On this laptop, 12 alternating pairs of warm starts in private KWin
at 190% scale cut median time to the Store's first frame from 1,278
to 1,128 ms. The catalog was visible in 1,419 ms, down from 1,635 ms.
A second run with the installed preview during other checks took
1,422 vs 1,538 ms to first frame. First frames arrived sooner in
19 of 24 pairs and used fewer user-space instructions in all 24.
With harmless EXE and MSI files the installed review opened in 774 ms,
down from 1,005 ms across 12 pairs. Those checks end before launch
or installation and exclude remote artwork.

The nine music bars in the notch now share one animation. Tiny changes
accumulate until the target moves by a third of a logical pixel.
In a private Qt software rendering test, 40 near-steady samples caused
zero additional frames after settling, down from 116. Larger changes
still moved the bars and silence returned them to their resting height.
This measures redraws during playback. Battery impact remains unmeasured.

The library reader now escapes Linux paths directly for local art
and read-only history databases. It avoids starting Python's HTTP
client for local paths and skips comment checks on unused translations.
Ten language settings produced byte-identical app lists, including
a localized test launcher. With 69 apps and a private history database,
the installed scan took 190 ms, down from 239 ms, and was faster in
all 12 pairs. User-space instructions fell from 412 to 327 million.

At 190% scaling, launch to the populated grid used fewer instructions
in all 12 private KWin pairs. Elapsed time improved in six pairs
(1,187 to 1,173 ms median), and first frame in five (1,009 to 974 ms).
The scan win has yet to translate into consistently faster opening.
An experiment loading the detail page separately also delayed its
first click, so the existing page layout remains in place.

Apps can now use the original PNGs from 80 Monet icons. The package
stores one copy per painting in the Games directory, adding about
5.2 MiB of image data. Aliases share the same file. Other SVGs and personal
icons keep their previous loading paths. The Discourse painting was
missing because its SVG comment contained an invalid UTF-8 byte.
All 20 visible icons rendered on the installed preview at 100%, 125%,
150%, 175%, 190% and 200%. Raster requests use the screen's pixel density.

On this laptop ten alternating pairs opened Apps with 69 entries on
a private KWin desktop at 100%, with four fixed CPU cores and warm caches. From
the end of the library query to the first populated grid frame,
median time fell from 141 to 115 ms and user-space instructions from
680 to 332 million. The preview won eight of ten drawing comparisons.
From launch to that frame, the medians were 1,004 and 990 ms, with
five wins. The first window also won only five pairs. The evidence
supports faster drawing, with no consistent overall launch gain.

At this laptop's 190% scale, two series with opposite starting orders
gave 20 measured pairs after warm-up. Grid drawing fell from 170 to
125 ms, faster in 17 pairs. Instructions during drawing fell from
684 to 337 million. The first frame took 1,021 ms versus 985 ms
previously. Launch to populated grid took 1,189 versus 1,197 ms,
but improved in only eight pairs. The next comparison should isolate
the delay before the library request and the first window frame.

Hidden clock controls in Quick Settings and the notch now release
their format watchers. In a private replay with this laptop's settings,
closed panels kept three file watchers instead of five. Defaults kept
two. Across 40 simulated configuration changes, median watcher CPU
time over three runs fell from 122 to 71 ms on this configuration.
That measures work during file changes. It cannot predict battery
life. Monet's time format command refreshed the open panel in four
consecutive tests. An external editor that overwrites the file in
place may leave the old format visible until the next panel opening.

The Linux package and local preview expose the original PNGs embedded
in the Settings, Games and Store icons. KDE can skip parsing the SVG
at each requested size. The SVGs remain available. On a private KWin
desktop the Plasma task model matched all three test windows to their
launchers and theme icons. At 48 pixels the different scaling paths
changed channel values by about three out of 255 on average.

On this laptop ten alternating pairs per app used four fixed CPU cores,
warm caches and the Monet theme. For each pair the same installed
launcher ran with and without the preview icons in separate profiles.
These medians end at the first submitted frame. A fully loaded library
or catalog can take longer.

| App | Previous | Preview | Faster pairs | Fewer user-space instructions |
| --- | ---: | ---: | ---: | ---: |
| Settings | 1,061 ms | 963 ms | 5 of 10 | 8.3% |
| Games | 1,102 ms | 1,027 ms | 7 of 10 | 5.6% |
| Store | 1,198 ms | 1,125 ms | 5 of 10 | 6.8% |

Instruction counts in the instrumented process and its workers fell
in all 30 pairs. The elapsed time varied more between runs.

The notch keeps its four System buttons alive while readings change.
Keyboard focus now stays on the selected button. Over 20 simulated
CPU changes, the number of button replacements fell from 80 to zero.
Median process CPU time fell from 504 to 31 ms in the overview and
from 391 to 30 ms with details open. This test covers the open view.
It does not measure battery life or idle savings with the notch closed.

The shared Apps and Games launcher now uses checked bytecode. Both
private window hosts and the OS installer generate a cache from their
own copy of the source. In an isolated session on this PC, 30 alternating
pairs per shortcut measured delivery to an existing listener. The median
fell from 36.2 to 27.5 ms for Apps and from 35.5 to 27.3 ms for Games.
All 60 pairs improved. These timings end at receipt of the request.

Light & Wallpaper decodes the top row while building the next row.
The two Hours cards share one image. Deferring the entire grid sometimes
left blank tiles when the controls appeared, so only the top row and
personal photo load in the background. All eight built-in previews were
ready in ten measured launches of the revised version.

| First launch with warm caches | Previous | Installed | Faster pairs |
| --- | ---: | ---: | ---: |
| Light & Wallpaper, window created to controls ready | 348 ms | 288 ms | 6 of 10 |
| Light & Wallpaper, start to ready frame | 1,140 ms | 1,189 ms | 4 of 10 |
| Power & Sleep, start to ready frame | 1,254 ms | 1,112 ms | 6 of 8 |

These are medians after one warm-up pair in private KWin sessions on
four fixed CPU cores. Both pages used fewer user-space instructions in
every pair. The time before the window appeared still varied substantially.

The collapsed clock now releases its folder watcher. A private Plasma
fixture counted one fewer idle thread and a single notes read on each
of three ordinary opens. When another widget saved a note during a read,
a deferred refresh retrieved the edit. This does not quantify battery life.

The Settings shortcut now loads checked bytecode and falls back to source
if the cache is missing or damaged. Storage and Backups share a separate
confirmation dialog so other pages can skip loading it. Over 24 alternating
pairs, a repeat shortcut delivered the page and activation token to a
private listener in a median of 38 ms, down from 49 ms. All 24 improved.
This measures delivery, excluding the existing window's reaction.

For new windows, eight alternating pairs per page in a private KWin
session with warm caches and four fixed CPU cores gave mixed results.
With other checks stopped, Light & Wallpaper went from 1,226 to
1,258 ms to the first ready frame (four pairs faster), Power & Sleep
from 1,541 to 1,368 ms (five faster). Both medians were slower during
concurrent tests. The instrumented process and its workers executed
2–3% fewer user-space instructions on both pages. First-launch latency
still needs work.

In the native Power panel, six accelerated timer ticks previously led
to twelve redundant status and audio checks. The installed preview ran
none and still refreshed the power profile on a simulated unplug.
The older host fallback retained its six status reads. This measures
helper calls while the panel is open.

Settings opens the requested page without loading Light & Wallpaper first.
The installed preview opened each of the 24 pages, Welcome and legacy
links in a private session. Light & Wallpaper can read preferences and
wallpaper status after the first frame while the controls load. Writes
still wait for the page. A late reply preserves more recent edits.

The earlier comparison of direct page loading used the saved original and preview in
a private KWin session on this PC. Each case had one warm-up pair and
six measured pairs with alternating launch order, a warm cache and
four fixed CPU cores. Times are medians to the first frame with the
requested controls ready.

| Settings page | Original | Preview | Faster pairs |
| --- | ---: | ---: | ---: |
| Light & Wallpaper | 1,349 ms | 1,452 ms | 3 of 6 |
| Power & Sleep | 1,505 ms | 1,574 ms | 3 of 6 |
| Light & Wallpaper with a simulated 280 ms service delay | 1,734 ms | 1,539 ms | 6 of 6 |

With the delay, the wait after building the page fell from 301 to 87 ms.
Normal launches varied and both medians rose. The follow-up above
measured the window and initial page separately.

The shared window code starts checking for KWin blur before the first
frame and applies it once that frame is on screen. In six more paired
Settings launches the request followed the first frame by 2 to 3 ms.
Median readiness stayed near 1.34 seconds. Widgets without a frame
signal retain their previous delay.

The System dials skip animation for changes of one or two points.
Replaying 17 small changes recorded on this PC in an isolated Qt
software renderer reduced frames from 136 to 35 and CPU time from
97 to 42 ms. Larger changes still animated. These results cover the
dial alone. Sampling intervals and warning thresholds are unchanged.

Eight built-in search shortcuts now use the same launcher as installed
apps. Both the shortcut and desktop entry must match. Older menus can
still use the helper. In an isolated desktop session, the median time
from selection to a test program starting fell from 104 to 5 ms across
24 launches per path. Each shortcut ran three times on each path.

For Files, a second test measured from menu selection until KWin
reported Dolphin's window. Each run used a fresh temporary home and
private Wayland session on the same PC. After one warm-up pair, the
median fell from 788 to 726 ms. The new path was faster in five of six
pairs, alternating the order. The test stopped at window creation and
did not time loading a populated folder.

The Task Manager shortcut now restores a window as soon as the desktop
identifies it. A missing window still gets a 150 ms grace period before
launch. The panel creates the launch helper only when needed. In six
paired trials with a minimized test window on a private KWin desktop,
the median time to regain focus fell from 161 to 15 ms.

Calendar still checks the day every minute. While it can watch the notes
file, it skips repeat reads for five minutes after a successful read.
Five accelerated ticks within that interval started zero helpers, down
from five. Edits, hover and resume still request a fresh read. A missing
file or failed read keeps the shorter retry interval.

The Store can review local Flatpak bundles and Windows downloads
without a catalog lookup when there is no Flathub alternative to check.
It still checks the file and asks before opening it. Sending a second
file while the first is being read keeps the original order. Opening
**Installed** or a search starts the local app listing as the window
opens. A past download in the queue no longer forces a duplicate scan.
A new completion or a change to the Flatpak installation still triggers
a fresh listing. A failure to start a worker leaves Retry available.

These are median times in milliseconds from launch on this laptop.
For each row, six pairs alternated the previous and installed previews
after a warm-up. A private Wayland desktop had seven installed apps,
an initialized Flatpak profile and remote artwork disabled. The installer
test used a harmless placeholder and waited for its name and a focused
Cancel button. The Installed test waited for a frame with app cards.

| Store destination | First frame before → after | Usable view before → after |
|---|---:|---:|
| Local EXE review, empty Store catalog cache | 1,191 → 1,190 | 3,908 → 1,204 |
| Installed, empty Store catalog cache | 1,108 → 1,159 | 1,296 → 1,203 |
| Installed, cached catalog and a 550 ms listing delay | 935 → 1,112 | 1,582 → 1,240 |

The usable view arrived earlier in all six pairs in each test. The
first frame varied and was sometimes later. The Store still starts
catalog parsing after that frame. Experiments starting the parser
earlier slowed initial painting, so the preview keeps the current order.

The **Apps** button under **All apps** and installed apps found by Monet’s
supplemental search now use the same native launcher as pinned apps. A
missing module still uses the command helper. A native rejection keeps
the menu open and does not send a second request.

On this laptop, 15 alternating pairs of search activations started a
small test program in a median of 5.7 ms, down from 101.2 ms. Both paths
used the same native launcher and a private session bus. The native
Plasma menu also started just one process when a search activation was
immediately followed by a click on the corresponding app.

In a separate test, the installed **Apps** button opened the actual
library in a private Wayland desktop with a warm cache. Across ten
alternating pairs, the first frame took a median of 1.03 seconds, down
from 1.22 seconds. The grid of 69 apps appeared in 1.35 seconds, down
from 1.50 seconds. Both improved in nine pairs. These timings include
the app itself. Other apps can take different amounts of time to start.

A second test opened **Apps** directly on a private Wayland desktop.
The installed version loads Monet’s bundled artwork in the background.
Other themes, individual overrides and missing pictures still use the
desktop icon loader. After a warm-up, ten alternating pairs measured
the first frame with the visible icons loaded for a library of 69 apps.
The median fell from 1.47 to 1.26 seconds, faster in nine pairs. The
part after receiving the app list took 181 ms, down from 307 ms, and
improved in every pair. Median peak memory rose by about 1.3 MiB.

The 20 visible icons matched the earlier screenshots at 100%, 125%,
175% and 200% scale. At 150%, some paintings landed one physical pixel
higher. The click targets and tile sizes stayed the same.

**Watch a Window** skips scaling unchanged frames and pauses drawing
while minimized. Alerts and the notch still receive updates. The capture
service already copies each frame before releasing its source buffer,
so the preview can keep that copy. Other sources that reuse memory still
get a separate snapshot.

In two offscreen tests on this PC, a still 960 × 720 preview used about
87% less CPU time for frame handling. With a changing video minimized,
the reduction was about 92%. Each test alternated ten batches of ten
synthetic frames per version. For visible moving video the median cost
per batch went from 43.5 to 45.1 ms in one run and from 69.3 to 69.2 ms
in the other. Whole-system idle power and battery life were outside
the scope of these tests.

When no backup destination has been set up, the quarter-hour timer
skips the Python helper. An isolated systemd test skipped three checks
and then ran four after setup without a new login. A saved destination
still enables the check even if its drive is disconnected.

The command helper defers unused Python imports on this laptop. In 15
paired trials of the installed command, the median time for a menu search
result to reach a private test launcher fell from 110 to 80 ms. The
launcher checked the desktop ID and activation token on every call. The
Apps library command took 121 ms, down from 139 ms, and the menu game
check took 97 ms, down from 121 ms. These measurements include starting
the helper. They exclude the selected application's own startup.

With the lighter command helper and one appearance watcher per window,
eight paired launches on a private Wayland desktop gave the following
medians. Both versions already started the library scan early. The test
used 69 desktop apps and 260 synthetic Steam manifests with remote updates
disabled. The grid was ready sooner in five of eight Apps pairs and four
of eight Games pairs. Individual timings varied considerably.

| Window | First frame before → after | Populated grid before → after |
|---|---:|---:|
| Apps | 916 → 795 ms | 1,209 → 1,106 ms |
| Games | 1,086 → 941 ms | 1,250 → 1,134 ms |

### Earlier library changes

Apps and Games now start the first scan while creating their windows. The
host holds an early result or error until the grid requests it. It consumes
that result once. If a folder stalls, Apps releases the loading screen
after 15 seconds and offers Retry. The timeout applies to inventory reads.
Opening apps and installing games keep their own completion handling.

The shortcut reader keeps the active language, its fallback and the base
fields each view needs. It still checks the main desktop entry before
classifying a game. Results for 257 shortcuts matched the previous reader
in 12 locales. Across 12 paired trials, median CPU time went from 55 to
45 ms for the app list, 42 to 34 ms for a Task Manager lookup that needed
an alias scan, and 51 to 32 ms for the menu’s game check.

The next comparison used the existing on-demand details pages in both
versions, 69 desktop apps and 260 synthetic Steam manifests. Each cell below
is the median time in seconds from launch to a populated grid. The tests
used a private Wayland desktop with remote artwork and external updates
disabled. The fixed-core run restricted only the test programs.

| Launch conditions | Pairs | Apps before | Apps after | Games before | Games after |
|---|---:|---:|---:|---:|---:|
| Normal scheduling | 10 | 1.18 | 1.29 | 1.22 | 1.23 |
| Four fixed performance cores | 8 | 1.44 | 1.23 | 1.30 | 1.33 |
| Normal scheduling with a 500 ms inventory delay | 4 | 1.61 | 1.34 | 1.73 | 1.23 |

With normal scheduling the wait from first frame to populated grid fell
from 328 to 272 ms in Apps and 207 to 187 ms in Games. The delayed test
shows the benefit when a read takes longer. Overall startup on fast storage
varied between runs and showed no consistent improvement.

The Store creates app details, installer review and Fusion setup on first
use. It keeps each view for the rest of the visit so a late reply or a
return to a previous page reaches the same controls. Two installer files
sent twice each before catalog readiness produced two reviews in order.

On this laptop eight alternating launch pairs on a private Wayland
desktop used a fresh graphics cache, identical saved catalog and rankings,
and blocked network requests. At window creation the number of child
objects fell from 1,501 to 699. Median peak resident memory through the
first populated Home frame fell from 324 to 313 MiB. That frame arrived
in 1,633 ms, down from 1,683 ms, with a shorter time in only four pairs.
An offscreen test with a fixture app measured the first details command
at about 22 ms, up from 5 ms. Rebuilding an uncached catalog still took
several seconds. None of the alternate XML readers tested here showed a
consistent advantage.

The Store uses the last saved Flathub rankings as soon as the catalog
arrives. It refreshes expired rankings in the background. Three paired
trials with a warm catalog and an artificial 1.25-second network delay
measured the time from the start of catalog loading to a frame with the
saved order. The median for Tools fell from 1.55 seconds to 0.30 seconds.
Home went from 1.46 seconds to 0.33 seconds. Tools built its 1,034 entries
once per trial and Home showed ten top apps on the first pass. With fresh
rankings, Tools timings were similar at 250 and 264 ms.

The installed preview read details for all eight Flatpak apps in a median
281 ms, down from 859 ms over five paired trials after warmup. The sizes,
permissions and Repair availability matched. New apps use the system
Flathub for both details and installation, including on PCs with a second
Flathub configured for one account. Back cancels the information request.
The download queue runs independently.

Apps and Games build their details controls when opened. Their first focus
event no longer repeats a just-completed library read. Ten launches per
version in a private Wayland session alternated the launch order. Median
time to a populated grid went from 1.22 to 1.19 seconds for 69 apps and
from 1.24 to 1.01 seconds for 260 simulated games. Five Games launches
repeated the initial scan before the change and none did afterward.
Timings varied, with an earlier Games run taking longer overall. Opening
details costs about 15–23 ms of UI work in an offscreen check. These tests
cover library windows. In-game performance still needs a separate test.

Light & Wallpaper, Notifications and Display with live brightness controls
watch preference changes and keep a 30-second fallback while visible.
Timed Do Not Disturb, older brightness controls and read errors retain
their previous checks. With Do Not Disturb off, a 35.5-second idle trial
on Notifications recorded one extra helper call instead of nine. Helper CPU
time fell from 3.17 to 0.35 seconds. The installed preview picked up both
in-place edits and file replacements on all three pages.

With two simulated Zen windows whose saved titles could not distinguish
them, Monet confirmed the saved session in a median 0.41 seconds across
three trials, down from 5.40 seconds. This measures the wait after the
browser saved its tabs. Monet still waits for identifiable windows to
settle before placing them and leaves ambiguous windows alone.

## Settings and background activity on 28 December 2026

The Power & Sleep worker now queries UPower directly. A visible
page keeps its four-second refresh and charger events. Each read
closes its own connection. A failed or invalid reply falls back to
kernel data. Systems without Python D-Bus bindings keep the previous
command. Light & Wallpaper also opens local previews without loading
the HTTP client.

On the development laptop, 12 paired repeat reads returned the same
values. Median CPU time per refresh, including the previous child
process, fell from 6.66 to 2.25 ms. The first direct read used 18 ms
of CPU against 15 ms previously while loading the bindings. A private
bus verified transitions between charger states, a malformed reply,
service loss and recovery. No helper process started on the direct
path. Whole-system power consumption was outside this test.

The Quick Settings listener waits for a Windows app request without
loading the full settings command suite. It watches the desktop process
and the request pipe together. On hosts that cannot supply a process
descriptor, it keeps the one-second parent check. A name collision
with another file or a symlink leaves that file alone.

On this laptop the original listener made 175 voluntary context
switches in about 175 seconds. In separate 3.12-second tests with
private pipes, that count went from three to zero. Private dirty
memory fell from about 50 MiB to 4.2 MiB for the layout editor preview.
The previously cached Settings launcher went from 7.8 MiB to 4.2 MiB.
All five installed entry points returned the same prompt request.
The existing desktop listener renews after a request or an hour.

Settings shows its first page at full opacity. Later page changes still
follow the motion preference. The launch probe now waits for the page to
finish moving and for its controls to load. On Power & Sleep a battery
reading alone could previously count as success when the timers were
missing. Use the same probe for both versions when comparing launches.

On this laptop, eight paired Light & Wallpaper launches on a private
Wayland desktop used separate warm caches and alternating launch order.
The installed preview reached the first complete frame sooner in seven
pairs. Median time fell from 1,473 to 1,303 ms. The interval from the
first frame to the complete page fell from 364 to 214 ms.

Power & Sleep now starts one command for the power policy, Keep Awake,
graphics and session recovery checks. If only power reads are queued,
that command can run while the page loads after the first frame.
Each result arrives separately. A write, launch, input payload or
unrelated request keeps the whole queue waiting for the page.

In ten paired Power & Sleep launches under the same conditions, CPU
time through the complete frame fell in all ten pairs. The median for
Settings and its completed child processes went from 1,740 to 1,391 ms.
The wait after the first frame fell from 300 to 233 ms, shorter in nine
pairs. The first frame itself varied. Its median rose from 1,084 to
1,110 ms and total time fell only slightly, from 1,370 to 1,342 ms.
The private bus lacked the optional graphics preference. On the live
account all four results matched the separate commands.

Reduced motion now disconnects the notch audio meter. With the same
synthetic audio in two-second samples, the old meter produced 53 level
updates and used 18 ms of CPU time. The installed meter produced none
and used under 1 ms. Restoring motion brought back the live meter.
This measures the isolated widget with music playing. It says little
about whole-system idle power or battery life.

Light & Wallpaper reads preferences and painting progress in the existing
Settings worker pool. The notch editor loads when Customize or a direct
link opens it. Collapsing it preserves the selected tab. The installed
preview passed direct link and rapid navigation checks at 100%, 150% and
200% scaling with simulated screen replies.

On this laptop ten paired Light & Wallpaper launches used a private
Wayland desktop, separate warm caches and alternating launch order.
The installed version finished sooner in all ten pairs. Median time
to the first frame changed from 1,187 to 1,156 ms. The frame with the
theme, wallpaper choice and painting status arrived in 1,383 ms, down
from 1,731 ms. Median CPU time through that frame for the Settings
process and completed children fell from 1,814 to 1,287 ms. These
measurements include the test probe. They exclude sign-in and the
first uncached launch.

Power & Sleep also uses a worker for fresh battery readings. Three
refreshes in a visible, inactive test window used 270 ms of CPU in
10.0 seconds before and 44 ms in 10.7 seconds after installation.
The comparison used kernel readings with unrelated commands simulated.
A separate private UPower test checked the change from battery to AC.
The graphics preference query was unavailable on the private bus and
returned the saved mode on the live account. Whole-PC battery savings
remain unmeasured.

Each app window now uses the same appearance watcher as Monet’s desktop
widgets. A single worker handles the glass settings, including a change
from frosted to matte that leaves the number of files unchanged.

In a 103-second sample on this laptop, the Bottles group with Fusion
minimized at sign-in averaged 43.5% of one CPU core. Most of the spikes
every 30 seconds came from Autodesk Identity Manager and Wine. A separate
issue caused ordinary window title updates to cancel checks for newly
active background helpers. The installed fix passed ten restore checks
under continuous title changes with real X11 events and simulated timers.
Its effect on total Fusion CPU use remains unmeasured.

Power & Sleep reads 20 preferences in one KConfig request, with the
individual KDE queries available as a fallback. The account preview on
the development laptop returned the same values in 12 paired trials.
Median elapsed time for the power command fell from 258 to 165 ms.
CPU time including child processes fell from 456 to 163 ms.

Five paired launches after warmup used a private Wayland session and
alternated the launch order. Median time from launch to the first frame
with Power & Sleep data went from 1.71 to 1.50 seconds. The data portion
went from 394 to 263 ms. Light & Wallpaper had similar launch times in
both versions. During 13 seconds with that page visible and idle, the old
version started three extra commands and the new one started none.

Until the first shared network is active, the listener loads only the
network reader. Across ten paired starts with a simulated network and
the installed Python cache, median proportional memory use fell from
11.2 to 8.3 MiB. The full watcher checks the connection again before
scanning sockets. It keeps its answers and pending prompts across
subsequent network changes. If an update temporarily leaves an older
reader without the required methods, the watcher retries at the next check.

With sharing off, the network listener now schedules one wake per minute
instead of twelve. A simulated clock covered ten minutes per run. Active
sharing still checks listening programs every five seconds. In a separate
test with simulated CS2 and Discord streams and 18 background apps, median
CPU time per audio event fell from 987 to 161 microseconds. These checks
measure helper activity. Battery life and in-game frame times need separate
measurements.

## Setup USB recovery on 28 December 2026

The current writer booted the existing 0.9.9-5 beta 6 Setup ISO to
Hello from 2 and 32 GB virtual sticks with plain UEFI and from 16 and
64 GB with Secure Boot enabled. A private repair test resumed a copy
interrupted at 11 MiB, restored a damaged bootloader, preserved unrelated
files and made no changes on the second repair.

The Windows USB builder reads back the EFI loader, boot configuration,
boot.sdi, boot.wim and setup.exe from the FAT image before publishing
it. In a disposable image, a one-byte change in boot.sdi blocked
publication and the ready record. A clean retry with the real Windows
boot.wim and test files took 4.35 seconds for the readback.

A separate, previously generated Windows USB image reached the language
dialog on plain UEFI and with Secure Boot. The first read-only Secure
Boot run without a target disk stopped at `0xc000000f`. Two fresh
repeats passed. A writable overlay with a blank virtual disk also
reached the dialog.

On 28 December a read-only repeat reproduced `0xc000000f` with
7,194,112 bytes read and nearly 16 seconds of cumulative read time.
QEMU spent several seconds at a time waiting during early USB reads.
Even a status query that did no disk work changed the timing. A second
sparsely monitored boot reached Recovery with `0xc0000102`.
With the same image and Monet's regular VM monitoring cadence, two
controls and the new `tools/test-windows-usb.py` probe all reached
Windows 11 language selection by 36 seconds. Each read 747,184,128
bytes with zero failed reads. This points to a timing problem in the
virtual USB path. The exact cause inside QEMU remains open. These checks
stopped before installation and used no physical drives.

If a complete local image passes verification and staging needs more
space, Monet can discard an interrupted download for that exact image.
It checks the lock, ownership, permissions, size and file identity
before cleanup, then measures available space again. The installed
preview passed 62 Setup tests. A simulated low-space retry prepared
all seven files without a new download. Separate tests preserved active,
edited, hard-linked and complete files.

An interrupted download that reached the exact expected length can now
finish without another request. A complete HTTP 200 response or a resumed
206 response still has to pass full image verification. If a file appears
or changes at Setup.iso during the transfer, Monet uses a separate cache
file for this and later releases. If it cannot save to a cache slot, it
keeps the download under its digest. Monet verifies the image again before
reuse. The installed preview passed 58 tests with temporary files, including
late disconnects, corrupt data, repeated attempts and cache conflicts.

The installed preview resumed a copy stopped at 75% of the live system
file. It verified all seven files, preserved an unrelated file and found
nothing left to repair on the second pass. This used a temporary directory
and cached beta 6 downloads. The verified files were copied to a
single-partition FAT32 image and checked again. Three offline UEFI VMs
reached Hello with Secure Boot enabled, disabled and unavailable.

Repair now refuses to overwrite a newly arrived file. It also checks for
edits to an existing destination immediately before replacement. Those
last two operations are separate, so avoid editing Setup files during
repair. Physical USB disconnects and desktop firmware still need testing.

## Sound in Settings on 28 December 2026

The Sound page now follows volume, device and port changes from the audio
service. It groups related changes before reading the speaker and microphone
lists. Moving a slider sends the new level directly to the selected device.
If the per-app mixer fails to load, the device controls still follow
the audio service and only the app list needs regular checks. If the
device connection also fails, Settings uses the existing command controls.
Allowing a connecting service up to 240 ms avoids a duplicate device scan
at startup. Later device changes still settle for 60 ms.

In a 12.5-second idle trial with the mixer missing, helper requests fell
from 15 to four. Private PipeWire tests of the installed preview covered
device removal, volume changes and reconnection with and without the mixer.

On the development laptop, three runs per version opened **Settings → Sound**
in an isolated account with two virtual speakers. Over about 12 seconds
per run, the previous preview started 11 to 13 helper commands, including
six on startup. The updated preview started four in each run, all on startup.
The comparison counts requests from Settings. It does not measure battery
life or time to open the window.

## Storage in Settings

Opening Storage starts two helpers. One reads the drive list while the
other reports free space, Windows file sharing and OneDrive in that order.
The folder scan still waits for **Measure folder sizes**. If the capacity
check fails twice, **Try again** repeats just that check.

On 27 December 2026, 12 paired runs on the development laptop used the
real drive list and an isolated account with OneDrive signed out. Median
time to the free space reply fell from 160 to 129 ms. All four replies
arrived in 250 ms, down from 300 ms. Median CPU time for the caller and
its workers fell from 885 to 512 ms. These timings cover the requests
through their replies and exclude drawing the window.

**Open Trash** works before a scan. Emptying Trash requires a separate
confirmation that includes connected drives. Settings checks the command
result and the local Trash folder before reporting success. On failure,
it refreshes capacity and offers **Open Trash** to review remaining files.

Scheduling **Reduce size at next sign-in** starts a low-priority worker
that prepares a smaller copy of the file search index. You can keep
searching or cancel the cleanup. If the index changes during or after
the first copy, Monet stops using that copy. It waits for a quiet
20-second interval and tries once more, with a two-minute limit on the
wait. At sign-in, Monet checks the database revision, the copy and the
search tables. If the index changed again or file watches were unavailable,
the original sign-in checks still apply. A busy or rebuilt index stays
in place.

On 27 December 2026 a disposable copy of the laptop's 12.64 GiB index
took about 17 seconds to compact and release with the previous worker.
In two trials using the installed workers in isolated systemd units,
background preparation took about 19 seconds. With the prepared copy,
systemd reported search ready after 0.19 and 0.23 seconds. Six filename
and content searches returned the same results in the same order while
the old file was still being released. The resulting index was 1.26 GiB.
These timings cover the search service dependency only. They exclude
the rest of desktop sign-in.

On 28 December a new document indexed after preparation forced a fresh
copy at sign-in with the previous worker. In a paired test on disposable
copies of the same 12.64 GiB index, the time to search readiness fell
from 2.128 seconds to 0.208 seconds. Background work including the wait
took 46.6 seconds in total. Ten queries matched in order, including the
new document by name and content. In a separate test with the installed
service settings, adding a file during the copy stopped the stale write
and removed its partial file within 0.129 seconds. After the background
retry, systemd reported search ready in 0.231 seconds.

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

If the first audio or priority check completes just before the two-second
timer fires, Game boost counts the CPU work done since that reply. It
allows the same 10% timer tolerance as the indexer. A private replay
with eight busy threads on 20 logical CPUs no longer imposed a quota
for 20 or 300 ms bursts. Both 1.5 and 1.96 seconds of the same load
still qualified on the first timer tick. Later samples, manual limits
and call protection are unchanged. This measures quota decisions only.

An interrupted thread listing could drop the CPU limit on a shader
compiler after it renamed its main thread. The next check can now
identify the same process by owner and start time. A transient failure
preserves its existing limits. Exit, changed identity and lost access
still end tracking. In a simulated CS2 session the compiler kept four
CPUs during a missed read instead of regaining all 16 available to it.
Under simulated thermal pressure it kept two. The next complete poll
applied the limit to a new thread and ending the load restored the
original mask. The policy limits themselves are unchanged.

Steam can report a game window before its process appears in the
expected group. Monet retries a missing membership once after 150 ms,
including at the two-second focus check. It requires the same process
and start time. Private launch simulations recovered after both brief
misses and stopped on a replacement process, another focused window or
a persistent miss. Unplugging suppressed the performance request.
These checks do not measure in-game frame times.

Game boost recognizes OBS Studio and GPU Screen Recorder when systemd
escapes hyphens in their names. In a 20-CPU simulation with an active
recorder and browser, the previous preview limited both to two CPUs.
The installed helper applied neither limit. Recovery still releases a
limit from the previous preview only if the saved group identity and
quota match.

The priority service reuses the result of classifying a named app
scope. It still checks the process group identity and reads live CPU
usage every two seconds during Game boost. With 13 simulated apps,
median CPU time per budget check fell from 644 to 330 microseconds.
With 37 it fell from 1,533 to 766 microseconds.
This measures the installed helper's check
only. Frame rates and total battery use still need separate tests.

If Steam's thread directory is briefly unreadable, Monet checks the
workers it already knows about and finishes discovery on the next
successful scan. On a simulated 20-CPU machine, two download workers
kept their four-CPU limit during a match and two-CPU limit under heat.
The old version briefly let them use all 20. The installed preview
made no affinity changes during the gap or recovery and restored the
original limits on exit. Frame times still need a live game test.

An interrupted app scan could briefly remove Discord's protection and
undo the limits on Steam downloads and shader work. Monet now checks
the identity of the previously detected call's process group before
releasing those limits. A simulated interruption and recovery on 20
logical CPUs used to widen the download workers from four CPUs to
20 and shader workers from eight to 16. The installed preview kept
both limits and avoided all eight CPU affinity changes. Custom call
weights survived. Stopping protection or replacing the group still
released the previous limits. This replay used simulated processes.

The priority service skips unrelated units during voice checks,
avoids searching Steam's game scopes when its own launcher has focus,
and checks a process only once when it appears in both active and
fullscreen reports. In isolated replays using the installed helper,
median CPU time per idle voice check fell from 454 to 251 microseconds.
The Steam launcher case with six scopes fell from 545 to 73 microseconds.
A browser with 80 processes in both reports took 3.9 ms, down from
7.8 ms. A single report still took 3.7 ms. The regular checks for
voice chat and games keep their intervals. These tests measure service
work only. Gameplay and frame times still need a live comparison.

When AC arrives before Power Saver returns to Balanced, Monet can
respond to that second signal during the next ten seconds. It checks
focus, cooling, battery state and preferences again. Choosing another
profile cancels the shortcut. No extra timer runs. In a simulated CS2
match with Discord and a busy browser, the wait after Balanced for
background worker protection fell from 9.75 seconds to zero. The
browser limit took effect after two seconds, down from 11.75 seconds.
This tests scheduling, with no physical cable change or FPS measurement.

When leaving a game, Monet checks for inherited shader worker limits
without first scanning and limiting new Steam downloads. In a simulated
focus change with 140 unrelated threads and four new download workers,
the installed preview skipped 144 thread name reads and eight affinity
writes. A simulated temperature change needed 25 reads instead of 46
and applied the four new limits once. These checks cover scheduling work.

If Steam's process ID and Flatpak lookups fail during a game or call,
Monet checks the tracked client's executable and owner before releasing
its workers. In a simulated 20-CPU match, one interrupted read used to
expand two-CPU limits to 16 or 20 and cause eight affinity changes over
two checks. The installed worker kept the limits with no extra writes.
This test did not measure frame rates or voice quality.

If a Steam shader thread misses a CPU limit, Monet retries once at the
next regular check. It rechecks the thread, game, current limit and
thermal policy first. In a simulated 20-CPU session a rejected change
left the compiler eligible for 16 CPUs for all 20 seconds of the test.
The installed worker restored the intended eight within two seconds.
It also recovered a change from eight to two under simulated heat
without adding a poll. The test measured scheduling only.

If Monet briefly loses track of a foreground game's process group, it
releases the controls and checks again after 150 ms. The same process
must still be running. A new focus report takes precedence. The usual
two-second delay protects other apps during window switching. The
simulation covered a missed check, a replaced process, a manual power
choice and unplugging. No frame rate measurement was made in this test.

While regulating a busy app, the existing two-second check now renews
the list of audio streams shortly before it expires. A stream change
still invalidates the list immediately. A slow reply cannot extend the
old deadline or put a limit back on an app that just started a call.

In a 182-second simulated match, background CPU limits previously
dropped for two seconds at seconds 60, 120 and 180. The account preview
kept them in place in all three cases. Both runs made three audio
queries. The preview avoided six changes to CPU limits. This test
measured scheduling decisions only.

When changing CPU limits for Steam shader work, Monet now checks for
helpers created since the previous scan. In a simulated 20-CPU session
with a game, voice chat and downloads, one helper kept eight CPUs while
its parent dropped to two. The reverse transition left another helper
on two CPUs. Both now follow the parent and return to their original
16 CPUs after the game. Ten checks at steady load made no extra child
queries. A fork that happens during the check can still escape this
snapshot. The test did not measure game FPS.

The connection to the power service now opens asynchronously. In three
private sessions with simulated CS2 and Discord and a 650 ms connection
delay, median time in the focus handler fell from 654 to 3 ms. The first
Steam check ran after 240 ms, down from 657 ms. The installed helper
completed two checks during the delay. Cancelling a pending connection
left no performance hold behind. System bus address lookup is still
synchronous.

Steam checks now continue while Monet waits for the power services.
In three private sessions simulating CS2, Discord and a 650 ms delay in
the power service, the first Steam check arrived after a median of 259 ms,
down from 730 ms. Two checks ran during each delay. The installed helper
also ran two checks with each of the current and legacy services.
This measures how quickly Monet responds. Game frame times and voice
quality still need testing during play.

If a list of background apps is incomplete, Monet checks the original
process group directly before restoring a browser call’s CPU and disk
priorities. If that check is interrupted, Monet keeps the recovery
record for the next check. A replacement group or a priority the user
has changed is left alone. Tests simulated interruptions during a call
and when switching away from a game.

The game priority service now reads the initial CPU and disk weights
of new apps in a background worker. It checks the current game,
foreground app, audio activity and app group identity again before
applying any change. During a simulated 650 ms systemd delay with
CS2 and Discord, the installed service ran two Steam checks during
each stall, up from zero. In three trials per version, median time
spent blocking the priority callback fell from 652.5 to 1.9 ms.
This tests responsiveness of the helper. It does not measure FPS.

If the operating system cannot start a background worker, Steam monitoring
continues and the audio check can run again. Both failures reproduced with
simulated thread limits. The installed preview kept the normal GPU retry
delay and released the waiting audio checks.

The Steam timer now lists app groups once per check and shares that list
between voice protection and shader worker discovery. Each operation still
checks the current process or group before changing it. In 12 alternating
batches using a simulated Steam and Discord session, the median CPU cost
per check fell from 635 to 410 microseconds with 17 app groups and from
1,108 to 607 microseconds with 53 groups. This small reduction in background
work leaves the scheduling policy unchanged. CS2 frame times remain unmeasured.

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

## Weather while idle on 28 December 2026

The panel and desktop now share the initial forecast read when no
legacy location needs importing. One private Plasma replay started
one command across both widgets, down from three. A location change
during an active read previously left both views showing the old
location. Waiting for Plasma to release the previous command before
asking again let both receive the new location. The fallback wait is
bounded at 150 ms. Inactive views still finish explicit writes.

The weather helper now loads its network client only for an actual
forecast request. In eight alternating pairs with a synthetic warm
cache, median CPU time per read fell from 130 to 86 ms and the JSON
was identical. This measures the helper in isolation. It does not
estimate whole-system idle usage or battery life.

The desktop weather card skips the regular status command while the
forecast is fresh and the settings and forecast files are both being
watched. Five accelerated minute ticks in a private Plasma test started
five helpers before the change and none after. The timer still runs.
The installed preview checked again after expiry, manual refresh,
reactivation, changes to the files and removal of the forecast. This
test counted commands and did not measure battery life.

## Background memory checks on 28 December 2026

The two-minute timer can skip starting Python when at least half the
RAM and at least 3 GiB are free. In 20 alternating pairs on the laptop,
the median time for the installed command fell from 43.7 ms to 4.5 ms.
This measures a single check with plenty of available RAM. Both the
staged image scripts and account preview ran the full helper with a
simulated low reading. The live user service exited successfully without
writing idle history.

Under pressure, Monet skips the desktop check for small background apps
and restarts the idle wait after a large allocation. A simulated launcher
started a new worker after the first 128 MiB request. The previous helper
asked for 675 MiB in total. The updated helper stopped at 128 MiB.
Requests in this comparison were recorded in a test fixture.

Eleven checks used the running Fusion session's real process list with
simulated low memory, a minimized window, no audio and no CPU activity.
Fusion stayed protected in every check. No app memory was reclaimed in
these tests. Performance while editing a design remains unmeasured.

## Daylight scheduling on 28 December 2026

The development laptop logged 1,219 light checks in a single session
with Smoke selected. The new timer checks at activation and every six
hours. A preference, weather location, clock or time zone change also
updates the schedule. In a full day with a fixed theme and no such
changes, the recurring schedule has four checks, down from 1,440.

Follow the hours uses the same offline calculation for each minute in
the next six hours, including a five-minute overlap. A calendar timer
runs only at the predicted transitions and checks the actual light
and current choice again. If scheduling fails, a minute timer retries.
KDE can keep the active scheme in its defaults file. Monet now reads
that value when the account file omits it and respects a custom scheme.

For four locations including Stockholm, the high Arctic and the date
line, the installed helper predicted the same 2,354 changes as the
previous calculation across all 2,102,400 minute checks in 2026.
In isolated user services a test sunset ran in its scheduled second.
Blocking transient timer creation triggered a retry that cleared itself
on the next minute after recovery. Restarting the timer or reloading
the user manager can trigger an additional activation check. This test
did not include a physical suspend cycle or measure battery life.

## First use of the keyboard portal on 27 December 2026

The image build prepares the default IBus keyboard list. On demand, Monet
checks for an existing input service before using the list. Monet only
refreshes its own recorded copies. If a partial copy matches the beginning
of the same packaged list, Monet can restore it automatically. Custom
keyboard paths and settings leave discovery to IBus.

In nine paired runs on this PC with isolated homes and session buses, the
median time from the service condition through the first input context
fell from 2,073 ms to 145 ms. Repeat starts took 89 ms and 91 ms respectively.
Both paths produced identical registry bytes and the same 1,373 engine names.
In a staged image test IBus rebuilt the full list after the packaged copy
was truncated. An account copy cut to 114 bytes previously left IBus running
with zero engines. The installed repair restored all 1,373. A custom engine
added after a default start also appeared on the next launch.
These measurements cover the local preview and input portal only. A complete
image boot remains to be checked.

## App icons and Task Manager on 27 December 2026

Task Manager can use the icon name directly when KDE already searches
the Flatpak export folder. If the folder is missing from the desktop's
search path, Monet still looks for the exported image. Different requests
can now share the same index. During a scan, Monet checks targets of
links only for requested icon names.

The icon refresh skips rendering when the source image, generated frame
and theme textures still match. If an update removes the image temporarily
or leaves an incomplete SVG, the last good frame stays visible while the
launcher still requests it. Removing the launcher clears unused generated
frames. A custom icon added during rendering stays in place.

On this laptop, [13 paired trials](TESTING.md#app-shortcuts-and-search-in-099-5)
alternated the previous and updated account previews. Each trial used
a new disposable profile and the laptop's installed themes and Flatpak
exports. Both versions returned the same app names and icon references.
All 25 generated frames matched byte for byte with the test launcher
present.

| Median elapsed time per command | Previous | Updated | Faster pairs |
|---|---:|---:|---:|
| First icon refresh | 409 ms | 249 ms | 13/13 |
| Repeat refresh | 180 ms | 151 ms | 11/13 |
| Task Manager lookup for three Flatpak apps | 335 ms | 139 ms | 13/13 |
| Refresh after the lookup | 361 ms | 159 ms | 13/13 |
| Refresh after adding a launcher | 382 ms | 219 ms | 13/13 |
| Refresh after removing it | 343 ms | 177 ms | 13/13 |

These times include process startup and file writes. They exclude app
installation, the service's two-second delay for grouping updates and
the time KDE takes to redraw its menus.

## Bringing open windows forward on 27 December 2026

The launchers send the requested page and activation token before
checking the account preview’s native libraries. Settings and Games
also defer imports until a window needs to start. Store uses a checked
Python cache and can load its source if the cache is missing or truncated.
An incomplete request no longer brings a window forward on a blank page.

On this laptop, 15 pairs of launches per app alternated the previous
account preview and the installed update. Each timing starts at process
launch and ends when a private listener receives the whole request.
The medians exclude drawing the window and loading the catalog.

| Repeat click | Previous preview | Updated preview |
| --- | ---: | ---: |
| Games | 63.2 ms | 36.4 ms |
| Apps | 82.0 ms | 48.0 ms |
| Settings | 78.7 ms | 39.5 ms |
| Store | 99.5 ms | 31.1 ms |

In a private Wayland desktop, all four shortcuts restored the original
window with its previous size and focus. Four simultaneous launches per
app produced one window each. Two Windows installers opened separate
reviews alongside Store. A second launch recovered after the first
process stopped during startup and after it left a stale socket.

## Reopening apps during startup and shutdown on 28 December 2026

Files now reads Dolphin’s native session details with a small D-Bus
client. The accessibility fallback remains available for older builds.
In ten interleaved checks of a private Dolphin window with 250 files,
median verification took 292 ms before and 153 and 161 ms in the two
installed previews. Encoding 4,096 selected paths produced identical
bytes in 62 and 53 ms, down from 159 ms. Separate one-tab and three-tab
restore checks included percent signs and non-ASCII folder names.
These timings exclude starting Dolphin and painting the restored view.

When one Zen profile saves later than another, the last confirmation
now rechecks the earlier profile before clearing the recovery record.
Turning off Reopen during preparation or while waiting for the window
stops the pending action. A retry of an interrupted browser launch
reuses the current launch check. With 384 simulated processes it
needed two ownership scans before dispatching the next app, down from
four. Median dispatch fell from 222 ms to 75 and 88 ms in the two
installed previews. This test excludes browser startup and page loads.

PDF recovery reads the tabs of each process only when it needs another
match. It checks sibling windows together and still confirms the result
before placing a window. With a simulated 250 ms delay in an unrelated
viewer, median dispatch of the next app went from 294 ms to about 2 ms
in both installed previews. A necessary tab read can still wait up to
six seconds. Turning off Reopen during a read stops further launches
and placement.

Files now stops asking for tab layouts once it has matched the saved
windows. It checks all sibling window IDs when a process owns several
windows. With both matches in the first process and a simulated 250 ms
delay in an unrelated process, median dispatch of the next app fell from
286 ms to 3–4 ms in the two installed helpers. A required lookup can
still wait up to ten seconds.

On Retry, a manually reopened editor can count once even with extra
or reordered tabs. Exact matches take priority. Monet checks the
window ID as well as the process ID before reserving an owner. In
a private test where the original window already held every missing
file, Retry took about 3 ms in each installed helper, down from 284 ms
with a simulated 250 ms delay in an unrelated editor.

Monet checks the open tabs of an editor only when a saved window
needs matching. In a private interrupted sign-in test, a simulated
250 ms editor delay had held up the next launch for 286 ms. Each
installed helper dispatched it in about 3 ms across three trials.
Surviving windows and launches already in progress are accounted for
before matching documents. This keeps one editor from counting for
two when both windows had the same files open.

Monet keeps the browser process ID and the result of the tab check
together. If the preference for reopening tabs becomes readable or
changes while waiting for the window manager, a plain launch can
no longer count as a verified tab restore. The previous helper
confirmed a simulated restore without reading any saved tabs.
Both local copies now distinguish that case from a verified restore.

Zen can finish saving both windows before the compositor reports
the second one. Monet now checks twice more at 400 ms intervals,
rechecking the original process, profile and tabs. Both installed
helpers confirmed late second windows after 400 or 800 ms in a
private replay, including a missed compositor reply. Two windows
visible immediately incurred no extra wait. A genuinely missing
window still offered Retry. No test launched a second browser.

Files tracks a confirmed window by boot, process and window identity.
Changing tabs before Retry can no longer make it count twice. In four
private replays, Retry left exactly two windows open. The previous
version left one or three. Turning recovery off during a slow tab check
now stops the launch. Older saves without a known window still use tab
matching.

If a Zen window is still missing from the browser's own session file,
Monet schedules one follow-up after 16 seconds. Tests using temporary
compressed sessions recovered a late first profile, a second profile
and a close that Zen saved after Monet. Completed and private sessions
needed no extra check. An immediate shutdown before Zen saves or a
persistently missing session file can still require fallback recovery.

When a Zen window closes just before logout, Monet updates the saved
count for a matching profile. Tests with temporary compressed Zen
sessions confirmed that the newer one-window save reopened in the
right profile, including when another profile remained open. If the
normal and private windows are ambiguous, Zen handles placement.

When an app reopens fewer windows than it saved, recovery preserves
matches by identity and role first. If the remaining windows are
indistinguishable it prefers the one that was visible. A private KWin
test reproduced a sole returning window being minimized and confirmed
that it stayed visible with the preview. Two displays of the same model
with conflicting serial numbers no longer share a placement.

Before launching anything, recovery retries a missed window list once
after 400 ms. Each request uses its own KWin script and reply address.
A late response from the first check cannot overwrite the second one.
If both fail, the saved work stays available for retry. Private KWin
checks included a leftover script and a delayed response.

While waiting for Zen's restored windows to settle, Monet keeps only
the last live session summary for that check. A replaced or changed
save forces another read. Owner checks continue on every candidate
match. A named pipe in place of a session or preferences file now
fails promptly so recovery can continue.

In a synthetic two-window restore with 128 tabs, the helper decoded the
session once, down from 14 times, and made all 15 owner checks. Median
CPU time for the helper fell from 113 to 16 ms. Browser launch time
was outside this measurement.

Settings, Store, Games and Apps now close their shared launch listener
when Qt quits. On a private KWin desktop, we paused a second launcher
just before it checked for an existing window. We resumed it as soon as
KWin removed the first window. Previously, all four launches reported
success without opening a window. All four reopened in the installed
preview. Settings showed Power & Sleep and Store kept the Fusion search.
Each app also recovered after a startup interruption and a stale socket.

During startup, the normal launcher waits on the kernel lock with a
ten-second timeout. If the caller already uses the alarm or blocks it,
Monet keeps the previous bounded polling fallback. In 16 alternating
pairs, four Settings launches started 65 ms apart behind a held lock.
From lock release to the private listener receiving all four requests,
median time fell from 25.1 ms to 1.3 ms. The last request arrived last
in four previous trials and all 16 updated trials. Scheduling order
can still vary. In six separate runs with the Settings UI, Power & Sleep
was the final page in all six, including three where the first launcher
was stopped. Each run drew one window.

The image installer and preview installers precompile the shared module
with a checked source hash. In 24 alternating pairs with the same code,
median CPU time to import it fell from 13.2 ms to 7.9 ms. A disposable
copy picked up an edit with the same size and timestamp. These measurements
exclude the time needed to load and draw an app.

## Local Store results on 27 December 2026

The Store checks installed apps and Windows shortcuts while Flathub
loads. Searching for Fusion 360 waits for the local check before offering
a download. If the catalog is unavailable, you can still open an installed
copy of Fusion, change its settings and browse **On your Windows**.
**Try again** below search results keeps the query. A delayed catalog
update preserves the selected Windows app and scroll position.

On this laptop, three paired runs in a private Wayland session simulated
a catalog failure after 2.5 seconds. The median time from the first frame
to both **Open Autodesk Fusion** and **Fusion settings** appearing fell
from 2,531 to 88 ms. A separate run with the system catalog and an empty
Store cache showed both buttons after 288 ms, 3,266 ms before the catalog
loaded. These tests read the installed shortcut and profile without
starting Fusion or opening a design.

**Installed** and search now show local Flatpaks with matching exported
desktop entries as soon as the app list arrives. Installed starts in name
order and remembers a separate sort choice. The Store keeps desktop icons
when the catalog fills in more details. Local entries alone allow **Open**.
Repair and removal require matching catalog data. Returning to the Store
checks Flatpak's change markers on the existing background worker.

On the same laptop, three paired runs started on **Installed** with an
empty Store cache, the system catalog and remote artwork and rankings
disabled. The median time from the first window frame to a frame with
the app list fell from 2,615 to 200 ms. All eight Flatpaks appeared in
each run. The timings exclude launching the Store and starting an app.
With a simulated catalog failure, the previous preview showed no apps
and the installed preview showed all eight. In a separate private session
with no catalog results, **Open** launched a disposable Flatpak exactly
once, confirmed by a file written from inside its sandbox.

The Store, Apps and **Open Steam** in Games now send a desktop entry
directly to the session launcher on a background thread. Requests for
the same entry share a ticket while a reply is pending. If no launcher
is reachable before sending, the checked menu helper can open the app.
A timeout after sending leaves the decision to retry with the user.
If the desktop accepts a repeat click but reports the original launch as
unconfirmed, the app keeps the warning visible. A private Wayland test of
the installed Store sent one request for six presses and kept the Fusion
warning visible after the delayed catalog finished loading.
After a refusal the Store checks whether the shortcut is still present.

On this laptop, 12 paired tests with a private D-Bus launcher reduced the
median request time from 143 ms to 3 ms. In an isolated Wayland session,
the installed Store found the account’s Fusion shortcut during a catalog
stall. Six quick presses of **Open Autodesk Fusion** sent one request
to a test launcher that delayed its reply by 260 ms. These measurements
end at the launcher reply and exclude application startup. With no
launcher service, the offline Store opened a disposable Flatpak once.
Removing its exported shortcut before pressing **Open** showed a notice
and refreshed the results without starting a process for the app.

## Store catalog rebuilds on 27 December 2026

The Store reads AppStream in small batches and keeps the last component
until the parser has seen its end. It checks the complete document before
showing any apps. If Flatpak changes the source during a read, the Store
tries the new revision once. Personal entries stay out of the system
catalog cache. The first visit replaces older cache records in place.

The Store handles opening a section or starting a search as soon as the
window opens. Loading the catalog later leaves the current search or
section in place. App links, Flatpak references and Windows files with
a possible Flathub alternative still wait for app data. Other local
Windows installers and Flatpak bundles can open for review immediately.

Four paired launches per version alternated the previous and updated
account previews on this laptop. The tests opened Tools under an isolated
Wayland session on Intel Iris Xe with 3,397 apps, identical system and
personal catalogs, and remote artwork disabled. Each pair of launches
used an empty Store catalog cache followed by a repeat visit. OS file
caches stayed warm. Times are medians in milliseconds.

| Time to display Tools | Previous preview | Updated preview |
| --- | ---: | ---: |
| From launch with an empty catalog cache | 4,984 | 4,365 |
| From the start of the rebuild | 3,547 | 3,034 |
| From launch on a repeat visit | 1,719 | 1,565 |
| From the start of a cached read | 352 | 361 |

Most of the difference on repeat visits came before catalog loading.
Separate full reads produced identical app records in English and Swedish.
When a test process exited immediately before replacing its cache file,
the next launch recovered and a further visit reused the new entries.

## Store browsing on 27 December 2026

The Store prepares category membership, counts, filters, built-in app
labels and Monet’s picks with the search index on the catalog worker.
Installations, active jobs and popularity still update independently.
Direct links skip building Home. Home requests screenshots near the
viewport and keeps the loaded images on the way back. The Store and
Games share an eight-second inactivity timeout for pictures, with
separate caches. App downloads use a different worker.

On this laptop, 15 alternating runs per version used the same cached
3,397 apps, 1,000 popularity entries and 30 simulated installations.
The installed previews returned identical lists, ordering and counts.
Median times in milliseconds cover data preparation only.

| Operation | Previous preview | Updated preview |
| --- | ---: | ---: |
| Prepare search and categories once per catalog | 16.1 | 35.1 |
| Refresh category counts | 21.9 | <0.1 |
| List 1,034 Tools apps by name | 40.6 | 7.0 |
| List 801 Games by popularity | 27.4 | 5.0 |

Earlier launch checks used an isolated Wayland session on Intel Iris Xe
with a copy of the local Flatpak catalog. The first Tools launch took
5.8 seconds to display data while rebuilding the cache. Three cached
launches of Home or Tools took 1.7–1.9 seconds. Remote artwork was
disabled for these launches. A local image server confirmed that a
stalled featured picture left other cards usable and a later picture
loaded successfully. No live installation was required.

## Games artwork on 27 December 2026

Games uses Steam’s local banners first. When a tall cover or a game’s
wide image loads successfully, the window skips the backup banner.
After a missing image, a decoding error or about eight seconds without
network progress, the card can use the banner. A broken local banner
falls back to its web address. The Steam cache scan skips pipes and
symbolic links.

On the development laptop, three runs per version with isolated caches
and a local image server delaying each response by 55 ms gave these results.
The installed window requested 75 images instead of 150 while scrolling
through 75 games with no play history. The first 15 visible covers were
ready in a median of 510 ms, down from 723 ms. Scrolling back added no
requests in either version. In a separate library of 450 simulated Steam
games, 13 alternating runs per version reduced the median helper time
from 59 to 45 ms. These timings exclude game startup and gameplay.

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
- The Graphics column checks every known graphics handle each poll and
  rotates full scans of stable processes. For large tables it also keeps
  descriptor numbers in memory so changes to the count don't trigger
  thousands of redundant link lookups. It discards unrelated paths.
  Reusing a descriptor for graphics at the same count can take up
  to three polls to detect. Changing owners starts a new counter sample.
  On the development ThinkPad, 18 pairs of scans two seconds apart
  found the same 15 clients each time. Median CPU time per scan fell
  from 44 to 26 ms. Six paired Intel app list samples went from 91 to
  47 ms, with 0 ms of NVIDIA active time. The installed helper also
  matched full scans across 4,800 simulated process lifetimes. These
  measurements cover only the helper's CPU time.
- On the same ThinkPad with Fusion open, the entire Graphics column
  sampler, including NVIDIA's driver tool, averaged 7.54% of one CPU
  core before and 4.67% after matching the two-second refresh interval
  and splitting large scans. Each version ran twice for seven updates
  after warm-up, reversing the run order for the second pair. Three
  minimize and restore cycles and a forced Task Manager exit left no
  running NVIDIA sampler. The Intel and NVIDIA Vulkan test processes
  both cleared on the first update
  after exit. These measurements cover monitoring overhead only.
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

The CPU budget uses the same Application check while a game is running.
In an isolated Linux scope on the development PC, the installed helper
used Fusion's process names and simulated CPU readings. A half-core load
stayed unrestricted. An eight-core load received four CPUs. Focusing
Fusion while audio detection was pending or starting a game in a child
group restored the original limit. The live Fusion session stayed
untouched. Game frame rates still need a separate benchmark.

## Reopening work at sign-in

Monet compares restored windows by ID across two desktop observations.
Changing only the stacking order used to exhaust the simulated 40-second
wait. The same two-window test now places the windows after two observations
following launch. A change to the screen, work area, role, bounds,
maximization or fullscreen state still delays placement until it settles.

On Retry, Monet checks Files tabs only for windows that still need to
be matched. In a simulated session with one completed Files window,
one pending window and another app, the other app launched before the
first tab check. The number of tab checks fell from three to one.

Files, Zen and ordinary apps share one desktop query per polling round.
A test restoring two Files windows, Zen and an ordinary app needed two
queries including the initial check, down from five. A missed reply took
one extra query. After two missed replies the session remained available
for Retry. An explicit launch rejection no longer waits for a new window.

Once Zen has restored the expected windows and tabs, a changed tab title
can no longer use up the remaining time for verification. A test with two
windows and four tabs passed even when Zen finished 24.8 seconds into a
25-second wait. Placement needs two consecutive matching observations.
If there is too little time left, Zen keeps its own placement. Incomplete
restores and damaged launch records still leave the option to retry.

Monet now moves saved work into the restore queue with one rename. If a
second reboot interrupts sign-in before any launch, the next boot can
pick up that untouched session. In a simulated two-window Zen session
the installed preview opened the profile once and restored both positions
even when the windows arrived in reverse order. A newer checkpoint or
an existing return record prevents automatic replay.

Before Plasma starts, Monet now checks only the directories where Qt
stores its compiled files. An unchanged version and desktop revision
skip the scan. After an update, the helper replaces its version record
once cache removal succeeds. A damaged record or a named pipe at that
path no longer holds up the desktop.

On 27 December, alternating trials compared the previous and updated
account previews on this laptop. The test used disposable caches with
79 application folders, 336 subfolders and 12 QML caches. Times are
medians for the pre-desktop helper alone.

| Sign-in case | Pairs | Previous | Updated |
|---|---:|---:|---:|
| Repeat, both mouse bindings saved | 11 | 30 ms | 20 ms |
| Repeat, inherited middle-click setting | 9 | 39 ms | 29 ms |
| Desktop revision changed | 7 | 115 ms | 87 ms |
| Revision changed, 10,000 extra files in one app cache | 5 | 337 ms | 81 ms |

The session helper also reads the installed version once. In 11 pairs
with app launches and desktop services simulated, its median fell from
126 to 84 ms. A separate recovery test replaced four startup records
with pipes without writers. Zen preparation finished before the restore
request, and the next sign-in skipped the completed work. Neither
measurement includes a reboot or the time apps take to open.

The sign-in command now loads the recovery code once and reads each
checkpoint from disk when needed. The image installer builds checked
Python caches for recovery, Files, Zen, editors and PDFs. If a cache is
missing, stale or truncated, the reader can load its source.

On 27 December, 15 alternating trials per version ran
`monet-quick trip-apps-again` in an isolated account with no saved apps.
With a read-only installation simulated by disabling bytecode writes,
the previous build had no recovery cache. Median time fell from 458 to
168 ms, with the updated build faster in all 15 pairs. This laptop's
writable preview already had a cache. Its median went from 148 to 146 ms,
with the update faster in eight pairs. These timings cover just the
recovery command. They exclude boot and any app launches.

Ordinary apps now share a window check each time Monet looks for
newly opened windows. Those with two consecutive matching sizes and
positions move together. If one app keeps resizing, the rest can settle
first. A missed reply triggers another check within the original time
limit. A second consecutive failure leaves the pending apps available
for Retry. Monet still saves an opening record before launch and a
separate confirmation for each app.

On 27 December, [nine alternating pairs](TESTING.md#reopening-several-apps-in-099-5)
compared the previous account preview with the installed update on this
laptop. Eight Qt clients reopened real windows on a private KWin desktop.
All eight returned to their saved rectangles in every run. The updated
helper finished sooner in all nine pairs.

| Median per recovery | Previous | Updated |
|---|---:|---:|
| Elapsed time | 1,521 ms | 1,273 ms |
| Recovery helper CPU time | 111 ms | 33 ms |
| KWin scripts for window checks and placement | 25 | 4 |
| Checkpoint and summary writes | 50 | 34 |

These runs used warm clients and include the normal polling delays.
They exclude boot, cold application startup and restoring document
contents. The CPU times cover the helper alone.

A separate test replaced one recovery record at a time with a named
pipe without a writer. With each of the three records the old command
hit the 2.5-second test timeout. The updated sign-in command completed
in 142–153 ms, leaving the pipe untouched.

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

The 0.9.9-5 preview adds **Fusion settings** for the dedicated profile.
Monet keeps the current graphics choice unless you change it. With an
Intel primary GPU and a supported NVIDIA GPU, **Use dedicated graphics
for Fusion** selects NVIDIA for the next launch. Clear it to select Intel.
This changes only Fusion's Bottles profile. The Store hides this choice
for unrecognized configurations, including custom environment variables
and profiles with DXVK disabled. Monet can also match the screen scale
in Bottles and Wine or use software rendering for embedded WebView2 dialogs.

On the development laptop, an isolated Direct3D 11 test rendered and
read back the expected image on both Intel Iris Xe and NVIDIA RTX A500.
The installed Store saved both choices in a disposable copy of the
profile. These checks cover GPU selection. Performance on a real model
and battery life still need measurement.

On supported Intel and NVIDIA laptops, **Fusion settings → Automatic
graphics for Fusion** checks for external power on each fresh launch
from Monet. On battery it chooses Intel. When plugged in it chooses
NVIDIA. The setting is optional and lives in Monet’s shortcut. The
launcher uses a temporary copy of the Bottles graphics preference.
Unclear power readings or an unavailable Bottles interface leave the
manual choice in effect. Connecting a charger while Fusion is running
does not move the open design or restart Wine.

On 27 December, Fusion minimized at Sign In still held the laptop’s
NVIDIA GPU open. Its Bottles group used a median 44% of one CPU core
over six three-second samples. In separate offline test profiles,
the automatic launcher passed a Direct3D 11 pixel readback on each
physical GPU with simulated charger states and the opposite adapter
saved. The saved adapter stayed unchanged. This test did not measure
changes in idle CPU use or battery life.

With hover titles enabled, the Fusion design gets a fixed 40-pixel row
above its tools. It shares the plain title and controls of Settings and
the Store. KWin draws this row separately from Wine, using the glass tint
over the desktop and solid paper over other windows. On the development
laptop Wine took back the reserved row about 30 ms after a native maximize.
The Fusion controls now fit the client directly below the title and
remember its floating size for Restore. A window that starts filled with
no previous size restores to three quarters of the available width and
height. Native clients still use KWin's maximize and restore. The row
stays visible beside another app, yields to overlapping windows and hides
during full screen. Dialogs keep their usual controls.
Private XWayland and Wayland clients using the Fusion desktop ID each
accepted five toolbar clicks, repeated maximize and restore, minimize,
drag and close using the installed preview. A simulated center notch
received its own clicks and the title returned after dismissing KWin's
window menu.

Fusion's title background continues underneath the notch. KWin uses the
panel's live alpha to tint only the exposed area, so the real clock and
controls keep their input. The mask is loaded only while the title and
notch overlap. Software rendering keeps the split background.

On the development laptop, two transparent one-pixel helper windows at
the screen origin hid both halves of the title while Fusion Home was
active. Monet now ignores these tiny unmanaged windows when checking
for overlap. Menus, dialogs and panels retain priority. At 190% scale
the running Fusion session showed the title and all three controls
around the notch, with the toolbar fully visible below.

Wine maps the editor's Browser and Comments as separate X11 windows
that bypass KWin's normal stacking. On the development laptop these
covered a foreground Wayland app and intercepted clicks even at zero
opacity. Monet Work sends the covered areas of each editor to one helper
per Fusion process while there are floating tools. The helper checks
the Bottles profile, XRes owner and direct parent and excludes managed
windows and modal dialogs. It subtracts the covered pixels from each
tool's bounding shape and restores Wine's latest shape on return.
The helper stops watching shape changes during unobstructed editing.

At 190% scale, switching to another app removed both panels from the
picture and hit testing. Moving a small Wayland window across the
Browser left the uncovered rows and Comments available. Returning to
the design restored all 54 Browser rectangles. Private X11 checks also
cover a replacement shape, a late popup, worker loss and an unrelated
owner. For multiple editors, the helper matches each tool to its direct
parent and uses X11 stacking order to distinguish identical window sizes.
It releases clipping when the window lists disagree. Switching focus
between the same editors no longer requires scanning the X11 window tree.

Each separate design gets its own title controls, including designs
identified after another editor has taken focus. A private KWin session
with two simulated Wine editors checked overlapping and side-by-side
windows, switching focus, minimizing either or both and closing one.
On 28 December, the development laptop also ran two real Fusion editors,
one with an existing design and the other with a blank design. The two
editor processes shared a Wine server but had separate Bottles scopes.
Switching between them hid the covered editor's panels and kept the
foreground editor's title controls. Restoring either editor cancelled
the idle policy in both minimization orders.

The Store offers **Open second window** for the managed Fusion shortcut.
This asks the Autodesk launcher to join the existing Wine session.
Autodesk warns that multiple instances are unsupported. Monet leaves
that confirmation to the user. Save first and use different designs.
The action checks the existing editor, launcher locks, Wine server,
clients and installation before dispatch. Ordinary opens still focus an
existing window. The Store helper declines a third editor.

Settings and the Store keep their names in the task switcher. Monet
restores their saved size on the first event loop turn and recenters
positions that were already outside the original work area. Activation
brings an off-screen window back into view. A single delayed check
handles a late Wayland resize and cancels on interactive movement.
Closing the last window also stops the app accepting new launch requests
before the event loop exits.

In earlier minimized sign-in tests the Bottles group averaged
44–52% of one CPU core in three one-minute samples. All high-frequency
workers eligible for timer grouping already had the setting.

After five seconds with all Fusion editors minimized, Monet Work
checks the desktop entry, X11 owner and dedicated Bottles profile. It
samples secondary threads of Wine's device service and Autodesk Identity
Manager for one second. Workers scheduled at least 300 times per second
while using under 10% of one core can group nearby timer wakeups within 16 ms.
With one editor process, the dedicated Bottles Wine server gets a 2 ms
allowance only when it wakes at least 1,000 times per second while using
under 20% of one core. With two or more editor processes in the same Wine
session the allowance is 8 ms, with at least 2,000 wakeups per second and
under 30% of one core. Windows sharing one process count as one editor.
Monet checks the runner executable, account, sandbox, process namespace
and Wine prefix. Only timers at the default 50 µs qualify. Identity Manager
can hand work to a previously quiet thread after the first check. Monet
samples the remaining workers 8, 24 and 45 seconds after the initial
adjustment. It skips threads it selected earlier, even if the app resets
their timers. Interrupted samples close their unused timer files.
After that the helper waits for window events. It leaves editor and
rendering threads alone. Restoring any editor, adding or removing a
design window, losing its Fusion identity or disconnecting Monet Work
restores the original timers. If all remaining editors stay minimized,
the helper checks them again after the delay.

With both real editors minimized on AC power, four one-minute samples
compared the shared server allowances in the order 8, 2, 2, 8 ms. Means
combine both scopes and are percentages of one logical CPU.

| Component | 2 ms | 8 ms |
|---|---:|---:|
| Both scopes | 73.29% | 71.31% |
| Wine server | 18.23% | 17.17% |
| Autodesk Identity Manager | 9.99% | 8.55% |
| WebView2 | 27.93% | 28.53% |

Total CPU use fell in both pairs. Browser CPU use showed no consistent
improvement. In a separate four-minute comparison, allowing 16 ms for
WebView2 graphics workers increased mean browser CPU use from 28.17%
to 29.08%. The preview leaves browser timers and rendering settings
unchanged. These results cover a single laptop with software web
rendering and two open designs. A separate 60-second run of the
installed preview counted two editors and two scopes. Together they
averaged 71.48% of one logical CPU. WebView2 accounted for 28.06%,
including 21.88% in the renderer and 5.98% in the graphics process.

With an open design minimized on AC power, four one-minute measurements
on the development laptop compared the previous helper with the extra
Wine server adjustment. Each pair used the opposite order. The entire
Bottles group averaged 43.95% of one logical CPU before and 40.47% with
the adjustment. Scheduling cycles across sampled threads dropped from
about 15,086 to 13,147 per second. A separate one-minute sample of the
installed preview averaged 37.77%. WebView2 activity varied between
samples, so use the paired runs for comparison. Short WebView2 timer
trials showed no consistent benefit and its settings stayed unchanged.
These measurements cover one session and do not establish battery savings
or a change in CAD frame rate.

On the development laptop, 16 pairs of samples alternated the original
4 ms helper on and off with Fusion minimized at Sign In. Each sample covered
about 1.6 seconds after startup. Median CPU use of the Bottles group fell
from 42.65% to 37.2% of one core. CPU use fell in 13 pairs, with occasional
spikes in both modes. The sampled workers went from a median 5,238 to
3,052 scheduling cycles per second. Starting the helper used a separate
median 225 ms of CPU time. In ten runs cancelled before sampling, the
helper skipped opening X11 and left all timers unchanged.

Two Identity Manager workers alternated bursts. With the original
600 ms interval both qualified in eight of 14 trials. A one-second
sample found both in all 14, with little change to median CPU use.
In 13 further pairs, the one-second sample with 8 ms timer slack was
compared with the original 600 ms sample and 4 ms slack. Median CPU
use fell from 38.65% to 35.11% of one core. The sampled workers went
from a median 3,770 to 2,279 scheduling cycles per second. Each pair
used opposite settings for about 2.1 seconds each after initialization,
alternating which setting ran first. All 13 pairs used less CPU with
the new settings. CPU spikes still occurred.

Two longer pairs covered about 32 seconds per setting, in opposite
orders. The Bottles group used 44.83% and 45.21% of one core with the
previous helper, and 41.64% and 42.20% with the updated helper. Fusion
remained minimized at Sign In. These runs exclude helper startup.

The installed desktop script activated automatically on the minimized
window in 6.3 seconds. It adjusted eight Identity Manager workers and one
Wine device worker. Stopping the helper through Monet Work restored their
timers and ended the process in about 78 ms. A private KWin test with
simulated timer files also covered restoring a window, brief switches,
closing a second design and a game sharing the Wine class. These checks
cover idle use. CAD speed, cloud sync during editing and battery life
still need measurement.

In the 16 ms preview, the follow-up check uses the same process, bottle
and window checks as the first sample. A restore or disconnect cancels
the sample. It cannot catch every later change of worker. In a private
KWin session with simulated timer files, a second worker became active
after the first sample. The helper adjusted it about 16 seconds after
the first worker. Restoring the window after the check or during a
second sample returned the timers to normal within 27 ms in both the
source and installed previews. An unrelated
game kept its original timers. The test session denied direct timer
access, which is also covered by a test that skips the adjustment.

On the development laptop with Fusion minimized at Sign In, four
30-second pairs alternated the previous 8 ms version and the installed
16 ms helper. The table shows medians after startup. CPU percentages
are shares of one core. The first two rows cover the secondary Identity
Manager and Wine device threads, including ones left at their defaults.

| Measurement | Previous | Updated | Lower in |
|---|---:|---:|---:|
| Worker scheduling cycles per second | 4,208 | 3,637 | 4 of 4 pairs |
| Worker CPU | 11.35% | 10.23% | 4 of 4 pairs |
| Whole Bottles group CPU | 43.62% | 43.93% | 2 of 4 pairs |

Two preliminary 60-second pairs also showed fewer worker scheduling
cycles and mixed CPU results for the group. Shorter samples can miss a
burst about every 30 seconds. The extra check found a new worker in three
of the four installed runs. These results show less scheduling activity
in the helpers. Overall CPU savings and battery impact remain unproven.

On the running laptop, cancelling through Monet Work restored the
original timers within 62 ms in two trials, including one during the
follow-up sample. The editor's timer stayed at 50 µs. The installed
helper used about 13 ms of CPU for the follow-up and recorded no
scheduling cycles in the next five seconds.

With three follow-up checks, the installed helper caught a handoff after
46 seconds in a private KWin session with simulated timers. Restoring the
window during or after the final check returned the timers to normal
within 21 ms. On the laptop's actual minimized Fusion sign-in screen,
the three checks used 39 ms of CPU in total. Only the ten adjusted
timer files stayed open. The next eight seconds showed no further
scheduling activity from the helper.

Two 78-second recordings on the same laptop tracked an Identity Manager
worker that the previous check missed. In half-second samples where it
ran, the median fell from 539 to 237 scheduling cycles per second.
Five-second CPU bursts continued about every 30 seconds. These samples
do not establish a speedup for the whole application or for CAD work.

The staggered checks put the first follow-up seven seconds earlier
and keep the same number of samples. In a private KWin session the
installed preview picked up a simulated worker nine seconds after
the initial adjustment. A separate late handoff still worked at
46 seconds. The helper also skips loading Python's subprocess module
on the window identification and idle paths. In 16 paired launches
using an invalid process ID to isolate startup, median CPU time fell
from 96 to 87 ms for idle checks and from 100 to 89 ms for identification.
These measurements exclude the work of the running Windows application.

On 28 December two minimized recordings on the development laptop
covered 96 and 93 seconds. The Bottles scope averaged 42.36% and 46.41%
of one logical CPU. WebView2 averaged about 15% in both, with software
rendering enabled for web dialogs. Qt WebEngine averaged under 0.1%.
Identity Manager averaged 9.16% and 9.54%, with bursts every 30 seconds.
The Store now explains the CPU cost of software rendering. This preserves
the setting for PCs that need it to display web dialogs.

Temporarily restricting four heartbeat workers to one logical CPU
reduced Identity Manager's average CPU use in two 30-second pairs, but
increased scheduling activity and time spent waiting for CPU time.
The preview leaves CPU affinity unchanged. Grouping browser threads
also showed no consistent improvement. The browser remains unmodified.
Microsoft's [WebView2 suspension API](https://learn.microsoft.com/en-us/microsoft-edge/webview2/reference/win32/icorewebview2_3#trysuspend)
requires the host to hide the web view first. Monet can check the
desktop window state, but Fusion controls the embedded view.

Four pairs of 30-second runs alternated which helper ran first.
The standard helper allowed 16 ms for all eligible timers. An experimental
version allowed 32 ms for five heartbeat workers. Identity Manager used
less CPU and recorded fewer scheduling cycles in all four pairs.
Average CPU use fell from 9.76% to 8.87% of one logical CPU, with
3,509 and 3,223 scheduling cycles per second respectively. Average
three-second peaks across the runs stayed around 33%. The whole
scope used less CPU in three pairs. Other desktop tests overlapped
some runs, so the total can reflect differences in machine load.

Three more pairs used 60 seconds per run, with other desktop tests
paused. The first pair started with the experimental helper and the
next two started with the standard helper. The table shows means as
percentages of one logical CPU. Each run covered two heartbeat bursts.

| Minimized Fusion | Standard 16 ms | Experimental 32 ms heartbeat |
|---|---:|---:|
| Whole Bottles scope | 40.94% | 43.21% |
| WebView2 | 13.81% | 14.87% |
| Wine server | 11.65% | 12.02% |
| Autodesk Identity Manager | 9.31% | 8.87% |
| Fusion editor | 5.77% | 6.18% |

Identity Manager averaged 3,508 scheduling cycles per second with the
standard helper and 3,095 with the experiment. The entire scope used
more CPU in all three longer comparisons. The beta keeps the 16 ms
setting. On restore all 38 monitored secondary timers returned to 50 µs.

In the last standard timer run, WebView2's renderer accounted for
10.68% of one logical CPU and its graphics process for 2.95%.
All timer comparisons used software rendering for web dialogs.

A separate check on the same laptop compared software rendering with
WebView2's default GPU selection. One temporary launch removed only the
`--disable-gpu` override from a copy of the Bottles environment in memory.
The WebView2 graphics process showed activity on the NVIDIA GPU. Some
work may still use software. The CAD graphics settings, AC power and
16 ms timer policy stayed the same throughout. Each row covers 60 seconds
minimized at Home. Values are percentages of one logical CPU.

| Web rendering in test order | Whole Bottles scope | WebView2 | Identity Manager |
|---|---:|---:|---:|
| Software, original session | 42.27% | 13.02% | 9.07% |
| GPU allowed, first sample | 47.44% | 14.55% | 9.10% |
| GPU allowed, repeat | 43.51% | 13.80% | 9.18% |
| Software restored, first sample | 45.80% | 13.63% | 8.75% |
| Software restored, repeat | 42.05% | 13.50% | 8.92% |

Both fresh launches used more CPU in the first sample. Even on the
repeat, allowing GPU acceleration showed no CPU saving on this laptop.
These short runs give no reason to switch the user's rendering mode.

The existing Autodesk session reached Home, survived two minimize and
restore cycles and displayed the Open dialog and local file picker.
Both dialogs closed without opening a file. A new account sign-in and
CAD editing were outside this test. The normal Monet shortcut reopened
Home with the original software setting. The saved Bottles profile
matched the pre-test copy byte for byte.

Launching checks the active Autodesk build and focuses an open Fusion
window. Browser return now joins the
existing Bottles session for the same account and Wine prefix. In a
disposable profile, a second Flatpak invocation with a separate PID
namespace stopped the Wine server and left the first process frozen.
With the same PID namespace, the server survived five handoffs and the
original process responded to input and exited normally.

When opening Fusion again, Monet looks for the account's Bottles scope
first and checks the owner, Flatpak and Wine prefix before using a server.
It falls back to the process list if that scope is missing or stale.
During the gap between the updater and the design window, the launcher
rechecks the current Wine session before starting another copy.
If Bottles exits successfully but no Fusion client appears for four
seconds, Monet releases both locks and offers **Open Store**. This opens
the Fusion search with local settings and the online option. A client
that appears during the last check gets the remaining startup time.
Monet never repeats the launch automatically or passes sign-in links to
the Store.

On 28 December the installed shortcut found the running Fusion window
in all ten checks, taking a median 15 ms for process and window lookup.
A separate test ran the installed launcher with a missing profile in a
private session. The notification action requested the paired Store’s
Fusion search. The test intercepted the Store launch. Neither check
measured opening or editing a design.

Before reopening apps, Monet checks for missing targets in its generated
Fusion and Autodesk Identity Manager shortcuts. The repair recognizes
retired desktop previews and old commands that point directly to a removed
Autodesk build. It checks the current installation under the setup lock.
Working targets, edited shortcuts, deleted entries and browser defaults
stay untouched. In a disposable account, both preview layouts and the
previous image's direct commands recovered without starting Wine. The
second sign-in left the repaired files unchanged.

Fusion and games can both appear as `steam_proton` and even report the
same process number from different sandboxes. Monet now checks the
host process, dedicated Bottles profile and installed Fusion shortcut
before assigning a desktop ID to the main window. This lets Fusion
remember its own size and screen. Clicking the shortcut again can
find the window even when its title only shows a document name.
When several windows match, Monet checks which process owns each one.
It can also check ownership when Wine leaves out the window PID.
For multiple verified designs it uses the stacking order on the
current desktop, preferring a visible design over a minimized one.
If it still cannot tell which to raise, it offers Alt+Tab.

On 27 December the account preview passed six focus checks in a private
KWin session with two simulated design windows and an unrelated window
titled Autodesk Fusion. The last two checks minimized one design and
then removed both guest window PIDs. A separate read-only check on the
running Fusion instance matched its minimized window to the correct
Wine process. The private checks did not open a CAD document.

On the development laptop the open Fusion window gained its desktop
ID while staying minimized, with its position and size unchanged.
In an isolated KWin session a test window reopened at its saved width
of 565 pixels while a game using the same Wine class stayed at 408.
The test also covered starting the desktop service late and upgrading
the running KWin script. These checks cover desktop integration only.

On the development PC, the Atomic checkout reset Python source timestamps.
Fusion's window helper recompiled 37 Xlib modules each time it identified
a window. The installer now builds a private, source-checked cache using
the target interpreter. The Store and system Python keep their usual import
paths. A source change invalidates the affected cache entry even if the
file size and timestamp stay the same.

On 27 December, 16 alternating pairs of identification checks on the real
minimized Fusion window took a median 326 ms before and 194 ms after
installation. The check was faster in all 16 pairs. A private KWin test
used two windows sharing the same Wine class, with the Fusion title on the
wrong one. Across ten pairs, the time to run the focus helper and verify
the correct active window fell from a median 329 ms to 188 ms. This test
supplied the client ID and measured the ownership lookup and focus request.
It excluded Autodesk startup and rendering.

On 28 December, the Fusion shortcut also recovered when Wine reported a
different nonzero process number or the window list request failed. When
Wine windows disagree, Monet checks which Linux process owns each one.
If that check is unavailable on a desktop with sandbox process IDs, Monet
leaves focus alone. The isolated window helper now initializes only the
X-Resource extension on supported Python Xlib versions.

In a private KWin session the old helper missed a simulated design when
its window reported the wrong process number. It also chose the wrong
window when a second app had the expected number, title and desktop ID.
The installed helper found the design in both cases. It returned to the
frontmost of two designs in four alternating checks. With a competing
Wine window and both versions able to select the design, median time
to confirm focus fell from 181 ms to 159 ms in 12 paired trials.

In 20 alternating pairs of read-only checks against the real minimized
Fusion window, median X11 setup time fell from 62 ms to 41 ms. These
measurements cover window handling. They do not measure editing speed
or CPU use while the sign-in page is idle.

On Wayland, XWayland can list every design on desktop zero. When
several Wine windows are open and Monet can identify every Fusion
editor process in the session, the shortcut asks KWin to select the frontmost visible
design on the current desktop. A minimized local design takes precedence
over one on another desktop. If all designs are elsewhere, Monet switches
only when there is a single destination. Older sessions keep the X11
fallback. The startup window check never requests a change of focus.

On 28 December a private KWin session reproduced a switch to the wrong
desktop with two simulated designs and another Wine window. The installed
preview picked the local design both visible and minimized. It left the
other app in front when the designs were split across two other desktops.
With both designs on one desktop, median time from starting the focus
helper to confirming the active window fell from 153 ms to 118 ms in
12 alternating pairs. A second set during regression tests measured
200 ms and 151 ms respectively. Both used simulated Bottles discovery.
The single-window check stayed around 108 ms in the quieter run.

Monet Work now shares one helper across a burst of Fusion windows from
the same process. Its first scan includes notifications queued while
Python and X11 start. The helper keeps the connection open for 180 ms
after a scan to handle late windows, checking ownership again each time.
If another notification arrives as the helper exits, Work compares the
counts and requests a fresh scan. The existing 2.5 second limit applies
to the entire helper.

On 27 December, six trials per version in private KWin sessions opened
nine simulated designs from one process, including a late window. The
median total helper CPU time fell from 2,040 to 171 ms and elapsed time
to recognize all nine fell from 697 to 539 ms. The game, transient
dialog, hidden helper and personal desktop ID were left alone. Nine
notifications for the real minimized Fusion window also shared one
process. These measurements cover window detection only.

After an Autodesk update, **Fusion settings** recognizes Monet shortcuts
that still point to the previous build’s icon. A cold launch refreshes
the app icon and any existing Monet browser shortcut. It leaves personal
shortcuts and browser preferences alone. If the launcher files are
temporarily missing, Monet checks again after 80 ms, then at increasing
intervals for about three seconds. It checks the build before and after
finding the Wine session. A launch or browser return is sent at most once.

Opening Fusion while Monet changes the screen scale waits up to one minute
for settings to finish. Repeated clicks share the pending launch. If
Autodesk replaces the build while the display setting is being written,
Monet tries to restore the previous scale and asks for a fresh review.
The Store leaves the existing shortcuts in place.

On 27 December, six tests on the development laptop each started seven
shortcut processes during one simulated settings save. Each produced one
launch after the save. In a separate private KWin session, a test window
appeared 40 ms after a shortcut click. The median time to request focus
fell from 384 to 113 ms over six alternating runs per version. The test
used XWayland and verified the active window after each request. It
simulated Wine process discovery and did not time Fusion startup or CAD.

The shortcut watches for a Fusion window within the original 25-second
startup limit. It releases the launch lock when the window appears or
after four seconds without a Fusion client following a clean Bottles exit.
This check never raises a window or relaunches the program. In two private
KWin trials with a delayed test window and simulated Wine startup, six
quick clicks sent six commands before the change and one afterward.
The foreground window kept focus until the next deliberate click.

In a separate offline Bottles profile, a Windows test launcher started
a delayed window and exited. Bottles stayed running until the window
closed. The installed shortcut released its lock while the window was
visible and allowed another launch immediately after it closed. Six
presses during startup produced one launcher and one child process.
The test used the installed Wine runner and a private KWin display.

With 10 ms left in a simulated settings save, median time to dispatch
fell from 250.5 to 30.5 ms over nine paired trials on this laptop. In 25
paired checks of the real process list, median time to rule out a matching
Wine session fell from 9.3 to 4.7 ms. The installed shortcut still checked
the account, Flatpak and Wine prefix before reusing a session.

On 27 December, alternating 13 fresh Store processes per version on the
development laptop reduced the median time to find the shortcut and
settings from 127 to 22 ms. The test read the installed profile and
excluded window creation and Fusion startup. A simulated build change
in a disposable profile kept settings available and refreshed both icons.
The installed helper also completed 1,000 lookups with a directory in
place of the icon without leaving any extra file handles open.

Applications and Apps recognize **Fusion 360** and **Fusion360** from
the Autodesk Fusion shortcut. The Applications helper also finds
**Fusion** without the publisher prefix. With an exact app match it
delays installer discovery until the menu stays open and then checks
Downloads, Desktop and Applications. A filename search still includes
Documents and the rest of the home folder, subject to search exclusions.
Recent downloads counts directories and hidden items toward its scan
limit and skips broken folder links.

On 27 December, alternating the previous and updated helpers on the
development laptop gave median first responses of 184 and 142 ms
over 17 runs each for **Fusion**. The previous helper missed the
installed app. The second pass took 1,040 and 203 ms over nine runs
each. These timings cover the search commands, excluding menu delays
and Fusion startup. A private Plasma session launched a test shortcut
once per query in English and Swedish.

Enter and keypad Enter now skip the Applications typing delay. When the
app is already available, opening it skips the pending Downloads scan.
Replacing a query or closing the menu detaches both kinds of searches.
Old desktop results cannot be activated during the typing delay. If the
suggestions helper stalls, the menu releases it after eight seconds
for the first pass or 25 seconds for a deeper scan. A failed second pass
preserves the first matches. With no suggestions, **Retry** refreshes
the list without launching a result.

On 27 December, 11 alternating runs per version and query on the
development laptop measured the time from Enter to sending the native
query in a Qt test window. The median fell from 256 to 1.4 ms for
**Zen** and from 95 to 1.3 ms for **Fusion**. These measurements exclude
the search itself and application startup. In a private Plasma session,
the menu released a stalled helper and a repeat search for **Fusion360**
launched the test shortcut once.

The installed Store completed the review in a disposable profile with
the original bottle settings and a copy of the launcher layout. The
test verified the backup byte for byte, the compatibility setting, the
shortcut and its icon fallback. It left browser return disabled and did
not start Wine. Changing the display size uses the Bottles registry
tool after confirmation.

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

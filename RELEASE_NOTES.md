If you already use Monet, install the update in Settings and restart. You can add Windows later if you need it for games.

**Start here: [Install Monet](https://github.com/JonathanWenell/Monet/blob/HEAD/docs/INSTALL.md)**

### New in 0.9.9-6

- **Windows recovery.** After updating and restarting, open Settings → Play on Windows to repair startup without a USB stick. Choose **Repair Windows…** first. Monet can restore a missing boot entry or rebuild startup files from the internal drive while keeping your Windows apps and files. **Reinstall Windows…** erases Windows, its apps and your Windows files. Back up first and check both partitions shown. Both options require a Windows layout Monet can verify. The separate USB installer and Check Monet are under **Advanced options**.
- **Files and print previews.** Drag a file onto another tab to copy or move it between folders and drives. The Windows Explorer layout keeps tab close buttons visible and moves extra commands into the menu as the window narrows. If a file is busy, Files can identify the app writing to it. When it finds a single window, you can ask the app to close normally, respond to any save prompt and retry. Choose **Layout → Monet** to switch back. Files loads visible thumbnails first and uses less memory to preview 3MF and STL models. It also shows embedded pictures in G-code files. Press **Alt+P** for a larger preview beside your files. Press **Space** and use the arrow keys to browse a project's print plates. **Ctrl+Shift+D** opens two folders side by side.
- **Downloads and AppImages.** The folder button in Zen brings Files forward with your download selected, even when Files was minimized. Choose **Set as download path** on a local folder to change where downloads go. Search the app menu for a downloaded AppImage and choose **Install AppImage** to review and install a personal copy without making the download executable.
- **Download protection.** In Settings → Security, check when Monet last scanned Downloads and review quarantined files. Monet OS uses ClamAV on this PC and needs an internet connection to update its definitions. A scan can miss threats. When Monet cannot finish a check, review the warning before opening the file.
- **Drives and Disk Usage.** Compare scans of the same drive or folder to see what grew or shrank and review cleanup ideas. This PC shows each drive’s location, capacity and free space together with a button to scan it. Files clears stale readings when a drive disconnects. Refresh a scan and open **Changes**. Each window keeps recent scans in memory. Incomplete scans explain what the comparison missed. Disk Usage also flags unusual growth in the search index or a Monet Backup folder. Review a file and its estimated space savings before sending it to Trash. Shared data can make the estimate unavailable. Moving a file to Trash may leave the space in use.
- **Autodesk Fusion.** Monet asks Fusion to redraw the editor when you close the last floating tool. If the editor exits during startup, Monet releases its temporary performance request even when Autodesk background services keep running. If Bottles reports a failure after the splash and no editor or updater takes over, you can open the Store from the notification. A long session can still leave the canvas black while the toolbar works. If that happens, save your work and confirm the save before quitting normally and reopening the design.
- **Power and displays.** The notch and Quick Settings share one Keep awake timer and show when it takes effect. Even on battery, one click keeps the screen on until you switch it off or sign out. For a shorter session, open **Time** in the notch and choose the arrow beside **Keep awake**. Unplugging clears stale charging estimates. Settings and Store keep their bottom controls on-screen when moving to a smaller display. The Applications menu checks its position when you move the panel between displays.
- **Monet Health.** In Settings → Recovery, choose Check now to review storage, backups, updates, app failures and resource pressure. Check twice in the same window to see how much space changed. Review the report before copying it. Nothing is sent or repaired automatically.

### New in 0.9.9-5

- **Smaller hourly backups.** Monet skips the file search index, app caches and Trash when saving new versions. Your documents and app settings stay covered. Check **Settings → Backups** after the next hourly copy. On upgraded PCs, older copies keep their original contents until they expire.
- **Drive space.** Files, Disk Usage and Settings show the same decimal units and precision for drive capacity. Choose a drive to scan, explore measured folders without rescanning, and see how much space older search indexes still hold.
- **Opening apps.** The dock and Applications menu handle launch feedback that arrives before the app starts. This fixes a missed first click that could leave you waiting for a window.
- **Windows Explorer layout.** In Files, choose Layout → Windows Explorer for tabs above the address bar, Quick access and a command bar that fits the window. Press Ctrl+F to search the current folder and its subfolders. Right-click a local folder to choose Set as download path. Choose Layout → Monet to switch back.
- **Fusion startup and display.** When plugged in, Monet can request up to 40 seconds of extra performance while Autodesk Fusion starts. The standard graphics setup limits background shader work. When floating tools are open, Monet asks Fusion to redraw the editor after a window change, so you’re less likely to need to rotate the model to refresh the display.
- **Windows setup.** If the connection drops just after the last byte arrives, Monet and the Windows USB maker now check the completed download before asking you to retry. The file still has to pass verification.
- **Steam downloads and shaders.** If Monet briefly loses track of the available CPU cores, it keeps the current limits on background work and checks again on the next Steam update.
- **Store recovery.** If a background task can't start, you can retry the download or save your Fusion settings again without reopening the Store.
- **Settings.** Quick Settings opens pages faster, reuses the Settings window and pauses checks for hidden microphone and Keep awake tiles. Bluetooth, Brightness and Night Light buttons skip unrelated checks. Light & Wallpaper loads its first previews in parallel and shares matching artwork. A delayed reply can no longer undo a change to the appearance controls or hide progress on a new wallpaper. Updates checks the system version and update history together. If a saved system has incomplete information, Monet can still show the running build. An older reply can no longer undo your reset choice on screen.
- **System readings.** The notch keeps keyboard focus on the selected button while readings update. When a download grows, its size updates without interrupting the other buttons. The desktop widget shows small changes immediately and animates larger ones. Both sample just as often. The notch stops redrawing hidden countdowns and still rings when a timer ends. Hidden music views skip cover updates. When the notch can’t read live audio levels, the playback animation uses fewer redraws.
- **Restoring windows.** Once Monet finds your saved Files or PDF windows, it skips unrelated windows that could delay the next app. When one Files window is reopening the right folder, Monet gives it up to six seconds to load its saved tabs before trying another window. When reopening several PDFs, Monet checks for their windows together and verifies each document separately. It also skips checks for editors that already reopened. If two editor windows shared the same files, Retry can restore the missing window even if you reopened the first one with extra tabs. Files keeps your saved tabs while its launcher starts, even on a slow sign-in. It verifies restored tabs faster and remembers which windows came back, so changing tabs before Retry won't cause a missing or duplicate window. When only one of several saved windows comes back, Monet prefers a visible position if it can't tell which window returned. It also checks monitor serial numbers before reusing a position. Kate and KWrite wait for their windows before checking tabs and cursor positions. A missed window check gets another try. Retry recognizes an editor that’s still starting. Turning off Reopen stops pending editor placement and further tab launches.
- **Opening windows.** Settings and the Store have cleaner title bars and stay within the screen when you reopen them. You can reopen a window immediately after closing it. The Store opens local installer reviews faster and keeps your apps visible if Flatpak switches catalogs during startup. Its front page waits to draw your download history until you open Downloads and loads pictures as you approach them. Settings, Games and the Store spend less time preparing their icons. Clicking Apps or Games again reaches the open window faster. Monet checks that Zen saved the current session and waits briefly for a second window before suggesting Retry.
- **Steam.** Game boost can now recognize games that open a window before Steam finishes grouping their processes. It skips a second process scan when the last voice app closes during shader compilation. If Steam starts during a game or call, Monet can recognize download workers sooner. Opening a document with Steam in its name no longer triggers game checks after Steam closes. When several audio streams change as a game opens, Monet spaces out repeated checks while waiting for a stable reading. It still distinguishes brief bursts of activity from sustained work. It retries when Steam is slow to report a newly opened game. During a game or call, a temporary read error no longer lifts existing CPU limits on Steam downloads or recognized shader workers. Plugging in during a game can restore performance sooner when battery saver switches off. Monet keeps download and shader limits in place if a scan briefly misses Discord during a call, Steam’s process ID or its list of workers. Monet retries failed limits, recognizes replacement shader workers and preserves your CPU choices when restoring limits after a thermal change.
- **Sound.** Now Playing pauses progress checks when the screen is off or locked and catches up when you return. Volume sliders respond directly to the audio service. Sound stops tracking individual app volumes when you hide those controls. Speaker and microphone controls stay live even if the app mixer fails to load. A late reply can no longer undo the checkmark when you switch devices. Saved speaker names appear immediately. On supported systems the Sound panel checks for device changes less often while idle and still responds when you plug in a headset.
- **Returning to a window.** Games remembers which downloads to watch and skips rescanning unchanged entries when you return. Opening Storage directly starts the free space and drive checks while the page loads. If a drive changes while Storage is hidden, Settings disables the old drive list immediately and checks it once when you come back.
- **Opening apps.** The **Apps** button under **All apps**, installed apps in search and shortcuts such as “Finder” and “Activity Monitor” open faster. The panel shortcut brings Task Manager forward as soon as its window is found. The Store, Apps and the **Open Steam** button in Games now contact Monet’s launcher directly. Apps opening together share a window check. Repeated clicks reuse an app that is already starting, including apps that allow only one window. If the launcher refuses, stops replying or still can’t find the window, Monet names the app and lets you decide when to try again.
- **Reopen your work.** If the PC restarts again before Monet begins opening your apps, it can recover the pending session. At sign-in, Files, Zen, the PDF viewer and other apps share one check for new windows. Monet can recover if the desktop takes an extra check to report new PDF windows. Monet can now recognize a Zen session even when the browser already has hundreds of files open. Monet can place stable windows even when the desktop reports them in a different order. If an app refuses to start, Monet offers Retry sooner. On Retry, other apps can open while Files checks its saved tabs. If the desktop misses the first window check, Monet tries once more before opening any apps. Late replies cannot trigger a second launch. It can also recover from a damaged copy of the recovery code. Monet saves layout changes sooner while Fusion or another Bottles application is open. Games still get priority. If the restart file is busy, Monet keeps track of windows you close while it waits.
- **A second Fusion window.** Open Fusion, then search for **Fusion 360** in the Store and choose **Open second window**. Autodesk warns that multiple instances are unsupported. Save your work first and use a different design in each window. Regular launcher clicks still bring an existing window forward.
- **Autodesk Fusion.** Each separate Fusion editor now has its own title bar and window controls, matching Settings and the Store. Drag the bar to move a window or double-click it to maximize and restore. When you switch between designs, each editor’s Browser and Comments panels stay with that window. You can still use the exposed part of a panel when another window covers the rest. The controls stay clear of the toolbar even when maximized. Monet checks newly opened Fusion windows in batches, reducing CPU use and identifying designs sooner in the taskbar. The Store finds the shortcut faster. While Fusion starts, Monet spends less time checking unrelated Wine processes. If Bottles exits without opening Fusion, choose **Open Store** in the notification to review Fusion or use it online. With several designs open, the Fusion shortcut brings the frontmost design on your current desktop forward, even if Wine reports the wrong process number. If an update removes the launcher a Monet shortcut used, Monet reconnects Fusion and its existing sign-in shortcut the next time you sign in. After an Autodesk update, **Fusion settings** stays available and the next launch refreshes outdated shortcut icons. Quick clicks share one launch while settings finish saving and while Bottles hands off to Fusion. During a brief Autodesk update, Monet checks for the new files again before opening Fusion or returning from sign-in. With the Monet shortcut, Fusion can now remember its own window size and screen even when Wine gives it the same name as a game. In the Store, search for **Fusion 360** and open **Fusion settings** to match the screen scale or try software rendering for blank web dialogs. The Store explains how this workaround can affect CPU use. On supported Intel and NVIDIA laptops, turn on **Automatic graphics for Fusion** to use Intel on battery and NVIDIA when plugged in. Monet checks power when Fusion starts. Your current GPU choice stays in place until you change it. After all Fusion editors have been minimized for five seconds, Monet can group frequent timer requests from background helpers and Fusion’s dedicated Wine server. This now works across two editor processes in either minimization order. Monet checks for more helpers during the first minute. Then it stops sampling. Restoring any editor or opening another design returns the timers to normal. The Windows version runs through Bottles and remains experimental.
- **Backups.** Settings detects connected drives and explains why a setup stick, read-only drive or duplicate volume ID can’t be used. Storage protects your chosen backup drive from erasure. To reuse it, open **Backups** and choose **Stop**. Copy progress updates without rescanning every drive. Correcting a clock that was ahead no longer delays the next scheduled copy.
- **Earlier versions.** Settings now asks before turning off local history and deleting saved versions for every account. You can still browse local history if a USB drive check fails.
- **Apps and Games.** Monet reads your library as the window opens and loads details on selection. Apps skips unused translations in large launchers. Games skips an extra check when Monet already knows the Windows drive is closed. Apps draws Monet icons faster at your display scale and respects custom icons. The Discourse icon is visible again. If the Apps scan stalls, you can retry it. Resizing or refreshing keeps your place and keyboard selection. Scrolling or resizing while holding a mouse button cancels the click. Hidden buttons take less work to draw on PCs using software rendering. Apps can open while the desktop updates your recent history. Apps and Games reuse unchanged parts of large libraries. Tiles stay in place while downloads progress, and a held click is cancelled if the app underneath it changes.
- **Steam libraries.** Games reuses Steam’s saved banners and downloads backup artwork only when a cover is missing or fails to load. It skips damaged entries. If a library check stalls, Games keeps your page open and retries once. Choose **Try again** after reconnecting a drive. Paused downloads check less often.
- **Storage checks.** Storage finds the largest older downloads faster and shows free space while OneDrive checks its quota. Choose **Open Trash** to review files without scanning folders. Emptying Trash takes a separate confirmation and reports if items may remain. More storage settings shows cleanup options as each check finishes. Choose **Retry failed checks** to keep the results you already have. Clicks in cleanup and USB dialogs can no longer activate controls behind them.
- **Extracting archives.** After a restart, choose **Retry** in Transfers. Files checks the original archive and drive, keeps partial files and uses a new numbered folder. It can open the finished folder even after extraction exits. Transfers loads a long history faster, checks quiet extractions less often and responds sooner to Pause, Resume and Cancel.
- **Store downloads.** After a restart, interrupted installs and removals wait for you to choose **Retry**. You can keep browsing while the Store saves a request or starts a download. Cancelling an old transfer leaves newer attempts alone. A temporary download list error clears once the Store can read the list again. Minimizing the Store pauses its waiting animation and list updates. Downloads continue, and the latest progress appears when you return.
- **File previews.** Press Space to preview a folder, even when file sizes are missing. Files starts reading the first page or image while the preview window opens. It also reuses recent pages, slides and sheets. If a drive disconnects, reconnect it and choose **Try again** to return to the page you wanted.
- **Disk Usage.** Stop a scan, go back or close the window even when a drive stops responding. Monet retries a temporary read error once. If a drive disconnects, reconnect it and choose **Refresh**. Disk Usage spends less CPU time scanning large folders and shows the biggest items as it goes. While a drive is slow to respond, the window waits quietly for results.
- **Zen after sign-in.** Monet checks Zen’s saved tabs once while the windows settle and reads them again if the file changes. It checks the last matching Zen window’s profile first to avoid searching through every running app again. Changing to normal startup no longer leaves Monet waiting for additional windows. If Zen’s settings are unreadable, Retry stays available. A changing tab title no longer makes a successful restore look like a failure. Monet also confirms restored tabs sooner when window titles are missing or identical. It leaves windows in place if it can’t reliably tell them apart. If Zen takes longer to save its restored tabs, Monet checks again in the background. If one profile changes while another is still saving, Monet keeps the recovery details for Retry. Retry follows the original launch while it's still running.
- **About Monet.** Settings reads saved graphics card names so you can check your hardware without waking a sleeping laptop GPU.
- **Windows checks in Games.** Games shows when it’s checking for Windows and retries an interrupted check once. If a later check fails, it keeps the last confirmed result. Returning to Games within 30 seconds reuses that result. Press Refresh to check sooner.
- **Play on Windows.** Settings checks for Windows before loading game covers. If the check stalls, Monet retries once and offers **Try again**. If the game list can’t be read, your last working list stays visible while you retry.
- **Memory and responsiveness.** The Applications menu only sorts search results while you’re searching. This PC uses less memory and skips rewriting the drive list when only your pinned folders change. Game boost spends less CPU time checking background apps and recognizes OBS Studio and GPU Screen Recorder even when the desktop encodes their names. Monet skips scheduled backup checks until you set up a drive. The network watcher uses less memory until you connect to a network with sharing enabled. If a quiet app suddenly loads a large file, Monet gives it a fresh ten minutes before asking it to free memory. Monet also stops when the app gets busy, launches another process or the desktop can’t confirm which apps are in use.
- **Store browsing.** Opening **Installed** or a search starts checking local apps as the Store window opens. The Store checks saved listings with less work and rebuilds them if they contain an excluded app. It lets the catalog appear before saving a rebuilt copy. App details and installer dialogs load on first use. Saved rankings appear as soon as the catalog opens, even on a slow connection. Installed app details take one Flatpak check. Leaving an app page stops the lookup and keeps your downloads running.
- **Store.** While Flathub loads or is offline, you can search for installed apps, open them from **Installed**, change **Fusion settings** and browse **On your Windows**. Installed apps start in alphabetical order and keep their desktop icons when the catalog arrives. If the catalog fails, choose **Try again** below your search results. The Store keeps your search and local matches in place. It reuses an unchanged catalog after a restart, skips duplicates and uses less memory when rebuilding it.
- **Browsing the Store.** Opening a section skips loading Home first. You can start typing or switch to Downloads while the catalog loads. The Store keeps your search or the section you chose. In narrow windows, search and **Open installer…** move above the app list. Home loads pictures as you approach them and keeps your place when a download starts or finishes. If a screenshot stalls, you can still open the app’s page.
- **Opening installers.** Most Windows installers and local Flatpak bundles open for review while the catalog loads. The Store waits for the catalog when it needs to check for a Monet alternative. Queued files stay in order. If a drive stops responding, close the review or reconnect the drive and choose **Review again**. If the file changes before it opens, Monet asks you to review the new copy.
- **Quick Settings.** The Power panel skips checks for hidden controls and refreshes them when you go back. A damaged Keep awake timer can no longer stall startup or cancellation. Waiting for a Windows app request uses less memory and no longer wakes the listener every second on supported systems. Unlocking with the panel closed skips extra checks. Wi-Fi refreshes without checking unrelated devices, and the mixer stops watching volume while hidden.
- **Quicker Settings.** The first page appears without a fade. The sidebar loads artwork as you scroll and keeps it ready for your return. Light & Wallpaper loads your choices sooner and uses less CPU when checking painting progress. Power & Sleep uses less CPU at startup and when updating the battery display. The controls can load independently if one check takes longer.
- **Network sharing.** With sharing off, Monet checks once a minute for a shared network. On shared networks it still checks for programs accepting connections every five seconds.
- **Faster repeat opens.** Settings, Games, Apps and Store bring an open window forward sooner. Reopening an app just as it closes now starts a fresh window. Clicks during startup reach the same window as soon as it’s ready. An interrupted launch leaves the current page alone. Each Windows installer still gets its own review.
- **Task Manager.** Games and apps get their names sooner, even when a window title keeps changing. When two apps run helpers with the same name and one exits, the remaining helper shows the right app.
- **Wi-Fi and Bluetooth.** Settings responds to connection changes with fewer background checks. Recent Wi-Fi networks appear while the list refreshes. A late scan keeps your password field intact. Bluetooth checks all paired devices together and lets you retry failed connections.
- **Quicker sign-in and app updates.** Monet spends less time checking large caches after an update. Damaged startup records can be rebuilt while your saved apps reopen. If a hardware check fails, Monet keeps your lighter desktop settings, Steam startup timing and game shortcuts until it can check again.
- **Faster Applications search.** Press Enter to search immediately. If a window opens or closes as you press Enter, Applications checks the top match before opening it. Changing the search cancels the last request and prevents old results from opening. If suggestions time out, choose **Retry** to refresh the list or press Enter to try opening the first match again. Search for **Fusion**, **Fusion 360** or **Fusion360** to open Autodesk Fusion. Exact matches appear before Monet checks for installers in Downloads, Desktop and Applications. Include a filename like **Fusion Setup.exe** to search more folders.
- **More reliable shortcuts.** Monet refreshes app icons faster and keeps the last good icon if an update interrupts the replacement. Apps and Games skip unreadable shortcuts. Task Manager looks up missing names in one pass and skips extra icon searches for Flatpak apps already on the desktop’s icon path. Monet keeps your Windows shortcuts if it can’t read the latest app list.
- **Search locations.** In Settings → Privacy, choose which folders to exclude from file search. The Applications menu skips those folders when suggesting downloaded programs.
- **Smaller search index.** Settings → Storage → More storage settings shows how much space you could free. When you schedule cleanup, Monet prepares a smaller copy in the background. If files change, it can refresh that copy once before your next sign-in. Cancelling removes the copy. Monet skips cleanup if the index is busy.
- **Faster first use of text input.** Apps that use the input portal can start typing sooner on a new account. Monet ships the default keyboard list, lets IBus discover custom keyboards and keeps any input method already running.
- **Calendar.** Closing the clock releases its notes watcher. If you edit a note in one calendar while another is loading, the second one checks for the new text.
- **Weather.** The panel and desktop share their first forecast check. Weather updates the detailed forecast when you open it and skips drawing new rows while it’s closed. Changing your location during a refresh now updates both widgets. When the forecast is fresh, the desktop card skips the background check every minute. You can still refresh it at any time.
- **Quieter Settings.** Light & Wallpaper, Notifications and supported Display controls listen for changes so they can check less often while idle. Timed Do Not Disturb still updates as it counts down.
- **Fewer background checks for Mist and Smoke.** Monet schedules sunrise and sunset changes instead of starting a theme check every minute. Automatic switching also recognises colours inherited from KDE’s theme defaults.
- **Zen windows.** Monet checks again if Zen is still saving a window when Monet records your session. If you close one window just before restarting, Monet can reopen the remaining window in the right profile. Regular tabs stay with their own window by default. Pinned tabs stay shared. To reopen both windows, leave them open when you quit Zen or restart Monet and keep **Open previous windows and tabs** enabled.
- **Browser controls.** Zen waits for you to release a toolbar button before moving it around the notch. Edge swipes and middle-click paste are off by default. Your explicit browser preferences still apply.
- **Window edges.** Windows saved against the bottom edge follow the available space as the panel settles after sign-in. Snapped windows meet at the same edges on fractionally scaled screens.
- **Window controls.** Minimize and Maximize stay in sync when an app changes which actions it allows. Moving the pointer through apps and games takes fewer checks from the desktop.
- **One writable USB stick.** The Windows USB maker downloads this build, checks it and makes one FAT32 volume named **MONETLIVE**. If the server refuses to resume or the cached copy is damaged, the maker automatically tries one fresh download. It reads the boot files twice to catch unreliable reads before you restart. Back up the stick before confirming erasure. To reuse an older split stick in Monet, choose **Settings → Storage → Disks and partitions → Show details → Reset USB stick**. Select **Everyday storage** for exFAT.
- **Make or repair a Setup USB in Monet.** In **Settings → Storage**, choose **Make Setup USB** on a backed-up stick. Monet checks the complete download before erasing. If copying stops, reconnect the **MONETLIVE** stick and choose **Check & repair**. Monet resumes matching files and replaces damaged or missing Setup files. It stops if it detects a file changed during the copy. It waits for slower sticks to appear and can reopen a stick left read-only by interrupted verification. It keeps your other files and checks all seven Setup files before you unplug.
- **Faster Setup USB preparation.** On supported drives, Monet checks large boot files while reading the ISO and shares their data to save space. If space runs short and you already have the complete image, Monet can free space by removing its own unfinished copy after verifying yours. If it still needs space, it shows how much.
- **USB power protection.** Monet asks the system to wait before sleeping or shutting down while it writes and verifies a Setup stick or resets a USB drive. The screen can still turn off and lock.
- **USB progress and results.** You can close Settings during a repair and reopen Storage to see progress. After verification, Monet can show the result again while the same stick stays connected, unmounted and unchanged. Drives without write counters show the result once.
- **Changing drives.** Storage checks again automatically if a drive is slow to appear. If you swap sticks while a confirmation is open, Monet closes it and asks you to choose the drive again. Connecting another drive leaves your original choice intact.
- **Interrupted Setup downloads.** If your connection drops or the server is busy, Monet keeps your progress and retries automatically. If the last byte arrived before the connection dropped, Monet verifies the image immediately. If the connection stays down, choose the stick again in Storage when you're back online. Monet checks the complete image and the selected drive before writing.
- **Windows setup recovery.** If the Windows image and drivers outgrow the setup area, **Check space** shows what fits before retrying. Eligible PCs can review a larger setup area and reuse the download. Existing reservations are preserved.
- **Earlier drive checks.** Monet checks both areas reserved for Windows before downloading or preparing the image. If it finds a filesystem it can’t verify, **Review drive** opens the system drive’s details. You can still create a Windows USB image.
- **Windows setup progress.** Settings uses fewer resources to follow an installation. If a check fails, it keeps the last progress and tries again automatically. **Try again** checks the status without starting another download.
- **Windows 11 USB creation.** Open **Settings → Play on Windows → Create USB image**. Monet reads back the startup files from the finished image and checks them against the originals before offering the USB writer. Use **Open USB writer** to select a separate stick of at least 16 GB and confirm erasure.
- **Smaller Windows USB builds.** The current installer needs up to 28 GiB of working space, down from 38 GiB. Monet checks the final Windows files, shows verification progress and tells you where to free space. **Try again** rechecks the download and clears interrupted working files.
- **Windows USB recovery.** Monet remembers newly created images across restarts, even if the drive number changes. If a progress check fails, Settings checks again automatically. **Check again** refreshes the status without starting another download. If space runs out, Monet keeps the partial download and tells you to free space.

- **Play on Windows.** Open **Games → Install Windows…** or **Settings → Play on Windows**. If you didn't reserve space, Monet checks for unallocated space at the end of the drive without resizing existing partitions. Back up your files before approving installation. If Windows may already be installed, **Find Windows…** offers to restore its boot entry and restart after confirmation.
- **Steam games across systems.** Search Games for **ROB RUN** to open its Steam page. With Windows and Monet Bridge ready, **Restart & Install** sends the selected game to Steam in Windows. To reuse a download from Monet, choose the **Windows games** Steam library or move the game there from **Installed Files**. Windows-only games still need Windows to play.
- **Power & Sleep.** Battery readings update just as often with less background work. Quick changes to timers, buttons and lid actions now save in order, even when you switch pages. The charging limit and password-after-sleep switches wait for confirmation. If a change fails, the affected setting shows where to retry.
- **Secure Boot from Settings.** On supported PCs, **Settings → Security** can request Secure Boot without a trip into the BIOS. Some ThinkPads need a separate certificate step and a second restart. After each restart, a sign-in notification reports the result and links back to Security. **Disk recovery key** lets you verify a saved Monet key or add a spare on compatible encrypted PCs.
- **Open a Windows download.** Double-click an `.exe` or `.msi` to review it. Choose **Run in Monet** for a trusted program or **View in Store** to look for a Linux version. Each review keeps its own file selected, even under **More options…**. Monet asks you to review a changed download again. Fixed a Proton startup error that could stop the installer from appearing.
- **Protected games.** Recognized Epic and anti-cheat installers now offer **Game setup**. Installing Epic adds it to Applications. Earlier installs can use **Add shortcut** in Settings. Settings also offers Steam’s BattlEye and Easy Anti-Cheat runtimes. If Monet added the complete startup profile, you can turn it off for the next boot. Games shows the local library while compatibility reports load.
- **Game settings.** The FACEIT shortcut opens the Secure Boot controls directly. Escape cancels a startup review and a double-click can no longer confirm it by accident. Switches keep your saved choices when you leave the page. Changing function keys or replay skips a full scan of devices and game libraries.
- **Performance overlay.** Switch it on for the next launch of a Vulkan game that uses Monet’s Steam helper or a local game shortcut. New setups leave other apps alone. **Include other Vulkan apps** keeps the wider option for other launchers from your next sign-in.
- **Steam downloads and shaders.** While a game is in front or a voice app is open, Monet checks for new download and shader threads every quarter second, even when Steam moves a known shader compiler into a separate group. These workers share fewer CPU cores during play and calls. New shader helpers now follow changes to CPU limits as the PC heats up or cools down. If the priority service restarts, it restores their usual CPU access before checking again.
- **Apps opening during a game.** Steam and voice checks keep running while Monet connects to the power service, checks the power profile or looks up priorities for new apps. During a busy game, Monet checks for calls a little earlier to keep background apps within their CPU limits. Starting a call still triggers an immediate check. If the system is briefly unable to remove an app’s CPU limit, Monet tries again. If Monet briefly loses track of a running game, it can restore game priority without making you switch windows.
- **Browser calls while gaming.** Monet restores an app’s usual priority when it detects a call or playback. If it can’t check all of a browser’s audio processes, it releases the background limit. Game boost considers the combined CPU use of busy background apps when deciding whether to limit them.
- **Switching out of games.** Monet restores background apps’ CPU and disk priorities faster and retries if a check gets interrupted. If you change a priority during play, Monet keeps your choice.
- **CS2 frame pacing.** With Game boost active, Steam shader and download workers use fewer cores during CS2. This can slow background work. The game keeps its resolution, frame cap and CPU access.
- **Windows games.** Recognized games opened from Applications or Files now get the same graphics preferences as in Games. Fixed a startup crash when Steam uses Monet’s launch helper with UMU-Proton.
- **Windows apps on hybrid laptops.** On supported Intel and NVIDIA laptops, **Power & Sleep → Integrated graphics for Windows apps** defaults to **Power saver**. Choose **On** for every launch or **Off** to let apps decide. The setting leaves recognized games and manual GPU choices alone. Reopen an app to apply the change.
- **Last game.** In Settings → Games & Controllers, Monet keeps checking for graphics activity during long loading screens. It hides the graphics card when several games are in front. The summary stays in memory and clears when the priority service restarts.
- **Heat during play.** On supported PCs, Last game shows when the CPU slowed down to cool off, even on battery. The check leaves your power plan and thermal controls alone.
- **Task Manager graphics.** The Graphics column uses less CPU, especially with large Windows apps open. It leaves sleeping NVIDIA cards alone, stops its sampler when hidden and retries once if the driver stops reporting. The app list follows the card you select, clears old readings when you switch and stays steady on Pause.
- **Find files.** Switching folders no longer reloads all your pins. Open the location menu to see the latest bookmarks. Right-click a folder and choose **Find files here…** or open **Find files** from the launcher. Nearby matches appear while Monet checks subfolders. If a drive stops responding, **Retry** keeps the search and filters. Press Space to preview a result. Drag it to another folder or use Ctrl+C to copy it. Ctrl+Shift+C copies its path. Sort by size or date and go Back and Forward without losing your selection. Large searches continue past 200 matches.
- **Disk Usage.** Press Space to preview a file or folder before moving it to Trash. Close the preview with Space or Escape. Each tab keeps its filter and selection and shows the size of matching items. Use Ctrl+C and Ctrl+V or drag to copy items to another drive. Cleanup ideas skip unfinished downloads and files with other hard links.
- **Smaller screens.** Disk Usage keeps long folder paths easy to copy. Find files makes room for sizes and dates as the window narrows. Settings gives the Secure Boot review more space, and the notch returns to its chosen width when you change display scaling.
- **Laptop wake and idle.** Monet retries a dark laptop panel sooner after resume. The gaming service listens for app launches so it can check less often when idle.
- **Watch a Window.** Still previews use less CPU. When you minimize a preview, alerts and notch updates keep working. Restoring it shows the latest frame.
- **Desktop motion.** The notch changes height more smoothly when you switch pages, even after changing display scale. The Settings sidebar moves with the page without overshooting. The music bars now move together and ignore tiny fluctuations in steady audio. With reduced motion on, the notch stops measuring audio levels for the animated bars.
- **Ember for Spotify.** In dark mode, Spotify now uses warm charcoal panels, cream text and apricot controls. Album art still tints the player, and your library, tracks and controls stay in the same places.

### New in 0.9.9-4

- **Monet only by default.** On a clean install, choose **Save room for Windows** to leave 100–128 GiB for Windows and 10 GiB for setup files. Nothing downloads at sign-in. Existing installations keep their partitions.
- **Add Windows later.** Open **Settings → Play on Windows** to download Windows 11 from Microsoft or choose an ISO. Monet verifies the automatic download against Microsoft's catalog. When Windows opens, you can set a password for your new local account. Windows may still ask for a Microsoft account on some builds.

- **Follow Windows setup.** See preparation progress in Settings. On the first Windows desktop, use Tab and Enter to set your password. Monet shows what it’s installing and takes you back when setup finishes.

- **Install apps from a download.** Double-click a Flathub `.flatpakref` to review the app and choose **Install**. You can also use **Store → Open installer…** for Flatpak files and Windows installers. For familiar Windows downloads such as Spotify, the Store offers the matching Monet app.
- **Fix missing app components.** The Store now checks that required components were installed. If a Flathub app such as Bottles fails to start or finish setup, open its Store page and choose **Repair**. The app and its data stay in place.
- **Set up Fusion 360.** Search the Store for **Fusion 360** to download Autodesk’s Windows installer, open Fusion in your browser with an eligible account, or try the experimental Bottles installer. After installing in an Application bottle named **Autodesk Fusion 360**, quit Bottles and choose **Finish Fusion setup** in the Store. This adds a shortcut and offers to return browser sign-in to Autodesk Identity Manager. Desktop sign-in and CAD work remain unverified.
- **Quick notch settings.** Open the notch and select the gear on Home to change hover previews, auto-hide, the clock or playback buttons. Choose **More settings** for the full editor. Back and Escape return to Home.
- **Disk Usage.** See which folders take up the most space, open a folder to explore it or find the largest files across its subfolders. **Cleanup ideas** explains why a file is worth reviewing. You choose what goes to Trash.
- **Spotify artwork.** Playlist photos grow with the available space and stay fully in view. Albums, EPs and playlists show one banner image when it’s ready. Artist release grids fit as many albums as possible beside the photo. Lists start right below the controls.
- **Switching playlists.** Playlist headers keep their size while songs load. Monet remembers recent artwork and can prepare a photo when you pause over a playlist or artist.
- **Artist profiles.** Wide photos fill Overview like they do on About and fade behind the first songs. Loading more songs keeps the photo in place. Monet can show a fuller version of a tightly cropped banner when the same shot appears in the artist’s gallery.
- **Spotify layout.** Artist tabs use a simple underline. Your favorites and Popular sit side by side when there’s room, with play counts closer to song lengths. Artist photos and album covers add subtle color to each page.
- **Spotify efficiency.** The right sidebar slides in and out. In **Settings → Monet**, choose **Full efficiency** to skip decorative photos, animations and preloading, or **Full efficiency on battery** to switch automatically when unplugged. A still equalizer marks the playing song. Minimizing Spotify pauses visual updates while music and notch controls keep working.
- **Quieter Task Manager.** On laptops with NVIDIA graphics, Applications and Processes can track the built-in GPU while the dedicated card sleeps. Game monitoring starts when an app uses the card. Open **Performance → Graphics** for detailed readings.
- **Now Playing and lyrics.** The player has larger artwork on wide screens, clearer controls and a soft tint from the playing song. Hover over the lyrics popup or use the keyboard to reveal extra tools. Close stays visible. Short fades respect reduced motion.
- **Spotify listening.** Add songs to playlists from **Most listened to by you**. The lyrics popup gets out of the way while you choose a playlist. A small line marks the current track when you open its album from another playlist. Spotify Settings groups related controls and keeps equalizer presets readable in both themes.
- **Smoother page changes.** The notch keeps enough space for both pages when you reverse direction. Pressing **Done** while the editor is loading restores the page you pinned. Toggling Keep awake off and on quickly no longer loses the second press as the service exits.
- **Waking the laptop.** After sleep or opening the lid, Monet checks whether the built-in screen is still off and retries briefly while the display reconnects. Your lock screen and external monitors keep their settings.
- **Function keys in games.** The top row now keeps its usual controls by default. With Fn Lock off, hold **Fn+F1** or **Fn+F2** to vote in CS2. To use the function keys directly in games on supported ThinkPads, turn on **Settings → Games & Controllers → F1–F12 while playing**.
- **Switching between games and work.** Monet recognizes Windows apps in standard Bottles Application profiles. With Game boost on, a heavy background job such as a Fusion export can give the game more CPU time. Switching back restores the app’s usual limits even if a game stays fullscreen on another monitor.
- **Game boost.** In Automatic mode on external power, supported PCs switch to Performance while you play. On PCs with at least eight logical CPUs, Monet also limits CPU use by busy background apps so they leave more room for the game. Heavy background work may take longer. Switching away or unplugging restores normal operation. Returning to the match skips the initial two-second delay for Performance. You can turn Game boost off in **Settings → Games & Controllers**.
- **Steam graphics.** New games can use the dedicated GPU on their first Play, even if you plugged in after opening Steam. No manual launch options or Steam restart needed. On supported hybrid laptops, Game boost enables **Settings → Games & Controllers → Steam on battery** by default. This can shorten battery life while Steam is open. Turn it off to use the dedicated default only when starting Steam on external power. Native games set up by Monet check power again at Play.
- **Graphics for local games.** On supported dual-GPU laptops, Game boost can start a Windows game added directly to Games on the dedicated GPU while plugged in. The game keeps that GPU until it closes. Your own GPU selection takes precedence.
- **Games and voice chat.** If the PC is too busy to start a graphics or voice check, Monet keeps monitoring Steam and retries the failed check. While you play or have a voice app like Discord open, Monet checks Steam for new shader workers every quarter second. It keeps shader compilation and recognized Steam download workers on fewer CPU cores. Voice apps get a larger share of CPU and disk time when apps compete, even between audio streams. Downloads can take longer. If your connection fills up, open **Settings → Games & Controllers → Downloads** to set a speed limit in Steam.
- **Easy Anti-Cheat.** Search Settings for **Fortnite** to check this PC for Epic’s Linux beta and install the Epic Games Launcher. Startup changes require review and a restart. There’s also a shortcut to the Proton EasyAntiCheat Runtime for Steam games that support it.
- **CS2 frame timing.** When Game boost starts native CS2 on the dedicated GPU while plugged in, Monet asks Linux to wake the game more promptly after short waits. CS2 keeps your resolution, graphics settings and frame limit.
- **Heat during play.** On supported CPUs, Game boost gives busy background apps less CPU time for 30 seconds after thermal throttling. If the power service reports a temperature warning or blocks Performance during play, Monet releases its request and waits before trying again.
- **Power switching.** The OS image addresses two TuneD problems that could prevent Performance from starting after many switches or leave it on after a game closes.
- **More space for the folder path.** Files keeps Search and navigation together. Use **Add to Places** to save the folder you’re in, **Folders** to browse the tree and **Filter** to narrow the current list by name.
- **Pinned folders.** Local folders you add to Places also appear under **Pinned** in This PC. Use the arrow beside **Up** to jump directly to a parent folder, even when the address bar shows only your bookmark.
- **Find your way in Files.** With the default start location, **This PC** and **Create Folder** have toolbar labels. **Alt+Up** takes you from Documents to Home, then to This PC. At the top of a drive, **Up** takes you straight to This PC. The arrow beside **Up** shows the drive by name. **Alt+Left** retraces your steps.
- **Open copied folder links.** While browsing local files, press **Ctrl+L**, paste a `file:///` link and press **Enter**. Files handles encoded spaces, accents and number signs. Ordinary paths keep their literal percent signs.

### New in 0.9.9-3

- **Smoother scrolling in Spotify Home.** Home prepares playlist covers one card at a time during idle periods. It keeps thumbnails on demand when Data Saver is on, the connection is slow or rendering quality is reduced.
- **Less waiting at game launch.** Monet lets Steam prepare Vulkan shaders in the background when you haven't already chosen a setting. On PCs with at least three logical CPUs, it leaves some CPU capacity free for the desktop while shaders compile. You can change background processing in Steam → Settings → Downloads. New shaders and driver updates can still require processing.
- **Matching artist stats.** World ranking lines up with Top listener cities below it. Monthly listeners and Followers share the remaining space evenly. In narrow windows the cards stack at full width.
- **Back leaves the artist.** Switch between Overview, Albums, Singles, About and other sections, then press Back once to return to the page you came from.
- **More artwork for playlists.** Discover mixes and personal playlists share a photo header. Wide views use a photo of the most featured artist when available, with the playlist cover as a fallback.
- **A clearer Spotify menu.** The three dots stay aligned with the collapsed Library as you zoom. Mist adds a darker background behind the white dots.
- **Close lyrics on any song.** The small Spotify popup has its own close button, even if the next track has no lyrics. Escape works while the popup has focus.
- **Keep awake on battery.** A manual hold in the notch stays on when you unplug. Timers keep their original end time.
- **Read day notes beside the calendar.** Select a date in the notch to see its note on the right. Use the pencil to edit it or open **Upcoming events** for your agenda.
- **Find the apps you have open.** Task Manager starts with apps that have windows, including minimized ones. Select **Show background processes** to see the rest, or search for a window title, application or desktop ID. Common processes now show a readable name alongside the executable.
- **Navigate Files from This PC.** Folders and drives have separate sections. Expand folders in Details, go up a level, return Home or create a folder from the toolbar.
- **See your storage at a glance.** This PC shows space bars and available storage. Toggle the folder tree with F7 and the details pane with F11. Extra folder tools are under **Advanced** in the right-click menu.
- **Open PowerPoint slides in Files.** Double-click a PowerPoint, Word or Excel file to open it in a compatible app. If you need one, Files offers LibreOffice in the Store. ZIP files still open in Extract.
- **Browse documents with Space.** Step through PDF pages, simplified PowerPoint slides and visible Excel sheets with the arrows in Quick Preview. Left and Right also turn pages and slides. Press Space again to close.
- **Choose which app opens your documents.** Search Settings for “pptx”, “Excel” or “Word”. Default Apps lists supported formats and checks that the desktop saved your choice.
- **Find tools by name.** File Search, Remote Desktop, Screen Sharing and System Logs have new names and icons. You can still search for their original names.
- **Quieter notifications.** Filter apps by name to control their popups and taskbar badges. Search Settings for “notification volume” to adjust the sound. Several extractions failing in quick succession share a single Files notification. Transfers keeps the individual results.
- **More consistent desktop controls.** Settings, Games and Store share motion timings and window button feedback. Storage dialogs use matching spacing and buttons. Settings shows progress on slow page loads.
- **Update personal apps.** Manual and automatic updates cover Flatpak apps installed just for your account. Settings shows progress and retries.

Install 0.9.9-3 in **Settings → Updates**. Choose **Check for updates**, install the regular update and restart. Beta 3 uses the same signed OS images. Its next regular update switches back to the stable channel.

For a new installation, use **Monet-0.9.9-3-Make-USB-Stick.exe** on Windows or write **Monet-0.9.9-3-Setup.iso** to a USB stick. **Monet-0.9.9-3-Installer.iso** is the fallback installer. Check the downloads against **SHA256SUMS.txt**.

**Compatibility** · Monet remains a preview. Testing covered fresh installation, upgrades and rollback in virtual machines. We haven't measured repeat CS2 launch times or verified every physical GPU, display, battery and sleep configuration. A complete round trip through Windows on current hardware remains unverified.

### New in 0.9.9-2: A more reliable everyday desktop

- **Complete Spotify song credits.** Song details use Spotify's full contributor feed, including composition, engineering, production and performer roles. Multiple roles stay grouped under the credited person, and long credit lists load beyond the first page.
- **Keep shuffle when changing music.** The latest shuffle choice carries across playlists, artists and albums and survives restarting Spotify. Picking a specific song still starts that song. Background artist headings stay hidden while the full song-details view is open.
- **Repair older update addresses.** Regular updates recognize Monet's former registry account while retaining the image variant, tag and signature checks. PCs already stuck on the retired address need the [one-time repair](https://github.com/JonathanWenell/Monet/blob/main/docs/INSTALL.md#updates-fail-with-403-at-the-former-repository-address).
- **Smoother Spotify Home scrolling.** Offscreen rows keep their real layout, avoiding repeated whole-page recalculations. Local before/after tests show fewer long frames and dropped frames. Full visual effects remain available on capable hardware. Initial content loading can still hitch.
- **Clean artwork corners.** Album covers, playlists and library pictures keep Spotify's matching image and container corners, removing the grey rim. Artist pictures retain their circular shape.
- **A clearer Task Manager.** Startup shows app icons, statuses, counts and filters. Applications includes terminal-launched apps, AppImages and minimized windows. Keyboard navigation keeps focused actions visible, and the System row explains memory outside app processes, including kernel memory and temporary files in RAM.
- **More accessible controls.** Settings switches announce their name and on/off state. Startup keeps focus on the app after saving, and Escape leaves the app menu correctly.
- **More useful Files and import dialogs.** Downloads opens the correct folder and starts with newest items first. Details columns make room for sizes and dates, and supported file pickers show image previews.
- **Window controls around the notch.** Monet's controls and Zen's header use the exposed sides while windows keep their full height. Apps with their own controls avoid a duplicate bar. For other covered content, hide the notch for 15 seconds from its menu or with **Super+Shift+N**. Its clock and empty frame areas close the expanded notch.
- **A quieter first boot.** Steam waits until you open it instead of interrupting setup with its updater; existing personal startup choices are retained.
- **More control over app access.** Flatpak Privacy controls add read-only and writable folder grants, removal of grants, and supported audio-access controls.
- **More complete recovery.** Restore selected Flatpak applications from a backup inventory with progress, cancellation and retry. Recovery tests cover interrupted workers, full destinations and offline sources while preserving existing files.
- **Multipage scanning.** Save multipage PDFs and use feeder/duplex options reported by the scanner. Cancelled or failed scans leave existing files intact.
- **Complete, verified releases.** Signed images, both installers and the required desktop walkthrough finish before downloads and update channels advance. Interrupted publication can be retried. The vulnerable optional Electron dependency chain has been removed.

Download **Make-USB-Stick.exe** on Windows, or write **Setup.iso** from Linux or macOS. **Installer.iso**, the Linux package and Windows Bridge package are also included, with SHA-256 checksums. Existing installations receive the release through Settings → Updates.

**Compatibility and test scope:** Monet remains a preview. Physical GPU variants, laptop sleep/wake, Wi-Fi/Bluetooth reconnection, docks/mixed scaling, battery drain and scanner feeder/duplex compatibility are not comprehensively qualified. The current successful Monet → Windows → Monet roundtrip is still unverified; cancellation and missing-loader recovery have VM coverage. See the [release qualification record](https://github.com/JonathanWenell/Monet/blob/main/docs/RELEASE-0.9.9-2.md) and [hardware testing scope](https://github.com/JonathanWenell/Monet/blob/main/docs/STABLE-0.9.9-2.md).

### New in 0.9.9-2 beta.11 — published 7 December 2026

- **Hear Settings switch states.** Settings exposes each switch as one named checkbox, including its current on/off state, instead of a button and an unnamed visual checkbox.
- **Keep your place in Startup.** Enabling or disabling an app keeps keyboard focus on that same app as the list reorders. A save does not take focus back after you move to search.
- **Leave the app menu with Escape.** Escape from pinned apps, recent files or All apps follows the menu's navigation instead of inserting an invisible search character. Ordinary typing still starts a search.
- **Exercise interrupted publication.** CI now tests real image-manifest transfers against a private registry, including a failure between the two update channels and a retry that leaves completed work intact.

[Beta.11 was published for hardware testing](https://github.com/JonathanWenell/Monet/tree/v0.9.9-2-beta.11). The accessibility fixes passed with actual keyboard and Orca checks; fresh installation, two candidate boots, recovery and rollback to 0.9.9-1 also passed. Both beta channels then offered those qualified images, and the installed 0.9.9-1 updater confirmed the offer. At beta.11 publication, stable remained at 0.9.9-1. The regular 0.9.9-2 release is now available with the preview compatibility scope stated above; physical hardware and broader accessibility checks remain open. See the [stable-readiness record](docs/STABLE-0.9.9-2.md).

### New in 0.9.9-2 beta.9 — published 6 December 2026

- **Clearer Task Manager searches.** Aggregate System and Other groups disappear while filtering applications and return when the search is cleared.
- **Reach long lists by keyboard.** Applications and Startup keep focused actions visible as Tab, Shift+Tab and arrow keys move through entries. Process groups also support keypad Enter, and window/startup actions provide more useful accessibility descriptions.
- **Test recovery when things go wrong.** New checks exercise a killed restore worker, a full destination, offline app sources, cancelled downloads and retry without replacing current files or duplicating completed work.
- **Remove vulnerable SDK dependencies.** The Electron integration drops its obsolete optional native dependency chain. CI now audits the complete dependency graph, including optional packages.

Beta.9 has been superseded by beta.11. Its fresh installation, signed beta.8 → beta.9 update, second boot and rollback passed with saved data intact. The [qualification record](docs/RELEASE-0.9.9-2.md) retains its actual-app coverage and the remaining hardware checks.

### New in 0.9.9-2: Reliability and everyday consistency

- **A complete update before it is offered.** Signed image candidates wait for both installers and the required installed-desktop walkthrough. Release downloads are assembled and checked in a draft before the update channel advances.
- **Open the folder you chose.** Downloads repairs a stale built-in bookmark that could open Desktop. New Files profiles use a familiar Details view with folders first and Name, Size, Type and Modified columns.
- **See what starts and what is running.** Task Manager's Startup page shows application icons, explicit statuses, counts and filters. Applications also lists windows from terminal-launched programs and AppImages, including minimized windows.
- **Reach the right window controls.** Monet's dropdown starts reliably after reloading and reacts when changing desktops or enabling hover controls. Apps with their own controls, including Bambu Studio's main window, avoid a duplicate bar; ordinary dialogs retain their controls.
- **Close the notch with one click.** The clock, heading and black outer margins close the open notch. Hover does not immediately reopen it, and its page controls remain usable.
- **Reach controls beside the notch.** Monet's window controls and Zen's native header controls fit into the exposed sides, including Zen's compact hover bar. Windows keep their full height. For covered content in other apps or web pages, right-click the notch and choose **Hide notch for 15 seconds**, or press **Super+Shift+N**; press again to restore it early.
- **A quieter first boot.** Steam waits for you to open it instead of launching its updater automatically. Explicit personal startup choices are preserved.
- **Choose an app's folder access.** Privacy adds read-only and writable folder grants, removal of grants and Flatpak's combined audio access control, with confirmation of the saved result.
- **Restore applications with your files.** Backups lets you select Flatpak apps from a saved inventory and reinstall from configured sources, with per-app progress, cancellation and retry.
- **Scan multiple pages.** Scanning can save multipage PDFs and use feeder and duplex options reported by the scanner. Failed or cancelled jobs leave existing documents intact.
- **Measure responsiveness.** An opt-in Spotify collector records frame timing and input delay for repeatable comparisons. This beta does not claim measured improvements across untested laptops.

See the [0.9.9-2 qualification notes](docs/RELEASE-0.9.9-2.md) for tested behavior and remaining hardware coverage. Scanner compatibility, physical battery drain, sleep/wake, wireless reconnection and mixed-monitor scaling require checks on the actual hardware.

### New in 0.9.9-1: Recovery and everyday controls

- **Keep updates and rollback in agreement.** Both read the same saved-system state and refresh after every installation or rollback attempt. Restart actions wait for confirmation. A rollback waiting for restart is protected from later automatic or manual updates.
- **Smoother Spotify browsing.** Home and artist pages reuse loaded content and adapt visual work to the available hardware. Artist photos continue through releases and About, track counts line up with Popular, and hidden sidebars stay hidden during playback changes.
- **Reach desktop controls reliably.** The compact notch keeps its media and Keep awake buttons clickable over other windows, opens without briefly shrinking, and expands to fit its contents. Window controls stay reachable when windows overlap, and Task Manager can be moved by dragging an empty surface.
- **Keep recovery copies when a backup fails.** Incomplete external copies remain retryable and keep the last successful backup date. A failed hourly snapshot leaves older versions intact, and Recovery checks scheduled backup failures as well as manual copies.
- **See which system is running.** Updates separates Running now from After restart, including beta numbers and rebuilds. Automatic-update changes wait for confirmation, and failed beta lookups offer Retry instead of claiming there is no newer beta.
- **Go back with confirmation.** Settings confirms that the saved system is selected before offering a restart, keeps failures visible and prevents duplicate rollback requests. A failed recovery check now offers Refresh instead of looking like no saved system exists. Local image installs, encrypted installations and customized systems can read their saved deployment too.
- **Clearer Spotify pages and lyrics.** Artist covers are taller, Most listened shows each track's total play count, and scrolling uses a compact header with a background that spans the playlist. Expanding lyrics closes the small popup; the microphone closes full lyrics and returns you to the same place in the page.
- **Readable dark popups.** Dark tooltips and disabled controls use consistent, legible colors across Monet's glass, matte and solid styles.
- **Widget edits stay saved.** A background configuration refresh no longer discards a checkbox or text change waiting for autosave. Changes to other settings still appear, and undo and saved layouts keep working.
- **A calmer restart.** Browser close-tab confirmations keep Monet's shutdown screen visible. Cancel to return to your apps, or explicitly choose Restart anyway or Shut down anyway after the unsaved-work warning. Zen's restored windows are matched to their saved positions rather than their launch order.
- **A more personal lock screen.** The Monet clock, painting and password card share a clearer layout, with a compact arrangement for smaller screens.
- **Spotify remembers your layout.** Hidden sidebars stay hidden between pages and when another playlist starts. Deliberately opening a panel still takes priority. Shuffled playlist starts get a fresh session, and Most listened combines duplicate releases of the same recording while keeping extended and other distinct versions. Search results stay inside their scrolling glass panel.
- **Control each app's sound.** Quick Settings now shows app volume controls without changing the master output volume.
- **Time on your notch.** Activity settings offers separate clocks for the closed notch and inside the open notch, following your time format.
- **Playback on the small notch.** Previous, Play/Pause and Next stay visible while a media player is available. Hovering the controls keeps the notch compact, and its settings button now uses a gear with a Settings label where space allows.

- **Find and preview notch pages.** Browse feature sections or search when choosing shortcuts. Pages now offers 24 choices, including lyrics, Up next, Recent captures, snippets and emoji, with live editing on the real notch. Pages shows the selected page or the arranged sections; Layout resizes the actual notch from its corners or sliders. Companion changes appear immediately on the resting notch, including companions normally hidden between visits. Done, leaving the editor, minimizing or closing Settings returns the notch to its previous state. Filter the page list by section, then return to All sections to drag pages into order.

- **Keep text and images in their places.** Clipboard shows three compact text copies without repeated labels. Copied images stay in Recent Captures. The notch shortcut chooser can search all tools and pages, including screenshots, colour picking, lyrics and app launchers.
- **Arrange the notch directly.** Drag page grips to reorder with a live preview, and click the small icons in Layout to replace or remove shortcuts such as Timer and Clipboard. Use + to add one. Overview cards now open their matching settings pages.
- **Choose where notifications appear.** Settings → Notifications includes screen positions, a shortcut to the right of the notch, and a preview you can freely drag anywhere on screen. Save the position and send a test notification to check it. A small app icon beside the notch identifies new notifications and opens them when clicked. Message text remains optional; the notch’s Activity settings let you control the icon and text separately.
- **Review an app’s access.** Open Settings → Privacy → App access to see the network, file, audio and device access granted to installed Flatpak apps. Ordinary desktop apps are clearly identified as outside these sandbox controls.
- **Choose which apps can use the network.** Allow or turn off network access for an individual Flatpak app in your account. Quit and reopen the app for the change to take effect.
- **Keep your other permissions.** Changing network access preserves existing folder grants and other overrides, including after an app update. The page checks the saved result before reporting success.
- **Find the app you need.** Search installed apps or move through the list with the keyboard. Separate installations are identified, and the page explains when an account-level change affects multiple copies of the same app.
- **Restore with a preview.** Settings → Backups can review a saved account, restore selected personal files, desktop preferences, saved layouts and an app inventory, and keep conflicting current files. Restore can be cancelled and retried without creating duplicate copies. Credentials and installed applications stay separate.
- **Connect your VPN.** Settings → Internet lists saved VPNs, confirms connection changes and imports OpenVPN or WireGuard profiles. Imports stay disconnected until you choose Connect; the desktop handles credentials.
- **Print and scan from Settings.** Discover and set up driverless IPP printers, send a test page, select a default and cancel your waiting jobs. Find SANE-compatible scanners and save a single page as PNG at 150 or 300 dpi, with cancellation and protection for existing files.
- **Status that keeps up.** Print queues notice jobs from other apps. VPN and printer refreshes keep unchanged controls focused and leave failure messages visible. Restore and scan progress catch up when you return to Settings, with cancellation available during background checks.

Scope: app permissions other than network access are review-only. Scanning is single-page PNG; use Advanced for printer-specific setup. Virtual device tests do not certify physical printer/scanner compatibility, VPN provider login dialogs or hardware sleep/wake. See the [release qualification notes](docs/RELEASE-0.9.9-1.md) for coverage and restore limits.

### New in 0.9.9: Your taskbar, your controls

- **Lyrics and what’s next in the notch.** Spotify now shares its timed lyrics and actual upcoming queue with the notch. Other music players can use lyric lookup when track details are available, alongside their own shared lyrics and song/video queues.

- **See a color before picking it.** The screen color picker shows a magnified pixel grid, live swatch and HEX value beside your pointer. The outlined center pixel shows exactly what you are picking. Move over a color to preview it, then click to copy.
- **Spotify fits Monet.** The glass appearance, album and artist views, lyrics popup, Genius explanations and saved panel layout now travel with Monet updates. Existing Spotify installations refresh their appearance when Monet's styling changes.

- **Try a layout, then undo it.** The desktop editor now has Undo, Redo and Restore start. Bring back removed controls with their preferences, or return to the layout you had when editing began.
- **Keep layouts for different tasks.** Save your taskbars, notch and Quick Settings together. Preview a saved layout or the Minimal, Laptop and Full controls presets before applying. Existing app pins and custom widgets remain in the starting presets.

- **Find every shortcut in one place.** Notch & Tools → Shortcuts brings keyboard, mouse-button and wheel bindings together. Search by action, app or keys, edit alternate keyboard bindings, reset defaults, and see which action already owns a conflicting shortcut.
- **Open the radial menu your way.** Add a side mouse button or a modified wheel gesture alongside your keyboard shortcut. Compact keycaps replace the old recorder; modifier-only bindings are rejected, and a single scroll gesture opens the wheel once.
- **Quieter window controls.** The dropdown title bar has smaller controls and a soft rounded surface that follows an app’s declared color scheme. Its first-click and drag behavior stays consistent as windows overlap.

- **Edit the item you click.** Open the desktop editor and click Sound, Quick Settings or another item on the taskbar to see its options. The Items page also lets you choose, move, remove and add controls. Right-click a Monet control and choose **Customize this item…** to go straight there.
- **Keep controls reachable as space changes.** Status labels shorten or hide before their icons run out of room. The selected taskbar item has a close-fitting outline, and choosing an everyday control already on this bar opens its options instead of adding another copy.
- **Reach apps on a crowded bar.** Very narrow task areas show an Apps button with a searchable list of pinned apps and individual windows. Wider bars keep their scrolling arrows. Search, arrow keys, Enter and Escape work in the compact list.
- **Less background drawing.** System widget dials settle quickly between readings and stay still when their displayed percentage has not changed. Sensor readings keep their normal update rate.
- **Clearer keyboard and screen-reader controls.** Editor tabs expose their selected state. Shortcut recorders open with Space, cancel with Escape and announce the saved binding and recording instructions.
- **More readable notch settings.** Primary buttons, selected choices, secondary labels and shortcut prompts keep clearer text in both light and dark appearances.
- **Remember the editor's display.** Closing an editor after unplugging its monitor preserves its original position for reconnecting. Saved layouts track display connector names as monitors are attached during editing.
- **Choose what Quick Settings contains.** Show, hide and reorder its tiles, including an optional Power mode tile. Choose which brightness, keyboard-light and volume sliders appear, and whether to show the appearance chooser and battery summary.
- **Give everyday controls their own icons.** Add Monet Battery, Network, Bluetooth, Brightness, Night Light and Do Not Disturb. They open the same compact Monet controls directly. Show an optional status label beside each icon.
- **Make Sound yours.** Choose a volume percentage, scroll-to-adjust and middle-click-to-mute behavior, and whether the popup shows microphone controls and individual app volumes.
- **Replace native controls without rebuilding the bar.** **Use Monet controls** replaces the matching native controls while retaining pinned apps and background-app icons.

### New in 0.9.8-9: Notch, editors and everyday tools

- **A notch that appears when you need it.** Turn on **Hidden until hover** to hide the closed notch. Moving the pointer into its normal position reveals it immediately. Hover previews, music controls and returning from tools stay stable.
- **Edit your desktop without shrinking it.** The taskbar, notch and widget editors open over the desktop as movable windows. Edit panel reuses the same window and selects the right tab. Preview size changes, drag corners to resize, enter exact dimensions and center the bar or its app icons. Closing the editor consistently ends editing.
- **Tools that fit inside the notch.** Compact recording, cleaning, emoji, text snippets and other tool pages keep controls and text inside the available space. Clipboard actions report what they did. Full applications remain in desktop Utilities.
- **Notch settings and a separate radial menu.** Browse settings by section, configure the wheel's shortcut, then select a slot, category and action. Media actions include play/pause and next track. Emoji opens a searchable picker beside the wheel, with categories and a way back. Scrolling through settings no longer changes values accidentally.
- **Music and AI activity at a glance.** A redesigned player brings the cover, timeline, volume and playback controls together. AI agents keep a consistent order and show saved usage while refreshing, with available token and estimated spending details.
- **Laptop keys and power readings.** On supported ThinkPad keyboards, optionally use F1–F12 in a focused game and hold Fn for brightness or sound. The corrected keyboard helper preserves wireless switches. Background graphics readings avoid waking a sleeping dedicated GPU; Power & Sleep adds battery health, capacity and power draw.
- **Clearer update and recovery labels.** Updates and About distinguish beta numbers and local builds. A saved system with the same version number is identified as a previous build, with its build ID and date, rather than looking like the current version is an upgrade or downgrade.
- **Portable startup fixes.** Routine boots avoid redundant crypto-policy work and unnecessary network waits for local health checks. Health checks and recovery remain enabled. Firmware changes and experimental direct-UEFI boot remain opt-in diagnostic tools.

- **Customize Home Bar.** Choose **Add panel** to create a top-center notch, a Home Bar with shortcuts, or an empty panel. Open **Notch** to change its size, shortcuts and behavior. The widget gallery shares one search across both catalogs and loads rows as you scroll.
- **Use the top-center notch.** Hover for playback controls, or click to open its animated section grid. Use the round side buttons to switch sections, open recent screenshots and recordings, adjust sound and brightness, or keep a timer alongside music. Choose hover controls and combined activities in **Customize Home Bar**. In **Utilities**, browse tools by category and customize which groups appear.
- **Install downloaded AppImages.** Choose **Install AppImage** in Utilities, or right-click an AppImage in Files and choose **Add to apps…**. Monet keeps a personal copy that opens from the app menu. You can send the download to Trash after installation and remove the installed copy later in Apps.
- **Choose what the notch controls.** When a browser and music app are both open, choose one in **Music → Playback source**. Optional music levels follow that app, including when you move its audio to another output. Click a song in **Up next** to play it, or drag the timeline to seek through a song or video. Shuffle and repeat appear for players that support them.
- **Build a wheel for each task.** In Utilities → Customize wheels, arrange apps, files, links, desktop shortcuts and tools into submenus. Press Super+Alt+W and click the center to switch wheels. A stationary pointer can use the center on the first click. Under Wheel options you can also assign each wheel its own keyboard shortcut. Tap to browse, or hold the shortcut, point at an action and release a modifier to choose it. Change this under Shortcut behavior.
- **Choose when Paste forgets a copy.** Utilities can clear the current clipboard after a delay, when you lock the screen, or when the computer sleeps. Saved clipboard history stays available.
- **Clean shared links by website.** In Utilities → Copied link settings, preview a link, choose which parameters to remove, or add rules for a website. YouTube share links keep their start time. Manual and automatic cleanup use the same rules.
- **Boost a quiet app.** In the volume mixer, drag past the 100% mark or enter a percentage up to 200%. The Home Bar also remembers boosted levels between tracks.
- **Lower speakers when headphones disconnect.** In Settings → Sound → Preferred output order, choose a speaker volume limit for unplugging headphones. You can still switch outputs and change the volume yourself.
- **Keep awake from the notch.** Under Time, choose a duration or a local end time today or tomorrow. Click the remaining minutes in the closed notch to change or stop the session. Settings and Utilities follow the same timer. If the Keep awake service restarts, your timer resumes with its original deadline.
- **Calculate with measurements.** The desktop and notch Command Bars handle rates, mixed units and area. Enter copies the result, and `ans` reuses it in your next calculation.
- **Keep awake through a dock reconnect.** In Utilities → Keep awake, choose how long to wait for the charger to return. Automatic rules can now require all selected conditions, such as power and an external display.
- **Search inside the notch.** Click the search button or press Ctrl+K in the open notch. Search apps, files and commands, or press Escape to return to your previous tab. Ctrl+Tab and Ctrl+Shift+Tab cycle through your chosen tabs. Escape backs out of a detail page before closing the notch.
- **Clipboard in the notch.** Add Clipboard in Customize Home Bar → Notch → Edit notch tabs. Search, star and restore copied text, pictures and files.
- **Convert colors in the Command Bar.** Press Super+R and type `#369 to rgb`. A swatch shows the color and Enter copies the converted value.
- **Variables in text snippets.** Add a date, time or the current clipboard text from Utilities → Text snippets → Variables. Custom dates support a time zone and show a preview. Typing shortcuts and Command Bar use the same saved snippet.
- **Choose the rename shortcut in Files.** Search Utilities for **Rename shortcut in Files** to set a primary or alternate shortcut in the file manager’s own editor.
- **Save a copied picture in Files.** Right-click inside a folder and choose **Paste Image as PNG…**. You can save the picture even when the clipboard also contains a caption or link.
- **Keep text and links on the shelf.** Drop a web link or selected text on the notch and drag it into another app later. The shelf in Utilities shares the same entries.
- **Snap from the Home Bar.** Open an app’s window previews and choose **Snap layouts** beside the window you want to arrange.
- **Monet Utilities and the notch.** Open Utilities from the app menu for the file shelf,
  scratchpad, searchable desktop tools and favorites. In Customize Home Bar, choose
  Compact or Wide to put the notch at the top center of that screen. It offers media
  controls, notifications, countdowns, focus sessions, a stopwatch and the shared calendar.
  The Music tab follows timed lyrics and updates the upcoming queue when the player shares it.
  In Calendar → Upcoming appointments, link calendar files or follow subscriptions. The agenda shows recurring meetings, schedule changes and all-day events, including a saved copy when offline.
  In Activity → Watch, pin a window region and get an alert when it changes, settles, or shows a phrase.
  Dropping files on it adds them to the shelf. Music levels and accessory alerts are optional.
- **Home Bar clicks.** Under Customize Home Bar → Behavior, choose how to switch between an app’s windows and what a middle click does. One option minimizes or restores a whole group. Clicking a preview’s title now selects its window, just like clicking its thumbnail.
- **Notch companion.** In Customize Home Bar, choose a face, shape, color and side, and preview its greeting. Set how often it appears and whether it reacts to desktop activity.
- **Compress media.** Drop photos, videos or GIFs into Utilities. Choose a maximum file size for sharing and compare the original and saved sizes. Preview exact picture dimensions, cropping, padding and text or logo watermarks before saving. Use Export options to save a preset or preview batch filenames. Names can include the final dimensions. Web and Social picture presets remove camera and location tags. Batches run one file at a time and keep the originals.
- **Copy text from your screen.** Drag over text or QR codes to copy them from the app in front of you. Open the tool in Utilities to review and edit what it recognized.
- **Notch timer display.** In Customize Home Bar, choose whether the countdown appears while a timer runs. Its finish stays in the notch until you dismiss it or start another timer.
- **Focus rounds.** Pause or resume a countdown in the notch. In Time → Focus options, choose how many sessions to do and when to take short or long breaks. The next interval starts when you choose it.
- **Window controls beside the notch.** Drag a maximized window from either side of the notch, or click Close at the upper-right edge. The notch still opens with one click while the title is visible.
- **Notch gestures.** Use the mouse wheel or a two-finger scroll to open the notch. Over the song title or cover, scroll up to close or sideways to change tracks. Customize Home Bar includes a switch for gestures.
- **Wallpaper gallery.** Browse included backgrounds, keep your own pictures and folders in Utilities, and apply a wallpaper to one display or all of them.
- **Monitor controls.** Adjust brightness for each supported screen in Quick Settings or Settings → Display. The Display page also lets you put an individual monitor to sleep or wake it.
- **Homebrew packages.** Search for formulae and casks, install or remove individual packages, and review and apply updates from Monet Utilities.
- **Cleaning mode.** Pause input for up to two minutes while you wipe the keyboard or display. Keep your apps visible, darken every display or lock the session. Visible and darkened cleaning both return to the desktop when time runs out, when you click **Finish cleaning**, or when you press Esc five times.
- **Favorites wheel.** Press Super+Alt+W to open your first eight favorites around the pointer. Click an action or use the arrow keys and Enter.
- **Quick Panel.** Press Super+Alt+U to open your favorite tools. Add and remove favorites in the panel, and drag them into the order you want. The favorites wheel and tool search follow that order.
- **Desktop actions.** Pin appearance, keyboard backlight, screen lock, display power and Empty Trash to your Quick Panel, or run them from tool search. Empty Trash asks before permanently deleting files.
- **Automatic Keep awake.** Keep a laptop awake while plugged in, using an external display or running a chosen app. Timers work alongside rules. Automatic rules allow the screen to lock unless you choose to keep it on.
- **Home Bar readings.** Add the System widget to a bottom or side bar to see CPU, memory, graphics, traffic, battery time and fan speed. Choose which readings to show and whether usage appears as a number or a bar.
- **Network activity.** View traffic and local addresses by interface, and run or cancel an Internet speed test from Utilities.
- **System alerts.** In Utilities, choose which CPU, memory, temperature, disk or battery conditions should notify you. Monitoring starts when you enable an alert.
- **Fans and cooling.** Utilities shows live fan speeds and reported RPM targets. With a supported CoolerControl channel, set a fixed speed, draw a temperature curve or restore hardware control.
- **Command Bar.** Open it from the notch or with Super+R. Search saved snippets, clipboard text or emoji and press Enter to copy a result. Type `menu:` to find and run a command in the active app. The bar waits for the app to apply the command before returning keyboard focus. Add an executable file in Utilities → Saved scripts and type `script:` to run it with your text. Scripts can optionally preview their output as you type.
- **Find Utilities from anywhere.** Press Super+Alt+Space for the tool search and your favorites, or search from the Home Bar or Super+R. Select a result to open it directly.
- **Codex account limits.** Enable them in Utilities → AI session usage to see your remaining allowance and reset times in the notch. The account check runs when you use the feature.
- **Window focus.** In Settings → Mouse & Keyboard, choose whether clicking or hovering focuses a window and whether the first click also presses what is under the pointer.
- **Touchpad clicks.** Choose how each touchpad handles finger taps and physical presses, and test primary, secondary and middle clicks in Mouse & Keyboard.
- **Utilities and the notch share your choices.** Hide a tool in Utilities to remove its notch controls on every display. Showing Scratchpad again restores the Notes tab in its previous position.
- **Customize notch tabs.** Show, hide or reorder the five tabs in Customize Home Bar. The bar remembers your choices when you switch the notch off and back on.
- **File shelf in the notch.** Drop files or folders onto the notch, then drag them into another app. Select several to drag together. The separate Utilities window shares the same shelf.
- **Notch downloads.** Open Activity → Downloads to see recent files, recognize partial downloads, show a finished file in Files or add it to the shelf. The folder can be changed from the same view.
- **Notch notifications.** Read a message from Activity, reply or use the actions its app provides. Customize Home Bar can show a brief preview in the closed notch while the desktop is unlocked and Do Not Disturb is off.
- **Quit on last window.** In Settings → Default Apps, choose which apps should also leave the tray when their last window closes. Apps keep their usual behavior until selected.
- **Media keys.** In Settings → Sound, choose which players can respond to playback keys. You can also choose a music app for Play to open when no player is available.
- **Volume mixer.** In the notch’s Music tab, Settings → Sound or the Home Bar sound popup, adjust an app’s volume, mute it or choose which output it plays through. Pin the apps you use most and drag their names to put them in order.
- **Scratchpads.** Keep several named notes in Utilities or edit them from the notch’s Notes tab. Open a pad above another app, preview Markdown or export text. Existing scratchpad text carries over.
- **Ports and processes.** In Utilities, search for a listening port or a running process. Inspect its children, end a selected process or branch, or restart a desktop app that has a matching launcher.
- **Screen recorder and editor.** Record a region, window or screen from Utilities. Trim the recording, crop the picture, change speed or mute audio. Place timed captions, images and blur regions on the video, then export a new MP4 or animated GIF. In Zooms, choose where and when the camera zooms in. Preview the movement or undo a zoom before exporting. Previewing blur regions takes less processing time. Portrait recordings keep their orientation when you place overlays and crop. Enable **Record… → Zoom to clicks** to place editable zooms as you click inside a recording.
- **Screen colors.** Pick a pixel from search or the Quick Panel while keeping your app in view. In Utilities, choose between HEX, bare HEX, RGB, HSL and SwiftUI for future picks.
- **Camera mirror.** Add Camera in Customize Home Bar → Notch → Edit notch tabs to check your camera before a call. The notch and floating Utilities mirror remember your camera choice.
- **Search in Alt+Tab.** Hold Alt, press Tab and type a window title or app name. Change the switcher’s previews, window grouping and display selection in Settings → Mouse & Keyboard. The compact list uses app icons without capturing window previews. Releasing Alt hands an immediate mouse click over the closing switcher to the selected window.
- **Extra click filter.** If a worn button double-clicks on a single press, open Settings → Mouse & Keyboard to filter rapid repeats for that mouse. The first click still reaches the app immediately. Filtering starts off.
- **Mouse wheel scrolling.** In Settings → Mouse & Keyboard, choose a fixed distance per wheel step or a smooth glide. You can also hold a modifier to scroll sideways. System default is selected on first use. You can exclude individual apps from custom wheel behavior and extra-click filtering. With filtering on, moving away and back starts a fresh click.
- **Quit and close protection.** Monet Utilities can catch an accidental Ctrl+Q or Ctrl+W. Choose which apps to protect and whether to hold, press twice or add a modifier to confirm. Each shortcut is opt-in.
- **Live session activity.** Choose a file in Utilities → AI session usage → Session file. The notch follows recorded turn events, token counts and reported costs while Activity is open. Select the row to see the full reading.
- **Claude Code limits.** In Utilities → AI session usage, choose Claude Code to see your remaining allowance and local reset times. The notch can show Claude Code and Codex together. Both are opt-in.
- **Text snippets.** Give a saved phrase a typing shortcut in Utilities. With Monet Text Snippets enabled, typing `;hi;` can insert your greeting directly into an editor.
- **Paste as plain text.** Press Super+Ctrl+V in an editor to paste without the copied formatting. Regular paste still has the original formatting. You can change the keys in Keyboard Shortcuts.
- **Copied links.** In Utilities → Copied link settings, turn on automatic cleanup to remove tracking parameters when you copy a plain web address.
- **Bluetooth during sleep.** Settings → Bluetooth can turn the radio off during sleep. Choose whether to restore it on wake and reconnect the mice and keyboards you were using. This feature is off by default.
- **Preferred sound outputs.** In Settings → Sound, rank headphones and speakers in the order you want to use them. Monet switches when devices connect or disconnect and remembers choices that are temporarily offline.
- **First click after switching windows.** The previous title overlay retires on focus
  changes. A pointer resting at a window edge gets a second geometry check as the window
  settles, and dismissed snap overlays release input during their fade. After snapping or
  maximizing, the top edge reveals the controls even when the pointer stays still.
  You can grab or close the window while the snap preview fades.
- **Graphics in Task Manager.** Applications and Processes show a sortable Graphics
  column beside CPU and Memory. Sorting keeps the arrow inside its column. Hover
  over a shortened heading to read the full name. Applications and Processes
  show their tables sooner. Refreshing app totals and checking GPU use take
  less CPU time at the same sampling rate.
- **This PC in Files.** Browse your usual folders, system drive and mounted disks
  from one place in Files. Restored tabs and custom start folders are preserved.
- **Wallet prompts at sign-in.** Settings → Passwords controls whether apps that Monet
  restores can ask to unlock saved passwords. Restores are quiet by default. Apps you
  launch yourself can still ask.
- **Taskbar badges.** In Settings → Notifications, each listed app has its own switch for the numbered badge on its taskbar icon.
- **Reopen portable apps.** Session restore can match a window to its installed launcher
  by window class when the app omits its desktop ID. New portable app shortcuts keep
  the window class supplied by the package.
- **Bluetooth input at sign-in.** Previously paired and trusted mice and keyboards
  have longer to wake during startup. Monet retries once if a Bluetooth Low Energy
  connection misses its advertising window.
- **Faster Store search.** The Store prepares searchable text when it loads the catalog
  and reuses result cards as you type or scroll. Localized names, suggestions,
  result order and keyboard navigation are preserved.
- **Quicker desktop actions.** Settings, Quick Settings and the app menu can start
  their shared helper from a checked copy compiled during installation. Settings
  search also waits for the destination page to load before looking for its control.
- **Less compilation at first login.** The OS image precompiles Monet's login,
  desktop, window and app interfaces with its matching Qt runtime. Sources remain
  installed, and Qt can fall back if bytecode is damaged or incompatible.
- **Faster, smoother Settings.** Settings compiles only the selected page and
  loads it asynchronously, keeping the window responsive during navigation.
- **Full-height windows stay stretched.** Move a stretched window sideways or
  reopen it after signing in and it keeps its width and fills the available height.
- **Pinned tabs in Zen.** An ordinary click on an external link from a pinned
  tab now opens a regular tab by default. Returning to the pinned tab shows
  the original page. The Glance shortcut still opens previews on request.
- **Less work before the window appears.** Initial hardware and data requests
  wait until the window has drawn and the selected page has been constructed.
- **Preserved preferences.** Existing app, bar and Task Manager customization is
  retained. This update does not repeat 0.9.8-8's Task Manager reset.

See [the 0.9.9 qualification record](docs/RELEASE-0.9.9.md) for validation
results and the remaining hardware-specific limitations.

### Earlier release downloads (0.9.9)

| File                               | What                                                                                                                                                   |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Monet-0.9.9-Make-USB-Stick.exe** | Start here on Windows to make a Monet USB stick. |
| Monet-0.9.9-Setup.iso              | Monet Setup for writing the USB stick yourself. |
| Monet-0.9.9-Installer.iso          | The Fedora-based fallback installer. |
| Monet-0.9.9-Windows.zip            | Monet Bridge for an existing Windows installation. |
| Monet-0.9.9-Linux.tar.gz           | Monet for an existing Bazzite installation. |

### New in 0.9.8-8: A steadier, faster desktop

- **No bright wallpaper after Restart or Shut down.** The late power screen is
  black, including the next boot after restarting. Startup has a small dim Monet
  wordmark; disk-password prompts still work. The desktop's own Restarting or
  Shutting down screen covers apps while they close and keeps save prompts accessible.
- **More reliable window controls.** Grabbing floating windows and clicking Close,
  Minimize or Maximize uses steadier targets. Controls appear briefly when a window
  opens so you can see where to find them. The Store fills the screen when maximized.
- **Smoother Home Bar.** App icons animate as you reorder them. Crowded app lists
  stay inside their space, with buttons to reach more apps. Switching between one
  and three bars preserves your pins and restores the appropriate layout. Repeated
  changes between the side and bottom keep a consistent layout, and duplicate
  quick controls are removed from the tray.
- **Your work returns more reliably.** Zen's normal tabs and saved window placement
  return after restarting. Its generic multiple-tabs warning no longer interrupts
  restarting; warnings about unsaved page changes remain. Restoring apps no longer
  runs again during delayed desktop maintenance.
- **Quick Settings does more itself.** Choose Wi-Fi networks, manage Bluetooth,
  adjust Night Light and set Do Not Disturb without opening the full Settings app.
- **Automatic power and battery saving.** Balanced hardware scaling is the normal
  choice, with automatic low-battery saving at 20%, adjustable in Settings.
- **Clearer sound outputs.** Speakers, headphones, USB, Bluetooth and display audio
  have readable names and connection details. Rename an output in Settings if you wish.
- **Task Manager starts from the standard layout once.** Graphics has its own page.
  The editor explains rows and charts and offers common chart presets. Your previous
  layout is backed up under `.local/share/monet/task-manager-backups/0.9.8-8/`;
  customizations made after this reset are kept.
- **Apps can uninstall programs.** Store apps and registered portable programs can
  remove the actual installed program. Erasing supported app data is selected by
  default in the confirmation, with an option to keep it. Windows programs installed
  in Monet open their own Wine/Proton uninstaller; core OS components stay image-managed.
- **More storage settings.** Open disk maps, find large folders, review cache and
  older downloads, and explicitly remove unused Flatpak support files.
- **Drag files to Trash with feedback.** The icon highlights and lifts when it will
  accept your files. Screenshot capture is prepared in the background to reduce delay.
- **A desktop ready sooner.** Optional startup work runs after the desktop is usable,
  unchanged hardware skips unnecessary setup waits, and early graphics loading
  follows the PC's actual hardware. Profile setup launches fewer helper processes,
  and Store refreshes leave the interface responsive while checking installed apps.
- **CLI help only shows help.** Adding `--help` to Update, Rollback or a helper command
  returns the instructions without starting an update, requesting elevation or writing state.

#### Installing the update

Open **Settings → Updates**, choose **Check for updates** and **Install**, then
restart. This is the regular **0.9.8-8** release. Boot speed and battery savings
depend on the PC's hardware. Repeated Steam shader processing remains a separate
desktop-specific investigation.

### New in 0.9.8-7: Find your way back in the Store

#### November 17 maintenance update

Open **Settings → Updates**, choose **Check for updates** and **Install**, then
restart. The version still reads **0.9.8-7**. If you install from the original
USB images, use Settings after your first sign-in to get these fixes.

- **Window placement and fullscreen survive a restart.** Monet saves window
  size, position, and fullscreen or maximized state while you work. It can
  also remember windows such as ChatGPT's that lack a desktop-file ID.
- **Games finds standalone Windows games installed in Monet.** Games checks
  Wine and Monet's Proton folder for game shortcuts and recognizable game files.
  Use **Add game** and choose the playable `.exe` if a title doesn't appear.

- **Apps remember where they were.** After you close an app's last main window,
  the app reopens at the same position and size, on the same monitor when it's
  connected. If you closed it maximized, it reopens maximized.
- **Easier window controls.** The title bar fades into place with steady,
  larger targets for minimize, maximize and close. It appears briefly when
  a window opens, then fades away. Point near the top to bring it back. The
  hover area is taller on floating windows, so the top is easier to hit.
- **Back to exactly where you were.** In the Store, Back after an app's page
  takes you to the very spot you left in the list, whether the front page, a
  section or a search, instead of a little above or below it.
- **Back and Forward through the Store.** Back also steps back through the
  sections and app pages you visited, each where you left it, and Forward goes
  the other way again, as in a browser.
- **The mouse's back and forward buttons.** The side buttons on a mouse go
  back and forward in the Store, and so do Alt+Left and Alt+Right. With a
  picture open, Back closes the picture first.
- **The keys stay with the list.** After Back, typing and the arrow keys go to
  the list or the search again, not to the app page that just closed.
- **Wi-Fi in every language.** Quick Settings shows the Wi-Fi tile again when
  Monet is set to a language other than English.
- **Storage that adds up.** When files are shared between folders, Settings
  no longer splits the storage bar into more than the space in use, and the
  Trash says "Not measured" until it has been.
- **A quicker start with NVIDIA graphics.** The check that keeps Flatpak apps'
  NVIDIA drivers matched now runs half a minute after the PC starts, instead
  of holding up the start by several seconds.
- **Desktop cards fit the screen.** On a new desktop, the placard, Weather and
  Calendar are set out to suit your screen, small or large, wide or turned on
  its side, with their tops lined up and none of them cut off at an edge. Once
  you arrange them yourself, they stay just where you put them.
- **The fallback installer asks before it writes.** Fedora's fallback installer
  now waits on its summary page, so you can check the drive, and writes
  nothing until you click Begin Installation. It also asks for an
  administrator with a password first, so you can always sign in and look
  after the PC afterwards.
- **Smoother widget editing.** The widget gallery's list scrolls on smaller
  screens, Remove takes a widget off only the desktop or bar you're editing,
  and Done in a bar's widget gallery brings you back to that bar's settings.
  On a narrow screen, edit mode keeps its buttons in view.
- **Search within Tab's reach.** In Settings and the Store, Tab and Shift+Tab
  stop at the search too. With large text, Settings' cards and buttons wrap
  their words instead of running past the edge, and the Store's most-installed
  list stays in view in a narrow window.
- **Downloads that stall can be cancelled.** If the connection drops partway
  through a Store download, Cancel now stops it straight away, and after 45
  seconds without progress the Store says Flathub couldn't be reached, so you
  can try again. An app is only installed once all of it has downloaded, and
  the last step of installing it is never cut short.
- **On a cable, Quick Settings says so.** When your PC is plugged into the
  network with a cable, the Wi-Fi tile says LAN instead, and it shows even on
  a PC without Wi-Fi. Click it to open Settings at LAN (Ethernet), on the page
  now called Internet, where each network adapter shows its IP addresses,
  gateway and DNS servers, with Wi-Fi just below as before.
- **App volume from the first second.** A video or song that starts right
  after another sometimes began at full volume because its player set its own
  level a moment after the Home Bar had restored the app's. The Home Bar now
  puts the app's level back then too.
- **A tidier tray.** KDE's own sound, Bluetooth and brightness icons are no
  longer in the tray beside Monet's, where they were the same controls twice.
  Bluetooth and brightness are in Quick Settings, and Monet's sound control
  sits right next to it. If you bring one back in the tray's settings, it
  stays.
- **Straight back from Windows.** Monet Bridge now downloads its own updates
  quietly in Windows a couple of minutes after you sign in, and checks them,
  so going back to Monet only installs one that's ready. Most of the time the
  PC restarts into Monet straight away, even on a slow connection.
- **Sound goes where you pick.** Choosing speakers, headphones or a microphone
  in Quick Settings, Sound or Settings now switches to exactly that device,
  even if something was plugged in or out a moment before. It's shown as
  chosen once the sound has really moved, and if it couldn't switch, Monet
  says why, with Try again beside it.
- **Monet Setup sees the cable.** A network cable plugged in or pulled out
  after Setup has started shows on its network page within seconds, without
  Look again, and so does Wi-Fi that drops. If the download server can't send
  this version of Monet, or its certificate can't be checked, Setup now says
  so before it changes anything on the drive, instead of after minutes of
  trying.
- **Three bars on a narrow screen.** On a small screen, one turned on its side
  or one set to a large size, the middle bar of the Home Bar now sits between
  the other two instead of partly over the right one. Only on the very
  narrowest screens do the side bars give up some of their room.
- **Counter-Strike 2 on FACEIT.** Counter-Strike 2 still plays right here,
  and its page in Games now shows FACEIT too, whose matches and anti-cheat
  only run in Windows. Set up FACEIT restarts in Windows, where FACEIT's own
  installers download from FACEIT and open for you, so its terms are yours to
  read and accept, and Monet runs them only once Windows confirms FACEIT made
  them. After that, Play on FACEIT restarts in Windows with FACEIT open, then
  the game, and brings you back when you quit. The page also says whether
  Secure Boot and TPM 2.0 are on, as FACEIT needs, and how to turn them on;
  Monet never turns a protection off.
- **Store downloads by keyboard and screen reader.** Each download's buttons
  say which app they're for, and a screen reader hears when an app starts,
  installs, finishes or fails, without the keys moving. When Cancel turns
  into Retry or Open, the keys go with it. Once an app is installing, the
  Store says it can't be cancelled instead of showing a Cancel that wouldn't
  work, and with animations turned off its waiting bar holds still. Back and
  Forward also put the keys back where they were on an app's page.
- **Your whole game library in Games.** Games now shows every game you own in
  Steam, and in Epic, GOG and Amazon through Heroic or Lutris, not just the
  ones installed. Each says whether it's installed, downloading and how far
  along, or not installed yet, and All, Installed and Not installed pick which
  to see. Install opens the launcher's own install window, and a download in
  progress opens its downloads. For Steam, add your own Steam key once (Games
  shows you how); it never asks for your password, and works offline from the
  last list it got.
- **Your desktop as you left it.** After a restart, a shutdown or signing out,
  and even after a crash or a power cut, the apps you had open come back by
  themselves: each window on the same screen and desktop, in the same place
  and size, maximized or full screen as it was, with your saved documents and
  Files tabs. Monet keeps a fresh note of your work as you go, so there's
  nothing to do first. Apps you closed stay closed, nothing opens twice, and
  if something can't come back, a note says so with Retry. Turn it off in
  Settings, Power & Sleep, Reopen your work.
- **Your games on other drives stay in Steam.** When a drive inside your PC
  turns up in a new place after an update, Monet finds the Steam libraries on
  it again and tells Steam where they are before it starts. When Steam starts
  with your PC, it waits a moment for your drives to be ready, so you don't
  have to add them again.
- **Cleaner windows.** Apps now have the whole window to themselves, with no
  title bar across the top. Move the pointer to the top of a window, or to the
  top of the screen when it fills it, and the title bar appears with the
  app's name and the minimize, maximize and close buttons. Drag it to move the
  window, double-click it to fill the screen, and it fades away again when
  you move on. Apps that draw their own title bar look just as they did. If
  you'd rather keep a title bar on every window, turn off Title bars appear
  when you point at the top in Settings → Light & Wallpaper.
- **Scrolling in Zen carries on.** When a scroll inside a box on a web page,
  like a code block or a chat, reaches the box's end, the page itself scrolls
  on. Before, the next turns of the wheel went to the box for a second and a
  half and seemed not to register.
- **A volume for each window, kept from song to song.** When two windows of an
  app play sound, like a video in each of two Zen or Firefox windows or two
  video players, the Home Bar's preview now has a volume slider under each of
  them, and the next video in that window keeps its level. Where the sound
  can't be told apart by window, as in Chrome or a tab that isn't showing, the
  app keeps one slider. And a level you set for Spotify in the Home Bar now
  stays when the next song starts, instead of going back to Spotify's own.
- **File dialogs that fit an ultrawide screen.** On an ultrawide monitor, the
  window for opening a file or choosing a folder no longer opens as a long,
  low strip across the screen. It opens the size it would on a regular screen,
  centered on the app that asked, so names, sizes and dates all fit. Make it
  bigger or smaller and it keeps your size from then on.
- **Graphics in Task Manager for everyone.** If you'd used Task Manager before
  0.9.8-6, it kept your own copy of its Applications and Processes pages, so
  the Graphics column beside CPU and Memory never appeared. It's added there
  now, after Memory, and your other columns stay as you had them.
- **Try the next Monet early.** Turn on Show beta versions in Settings →
  Updates to see betas, new versions that aren't fully tested yet, with their
  release notes. One installs only when you choose Install beta, never by
  itself, and once that version is released your PC moves to it on its own.
- **Shaders without the stutter.** When Steam processes a game's shaders,
  before it starts or in the background, it now only uses what the rest of
  your PC leaves, so the desktop, your browser and other apps stay smooth.
  With nothing else to do, as while Steam shows its progress before a game,
  it still goes at full speed.
- **Games stay smooth when you switch away.** While a game runs, Monet's own
  work in the background keeps out of its way. A game you Alt+Tab away from is
  never compressed to make room in memory, so it doesn't stutter when you come
  back. And Monet's note of your work, for Reopen your work, waits until the
  game has quit, or a few minutes in a long session, instead of following each
  switch, which could make the game hitch for a moment. Windows you close
  meanwhile still stay closed.
- **Your game comes first.** While you play, apps in the background, like a
  browser with lots of tabs, get a smaller share of the processor and the
  disk, so they can't slow the game down. They only notice when the two want
  the same thing at once, and they're back to normal as soon as you switch
  to them or quit the game. Apps playing sound, like a call or your music,
  are never held back.
- **Games on your graphics card.** On a desktop with a graphics card and the
  processor's own graphics turned on too, Steam and its games could start on
  the weaker built-in graphics. They now stay on the card. Laptops still use
  the stronger graphics for games and the built-in ones for everything else.
- **Games by name in Task Manager.** A Steam game you're playing shows up in
  Task Manager by its own name and with its own icon, so R.E.P.O. is called
  R.E.P.O. instead of app3241660. Apps that came from the Store, like
  Chromium, show their name and icon there too.
- **See what each app is showing.** Under an app's name, Task Manager now says
  what its front window shows, so a busy browser says ChatGPT, or "ChatGPT
  and 3 more". A web app you installed from your browser goes by its own name
  and icon. Only the windows' titles are used, never what's inside them.
- **Processes tell you their app.** On the Processes page, each process says
  which app it belongs to, so REPO.exe says R.E.P.O. and chrome says Chromium.
- **Applications that add up.** The rows on the Applications page now add up
  to the CPU, memory, network and storage figures above them. Programs an app
  started count in that app's row, your other programs share a row named
  after what's running there, like Java (8), and System holds the rest: the
  PC's own services and Linux itself. Click a row to see what's busiest in it.

### New in 0.9.8-6: Steadier trips to Windows

- **One bar or three.** Right-click the Home Bar and choose Customize Home Bar,
  then Layout, to switch between One bar and Three bars. Your pinned apps and
  widgets stay, and any missing everyday controls are added. In Transfers, the
  × beside an entry hides it from the list while the transfer itself continues.
- **Paintings that fit ultrawide screens.** On a 21:9 or 32:9 monitor, each
  painting is now painted wider instead of being cut off. The harbor, the pond,
  the field and the snowy fence go on past both sides, with more boats, lily
  pads, haystacks, trees and farmhouses to see. The picture in the middle stays
  the same, and 16:9 and 16:10 screens are unchanged.
- **See which apps use the graphics card.** Task Manager's Applications and
  Processes tabs have a Graphics column beside CPU and Memory, and the
  Graphics page lists each app's share, naming Monet's own desktop parts such
  as windows and effects. It works with NVIDIA, AMD and Intel graphics, and
  only measures while it's on screen. The Graphics page's device list no
  longer shows an extra "Graphics device 1" that was every device added
  together, and the graphics built into the processor is named as such
  instead of "GPU 2".
- **Smoother on older PCs.** When memory runs low, apps you've minimized and
  left for ten minutes are compressed in memory, so the app you're using keeps
  its room; they come back as soon as you open them. Apps on screen, playing
  sound or still working are never touched. On PCs with 8 GB or less, Zen
  also puts tabs to sleep after ten minutes and reloads them when you return.
- **Kinder to laptops and full memory.** The automatic update skips its turn
  while a laptop's battery is under half and not charging, or in Power Saver,
  and tries again at the next start or the next day. Check for updates in
  Settings still works any time. When memory stays nearly full for a few
  minutes, a notification names the apps using the most, with a button to open
  Task Manager. If memory runs out completely, Linux now closes the largest app
  instead of the whole PC freezing while it struggles.
- **Scrolling keeps going.** A long scroll with the mouse wheel or touchpad in
  Monet's own apps no longer stops partway when a drop-down list or number box
  passes under the pointer, as on Settings' Storage page, and no longer changes
  it. Pages that refresh themselves, like Wi-Fi's in Settings or a Store page
  filling in, no longer pull you back to the setting you last used once you've
  scrolled away from it.
- **Trips to Windows recover by themselves.** If the PC's firmware drops
  Monet from the boot list during a trip, Monet puts itself back first when it
  returns. If the firmware once ignored a one-time restart into Windows, Monet
  stops working around it as soon as the firmware follows one. A Windows entry that has started
  Windows before is no longer replaced after a single failed start, such as
  Windows finishing an update.
- **Windows from 0.9.8 finds numbered updates.** Monet Bridge on a Windows set
  up with 0.9.8 couldn't see updates like 0.9.8-5. Monet gives it the newer
  updater once, from Linux, so it can update itself again.
- **Windows setup tries again.** If Monet's setup in Windows fails at the first
  sign-in, it runs again at the next sign-in instead of stopping there.
- **Updates finish when Settings closes.** Closing Settings during an update no
  longer stops the app updates partway through.
- **Windows programs that ask for a restart open normally.** An installer that
  finishes by asking to restart, or that you cancel, is no longer reported as a
  program that failed to open.
- **App volume works with every mixer.** The Home Bar restores an app's volume
  once when it starts playing, so pausing and playing never undoes a change
  made in the sound menu or Settings. That change is also kept for the app's
  next track.
- **Clearer sound settings.** Settings → Sound lets you choose the
  microphone to record from. An audio interface such as a Focusrite Scarlett is
  listed once for each of its inputs ("Input 1", "Input 2") instead of three
  times under internal names, and a game controller's name isn't said twice.
  An app playing several streams, like a browser with a tab for each, has one
  volume slider. Advanced sound settings say what they're for: a device's
  profile and channels.
- **Apps, a library of every app.** Like Games, but for apps: open Apps from
  the menu to see every app you have, by where it came from (the Store, Monet,
  added by you, Windows) and what it does, sorted by name or by when you last
  opened it. An app's page opens it, takes a Store app to its Store page to
  update or remove it, and removes a shortcut you added yourself.
- **Games stay in Games.** The menu's All apps no longer lists the games
  Steam, Heroic and Lutris add there, like Counter-Strike 2. They're in Games,
  and searching the menu still finds them.
- **Smaller desktop fixes.** Alt+Tab shows a few windows side by side instead
  of in a column. In right-to-left languages, Start and End put the bar on the
  matching side. The keypad's Enter works in the bar editor. A transfer's
  progress bar no longer stays dimmed once its size is known. Search results in
  the menu stay correct when a new search finds the same number of apps. A
  setup step that keeps failing no longer clears the desktop's caches at every
  sign-in. A stuck update check now gives up after five minutes instead of
  leaving Settings waiting. When two sound devices share a port name, such as
  Analog Output, the device's name is shown too.

### New in 0.9.8-5: Easier everyday use

- **More reliable updates.** Long downloads can finish without the old one-hour
  timeout. Updates hold sleep protection, and Settings keeps the display awake
  while installing. A second update request explains when another update is
  already running. Failed app-repository checks no longer hide an available system
  update, and errors retain the actual failure instead of always blaming the
  internet connection.
- **Refresh the desktop after an update.** Compiled QML and the application
  index are rebuilt when Monet's desktop contents change, including repairs
  that keep the same version. Existing Monet panels remove duplicate sound
  controls without resetting other panel choices.
- **A dark handoff at shutdown.** After the application-closing screen,
  shutdown and restart use a black background instead of the bright painting.
- **Remember app volume between tracks.** Volume chosen in a Home Bar app
  preview is saved for that app and restored when its next video or song starts.

- **Find downloads and launch apps from the menu.** Recently downloaded
  installers appear in the menu. Search can also find a Windows program
  by the name of its extracted folder, even when the file is called
  Setup.exe. Downloads has its own folder again, and extraction suggests
  a folder next to the archive.
  Starting a Windows program shows progress or a launch error when Proton fails.
  Finder also offers downloaded RPM files through the extractor.
- **Set notification volume and hear a preview.** The default is 35%.
  Sound settings prioritize the selected output when several are available.
  Music uses PipeWire's PulseAudio interface to avoid repeated stream errors
  while paused.
- **Customize the Home Bar and switch windows.** Panel settings explain how
  to center icons or choose a different bar layout. Right-click the desktop
  or the Home Bar to open Task Manager. Alt+Tab shows a scrollable grid of
  titled window previews.
- **Check your display and manage disks in Settings.** Display has a full-screen
  test for shadows, highlights and neutral grays, alongside per-monitor color
  profiles and supported HDR controls. The desktop menu opens Display in Monet
  Settings with a single entry. Storage lists disks and their partitions,
  with actions to format or create partitions on available disks.
- **Reopen work after Windows.** A background process alone no longer counts
  as a reopened window. Files can reopen its window and explain when its tabs
  could not be saved.
- **Recover an interrupted Windows setup.** Play on Windows shows why an ISO
  download failed, offers a retry or an ISO picker, and can retry a prepared
  installation if the restart returned to Monet. First-run setup and Settings
  detect completed Windows downloads in Downloads and on the desktop.
  A verified deployment starts
  Windows automatically to finish setup. Monet Bridge restores Monet as the
  default when Windows is ready. On supported ThinkPads, Setup prepares
  signed touchpad, network and Bluetooth drivers before Windows starts.

### New in 0.9.8: Security at a glance

Monet 0.9.8 is a prerelease. Check the release verification record for the
install, update and hardware combinations tested with this build.

- **See what needs attention in Settings → Security.** Check Secure Boot, disk
  encryption, app isolation, the firewall, and updates in one place. Monet
  explains unavailable checks. Protection history shows confirmed firewall
  changes and failed automatic updates. A downloaded update still offers
  Restart when automatic updates are off. Restarting into firmware waits
  for apps to finish closing before changing the next boot.
- **Boot recovery keeps the working deployment.** If three interrupted starts
  send GRUB back to the previous deployment, it stays the default for later
  restarts and the automatic updater skips the failed image.
- **Choose where to share ports.** Pick a connection profile for shared apps
  and ports. Settings lists older firewall exceptions for review. Removing
  them requires administrator approval.
- **Administrator prompts follow the action.** Preparing Windows and rolling
  back Monet require administrator approval. Play on Windows still works
  directly from the active desktop session.
- **Installer downloads are pinned to a specific image.** Monet Setup and the
  Fedora fallback record the expected image when their media is built. Setup
  verifies the saved download before using it offline. On encrypted installs,
  Monet enrolls the TPM on the first boot and keeps the temporary key through
  an interrupted restart. Before retiring the key, Monet updates the retained
  boot entries so rollback can unlock through the TPM too.
- **Monet's update repositories use signed images.** New installations trust
  the Monet release key. If you're updating from 0.9.7, the install guide has
  the steps to verify your first download with that key.
- **Terminals start cleanly on a fresh install.** Homebrew shell setup waits
  until its files are ready. The terminal's image warning checks the system
  that actually booted.
- **Clear widget glass follows The Hours.** Widgets pick up Monet's painting
  when it loads or changes, including after sign-in. Other wallpaper plugins
  use the widgets' paper background.
- **The USB maker checks the stick before erasing it.** It refuses drives
  with unsupported logical sectors and warns about a partial write if it
  has already attempted to change the disk layout. If a download fails
  verification, the maker removes it so the next attempt can fetch a fresh copy.
- **Print Screen saves the area you select.** Drag over the part you want and
  press Enter. The picture goes straight to Pictures → Screenshots. Win+Shift+S
  does the same.
- **Settings stays where you left it.** Switching back keeps your scroll position.
  Power & Sleep labels fit at larger scales, and the sound panel hides inputs
  that the audio system reports as disconnected.
- **More room for Monet on new dual-boot installs.** Setup allows 100 to 128 GiB
  for Windows, with another 8 GiB for its setup files. Existing partitions
  keep their sizes during an update.

### New in 0.9.7: quicker everyday use

Monet 0.9.7 is a prerelease. Physical display, removable-drive and restart
testing is still in progress.

- **Your region supplies sensible defaults.** The city chosen in Setup supplies
  the clock format, Celsius or Fahrenheit and the initial weather location.
  Existing manual choices stay in place.
- **Brightness remembers your last level.** The built-in screen restores the
  chosen slider/key level after sign-in, including when power management starts
  late. Temporary dimming and HDR's raw backlight level do not replace it.
  The separate sign-in screen also restores the last internal-screen level and
  offers brightness keys and a slider.
- **Leaving keeps a Monet screen.** Restart, shut down and sign out cover
  closing apps with Monet's progress screen. Native save prompts are revealed
  when needed, and cancellation returns to the desktop.
- **Pinning uses clearer names.** App menus say **Pin to Home Bar**, **Unpin
  from Home Bar** and **Configure Home Bar…**, keeping them distinct from the
  Task Manager app.
- **Downloads are easier to find.** Desktop is the default destination. Right-click
  a folder in Files and choose **Set as download path** to choose another place;
  existing custom download locations are preserved.
- **Archives have separate extraction and browsing actions.** Double-click an
  archive to open its destination-folder extraction box. Choose **Open** from
  its right-click menu to inspect the contents directly in Archives. The separate
  **Extract archive…** action also opens the extraction box.
  RPM packages follow the same prompt without first listing their payload;
  extracting a package does not install it.
  Archive menu actions also work correctly in ordinary user accounts, fixing
  the incorrect authorization error.
  Large RPM packages open for inspection from their existing file index, avoiding
  a full payload scan before showing their contents. Extraction remains native.
  Files follows this handler by default instead of browsing archives as folders.
  Password prompts remain native, duplicate names
  offer Keep both, and completion offers **Open folder**. Space previews files;
  optional Desktop Stacks and Transfers help organize files and follow operations.
- **Files keeps responding around slow locations.** Navigation and Cancel remain
  available while drive information and file-operation preparation load in the
  background. The disk-space label stays readable in the status bar. Background
  thumbnail work has a loading indicator and Stop/Escape; Refresh resumes it
  without changing your saved preview choice. Ordinary
  local-folder opening is comparable in the measured runs.
  Tab-close icons have a larger square click target while retaining their
  original appearance and hover/press effects.
- **Search puts applications first.** Cold results refresh as application
  metadata arrives, without waiting for an app to be launched. Installed apps, matching running apps and
  executable file results precede archives, packages and folders. A running
  file viewer displaying a matching download does not outrank the app itself.
  Ranking uses result metadata without checking file paths on the desktop UI
  thread. Short typing pauses combine runner requests and result updates;
  closing the menu cancels its searches.
- **Faster repeat Store starts and less hidden widget work.** Store reuses unchanged
  catalog data after the first load. Widgets pause unnecessary updates while
  the screen is locked or off, or a popup is closed, then refresh when needed.
  Hidden city-search and password cursors no longer keep requesting redraws.
  Wallpaper weather changes settle promptly instead of redrawing for minutes.
  Measurements cover catalog reuse, foreground responsiveness and VM sessions;
  laptop power testing remains open.
- **A clearer clock screen.** Keep the painting and large Monet clock, then use
  a key or Unlock to open the password form. The layouts fit smaller screens;
  keyboard focus, typing and Escape work consistently.
- **Calendar repeat choices stay beside their button.** The picker opens above
  or below as space allows, with rounded Monet options and keyboard controls.
- **Settings search reaches the control.** Searches for screen locking, the download
  folder, a battery limit or Keep awake open and highlight the relevant setting.
  The four destinations include search phrases and result labels in every
  supported catalog, with English phrases still available.
- **Power and sleep are in one place.** Screen-off, sleep and locking controls live
  in Power & Sleep. Charging information distinguishes a connected charger and a
  battery paused at its charge limit. Keep awake pauses idle timers for 30 minutes,
  an hour or the rest of the session, with a countdown and an off switch.
- **A Monet power page.** Sleep, restart, shut down and sign out use a compact
  Mist/Smoke panel with consistent drawn icons, readable buttons and a separate
  Cancel action. Smaller screens, larger text and keyboard navigation fit the
  layout. The page now loads through Plasma's desktop shell, with the original
  native page retained as a fallback.
  Hover feedback uses stable colours and keeps scrollbars clear of the buttons.
- **Opening an app gives immediate feedback.** Starting indicators, duplicate-launch
  protection and actionable failures make repeated clicks less confusing while
  keeping deliberate new-window actions available.
- **More consistent input and layouts.** Keyboard focus, Enter, Escape, touchpad
  scrolling, large text and fractional scaling have been polished across Settings,
  Store, the app menu, extraction and Transfers. Long choice labels wrap instead
  of running off their card. Settings clears the old sidebar highlight as the
  pointer moves between rows. Desktop-menu defaults are repaired while preserving
  existing custom bindings.

Measurements and current qualification limits are recorded in the
[testing notes](https://github.com/HappyHamster135/Monet/blob/main/docs/TESTING.md).

### New in 0.9.6: a smoother desktop, clearer recovery

- **Choose the installation drive explicitly.** Setup shows each drive and what
  will be kept or erased. Interrupted installs can reuse verified downloads,
  including offline, and preserve the previous attempt's files. A gentler
  installation option reduces worker CPU load.
- **Recover files before making room.** Storage reviews unfinished installations,
  saves your account's files to a chosen drive and requires confirmation before
  removing a saved installation. The running system and rollback are protected.
- **Startup apps belong in Task Manager.** Add apps, turn sign-in startup on or
  off and search the list, with clear feedback and protected desktop components.
- **Recovery explains the next step.** Check space, updates, backups and rollback
  availability; preview a private diagnostic report. Review and undo Monet's
  recorded desktop changes while preserving newer personal choices.
- **Performance graphs start immediately.** The first reading appears at once;
  the graph expands with available history up to the latest 60 seconds.
- **Monet from sign-in onward.** The OS image's native sign-in screen gains the
  Fraunces clock, glass panel and clearer password controls, with compact and
  software-rendered layouts and a built-in fallback sign-in page.
- **Smoother everyday interactions.** More reliable dock hover animation,
  improved keyboard focus and Mist/Smoke contrast, bounded on-demand storage
  scans and less work while windows are hidden.
- **Better English spelling suggestions.** System dictionaries prioritize common
  contractions and typos, including `im` → `I'm` and `preformace` → `performance`.
  Apps that manage their own dictionaries keep their own spelling behavior.
- **Optional app login saving and filling.** Enable it in Password settings to
  approve saved accounts and choose a login from Monet's native picker. Supported
  native and sandboxed controls can fill directly. Accessible Electron forms can
  offer to save; native Electron filling requires support from the app through
  Monet's new integration. Review app support can enable sign-in field access
  for a selected sandboxed app and undo the change. Embedded pages keep separate
  accounts for each app and site.
- **First boot works without extra downloads when none are needed.** An empty
  app selection, or apps already included in Monet, finishes offline.

This is a preview release candidate. Local automated and virtual-machine tests
are recorded in the [testing notes](https://github.com/HappyHamster135/Monet/blob/main/docs/TESTING.md).
Physical hardware qualification remains pending, including the reported Razer
hard lock, Secure Boot/TPM, suspend, peripherals and Windows/game round trips.
These changes do not establish a fix for the laptop's overheating or a measured
performance advantage over Windows or other Linux distributions. Nothing is
published by preparing this local candidate.

### USB maker refresh — 5 November 2026

The one-click USB maker now replaces a previously written installer stick's old
partitions automatically. It initializes cleared media before writing and waits
for Windows to release newly mounted volumes, fixing the reported repeat-write
failures. The installer image normally exposes multiple partitions in Windows.

Twenty native Windows unit tests and two consecutive Kingston DataTraveler
rewrites passed, with a full byte-for-byte read-back after each write. This
refresh replaces only `Monet-0.9.6-Make-USB-Stick.exe`; the OS images, ISO files
and other downloads keep their original bytes. The updated maker's
[source commit](https://github.com/HappyHamster135/Monet/commit/031fdfd) and
qualification details are identified in the release verification record.

### New in 0.9.5: a clearer, lighter desktop

- **Task Manager is more useful at a glance.** Applications and Processes show
  system-wide CPU, memory, graphics, network and disk totals above their tables.
  Performance keeps live readings beside each resource; System Details is its own
  sidebar page with processor cores and clocks, memory, drives, interfaces and
  supported hardware sensors. Missing readings say so instead of pretending to be zero.
- **Simpler Task Manager controls.** Open it from the desktop right-click menu.
  One click folds the sidebar; right-click its empty space for page tools. New
  custom pages save correctly and can be removed with confirmation.
- **Files and downloaded apps are easier to find.** Files keeps its tabs visible,
  shows full breadcrumbs and reports usable disk space correctly on the OS image.
  Folder actions show drive capacity and find launchable apps in extracted downloads.
  Add a Linux app to the menu without launching it; installed apps then rank ahead
  of folders in Start search, including ChatGPT.
- **More readable controls and more painted icons.** Larger default text, clear
  Settings window buttons, per-screen scale choices and additional painted app icons.
  New accounts start at 125% on suitable lower-density displays, while dense panels
  keep their higher scale. Existing display preferences are preserved.
- **Widgets keep their place.** Moving and resizing survive leaving edit mode and
  restarting the desktop. Storage and Network join the widget gallery. Weather
  search handles failed requests and retries correctly; Stockholm was checked in
  both the desktop widget and the bottom-right popup.
- **Light follows the sun.** Automatic Mist and Smoke changes use local sunrise
  and sunset, calculated offline from the weather location or time-zone city.
  Explicit appearance choices remain in control, and open apps update more reliably.
- **Less work in the background.** Widgets share appearance watchers, layout saves
  respond to changes instead of polling, and the wallpaper releases its spare image
  after fading. Settings and Task Manager stop unnecessary hidden work. In a short
  laptop comparison, Plasma shell proportional memory fell from about 350 to 304 MiB;
  this is a desktop-shell measurement, not a whole-OS or battery-life benchmark.
- **Everyday fixes.** Screenshots copy automatically by default, new touchpads use
  natural scrolling, audio selection gives clearer feedback and disconnected outputs
  no longer crowd the list. Existing explicit preferences are kept.

This is still a preview. Encrypted boot cleanup and interrupted Windows preparation
remain open, and physical Secure Boot, sleep/resume, Bluetooth, backup restoration
and Windows/game round trips still need acceptance testing. The native Task Manager
and Files fixes ship in the OS images; the Linux add-on package keeps the host's
native KDE executables. See the [0.9.5 backlog](https://github.com/HappyHamster135/Monet/blob/main/docs/BACKLOG-0.9.5.md)
for verification details and remaining work.

### New in 0.9.4: safer switching, more of your desktop comes back

**Refreshed 30 October 2026:** download the USB maker again and rewrite the stick
to get the installer fixes below. Existing sticks keep their old installer.
The refreshed maker keeps downloads separate by checksum, so a partial download
of the previous 0.9.4 installer cannot be resumed into the replacement.

- **Widget edits stay saved.** Done keeps added, moved and resized widgets, including
  after restarting the desktop. Adding widgets from Settings targets the right
  desktop, and new accounts receive Monet's right-click menu defaults.
- **Setup works better with a keyboard and basic graphics.** Tab and Enter activate
  the buttons, selections keep focus, and small-screen dropdown labels are visible.
  Installation shows live Details and handles worker completion and timeouts correctly.
- **Stronger Secure Boot checks.** Installer builds check the signed boot files and
  matching USB boot contents. Some firmware still needs Microsoft's third-party
  UEFI CA enabled while Secure Boot stays on; see the install guide. These changes
  do not establish the cause of the reported Razer laptop freeze.
- **Clearer phone connection and sharing feedback.** Phone discovery updates properly
  and file sharing reports when the request has been sent.
- **One USB maker for supported PCs.** The same Make-USB-Stick.exe and installer
  serve Intel, AMD and NVIDIA PCs. The installer chooses drivers on the PC being
  installed, independently of the Windows PC that made the stick.
- **USB writes are checked before and after.** The maker verifies the release's
  checksum, checks the selected device again before writing, refuses a busy or
  changed device, and reads the written image back before reporting success.
  Errors leave a diagnostic log in Windows' temporary folder. These safeguards
  cannot guarantee a faulty USB stick will keep working.
- **Safer trips to Windows.** Apps can cancel a switch to protect unsaved work.
  Supported editors and PDF windows report their final documents after Save As,
  so recovery follows the saved name. Cancelled switches keep surviving windows
  and avoid reopening them twice.
- **More of your workspace returns.** Recovery now handles more browser profiles,
  separate editor and Files windows, tabs, editor view state, and PDF pages.
  Missing files stay pending for an explicit retry instead of silently disappearing.
  Exact recovery still depends on the app; see the restoration backlog.
- **Everyday desktop improvements.** Settings and the Store have received layout,
  search and feedback fixes. Switching between 12-hour and 24-hour clocks updates
  the desktop immediately. Native notifications and window controls fit Monet's look.
- **Rollback failures stay visible.** A failed rollback request keeps the recovery
  record and reports an error, instead of marking recovery complete and restarting.

This is still a preview. VM restoration and rollback checks do not replace physical
USB, laptop-driver, multi-monitor or real Windows round-trip testing. The in-house
Passwords app remains a development prototype and is not included in the installed OS.

For a new install, use **Monet-0.9.4-Make-USB-Stick.exe**. Existing installs update
through Settings → Updates. Keep a backup before installing or changing systems.

### New in 0.9.3: Windows looks like Monet, sticks that work

- **A trip to Windows looks like Monet.** While Windows starts a game, Monet's
  painting covers the screen with the game's name, and Back to Monet now if
  you change your mind. A launcher that needs you comes up over it. When you
  quit, Monet says Back to Monet and counts down: Go now, or Stay in Windows.
  A Windows that Monet installs from now on hides its taskbar until you
  point at it.

- **Sign in to your game launchers once.** Settings → Play on Windows → Game
  launchers → Sign in… restarts in Windows with Steam, Epic, Riot,
  Battle.net and the rest listed. Sign in to each, with Remember me ticked,
  and the games you play from Monet start without asking.

- **Windows games up to date.** Settings → Play on Windows → Update Windows
  games → Update & switch off. Windows updates itself and your games, then
  switches the PC off, so the next Play starts the game, not a download. Good
  before you go to bed.

- **The blue screen, in pictures.** Monet Setup's last page shows the blue
  screen at Monet's first start step by step, to take a photo of. And if
  Continue boot is chosen anyway, the PC asks again by itself and restarts
  into the blue screen: no USB stick needed.

- **Make-USB-Stick.exe works with more sticks.** It wiped the stick's
  partition table before writing, which made some sticks stop answering
  halfway and left them looking dead. Now it writes over what's there, closes
  every part of the stick first (with a drive letter or not), and tries a
  busy stick again. If writing still fails, it says so: the stick isn't
  broken, and Windows can format it again in Disk Management.

- **Security at a glance.** Settings → Security shows what keeps the PC safe
  in one place: Secure Boot, encryption, the firewall, updates, firmware and
  earlier versions of your files. Each has a tick when it's as it should be,
  or a "!" and the button that fixes it.

- **Only what Monet uses comes in.** A new Monet's firewall lets in from the
  network only what Monet itself uses: your phone, printers and devices
  nearby, and Steam's Remote Play and game transfers between your PCs.
  Everything else stays out. A Monet installed before keeps its firewall as
  it was, and the switch on the Security page tightens it.

- **Monet starts behind its start screen.** A Monet installed with Monet
  Setup started as scrolling text; now it starts the way the stick does. One
  installed with an earlier Setup keeps the text until it's installed again.

Updating from 0.9.2: Monet updates by itself within a day (or Settings →
Updates → Install, then restart), and Monet Bridge updates itself the next
time you come back from Windows. For a new install, download the new
**Monet-0.9.3-Make-USB-Stick.exe**.

### New in 0.9.2: set up your way, your phone in reach

- **Monet Setup asks what Fedora's installer did, the Monet way.** Hello
  has your time zone: a region, then a city, with the time there now. Setup
  guesses it from your language and, once online, from where the PC is,
  unless you chose one. Your password is typed twice, and any password will
  do. Or leave it empty: Monet then signs you in by itself and the screen
  doesn't lock, and Setup says so before you go on.

- **The blue screen, skipped by accident, isn't the end.** After
  installing, a blue screen asks to trust Monet, and it opens on "Continue
  boot", which leaves Monet unable to start. Start from the USB stick again:
  Setup sees it and offers **Ask again and restart**, and the blue screen
  is back.

- **Your phone.** Settings → Phone pairs your phone with the app (a QR code
  gets it), then shows its battery, rings it, sends it a file, and opens its
  texts and files on the PC.

- **Monet Bridge keeps itself up to date.** On the way back to Monet,
  Windows checks for a newer Monet Bridge, checks the download is whole,
  installs it and restarts as before. A Windows that Monet set up also wears
  the painting as its wallpaper.

- **A magnifier.** Settings → Accessibility → Magnifier: Windows key and
  plus or minus zooms in and out.

- **Your fingerprint.** With a fingerprint reader, Settings → Lock & Privacy
  sets up a finger, which then unlocks the screen and answers administrator
  prompts. (The sign-in screen still asks for the password.)

- **Text from a picture, in your language.** A screenshot's Extract Text
  reads every language Monet speaks, starting with yours.

- **Save a report.** Settings → About Monet → Save a report puts one file
  in Documents with what someone helping you needs: the PC, this start's
  errors, the start before, sleep and Monet's own records.

- **Make-USB-Stick.exe, sturdier.** It writes the start of the stick last,
  so Windows can't take over the stick halfway, and if writing fails it
  notes Windows' reason in Monet-USB-Stick.log in your temporary files. An
  ISO dropped on it is written as it is.

Updating from 0.9.1: Monet updates by itself within a day (or Settings →
Updates → Install, then restart). Monet Bridge updates itself from this
version on: once more, in Windows, download **Monet-0.9.2-Windows.zip**,
open it and double-click **Install Monet**. Setup's changes are for new
installs.

### New in 0.9.1: safe to update, at home on both sides

- **A new Monet that doesn't start goes back by itself.** If an update
  hasn't brought up the sign-in screen within five minutes of starting, the
  PC restarts into the Monet from before, Settings → Updates and the next
  sign-in say so, and the daily update waits for the next one.

- **Reset this PC.** Settings → Updates → Reset this PC puts Monet back
  as it came at the next restart: its settings, the desktop's look and the
  changes made to the system, for everyone. Files, games and apps stay, and
  so do accounts, Wi-Fi and printers. It asks for an administrator's
  password first, and keeps everyone's settings from before.

- **Your disk, encrypted.** On a PC with a security chip (TPM 2.0, which
  every Windows 11 PC has), Monet Setup encrypts Monet's disk, and Monet
  unlocks it by itself when it starts, as Windows does with BitLocker. Setup
  shows your recovery key once, eight groups of eight letters: keep it
  somewhere other than the PC. Monet asks for it only when the chip can't
  vouch for the start (after a big firmware update, or with the disk in
  another PC).

- **Controllers and headsets on both sides.** Pair a Bluetooth controller
  or headset in Monet, then once in Windows: Monet picks up Windows'
  pairing at its next start, so it works in both from then on, instead of
  each pairing undoing the other.

- **Back to Monet by itself.** Quitting a game in Windows restarts the PC
  into Monet. Before, Windows hibernated and the PC stayed off until you
  pressed the power button. And Windows' clock is right after a switch now,
  instead of off by your time zone.

- **A quicker sign-in.** Work that can wait (painting new apps' icons,
  Zen's look, games on a laptop's NVIDIA chip) runs a minute after you sign
  in, at the lowest priority, and only when something it looks at changed.
  Steps that only matter once, or after a trip to Windows, are skipped the
  rest of the time.

- **What you saw in 0.9.0, fixed:**
  - The desktop and the lock screen were black instead of showing the
    painting.
  - The bar could stay hidden, and pointing at the bottom of the screen
    rarely brought it back (in a virtual machine, never). It stays in view
    again; Light & Wallpaper → **Bar steps aside** still lets it slide away.

Updating from 0.9.0: Monet updates by itself within a day (or Settings →
Updates → Install, then restart). The painting is back at once, and the bar
at your next sign-in. Monet
Bridge, in Windows, doesn't update by itself yet: once, in Windows, download
**Monet-0.9.1-Windows.zip**, open it and double-click **Install Monet**.
Then quitting a game restarts into Monet and Windows' clock is right.
Encryption comes with Monet Setup, so it's for new installs.

### New in 0.9.0: your files kept safe, a painting for every season

- **Earlier versions of your files.** Every hour Monet keeps your files as
  they were: all from the last day, then one a day for two weeks and one a
  week for two months. Settings → Backups opens them as they were an hour,
  a day or a week ago, and in Files, right-click a file → **Earlier
  versions** to show one of its versions or put it back beside it. They
  only take room for what has changed since, and the oldest go first when
  the disk gets full.

- **A copy on a USB drive.** Pick a drive once in Settings → Backups.
  Whenever it's plugged in, at most once a day, Monet copies your files to
  "Monet Backup" on it, leaving out caches, the Trash and games. What a copy
  replaces or deletes is kept on the drive for three months, and a week
  without a copy says so once.

- **Keep your Windows and your files.** In Monet Setup, "Monet next to my
  Windows" no longer needs a full reset: with too little free space, Monet
  makes room by shrinking Windows' drive (Windows keeps what it uses and
  half its free space, at least 30 GB). Leave **Bring my files** ticked and
  your Desktop, Documents, Pictures, Music, Videos and Downloads (OneDrive's
  too) come along into your new folders, named in your language; they stay
  in Windows as well. A Windows left asleep by Fast Startup, a drive that
  needs a check, or BitLocker each say what to do instead. With Fedora's
  installer, **Install Monet next to my Windows** → **Free up space**
  shrinks Windows too, and your files stay on Windows' drive, a click away
  in Files.

- **A painting for every season.** **The Magpie** joins the wall, after
  Monet's *La Pie*: a farm under snow, trees white with frost and one
  magpie on the gate, with Monet's blue and violet shadows across the snow,
  in four lights like the others. **Through the year** in Light & Wallpaper
  hangs the season's painting: The Hours in spring, Water Lilies in summer,
  Haystacks in autumn, The Magpie in winter (the other way round south of
  the equator).

- **Every painting, repainted in oil.** All four are laid in strokes of a
  loaded flat brush now: its bristles streak the paint, and the end of each
  stroke breaks up where the brush runs dry. Water Lilies has lilies drawn
  by hand, no two alike, and pads that float apart instead of piling up;
  the Haystacks are rounder and looser; the people in The Hours' boats are
  a few quick strokes, as Monet put them down.

- **The painting follows your sun and your weather.** The Hours turns to
  dawn, midday, dusk and night at your own sunrise and sunset (from the
  Weather widget's town, or else your time zone's city), not at fixed hours.
  Rain, fog and snow where you are soften the painting with mist; Light &
  Wallpaper turns that off.

- **Focus, like a painter outdoors.** Timer → **Focus**, then start:
  notifications stay quiet until the timer ends, and The Hours runs a whole
  day, dawn to night, over the session.

- **Save the last 30 seconds.** Turn it on in Games & Controllers, then
  **Windows key + Alt + G** saves the last 30 seconds of the screen and its
  sound as a video in Videos, as Xbox Game Bar does. The first time, it
  installs its recorder and asks once which screen to record.

- **Which games play here.** Play on Windows' covers and the Windows Games
  widget mark the games that play in Monet too ("Plays here too"), and Games
  & Controllers lists the games installed here whose anti-cheat only allows
  Windows.

- **HDR and smoother games.** Settings → Display offers **HDR** and
  **Smoother games** (variable refresh rate) on a monitor that can do them.

- **Search finds Settings' pages.** Search the menu for "printers" or
  "Wi-Fi" and that page of Settings is there.

- **The bar steps aside.** The islands at the bottom slide away when a
  window comes over them, and back when you point at the bottom of the
  screen. Light & Wallpaper → **Bar steps aside** keeps them in view.

- **What you saw in 0.8.5, fixed:**
  - Make a Monet USB stick found no USB stick to write to.
  - Settings → Updates called the update "44.20261012.1"; it says "Monet
    0.9.0" now.
  - Settings can be made bigger and smaller from its edges and corner
    (double-click "Settings" to fill the screen), and keeps its size. Its
    scroll bar no longer runs into the highlighted page.
  - Settings, the popovers (Disks & Devices, Audio Volume, Notifications),
    the menu's search and the bar have the clear glass, like the desktop
    widgets, instead of a matte one.
  - Notes in the clock's calendar no longer leave it wide after they close,
    and a note shows in the Calendar widget at once instead of after a
    while. The clock's highlight in the bar fits it.

Updating from 0.8.5: Monet updates by itself within a day (or Settings →
Updates → Install, then restart). The first start after it takes a little
longer, once, while Monet gets your files ready for earlier versions. At your
next sign-in the bar starts stepping aside, and Windows key + Alt + G is
there for Save the last 30 seconds.

### New in 0.8.5: in your language, under clearer glass

- **Monet speaks your language.** Settings, Monet Setup, the widgets, the
  lock and shut-down screens, notifications and the Make a Monet USB stick
  tool come in 29 languages besides English, from Spanish, Chinese and
  Hindi to Swedish and Hebrew. Monet Setup's first page offers them all,
  each with its keyboard; a keyboard without Latin letters keeps the US one
  beside it (Alt+Shift switches), so Wi-Fi passwords can still be typed.
  Arabic and Hebrew read from right to left, and the layout with them.

- **Clearer glass, closer to Apple's.** You see the painting's brushstrokes
  through the widgets, the bar and the popovers now, only softened. Along the
  widgets', the bar's and the popovers' edges the glass bends the light a
  little, like a real pane, and the rim catches the light at the top left
  and bottom right. Quick Settings' tiles are pebbles of lighter glass, as
  in Control Center.

- **Monet for AMD and Intel too.** Monet now comes in two: one for NVIDIA
  graphics (RTX 20 series, GTX 16 and newer) and one for AMD and Intel,
  without NVIDIA's driver. The installer picks the right one for the PC by
  itself, and updates stay with it. PCs with an older NVIDIA card can now
  install Monet as well: it draws with the open driver, fine for everyday
  things, while games run best in Windows.

- **The everyday apps are built in.** Photos, Documents, Video, Music,
  Calculator and Archives are part of Monet now: there at your first
  sign-in, in Monet's look (Music's icon is a painted gramophone), and small (they share what the desktop already
  has). Pictures, PDFs, films, songs, archives and text each open in the
  right one from the start, and Files shows what's inside PDFs and videos.
  Before, Monet came with no apps beyond Steam, Lutris and the Text Editor.

- **Choose more while installing.** Monet Setup has a new step, Your apps:
  Zen Browser is ticked, and Office, Mail, Discord, Spotify, Heroic, Prism
  Launcher, OBS Studio and Krita are a click away. They download after your
  first sign-in and show up in the menu under their plain names. A PC set
  up before gets Zen once, by itself.

- **What other systems have, Monet's way.** The things you'd miss coming
  from Windows, a Mac or a phone:
  - **A welcome** at your first sign-in: where Quick Settings and the
    widgets are, Play on Windows, the light, and searching Settings, each
    with its way there.
  - **Each app's own volume**, in Settings → Sound, and a choice of where
    sound plays (speakers, headphones, a screen) under the volume in Quick
    Settings.
  - **A hotspot** in Settings → Wi-Fi: a phone or tablet can use this PC's
    internet; its name and password are right there.
  - **Protect the battery** in Power & Sleep, on laptops that can (ThinkPads
    and many more): charging stops at 80%, so the battery lasts more years.
  - **Batteries**, a new widget: this laptop, the mouse, the keyboard,
    controllers and headphones, each with how full it is.
  - **LocalSend** among Your apps in Monet Setup and in the Store: send
    files between the PC and your phone.
  - Recording the screen (Meta+Alt+R) is in the list of shortcuts.
  - **Ready when you come back** (Settings → Play on Windows, off until you
    turn it on): after Windows, Monet starts your desktop behind the lock
    screen, so it's there as soon as you type your password.
  - **Last start** in Settings → About: how long the PC, Monet and your
    desktop each took to start.
  - Quick Settings' All Settings is a pebble of glass like its tiles.

- **Four new widgets.** System, Recently Played, Timer and World Clock, in
  the widget gallery:
  - System: how hard the processor, the graphics and the memory are working,
    on dials that warm from lily to the sun, how hot they run, and what's
    downloading.
  - Recently Played: the games you played last, with their covers; one
    click and you're back in.
  - Timer: a few minutes on the sun's path, with a ring and a notification
    when they're up.
  - World Clock: the time in other towns, each on a little clock face,
    light by day and dark by night.

- **Notes for your days, on the desktop and in the bar.** The Calendar
  widget and the clock's month share the same notes:
  - Days with a note have a dot under them; point at one to read it. The
    line under the month shows the chosen day's note.
  - Notes (or a click on that line) brings out a panel beside the month to
    write the day's note, step to the day before or after, and see what's
    coming up. It's kept as you type.
  - The clock's month now turns too: ‹ ›, the wheel, or the arrow keys, and
    a click on the month's name comes back to today.
  - Make the Calendar wide and the notes sit beside the month.

- **Weather in more than one place.** Add another town or country from the
  card (or its settings), and the ‹ › beside the place's name go through
  them; each keeps its last forecast, so going back is instant.

- **Two more paintings.** Light & Wallpaper offers Monet's Water Lilies and
  Haystacks beside The Hours, each drifting through dawn, midday, dusk and
  night the same way.

- **More of Settings.** Three new pages, and one that says more:
  - **Games & Controllers** (new): your controllers and their batteries,
    pairing a new one and testing its buttons, the performance overlay over
    games, and where your games are kept.
  - **Lock & Privacy** (new): when the screen locks, the password after
    sleep, and whether Files and the menu remember what you opened (and
    forgetting it).
  - **Printers** (new): your printers, what's printing and waiting, and
    which one is the default. Printers on your network show up by
    themselves.
  - **Mouse & Keyboard** also lists the keyboard shortcuts worth knowing.
  The rarer settings are a "More…" away on each page.

- **What's new, after each update.** Once a new Monet has started, a note
  offers its highlights, and Settings → Updates keeps them.

- **At home on a laptop.** The battery, the keyboard's light and Wi-Fi on
  the move get their place:
  - Quick Settings and Power & Sleep show the battery: plugged in or
    charging, and how long it lasts.
  - A slider for the keyboard's light, and Monet's own signs when you
    press the brightness, keyboard-light and touchpad keys.
  - The arrow on the Wi-Fi and Bluetooth tiles opens their page, to pick a
    network or a device; the tile itself still switches it on and off.
  - Networks you've joined before join again without the password, and
    work and school networks (eduroam) ask for your name too.
  - Bluetooth switches back on even after KDE's own switch turned it off.
  - Settings scrolls its list of pages on a small screen.
  - Monet doesn't update over a phone's hotspot.
  - Brightness follows the laptop's own screen when a monitor is plugged in.

- **Laptop gaming.** On a laptop with an NVIDIA chip beside its built-in
  graphics, Minecraft (Prism Launcher), RetroArch, the console emulators and
  the other games in the Store's Play row start on the NVIDIA chip by
  themselves. Everything else, Steam's window too, stays on the built-in
  graphics, which saves the battery. The Store's Play row also has LACT, to
  watch and tune the graphics card: its fans, clock speeds and power.

- **Kinder to older PCs.** Monet runs well on an older laptop too:
  - Monet Setup checks the PC before anything is erased: too little memory
    is said on the first page, and Install waits. An older NVIDIA card, or
    4 to 6 GB of memory, is mentioned before installing.
  - Glass off (Light & Wallpaper) now reaches the desktop widgets and the
    lock screen too: they sit on paper instead of blurring the painting,
    much lighter for older graphics. Monet still turns it off by itself
    where there's no graphics driver.
  - On a PC with 8 GB of memory or less, or a spinning hard disk, Monet goes
    easier by itself: the widgets' glass leaves out its magnifying edge,
    Files searches by name instead of reading every file (unless you've
    chosen otherwise), and Steam starts a little after the desktop instead
    of with it, so signing in is quicker.

- **Ink signs in apps' toolbars and menus.** Save, print, zoom, rotate,
  crop and the rest are brushed in the same ink as the bar, and change with
  the light.

- **Tooltips on one clean pane.** The names that show when you point at
  something sit on a single sheet of glass, no longer a box within a box.

- **Zen, more at home.** The open tab sits on a pebble of paper, the address
  field rings in lily while you type, and Zen starts ready, without its
  welcome tour or asking to be the default.

- **Easier to find your way.** Small things that said too little:
  - Weather's place button now says "Add a place", and the place shown can
    be forgotten right there; when the weather can't be reached, a click
    tries again.
  - The widget gallery says how many of a widget are on your desktop, and
    "Remove all" when there's more than one.
  - Quick Settings says what Hours, Mist and Smoke do, Wi-Fi says "Not
    connected" instead of "On", and Night Light and Do Not Disturb have an
    arrow to their settings.
  - Pointing at the town in Weather, the cover in Now Playing, the Photo
    Frame, the Timer's minutes or your name in the menu says what a click
    (or the wheel) does. An empty Photo Frame says where photos come from.
  - World Clock has a + for another town while you point at it.
  - The lock screen names the painting that's really hanging, and a wrong
    password says so plainly, for longer.
  - "Windows & Games" in Settings is now "Play on Windows", so it isn't
    mixed up with Games & Controllers; if Windows doesn't finish starting,
    the note says where to check, not a command to type.
  - Monet Setup reminds you to take a photo of the blue screen's steps
    before restarting.
  - Clearing recent files says it's done.
  - Searching Settings works in your language, not only in English, and
    accents don't matter: "ecran" finds "Écran".

- **When an app closes unexpectedly.** A short note says so, with its name
  and picture, and Open it again starts it straight back. Before, it just
  vanished. When only a part of it stops, like a browser's tab or a game
  under Steam, nothing is said.

Updating from 0.8.3: Monet updates by itself within a day (or Settings →
Updates → Install, then restart). At your next sign-in the glass turns
clearer and the apps' names follow your language; your panels and widgets
stay as they are. A PC with AMD or Intel graphics stays on the Monet it
has; `sudo bootc switch ghcr.io/happyhamster135/monet-amd:latest` moves it
to the one made for it.

### New in 0.8.3: your apps, kept up to date

- **Choose your apps while installing.** Monet Setup has a new step, Your
  apps: the everyday ones are ticked (Zen Browser, Photos, Documents,
  Video, Music, Calculator), and Office, Mail, Discord, Spotify, OBS
  Studio and Krita are a click away. They download after your first
  sign-in and show up in the menu under their plain names. A PC set up
  before gets the everyday ones once, by itself. Before, Monet came with
  no apps beyond Steam, Lutris and the Text Editor.
- **Zen is the browser, in Monet's look.** Web links open in Zen
  Browser (Settings → Default Apps picks another). Its window sits on the
  painting, softened as behind glass, with lily for the accent, in Mist by
  day and Smoke by night like the rest of Monet, and a new tab opens on The
  Hours itself.
- **The big apps, painted.** Zen, Discord, Spotify, OBS Studio, Krita,
  LibreOffice, Thunderbird, Chrome, VLC, Telegram, Heroic, Prism Launcher,
  RetroArch, Bottles, GIMP, Blender, Kdenlive, Audacity, VS Code, Obsidian
  and Signal get icons in Monet's oil paint that keep their own marks, so
  you still know them at a glance.
- **Every app fits in.** An app Monet hasn't painted shows its own icon
  on a small painted canvas, with the brush's texture over it, as soon as
  it's installed. Your Steam games too.
- **Monet keeps itself up to date.** Once a day, in the background: your
  apps right away, and a new Monet ready for your next restart, never
  while you work. Settings → Updates → Update automatically turns it off.
  What apps leave behind as they update is cleared away too.
- **Go back to the Monet from before.** If something stops working after
  an update, Settings → Updates → Go back starts the one before at your
  next restart, with your files and apps as they are.
- **Every page of Settings is Monet's.** Mouse & Keyboard, Power & Sleep,
  Notifications and Default Apps no longer open KDE's settings:
  - **Mouse & Keyboard:** pointer speed, tap to click, natural scrolling,
    left-handed and "off while typing" for the mouse and the touchpad, and
    the languages you type in, found by name.
  - **Power & Sleep:** Power saver, Balanced or Performance, when the
    screen turns off and when the PC sleeps (plugged in and on battery),
    and what the power button and the lid do.
  - **Notifications:** Do Not Disturb, sounds, going quiet by itself while
    a game fills the screen or you share it, where popups appear and how
    long they stay, and which apps may pop up.
  - **Default Apps:** what opens web links, mail, folders, music, video,
    photos, PDFs and text, with the Store offered when nothing can.
  - **Accessibility** (new): the size of everything, a larger pointer,
    less motion, and the screen reader when there is one.
  - **Storage** (new): what fills the PC (games, apps, your files,
    Monet) in one bar, and room to make: empty the Trash, look through
    Downloads.
  The rarer settings are a "More…" away on each page.
- **The Calendar opens its days.** Click a day for its page: the date in
  Fraunces, ‹ › to the day before or after, Today to come back, and a note
  for that day, kept as you type. Days with a note have a dot of lily under
  them. Make the widget wide and the month and the day sit side by side;
  the wheel turns the months.
- **Now Playing starts the music.** With nothing playing it offers your
  music apps, the PC's own first, or the Store to find one. While something
  plays, a line shows how far along it is, with the time gone and the time
  left: click or drag it to go there. The cover brings the player forward.
- **The Photo Frame fades and steps.** Pictures fade from one to the next,
  ‹ › appear while you point at the frame, and a click opens the picture in
  Photos.
- **Account pictures from Monet's world.** Change Avatar offers pieces of
  The Hours (sunrise, midday on the water, dusk, the moon, a boatman, the
  harbor's lights) and small paintings (a water lily, poppies, the Japanese
  bridge, a haystack, the magpie, irises, a parasol, a sailboat) instead of
  KDE's dragon and photos.
- **One switch for the light.** Brightness and Night Light are in Quick
  Settings, beside Mist and Smoke, so KDE's own Brightness panel, with its
  second "Dark Mode" switch, leaves the bar.
- **The bar's highlight keeps to its icon.** The pebble behind an open icon
  in the bar no longer reaches over the icons beside it.
- **Trash is the garden pot again.** 0.8.1's sign for Trash in menus had
  taken the dock's painting; menus keep the sign and the dock the pot.
- **Date & Time and Accounts are Monet's own.** Settings shows the time as
  your clocks will, sets it from the internet, finds your time zone by its
  city and switches to 24-hour time (from your next sign-in). Accounts shows
  you with your picture and name, changes your name and your password on
  Monet's paper, and lists the other people on the PC. Before, both opened
  KDE's settings; the face in the menu now opens Accounts here too.
- **Monet's own sounds.** Messages, warnings and errors, a drive or the
  charger plugged in or out, a low battery, the volume step and emptying the
  trash sound like Monet now: soft felt and glass, quiet and warm. Before,
  they were KDE's.

Updating from 0.8.2: Settings → Updates → Install, then restart. After
that Monet updates by itself. At your next sign-in KDE's Brightness panel
leaves the bar, Monet's sounds take over from KDE's, and the everyday apps
start downloading.

### New in 0.8.2: the everyday screens

- **Monet's own menu.** The sun in the left island opens your pinned apps
  and the files you opened last, a search for apps, files and settings that
  starts as you type, all your apps from A to Z, and you at the foot with
  Lock and the power sign. The pins you had stay. Before, this was KDE's
  menu in Monet's colors.
- **Restart and shut down on Monet's screen.** The desktop softens behind
  one question, "Restart now?" with the sun on Restart and a countdown, and
  the screen fades to night before the PC goes. From the power sign,
  Ctrl+Alt+Del or the PC's power button, it offers sleep, restart, shut down
  and sign out, and says see you soon.
- **Monet's password prompt.** When an app needs more rights, Monet says
  what it wants and asks for your password on its own paper, with Cancel
  and the sun to allow it. A wrong password shakes it.
- **Widgets the way a Mac does them.** Right-click the desktop and choose
  Add or Manage Widgets (or Settings → Light & Wallpaper → Edit widgets): a
  gallery opens beside your desktop, with Monet's widgets down the side and
  big cards showing each one as it looks, + Add on each, and Remove for the
  ones already out. Click one to add it, or drag it where you want it; Done
  when you're finished. KDE's widgets are a list under More widgets.
- **Editing the desktop is light.** While you add or move widgets the
  desktop steps back into a frame on a wash of mist or smoke, instead of
  KDE's blur of the whole desktop, which stuttered wherever the processor
  draws the screen, as in a virtual machine.
- **Widgets from the start.** The placard, Weather and Calendar
  could miss a desktop when Plasma started slowly, and then never came. Now
  a new account starts with Monet's layout, and any desktop without them gets
  them once, trying again at the next sign-in if Plasma wasn't ready.
- **The weather breathes.** The next four days have room under today.
- **Choose the weather's place on the card.** "Where are you?": type your
  town and pick it, right on the widget, instead of a settings window. Click
  the place's name for another. Fahrenheit comes on by itself where the PC's
  region uses it.
- **Just the widgets in the gallery.** Each card shows the widget itself
  with its shadow, without the painting around it, and the list down the
  side has an icon for each, Weather and Placard newly painted.
- **Plainer questions and errors.** Monet asks "Set up Windows?" as a
  question, not a warning. When Windows can't be set up, the box says why
  (not enough room, for one) with the details behind a button, and
  cancelling the password quietly stops instead of reporting a failure.
  Message boxes in every app have Monet's ink signs instead of KDE's
  triangle.

Updating from 0.8.1: Settings → Updates → Install, then restart. At your
next sign-in Monet's menu takes the place of KDE's in your panel, with your
pins, the widgets come if your desktop has none, and the right-click menu
offers Add or Manage Widgets.

### New in 0.8.1: just Monet

- **The painting goes with the light.** Choosing Mist or Smoke now changes
  the painting too, on the desktop and the lock screen: Mist drifts between
  dawn and midday, Smoke between dusk and night (or stays on midday or
  night with The Hours off). Before, only the colors changed.
- **Smoke, not Dark Mode.** KDE's own Global Theme page, with its "Switch to
  Dark Mode at Night" and Day-Night Cycle, is gone from More settings; its
  first page offers Mist and Smoke, and its Automatic means Follow the hours.
- **More settings looks like Monet Settings.** KDE's settings, one click
  away as More settings, get the same painted marks as Monet Settings'
  list, leave out the pages Monet looks after (themes, colors, window
  frames, icons, splash and sign-in screens, effects, KDE's updater, About
  this System), and Help menus no longer offer About KDE.
- **Apps by plain names.** Files, Terminal, Text Editor, Photos, Documents,
  Screenshot, Calculator, Music, Phone... instead of Dolphin, Konsole and
  the rest. KDE's and Bazzite's own tools leave the menu, and nothing
  greets you from Bazzite anymore: no portal or announcements at sign-in,
  no welcome in Terminal, no KDE Welcome Center after updates. KDE's
  About page says Monet.
- **The Store's front page is Monet's:** Play, Talk & stream, Music & film,
  Work & make and Everyday, each under a strip of The Hours (by daylight in
  Mist, by night in Smoke), without Bazzite's notes.
- **The window buttons are back.** In 0.8, minimize, maximize and close on
  Monet's window frames were there but invisible. Their pictures were named
  the way KDE doesn't look for them.
- **Updates draw from the new pictures.** KDE remembers what it measured in
  each of Monet's pictures, by file and time, and on Monet's image every
  file keeps its time from one version to the next. Now the first sign-in
  after an update starts KDE afresh, so frames and buttons come out right.
- **Monet's sign-in screen.** Bazzite's desktop signs in with KDE's Plasma
  Login Manager, not the SDDM that 0.8 dressed, so the sign-in still showed
  Bazzite's picture. Now it's the harbor at night, with Monet's colors,
  icons, type and pointer.
- **A clock of Monet's own** in the panel: the time over the date, and a
  click opens the day and its month on the glass, today on a dab of the sun.
- **The widgets after updating.** Desktops that kept their layout from
  before Monet had widgets get the weather and the month, once.
- **Files shows how much room is left** on the drive, in its status bar.
- **Menus and toolbars in ink.** The desktop's right-click menu, Files'
  toolbar and the power buttons get signs written with a brush, instead of
  KDE's.
- **The bar's icons are Monet's.** Sound, network, Bluetooth, brightness,
  media, notifications, the clipboard, drives and the battery were KDE's (or,
  for the volume, a music note from Monet's file icons). Plasma 6.7 takes
  them from the icon theme, so that's where Monet's ink signs are now,
  tinted for Mist or Smoke like the rest.
- **Straight glass edges.** The light along the glass's rim jumped a pixel
  where each corner met a straight edge, and the blur behind ran past the
  rounded corners in steps. The rim now follows the corner's curve, the
  blur stays inside it, and the shadow's edge under the glass is smooth.
- **Smoother in a virtual machine.** Where nothing but the processor draws
  the screen, Monet starts without glass, which made everything lag; turn
  it on in Settings → Light & Wallpaper to see it anyway.

Updating from 0.8: Settings → Updates → Install, then restart. Monet's look
freshens when you sign in (the plain names, More settings, the painting
for your light, the clock, the widgets); your panels stay as they are.

### New in 0.8: Monet's own, down to the pointer

- **Every icon is a small oil painting,** in short strokes the way Monet
  painted, with violet shadows and warm light. Settings is a painter's
  palette, Terminal a night canvas on an easel, System Monitor the harbor's
  masts at sunset, the Store a market bouquet, Trash a garden pot. KDE's
  apps (Gwenview, Okular, Kate, Ark, Spectacle, ...) and the app menu's
  categories get paintings too.
- **The rest of the dock and the menu too.** The browser is a window thrown
  open onto the harbor, Steam a locomotive steaming into Saint-Lazare,
  Lutris a rowing boat, Bazzite Portal the Japanese footbridge at Giverny,
  and the Flatpak tools, Waydroid and Input Remapper have paintings of their
  own.
- **Files and drives are painted.** Text, code, pictures, music, films,
  PDFs, spreadsheets, programs and archives each have their own painted
  sheet; disks are a paint box, USB sticks a tube of paint.
- **Monet's own window frames.** Title bars are the same glass as the
  window. The buttons are signs brushed in ink, and a dab of paint swells
  up under the one you point at: lily, ochre, or the sun to close.
- **Monet's pointer:** ink with a paper edge, and Monet's sun breathing
  over its reflection while something works.
- **Clearer glass.** The painting's color comes through the panels and
  popovers more, and their edges catch the light like a pane of glass:
  brightest along the top, fading down the sides.
- **Widgets on the desktop.** Weather, Calendar, Now Playing, a Note and a
  Photo Frame, as glass cards that frost the painting behind them. A new
  desktop starts with the weather and the month at the top right; the rest
  are in the widget gallery. The weather comes from Open-Meteo once you
  choose a place (no account; only the place is sent).
- **Monet's own lock screen.** At rest, the painting and its placard: the
  date, the time in Fraunces, which light it is. Touch a key and the
  painting softens behind a sheet of glass with your name, a well for the
  password and the sun to go back in. If it ever can't load, KDE's lock
  screen takes its place, so you can always unlock.
- **The bar's signs** for sound, Wi-Fi, battery, notifications, the
  clipboard, drives and power are brushed in ink. Sleep is the moon, shut
  down the setting sun.
- **Starting and signing in are Monet's.** The boot screen is the harbor at
  dawn (and asks for a disk password there), and the sign-in screen has
  Monet's fields, buttons, colors and pointer.
- **Monet's own installer on the USB stick.** Make-USB-Stick.exe now writes
  Monet Setup whenever the release has it, and Fedora's installer only
  otherwise. Monet Setup couldn't be built before: a check in its build
  stopped it every time.
- **Firmware updates in Settings.** Updates now also finds new firmware for
  the PC's own parts (its UEFI, disks, docks), from their makers, and
  installs it when you press Install, never by itself. It says when one
  installs during the next restart, and what's in the way (like "Plug in
  the charger first").

- **The first start can't be missed.** Both installers now say, before you
  restart, what the blue screen at the first start wants: Enroll MOK, then
  `monetsetup`. Choosing Continue boot there left Monet unable to start with
  Secure Boot on ("bad shim signature"); the install guide says how to
  recover if it happened.

Updating from 0.7: Settings → Updates → Install, then restart. The new look
arrives when you sign in; your panels stay as they are, and the weather and
the other widgets are in the desktop's widget gallery.

### New in 0.7: Monet all the way through

- **Quick Settings and Monet Settings open.** In 0.6.4 they didn't load at
  all ("Sorry! There was an error loading Quick Settings"). Now they do,
  and Settings → Windows & Games → Check Monet works again.
- **Make-USB-Stick.exe opens.** It closed right after asking for
  administrator rights. Now its window shows, and if something ever goes
  wrong it says what, instead of disappearing.
- **The bar is Monet's everywhere.** Running apps get a small dab of sun
  under them: longer for the window you're in, faint when it's minimized.
  The app menu, search, notifications, the popovers, the lock screen and
  Alt+Tab use Monet's buttons, switches, sliders and highlights instead of
  KDE's. When a window touches the islands they turn solid but stay
  Monet's, instead of becoming plain KDE panels.
- **Menus float.** Right-click menus and tooltips in apps like Files and
  Terminal cast a soft shadow, have dividers between groups again and a
  lily highlight.
- **The Store and other Flathub apps in Monet's colors.** Paper or smoke,
  lily for choices, the sun for the button that goes ahead. Before, newer
  apps like the Store kept their own grey and blue, older ones lost KDE's
  colors, and dark mode was bluish. The Store's icon in the dock is
  Monet's painted bag.
- **Settings is clearer.** Each page shows its painting and how things
  stand ("Connected to Harbor"), the list glides to the page you're on,
  pages that open KDE's settings are marked ↗, Bluetooth devices show what
  they are, secured networks show a lock, and updates show they're
  working. Everything fits again: "More settings in KDE" had slipped off
  the bottom.
- **Terminal** has a thin cursor, more room around the text, and its menu
  behind a button instead of a menu bar.
- **Window shadows** are softer and wider, in ink instead of black.

Updating from 0.6: Settings → Updates didn't open in 0.6.4, so open
Terminal and run `monet update`, then restart. The new look arrives when
you sign in; your panels stay as they are.

### New in 0.6.4: make the USB stick with one click

- **Monet-0.6.4-Make-USB-Stick.exe.** On Windows, double-click it, choose the
  USB stick, and it does the rest: downloads Monet (picking up where it
  stopped if the connection drops), writes the stick and checks it. Only
  USB sticks are offered, never the disk Windows runs from, and it asks
  before erasing. Nothing else to download or install: no Rufus, no
  Etcher, no Fedora Media Writer.

### New in 0.6.3: Monet's own switches

- **No more blue switches.** Apps that drew the usual blue toggles (Bazaar,
  Flatseal, Bottles and other GTK apps) now use Monet's: a pill that turns
  lily green when on, with a white knob. Checkboxes, radio buttons, sliders
  and progress bars match, in Mist and in Smoke.
- **Store is Bazaar when Bazzite has it**, otherwise Discover, and the dock's
  store button opens it.

### New in 0.6.2: more of Monet, everywhere

- **Apps from Flathub look like Monet.** GTK apps (Flathub's and the
  system's) use Monet's paper and ink, lily for choices and the sun for the
  button that goes ahead, and turn to Smoke after dark with the rest of
  Monet. A gtk.css you wrote yourself is left alone.
- **Store.** Discover is called Store in the dock and the app menu, and no
  longer pops up about updates: those stay in Settings, when you ask.
- **More in Settings:** Mouse & Keyboard, Power & Sleep, Notifications,
  Date & Time, Accounts and Default Apps, each with its swatch from the
  paintings. They open the matching page in KDE's settings.

Updating: sign out and in again after the update.

### Fixed in 0.6.1

- **The download shows itself.** Monet is a 5.7 GB download, and the installer
  only said "Running pre-installation scripts" the whole time, so it looked
  stuck. Now a Monet page covers it: how much is downloaded, how long is
  left, and a note that it picks up again if the connection drops.
- **A download that stops moving starts again by itself** after four minutes,
  keeping what it already has. Before, a stalled connection could hang there
  for hours.
- **Everything fits again.** 0.6 swapped the installer's font for a wider one
  and made its buttons roomier, but its screens are laid out for its own font
  and sizes, so labels and buttons spilled out of their boxes. The installer
  keeps Monet's colors and painting and its own font and sizes.
- **The painted start menu shows** on PCs without Secure Boot (GRUB gave up
  on it because the big title font was too wide for its text layer). With
  Secure Boot on, GRUB doesn't accept fonts from the stick, so the plain
  menu shows; Monet Setup, coming next, skips the menu altogether.

### New in 0.6: Monet's own installer

- **Monet from the first second.** The USB stick is called Monet, and its
  start menu is the harbor at dawn with the choices on smoked glass. The
  installer says "Loading Monet", and its pages are Monet's paper and ink:
  Inter for reading, Fraunces for titles, lily for your choices and the sun
  for the button that goes ahead, with the harbor rising along the bottom of
  the welcome and progress pages. (Before, only the side picture was Monet's;
  the rest of its look never loaded.)
- **Fewer "unknown error"s.** The installer waits for Wi-Fi, checks Monet can
  be downloaded (trying a few times), and downloads it in a way that picks up
  again when the connection drops, instead of failing on the first hiccup.
  It never mistakes the USB stick for the PC's disk, even when the stick
  doesn't say it's USB, and it waits for every disk to show up first.
- **A shorter install.** Windows no longer downloads at the end of the
  install, where 7 GB looked like the installer had stopped. It downloads
  after your first sign-in, with its progress showing, and Monet asks before
  restarting to install it.
- **Monet's name everywhere.** The PC's boot menu, KDE's About page, the
  sign-in screen (with Monet's mark) and the PC's network name say Monet.
- **A personal touch.** The placard on the desktop greets you by name:
  good morning, good evening, and "still up?" after midnight.

### Fixed in 0.5.2

- **Play goes to Windows.** Many PCs keep their old Windows boot entry after
  the disk is wiped, and Monet picked that one, so the PC came straight back
  to Monet. Monet now only starts a Windows entry whose partition is really
  there, and makes one if the PC has none. A Windows that's still finishing
  its own setup goes first for the trip, so its own restarts don't land in
  Monet. Monet checks that the switch was saved before restarting, always
  restarts through the PC's firmware, and the first trip after Windows set
  itself up no longer turns straight back before the game starts.
- **If a trip doesn't reach Windows,** Monet says why at the next sign-in
  (and in Settings → Windows & Games), and tries another way next time.
  Every trip is logged in `/var/lib/monet/switch.log`.
- **Dark mode keeps Monet's look.** KDE's Light and Dark choices now pick
  Monet Mist and the new **Monet Smoke**, instead of Breeze. Choosing a Monet
  theme in KDE's settings no longer resets the glass or the painting. If dark
  mode already broke your desktop, it's mended at the next sign-in.
- **Updates only when you ask.** Monet no longer updates in the background.
  Settings → Updates checks, installs Monet and app updates when you say so,
  then offers a restart.
- **Icons in step.** Settings, System Monitor, Store and Trash are redrawn on
  the same grid as Files and Terminal, so the dock reads evenly.
- **Smoother light changes.** Hours, Mist and Smoke switch once, right after
  the toggle moves, instead of stuttering it.

Sleep works normally on Monet. What Monet can't do is hibernate (Secure
Boot's lockdown blocks it), which is why Windows is the one that hibernates
to switch fast.

### New in 0.5.1: Settings and Files

- **Monet Settings.** One glass sheet with the settings you actually change:
  Light & Wallpaper, Wi-Fi, Bluetooth, Display, Sound, Windows & Games,
  Updates and About. The pages sit on paper so they're easy to read, and each
  is marked with a swatch cut from the paintings. Open it from Settings in the
  dock or the app menu, or All Settings in Quick Settings. Everything else is
  one click away under **More settings in KDE**.
- **Painted folders and icons.** Folders are cut from the paintings (Home and
  Documents in dawn light, Downloads at night, Pictures, Music and Videos at
  dusk), with a small white mark for what's inside. Files, Terminal,
  Settings, Store, System Monitor and Trash are painted marks with nothing
  behind them, instead of icons on tiles.
- **Files** keeps its glass at the edges only: your files sit on paper, with
  a soft Lily selection, bigger icons and previews.
- **New switches** in Settings → Light & Wallpaper: keep one painting all day
  instead of following the hours, hide the placard, or turn glass off for
  solid panels and windows.
- **Window titles** are set in Fraunces, like the clock.
- **Windows & Games** in Settings shows whether Windows is ready, plays a game
  from its cover, and checks that everything is set up.

Updating from 0.5: restart after the update. Your panels stay as they are,
and Settings in the dock opens Monet Settings.

### New in 0.5: Impression

Monet has its own look now, after Claude Monet's _Impression, soleil levant_.

- **The Hours.** The wallpaper is one painted harbor in four lights: dawn,
  midday, dusk and night. It drifts from one to the next as the day goes.
- **Glass.** The bar is three glass islands along the bottom, and panels,
  popovers, title bars, the terminal and app windows like Files are
  see-through, with the painting blurred behind them. Mist while it's light
  out, smoke after dark. Choose Hours, Mist or Smoke in Quick Settings.
- **A placard** on the desktop with the time, the date and the painting's name.
- **Windows Games** is a gallery of covers. Play asks once, then the screen
  fades to night as the sun sets, and the PC restarts in Windows.
- **Quick Settings** in the clock island: Wi-Fi, Bluetooth, Night Light,
  Do Not Disturb, sound, brightness and the light.
- **New icons and fonts:** the sun mark, painted pebbles for Monet's own apps,
  Fraunces for the clock and titles, Inter for reading.
- **A sunrise** when Monet starts, and the night harbor at sign-in.
- **The installer** uses the dawn painting and the sun for its main button.

Also new:

- **`monet update`** gets the newest Monet right away (it also updates by itself).
- **Wi-Fi carries over:** the network you used while installing works in Windows too.
- **For testing:** Slay the Spire is always in Windows Games. The first time,
  Windows installs it from Steam (sign in to Steam once), then starts it.

Updating from 0.4: restart after the update and your desktop changes to the
new look by itself.

### New in 0.4

- **Monet's own installer look.** The installer says Monet instead of Fedora,
  with Monet's sunrise artwork, logo and colors.
- **Monet's start menu on every PC.** The USB stick's menu now shows "Install
  Monet and Windows" (selected) and "Install Monet next to my Windows". Before,
  most PCs still showed Fedora's menu, with "Test this media" selected.
- **One screen less.** No root password screen: the person installing is the
  administrator.

### Fixed in 0.3.1

- "Test this media" on the USB stick works again (the installer's checksum was missing).
- If Monet can't be downloaded during the install, the installer now says why
  (no internet, or the Monet package isn't public) instead of "unknown error".

### New in 0.3

- **Install Monet and Windows.** The default choice on the USB stick. Monet
  splits the disk, installs itself, then downloads Windows 11 from Microsoft
  and installs it by itself. Nothing to prepare in Windows first.
- **Windows sets itself up.** No setup questions, no Microsoft account, no
  BitLocker, no Fast Startup. Monet Bridge and the Game Profile are
  installed automatically, and preinstalled apps games don't need are removed.
- **Matches Monet.** Windows uses your name, language, keyboard and time zone
  from the Monet install.
- **If the download fails,** choosing Windows in Monet tries again, or installs
  from a Windows file you downloaded yourself.
- **Install Monet next to my Windows** is still there for keeping an existing
  Windows.

### Good to know

- **Preview.** Not tested on real hardware yet.
- The installer's wording ("Installation Summary", "Begin Installation") is
  Fedora's own and can't be changed; everything around it is Monet's.
- "Install Monet and Windows" **erases the PC**.
- Windows activates by itself if the PC came with Windows. Otherwise it runs
  unactivated (small watermark).
- One blue screen at the first start can't be skipped: it's how the PC's
  firmware confirms the NVIDIA driver may run with Secure Boot on.

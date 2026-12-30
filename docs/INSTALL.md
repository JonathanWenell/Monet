# Install Monet

This guide covers the **0.9.9-6 beta**. Use matching Setup media for these
options. Earlier releases may reserve space and start Windows setup automatically.
Check the [release page](https://github.com/JonathanWenell/Monet/releases)
for available builds. Some PCs need a firmware setting enabled to trust Linux boot media.

You need:

- An x86-64 PC with NVIDIA, AMD or Intel graphics. The installer picks the Monet for your
  PC's graphics by itself. With an NVIDIA card older than the RTX 20 series
  (or GTX 16), Monet draws with an open driver: fine for everyday things,
  while games run best in Windows.
- UEFI firmware: the USB stick only starts that way, so a PC from before
  about 2012 can't run Monet. Every PC that runs Windows 11 has it.
- 4 GB of memory at least, 8 GB to run many apps at once
- A disk of 70 GB or more
- A USB stick of 2 GB or more with 512-byte logical sectors. Back up the stick first.
- Internet (Wi-Fi is fine)

Setup installs onto the drive you select. **Erasing that drive deletes all of
its partitions and files; other drives are kept.** Installation time depends on
the connection and PC. Clean installs default to Monet only. On a large
enough drive, select **Save room for Windows** before confirming the erase.
Setup shows the space for each system. You can download Windows later.

> **Monet is a preview.** Keep a copy of anything you can't lose before you install it.

---

## 1. Make the USB stick

The same USB maker and stick support Intel, AMD and NVIDIA PCs. Graphics are
detected on the PC you boot from the stick; the PC making it does not choose them.
ARM PCs, Apple Silicon Macs and BIOS-only machines are not supported.
512e drives meet the sector requirement. They report 512-byte logical sectors
and use 4 KiB physical sectors.

### One writable volume by default

**Back up the stick first. Making an installer erases the entire stick.**
Starting with 0.9.9-5 beta 4, the Windows USB maker creates one ordinary
FAT32 partition named `MONETLIVE` on sticks from 2 GB to 2 TiB. The
remaining space is available for files smaller than 4 GiB each.

On Windows

1. Download **Monet-0.9.9-6-Make-USB-Stick.exe** from the release you want.
   Open it and allow Windows to make changes. Windows may show a SmartScreen
   warning because the USB maker is unsigned. Check the source before proceeding.
2. Select your USB stick, click **Make USB stick** and check the drive and
   capacity in the confirmation.
3. The app downloads that release’s **Setup.iso**, checks its checksum,
   writes the installer and verifies the files and partition tables. It
   reads the boot files again in smaller blocks before reporting success.
   Wait until it says the stick is ready before ejecting it.

On Monet with the new Storage controls

1. Connect the stick and open **Settings → Storage → Disks and partitions**.
   Find it by model and capacity. If it already says **Monet Setup USB**,
   start with **Check & repair**. This keeps the partition and all other
   files. Close open files on the stick before continuing.
2. For a new stick, choose **Make Setup USB**. Check the drive, leave
   **Monet Setup · FAT32** selected and confirm **Erase and create**.
   This erases the entire stick. Monet checks the published Setup download
   before erasing. It can reuse a matching ISO in Downloads. On supported
   filesystems, Monet shares the ISO's data to avoid making another large
   copy. Allow up to 4 GB of free space on the PC for a fresh download
   and setup files.
3. Keep the stick connected until Monet says you can unplug it. The
   percentage shows progress on the current file. Monet reopens
   the drive, verifies all seven files and reads the boot files a second
   time in small blocks. If you close Settings, reopen Storage to see an
   operation in progress.

If the download stops, reconnect to the internet and select the stick again
in **Storage**. Choose **Check & repair** on a Monet Setup stick. On a
new stick, review **Make Setup USB** again before confirming erasure.
Monet keeps the partial download on this PC. It resumes when the same
image is available and the server supports it. A changed image or a
failed resume can require a fresh download. Monet always checks the
complete image before changing the stick.

If Monet runs out of space while preparing a verified download, free the
amount shown and try again. Monet can check the saved download again
without fetching it twice. Temporary boot files on the PC are released
when the worker exits, even if preparation stops unexpectedly.

If copying stops after the stick has been formatted, reconnect it and
choose **Check & repair** beside **Monet Setup USB**. Monet checks the
unfinished copy against the verified installer and resumes matching
large files. Leave the stick connected through verification. If you see
**Make Setup USB** instead, check the selected drive before continuing.
That option erases the entire stick.

On earlier Monet builds, other Linux systems or macOS

1. Start with one FAT32 volume named `MONETLIVE`. On Monet you can use
   **Settings → Storage → Disks and partitions → Show details → Reset USB
   stick**. For a stick of at least 2 GB, **Monet Setup** is preselected.
2. Open **Monet-0.9.9-6-Setup.iso** as an archive. Confirm that
   `EFI/BOOT/grub.cfg` mentions `MONETLIVE`. Copy the **EFI**, **LiveOS**
   and **images** folders directly to the top level and eject the stick.

After installing, you can delete those three folders to reuse the space.
Keep the label and folders intact while you still need to boot Setup.

### Compatibility images

Writing a raw ISO with a disk imaging tool creates a read-only installer
volume and a separate boot partition. This is still needed for earlier
versions without `MONETLIVE`. To use the Fedora fallback on Windows, drop
**Monet-0.9.9-6-Installer.iso** onto **Make-USB-Stick.exe** and review the
separate partition warning. Decline any requests to format those volumes
while you still need the installer.

### Reuse an installer stick

In Monet, open **Settings → Storage → Disks and partitions**. Refresh the
list, check the USB model and capacity, then choose **Show details → Reset
USB stick**. This **permanently deletes everything on the stick**. Select
**Everyday storage** for a single exFAT volume. If you plan to copy the
three folders yourself, select **Blank MONETLIVE · FAT32** where available.

### If the stick stops before Setup opens

If verification fails, don’t boot from that stick. Reconnect it directly
to the PC and choose **Settings → Storage → Check & repair** beside the
stick. Monet compares the files with the latest Setup for your release
and replaces missing or different files. If the check fails again, use
another stick. **Reset USB stick** is a separate action that erases it.
If the firmware shows **X64 Exception Type** or **Invalid Opcode**, take
a photo of the error. Try starting from a direct USB port with other
installer sticks disconnected. If the error returns, try another verified
stick and keep the photo for the bug report.

## 2. Install

Monet Setup uses signed boot files and can start with Secure Boot on when the
firmware trusts Microsoft's third-party UEFI CA. Firmware set to trust only
Windows can reject the USB before any installer code runs; Setup cannot change
that firmware setting itself.

If the USB shows a **Secure Boot error before Monet Setup opens**, check the
firmware's Linux boot trust settings. On applicable ThinkPads, Lenovo documents
**Security → Secure Boot → Allow Microsoft 3rd Party UEFI CA**; enabling this
allows signed Linux bootloaders while Secure Boot stays on. See
[Lenovo's instructions](https://download.lenovo.com/pccbbs/mobiles_pdf/Enable_Secure_Boot_for_Linux_Secured-core_PCs.pdf).
The exact error matters: this setting does not fix every signature or revocation
failure. This happens before the installed system's MOK enrollment described in
step 3. If the PC already has an encrypted system, keep its recovery key available
before changing firmware security settings.

1. Restart with the USB stick plugged in, and open the boot menu: **F12**
   (Dell, Lenovo, Acer, Gigabyte), **F9** (HP), **Esc** or **F8** (ASUS),
   **F11** (MSI). Choose your USB stick by name or look for **MONETLIVE**.
2. Monet Setup opens over the harbor at dawn. Choose your language,
   keyboard and time zone (a region, then a city: Setup guesses it, and once
   online, finds where the PC is), and click **Continue**.
3. Connect to Wi-Fi (with a cable, this step is skipped).
4. Enter your name and type your Monet password twice. Leave both password
   fields empty and Monet signs you in by itself. Anyone who uses the PC
   can then open your account. On a passwordless administrator account,
   firewall changes can go through without a password dialog.
   Settings → Accounts gives the account a password later.
5. Choose your apps, then choose an **Installation drive** by its model,
   capacity and device path. Review its existing partitions and the list of
   other drives that will be kept. No drive is selected automatically.
   Choose **Keep existing data and add Monet** to use free space (or check
   whether Windows can safely shrink), or **Erase this drive and install
   Monet** to delete everything on that drive. Keeping data currently requires
   an existing EFI system partition on the same drive; this is not a manual
   partition editor. **Bring my files** is optional and scans Windows only
   when requested. Review the summary, tick its confirmation, and install.
   On a PC with TPM 2.0, **Encrypt Monet** is selected by default. Keep the
   recovery key shown at completion; it also unlocks the disk if the TPM cannot.

Use the 0.9.9-6 Setup stick for the drive review and installation recovery
described here. Resume needs the recovery information saved by the Setup stick
that started the installation.

Setup downloads the system, then unpacks and writes it. A finished download is
not a finished installation: leave the PC and USB connected until **All set**.
Progress includes elapsed time, available memory and the highest temperature
reported by available sensors. **Gentler installation** limits the installation
worker and its children to at most two logical CPUs with lower priority. It can
take longer and is not a fix for a thermal, kernel, firmware or graphics fault.

If installation is interrupted after disk preparation, boot the updated USB
again. If the download completed and no network is available, choose **Continue
offline** on the connection page. Enter your account choices, select the same drive and choose **Resume
interrupted installation**. Setup verifies the drive, partition identities and
saved download before reusing them. It keeps the existing partitions. The local
installer update also checks the downloaded image against the exact digest
recorded for that graphics variant on the Setup stick. Account and Wi-Fi
passwords are not saved in the recovery record. Offline mode only resumes an
existing installation. A corrupted or missing download asks you to reconnect.
Setup refuses to resume if the drive identity, device numbering or layout changed.

An unfinished system is retained as a `previous-install-*` subvolume at the
Monet filesystem's top level when rebuilding it. Those files are not automatically
merged into the new account. Repeated late retries can consume space; inspect
and recover anything needed before removing old subvolumes. Cleanup is never
automatic. When retrying a late failure, Setup also preserves the former boot
files in a `saved-boot-*`
folder inside a retained subvolume before rebuilding the boot entries. The
installation receipt and other systems' EFI files stay in place.

Open Settings → Storage → Unfinished installations to review saved systems. After
successfully booting Monet, use Find saved installations, then Review files and
cleanup. Save your files to an archive on a folder/drive you choose and check it
before confirming permanent removal. Only the matching account's home is
exported; removal also removes other accounts' files in that retained system.
The running OS and its rollback are protected. This tool needs a working Monet
desktop and works on retained installations on the current disk.

For an encrypted installation, a temporary bootstrap key is retained on the
unencrypted boot partition until Setup finishes, alongside the existing first-boot
key mechanism. The recovery copy is removed on success; the installed first-boot
service retires its LUKS slot after verified TPM enrollment. Until that succeeds,
disk encryption does not protect against someone with physical access to this key.

6. Encrypted, Setup shows your **recovery key** once: eight groups of eight
   letters. Take a photo of it or write it down, and keep it somewhere other
   than this PC. Monet asks for it only if it can't unlock the disk by itself
   (after a big firmware update, or with the disk in another PC). Type it
   with the dashes.
7. When it says it's all set, click **Restart** and take out the USB stick.

<details>
<summary>With Fedora's fallback installer</summary>

The 0.9.8 fallback offers erase only when it can identify the boot media and
one eligible internal drive. If either check fails, use Monet Setup to choose
the drive. The older 0.9.7 fallback preselects the largest eligible drive.
This fallback waits at its summary until you click **Begin Installation**, and
writes nothing to the drive before that.

1. Open the boot menu and choose the USB stick, as above.
2. Monet's start menu opens (over the harbor at dawn, unless Secure Boot is
   on: then it's plain text). **Install Monet only (erases this drive)** is selected.
   To reserve space instead, choose **Install Monet and save room for Windows
   (erases this drive)**. Both choices require confirmation.
3. Choose your language.
4. Click **Network & Host Name** and connect to Wi-Fi.
5. Click **User Creation**, enter your name and a password, and leave
   **Add administrative privileges to this user account** selected.
6. Open **Installation Destination** and check the selected drive and partition
   changes before clicking **Begin Installation**. If the summary says
   **Kickstart insufficient**, select only the drive you intend to use and
   confirm its layout there. Monet shows download progress while it installs.
7. Click **Reboot System**. Remove the USB stick once the PC starts restarting.

</details>

## 3. First start

**Once**, a blue screen asks to trust Monet (its kernel and the NVIDIA
driver are signed with Universal Blue's key, which Secure Boot doesn't know
yet). With the arrow keys and Enter:

**Enroll MOK** → **Continue** → **Yes** → type **`monetsetup`** → **Reboot**

Monet Setup's last page shows these steps in pictures: take a photo of them.
Fedora's fallback installer asks the firmware to trust the key too, and shows
the same steps before **Reboot System**.

It opens on **Continue boot**: don't choose that. It skips this, and then
Secure Boot won't let Monet start. If it happens anyway, the PC says
"bad shim signature" for ten seconds, then Monet asks the firmware again,
says so, and restarts: the blue screen is back. (Starting from the USB stick
works too: Monet Setup notices and offers **Ask again and restart**.)

Sign in to Monet. It greets you by name.

## 4. Add Windows later if you want it

With **Save room for Windows** selected, Monet leaves 100–128 GiB of
unallocated space for Windows and another 10 GiB for setup files. Leave that
space unallocated until you run setup. The first sign-in starts no download.

If you didn't reserve space, open **Games → Install Windows…** or go to
**Settings → Play on Windows → Install Windows…**. The first click checks
the drive without writing to it or downloading anything. Back up your files
before approving installation.

- If the end of the Monet drive has about 110 GiB or more of unallocated
  space, Settings shows how much it can use for Windows and setup. Check
  the drive and sizes before continuing. Monet checks the layout again
  before using that space.
- If an existing Windows or data partition is detected, use **View drives**.
  If you know Windows is installed, **Find Windows…** offers to restore
  its boot entry if needed and restart after confirmation.
- Free space inside a filesystem is different from unallocated disk space.
  Monet won't shrink existing partitions. If there's no suitable space,
  you can install Windows separately on another drive using Microsoft's
  installation media.

1. Open **Settings → Play on Windows**. For **Download Windows 11**, keep
   at least 17 GiB free in Monet for the download and temporary files.
   Monet checks the download against Microsoft's catalog before preparing
   the drive. Converting the image can take longer than the download.
   To use an existing Microsoft Windows 11 x64 image, select **Choose ISO…**.
   If Microsoft declines the automatic download, use its
   [Windows 11 download page](https://www.microsoft.com/software-download/windows11)
   and select the downloaded ISO in Settings.
2. Approve preparation of the space shown in Settings. You can keep using Monet
   and check progress in **Play on Windows**. Keep the PC plugged in
   and save your work before restarting.
3. Choose **Restart and install** when ready. Your PC may restart several
   times. On the first Windows desktop, type your new Windows password,
   press **Tab**, type it again and press **Enter** to save. You will need
   it when switching to Windows for games.
4. Monet Setup shows progress while it installs Monet Bridge, prepares
   Steam and applies the Game Profile. Let it finish and return to Monet.
   If setup ran offline, connect to the internet in Windows and open
   **Install Steam** on its desktop. Use **Back to Monet** to return.

### Repair or reinstall Windows without a USB stick in the 0.9.9-6 beta

Open **Settings → Play on Windows**. If Monet recognizes the Windows
installation it prepared on this PC, it can reuse the reserved setup
partition. Leave the charger connected and close the Windows drive in
Files. Back up important files before you start.

- If Windows won't start, choose **Repair Windows…** first. Review the
  partitions and choose **Repair startup**. When the Windows loader and
  boot configuration are present, Monet can restore a missing firmware
  entry immediately. If startup files need rebuilding, Monet downloads
  Microsoft recovery files and replaces the contents of the reserved setup
  partition. Save your work and choose **Restart and repair**. The repair
  keeps Windows apps and personal files and returns you to Monet.
- To start over, choose **Reinstall Windows…**. Allow 20 GiB of free
  space in Monet. Verify the devices and sizes before checking the box.
  **Erase and reinstall deletes the Windows installation, all Windows
  apps and files, and the contents of the reserved setup partition.**
  Monet checks the Windows image before erasing Windows. Choose
  **Restart and install** when ready. Follow the first sign-in steps above.

If Monet can't match the saved layout, stop and check **Settings → Storage**.
Recovery requires the matching beta system update. An account preview on an
older system can still offer **Find Windows…** for an existing boot loader.
Use **Advanced options** for **Check Monet** or the separate USB installer.

## 5. Play a Windows Steam game

Search for **ROB RUN** in **Games**. If it isn't in your library yet,
**Open Steam store** opens the game's page. Once Windows and Monet Bridge
are set up, **Install in Windows… → Restart & Install** sends the selected
game to Steam in Windows. Save your work and sign in to Steam when prompted.

To download from Monet, open **Settings → Games & Controllers → Add to Steam**
after Windows has run with Monet Bridge. In Steam, select **Windows games**
as the installation library. If Steam already downloaded the game to
Monet's own library, open the game's **Properties → Installed Files →
Move install folder** and select **Windows games**. Wait for Steam to
finish before switching. Windows Steam may verify or update the files.
If Steam doesn't offer the download in Monet, install it in Windows.

---

## Good to know

- **Windows sign-in.** Setup requests a separate local administrator account.
  Windows may still require a Microsoft account, depending on the edition
  and build. You need a valid Windows license. Outlook is optional.
  Monet does not transfer your Monet password. The new account starts
  without a password until you set one in Windows. If you choose **Set
  later**, anyone at the PC may be able to open the desktop. Add a password
  under **Settings → Accounts → Sign-in options** in Windows. Automatic
  device encryption is disabled during installation. Existing Windows
  accounts are unchanged.
- **Play a game:** click **Games** in the panel (the sun as a play button).
  Every game is there, Steam's, Heroic's and Lutris' in Monet and the ones in
  Windows, each saying where it plays. **Play** on a Windows game restarts in
  Windows; while Windows starts the game you see Monet's painting, not Windows.
  When you quit, the PC comes back to Monet.
- **Shared downloads.** The **Windows games** library lets Steam reuse files
  across systems. A Windows-only game still needs Windows to play.
  In Heroic, choose the same folder for Epic and GOG games: Epic's launcher in
  Windows takes them over, and GOG's games start by themselves.
- **Your own photo, painted:** Settings → Light & Wallpaper → **Your photo**
  paints a photo of yours in Monet's hand, in the same four lights as The
  Hours, and puts it on the wall.
- **A guest:** Settings → Accounts → **Guest** lets someone use the PC without
  a password and without seeing your files, games or Windows; everything they
  do is gone when they sign out.
- **Your apps come back:** the apps you had open before a trip to Windows
  open again when you're back in Monet.
- **Screenshots and clips from Windows** (Windows key + Print Screen, Game
  Bar's clips) move into Monet's Pictures › Screenshots and Videos when you
  come back.
- **Sign in to your game launchers once:** Settings → Play on Windows →
  **Game launchers** → **Sign in…**. Windows opens with your launchers listed;
  sign in to each with *Remember me* ticked, then choose **Back to Monet**.
- **Keep Windows games up to date:** Settings → Play on Windows → **Update
  Windows games** → **Update & switch off**, before you go to bed, say. Windows
  updates itself and your games, then switches the PC off (within an hour and a
  half), so the next Play starts the game, not a download.
- **Windows' language and keyboard** match the ones you picked for Monet.
- **Wi-Fi in both:** a network you join in Monet works in Windows on your
  next trip, and one you join in Windows works in Monet when you're back.
- **A Bluetooth controller or headset:** pair it in Monet, then once in
  Windows. Monet picks up Windows' pairing by itself at the next start, and
  from then on it works in both.

## If something isn't right

Open **Terminal** and run `monet doctor`. It says what's wrong and what to do.

To ask for help, choose **Settings → About Monet → Save a report**. It puts
one file in Documents with what helps find the problem (Monet's records, the
PC's parts, and the errors of this start and the one before), and stays on the
PC until you send it to someone.

**"The Monet package on GitHub isn't public".** The installer can't download
Monet. Make the package public (GitHub → your profile → **Packages** →
**monet** → **Package settings** → **Change visibility** → **Public**), then
start the installer again.

**"Test this media" fails.** Windows can move GPT metadata after writing the
stick, which can cause Fedora's embedded ISO checksum to fail. Verify the
downloaded ISO against `SHA256SUMS`. If it matches, use the first menu entry.

**The start asks for a passphrase.** Monet's disk is encrypted, and this time
the PC's security chip couldn't vouch for the start: after a firmware update,
with Secure Boot turned off or on, or after the chip was cleared. Type your
recovery key, dashes and all. Monet then lets the chip learn the PC again,
so the next start doesn't ask.

**Something's wrong, and going back to the Monet from before didn't help.**
**Settings → Updates → Reset this PC** puts Monet back as it comes at the
next restart: its settings, the desktop's look and the changes made to the
system, for everyone. Files, games and apps stay, and so do accounts, Wi-Fi
and printers. It asks for an administrator's password first. Each person's
settings from before are kept in `~/.local/share/monet/before-reset`, and
the system's in `/var/lib/monet/before-reset`.

**Windows didn't install.** If you reserved space, open **Settings →
Play on Windows**. Review the error and retry or choose an ISO. If the
reserved area has changed, verify the disk layout before trying again.

If the setup files didn't fit, **Check space** reviews unallocated space
at the end of the drive. A legacy installation can use a larger setup area
only after you review the new layout. No existing partition is resized.
If the setup area is already fixed, choose a smaller Windows 11 ISO.

**Make a Windows installer stick.** In **Play on Windows**, expand
**Advanced options** in the beta and choose **Create USB image**.
Allow 28 GiB of working space with the current Windows download.
If Downloads is on another drive, keep 10 GiB free there for the image.
If creation stops, choose **Try again**. Monet checks the saved Windows
download and clears its abandoned working files. When the image is ready, choose
**Open USB writer** and check the destination model and capacity in Disks.
Restoring the image erases the selected drive. Use a blank stick of at least
16 GB. This opens standard Windows Setup when booted. It does not configure
Monet Bridge or provision a local account.

**Microsoft blocked the download.** In **Play on Windows**, choose
**Open Microsoft’s download page** and download the **Windows 11 Disk Image
(ISO) for x64 devices**. Monet shows the downloaded filename when it finds the
ISO. You can also use **Choose ISO…** to select it from any folder or connected
drive. Click **Set up Windows** to prepare Windows. Monet reads the ISO and
checks the setup and install images before creating or formatting Windows
partitions. When preparation finishes, choose **Restart and install**.

**The touchpad or network is missing in Windows.** New installs on the
ThinkPad P16s Gen 2 Intel (21HK and 21HL) include matching signed drivers
before the first sign-in. For an existing install, use the offline repair
bundle built by `tools/prepare-windows-repair.py` on a USB drive, then restart
Windows. Pair Bluetooth devices once in each OS and use **Back to Monet** so
Monet can read Windows' saved pairing after a full restart.

**A Steam game runs slowly on a laptop.** Plug in before pressing Play.
Use Automatic power and check **Settings → Games &
Controllers → Game boost**. On supported hybrid laptops, open Steam from
Monet and leave the game's launch options empty. Newly installed games
can use the dedicated GPU right away. Existing custom options are preserved.

After playing, open **Settings → Games & Controllers → Last game**.
The summary appears after a game has stayed in front for two seconds.
It shows whether Game boost used Performance mode. Choose **Show details**
when available to see voice priority and background limits.
The graphics card appears when Monet confirms activity for the game
process. If the line is absent, the check was inconclusive. In CS2, Game
boost can slow Steam downloads and shader work to leave more room for
the game. This keeps your chosen resolution and frame cap.
A heat warning means the CPU reported
slowing down to cool off during play. Some processors have no such counter.
Switching back to the same game keeps the summary. Starting a different
game replaces it, and signing out clears it.

**Steam on battery** lets new games use the dedicated GPU even if Steam
started before you plugged in. This can shorten battery life. If you turn
it off, start Steam while plugged in to get that default. Changes take
effect when Steam starts. A running game keeps its GPU until it closes.

**Windows downloads.** Double-click a downloaded `.exe` or `.msi` in Files.
Check the name and folder. If **View in Store** appears, look for a Linux
version there. A matching filename does not verify who made the download.
Choose **Run in Monet** only for files you trust. Proton can run many Windows
apps and gives them access to your files. Initial setup can take several
minutes. **More options…** opens the Windows program chooser.

**Fortnite and Easy Anti-Cheat.** Choose **Game setup** on a recognized
Epic installer, search Settings for **Fortnite** or open
**Games & Controllers → Easy Anti-Cheat**. For [Epic’s Linux beta](https://onlineservices.epicgames.com/news/eac-linux-v2-brings-fortnite-to-linux-in-beta),
choose **Install Epic**. If you already installed Epic from Settings,
**Add shortcut** puts it in Applications without another download. Monet
keeps your existing choice of app for Epic links. Select **Epic Games
Launcher** in Applications. Choose **Open** to sign in and install Fortnite
or **Fortnite setup** to return to the checks.
If Secure Boot is off, choose **Open Security**.

1. Keep a working disk recovery key outside the PC before changing firmware.
   [Changing Secure Boot affects the TPM’s automatic unlock](https://www.freedesktop.org/software/systemd/man/latest/systemd-cryptenroll.html).
   Search for the words **Disk recovery key** in Settings or Applications.
   On supported TPM installations, choose **Check key…** to verify your saved
   Monet key before restarting. Enter the eight groups only in the separate
   window and approve the system prompt. The check runs locally. If you made
   a typing mistake, **Try again** gives you a blank field.
   If you lost the original, **Add key…** opens a separate window.
   **Create key** asks for administrator approval. **Show key**
   displays an additional key. Write down all eight groups with their dashes,
   check them carefully and keep them offline. Existing keys still work.
   If you cannot confirm a recovery method, leave the firmware unchanged.
2. Confirm Monet’s kernel key is enrolled. If you see **Trust Monet…**,
   follow the enrollment instructions and return to Security before continuing.
3. Keep recovery keys for any other encrypted drives, including Windows,
   outside the PC too. Save your work. Under **Security → Secure Boot**, use
   the option your PC offers.
   - **Set up…** appears on supported ThinkPads that need the Microsoft
     third-party UEFI certificate. Review what the certificate trusts, choose
     **Allow certificate**, approve the system prompt and restart normally.
     At sign-in, choose **Open Security** in the notification for the
     next step. You can also return through **Settings → Security**.
   - **Enable…** lets you review and choose **Enable Secure Boot**. Approve
     the system prompt and restart normally. A firmware request can still be
     declined by the PC. Return to Security and check that it says **On**.
   - If only **Firmware settings…** is available and the certificate is
     missing, leave Secure Boot off. On [supported ThinkPads](https://download.lenovo.com/pccbbs/mobiles_pdf/Enable_Secure_Boot_for_Linux_Secured-core_PCs.pdf),
     go to **Security → Secure Boot**, enable only **Allow Microsoft 3rd
     Party UEFI CA** and press **F10** to save. Return to Monet’s Security
     page after restarting. Wait for the certificate check to pass before
     enabling Secure Boot. If the check still fails, leave Secure Boot off.

   Leave the TPM and enrolled keys intact. Enter the disk recovery key at
   startup if asked.
4. Once Secure Boot is on, return to **Games & Controllers → Easy Anti-Cheat → Check PC**.
   Review any startup changes. If you apply them, restart and check again.

See the [player guide](https://www.easy.ac/support/articles#linux-setup) for
hardware requirements. Steam games have separate requirements. Use **Open in
Steam** if a supported game needs the Proton EasyAntiCheat or BattlEye runtime.
Each publisher must [enable Proton support](https://partner.steamgames.com/doc/steamhardware/proton).

If hibernation or hardware controls stop working after setup, go to
**Protected game startup → Turn off…**, review the change, then restart.
This option appears when Monet can verify that it added all the startup
options and they are unchanged. It leaves Secure Boot alone. Protected games
that need these options will require setup again.

**Calls break up during downloads.** Monet gives voice apps priority over busy
background work. If Steam fills your connection, open **Settings → Games &
Controllers → Downloads** and lower the download speed in Steam.

**A game is missing.** Monet finds Steam, Epic, and Riot games. Add others in
`C:\ProgramData\Monet\custom-games.json` in Windows:

```json
[
  { "name": "Overwatch 2", "uri": "battlenet://Pro", "dir": "C:\\Program Files (x86)\\Overwatch" }
]
```

---

## Keeping Monet up to date

Monet keeps itself up to date. Once a day, in the background, it updates
your apps and gets the newest Monet ready; the new Monet starts the next
time you restart, never while you work. To update only when you ask, turn
off **Settings → Updates → Update automatically**.

To update right away, open **Settings → Updates** and choose **Check for
updates**. If there's something new, choose **Install** (it updates Monet
and your apps), then **Restart now**.

From a terminal, the same is:

```sh
monet update --check      # only look
monet update              # install, then restart
monet auto-updates off    # only when you ask (on turns it back)
```

### Testing a beta

A beta is the next Monet, out to try before it's released to everyone. It
isn't fully tested yet. To see betas, turn on **Settings → Updates → Show
beta versions**. When there's a beta newer than your Monet, Updates shows it
with a link to its release notes. Choose **Install beta**, then **Restart
now**, and Updates says which one you're on, like "Monet 0.9.8-7 beta 1".

A beta only ever installs when you choose Install beta: automatic updates
and Check for updates bring releases only. On a beta, the next beta comes
the same way, from its button. Once the release of that version (or a newer
one) is out, the daily update moves your PC to it by itself, and you're back
on releases. Turning Show beta versions off keeps the beta you have until
then. Betas are signed with the same key as every release, and checked the
same way.

From a terminal:

```sh
monet update --check --beta   # is there a beta?
monet update --beta           # install it, then restart
```

**First beta on Monet 0.9.8-6 or earlier**, which don't have the switch yet:
install it once with bootc, with the number from the beta's release page (here
beta 1 of 0.9.8-7):

```sh
sudo bootc switch --enforce-container-sigpolicy ghcr.io/jonathanwenell/monet:0.9.8-7-beta.1
```

If `sudo bootc status` shows `monet-amd` (AMD or Intel graphics, or an older
NVIDIA card), use `ghcr.io/jonathanwenell/monet-amd:0.9.8-7-beta.1` instead.
Restart when it's done. From then on, Settings → Updates has the switch.

To install a beta from a USB stick, use **Make-USB-Stick.exe** from that
beta’s own download page. A PC installed from
it stays on that beta in the same way. Monet Bridge in Windows keeps updating
from releases only.

### Updates fail with 403 at the former repository address

An older Monet installation can still follow `ghcr.io/happyhamster135/monet`
or `ghcr.io/happyhamster135/monet-amd`. Those registry addresses stopped
working after the account rename. A bearer-token `403 Forbidden` mentioning
one of them needs a one-time update-source repair; retrying the same address
will not fix it. The current public repositories are under `jonathanwenell`.

Monet 0.9.9 configured signature trust for the former addresses only. Carry
its **existing installed signing key** over to the new addresses before
switching. The signing key did not change. Download and extract the
[0.9.9-2 source ZIP](https://github.com/JonathanWenell/Monet/archive/refs/tags/v0.9.9-2.zip),
then open a terminal in the extracted `Monet-0.9.9-2` folder and run:

```sh
sudo python3 image/install-update-trust.py /etc/containers/keys/monet-update.pub
sudo bootc status
```

Only continue when the first command succeeds. If the current image is
`ghcr.io/happyhamster135/monet:latest`, use:

```sh
sudo bootc switch --enforce-container-sigpolicy ghcr.io/jonathanwenell/monet:latest
```

If the current image is `ghcr.io/happyhamster135/monet-amd:latest`, use:

```sh
sudo bootc switch --enforce-container-sigpolicy ghcr.io/jonathanwenell/monet-amd:latest
```

Keep the same variant. For an intentionally pinned version or a beta, preserve
its tag instead of changing it to `latest`. Save your work and restart only
after the switch succeeds. This stages a signed system update, retains the
previous deployment for rollback, and does not reinstall or erase personal
files. After restarting, normal updates follow the new address. If signature
verification fails, keep the error and do not disable verification.

Older installed updaters cannot obtain this repair through an address that
already returns 403. The one-time steps above work with the published 0.9.9-2
source. The refreshed 0.9.9-2 build also recognizes the former address during
regular update checks and preserves the image variant, selected tag and
signature verification when switching to the new address. An older installation
still needs the one-time repair above to obtain that build.

### First signed update from 0.9.7

Monet 0.9.8 Setup and the Fedora fallback configure signature verification for
Monet's update repositories. On an existing 0.9.7 installation, add Monet's
release key before the first update if you want that download verified too.

Download the 0.9.8 source archive from the Monet GitHub release and extract it.
From its top-level directory, run these commands:

```sh
sudo python3 image/install-update-trust.py image/monet-update.pub
sudo bootc status
```

Use the same repository shown in the current image. For an image named
`ghcr.io/jonathanwenell/monet`, run:

```sh
sudo bootc switch --enforce-container-sigpolicy ghcr.io/jonathanwenell/monet:latest
```

If your current image uses `ghcr.io/jonathanwenell/monet-amd`, use
`ghcr.io/jonathanwenell/monet-amd:latest` instead. Restart after the switch
succeeds. The previous deployment remains available in the boot menu.

### Going back after an update

A new Monet that doesn't start properly goes back by itself: if it hasn't
brought up the sign-in screen within five minutes, the PC restarts into the
Monet from before, and Settings → Updates says so. The daily update then
waits for the next one. If a new version misbehaves in some other way,
choose **Settings → Updates → Go back**, choose the previous one in the start
menu that appears while the PC starts, or run `sudo bootc rollback` and
restart.

The first time you start a version with a new look, Monet freshens your
desktop (the painting, the colors, the glass) and keeps your panels. Your
files and apps aren't touched.

**Settings → Recovery** links to Backups
and Updates and lists recent changes Monet recorded to this account's desktop
settings and application shortcuts. Choose **Review changes**, then **Undo these
changes** to restore matching entries. Later personal edits are kept; failures
and unreadable history remain visible. Save your work and sign out when ready
if restored settings have not appeared in running apps. Recovery never signs
you out automatically. This does not restore documents, reinstall Monet or undo
arbitrary unrecorded changes. A recent journal must exist, and this page requires
a working desktop.

Monet Bridge, Monet's part in Windows, updates itself on the way back to
Monet, at most once a day: when a newer Monet is out, it installs that
Monet's Bridge, then restarts into Monet as usual. A Bridge from before 0.9.2
needs it once by hand: in Windows, open the release's
**Monet-X-Windows.zip** and double-click **Install Monet**.

### If Play goes back to Monet

Monet writes down every trip to Windows in `/var/lib/monet/switch.log`, and
`monet doctor` lists the PC's Windows boot entries. If a trip comes back
without reaching Windows, Monet says why at the next sign-in and tries
another way the next time.

---

## Keep your current Windows and your files instead

No full reset needed. In the updated Monet Setup, select the Windows drive and
choose **Keep existing data and add Monet** (older Setup calls this **Monet next
to my Windows**):
Windows and your files stay, and Monet makes room for itself by shrinking
Windows' drive (it keeps what it uses and half its free space, at least
30 GB). Leave **Bring my files** ticked and your Desktop, Documents,
Pictures, Music, Videos and Downloads are copied into Monet too, into the
same folders (in your language). They stay in Windows as well.

With Fedora's installer instead, choose **Install Monet next to my Windows**
on the stick's start menu, then **Free up space** to shrink Windows, or use
free space you made in Windows' **Disk Management**. It doesn't bring your
files: open them from Windows' drive in Files.

Either way, fully shut down Windows. Hold **Shift** while choosing **Shut down**
to skip Fast Startup. If BitLocker is on, use existing unallocated space or a
separate drive to keep the encrypted partition intact. To let Setup shrink it,
first turn BitLocker off from Windows. Both clean install choices erase the target drive. Windows checks its drive the next time it starts after a shrink.

The first time Windows starts from Monet, click **Yes** once to finish.

## Already using Bazzite?

Download **Monet-0.9.9-2-Linux.tar.gz** and run `./monet-0.9.9-2-linux/install.sh`,
or switch the whole system: `sudo bootc switch ghcr.io/jonathanwenell/monet:latest`
with an NVIDIA GTX 16 or RTX 20 series card or newer, or `monet-amd:latest` with
AMD or Intel graphics or an older NVIDIA card.

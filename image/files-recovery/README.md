# Native Files recovery metadata

The default desktop toolbar keeps navigation, the folder path and Search
together. The Files toolbar includes Go to (Ctrl+J), Folders, Filter,
Add to Places, Create Folder, Disk Usage and view controls. Go to searches
places, connected drives and parents of the current folder. Add to Places saves
the current local folder even when an item inside it is selected. It
respects existing names, reveals a hidden place on request and avoids
duplicate entries. Filter narrows the current folder by name.

Choose **Layout → Windows Explorer** in the Files toolbar or the window
menu. Tabs sit above the address bar. Quick access uses the full height
of the navigation pane. Press F7 or use the folder tree button on the
command bar to switch between Quick access and the tree. The pane fits
the window automatically. Press Ctrl+F to search the current folder and
its subfolders by filename, then Enter to run the search. Escape clears
the box and the magnifier opens the full search controls. Alt+Left goes
back. The command bar switches to icons in narrow windows.

With the default global view preferences, Explorer starts in Details with
folders first and Name, Modified, Type and Size columns. With automatic
widths, the least important columns fold away as space runs out and
return when the window grows. Files keeps manual widths, custom columns
and Explorer view preferences. Per-folder preferences and the This PC drive view
still apply. Choose **Layout → Monet** to return to the original toolbar
and panels. The layout choice persists in the user's `dolphinrc`.

Right-click a local folder to choose Set as download path or Scan this folder.
The status bar and This PC use the same decimal units as Settings. On OSTree
the system drive opens at / and free space is measured on writable /var.
Before a local Trash or Delete operation, the account helper checks for
running programs. The original KIO job handles confirmation and Trash undo.

This PC groups Home and the standard personal folders under Folders,
visible local bookmarks under Pinned and mounted storage under Devices
and drives. Editing Places updates Pinned without opening the targets.
Hold Up in Explorer or click the arrow beside Up in Monet to list parent
folders, including those hidden by a shortened breadcrumb. With This PC as the start page, Up from Home or
the root of a displayed drive returns to This PC and stops there. The
menu uses each drive's displayed name. The watcher publishes those names
in a private session file when it refreshes the shortcuts. Navigation
never needs to scan the shortcuts or query a disconnected drive. Without
the file, Home and the system drive still lead back to This PC.
A custom start location keeps the usual Home action and parent navigation.

When browsing locally, pressing Enter in the location bar decodes an
explicit `file:///` link once. Plain paths keep literal percent signs.
Remote locations, queries and fragments retain the native behavior.

Generated shortcuts carry a group marker. Files reads only a short header
of each local entry at listing time and leaves extra files visible under
Other. This grouping applies only to This PC, which has its own icon view.
A saved view choice survives reopening.

Space previews the selected or current local item in the file view.
Selection Mode stays available in the menu. Its former window shortcut
would intercept Space before the view could handle it. Inline rename and
the location field keep ordinary spaces. Tools offers Quick preview and
Transfers. The preview launches through KIO so
Wayland activation is preserved. A process-level filter adds **Keep both** to
KIO's existing conflict dialog, retaining its previews, sizes, dates and native
unused-name/copy checks. Resume-only dialogs remain unchanged.

The roles updater limits speculative work to two pages before/after the view
and yields at a 32 ms budget. Visible items keep their existing priority. This
reduces background thumbnail/metadata work and long event-loop stalls without
turning off normal previews or changing saved view state.

Native thumbnail jobs share the existing delayed loading indicator and Stop
control. Stop or Escape pauses new preview work for that listing, retains
completed thumbnails and leaves the saved preview setting unchanged. Refresh,
navigation or an explicit preview toggle resumes work. The action follows the
active tab; cancelling only previews does not mark its completed listing as
cancelled. State uses QObject properties without adding class data members,
and the original exported no-argument cancellation helper remains available.

In a disposable matching build/test runtime, verify the pair with
`python3 image/files-recovery/bundle.py verify OUTPUT/runtime.json`, then run
`python3 tests/fixtures/files-thumbnail-native.py OUTPUT ARTIFACTS` from Monet's
repository. The fixture supplies its own home, cache, bus, Xvfb display and 2,000
synthetic photo paths. It verifies real native previews, responsiveness,
Stop/Escape, refresh, tab state, saved preview choice and graceful teardown.
Set `QT_SCALE_FACTOR=1.25`, `1.5` or `2` for the fractional-scale checks.

`tests/` builds native Qt/KIO checks for Keep both and Space-versus-text-input.
The image build runs these after compiling Dolphin. The package preserves
these test sources along with the experience adapter in its source archive.

Free-space lookup never discovers a filesystem root on the GUI thread. Exact
URLs share observers; native KIO workers resolve local and remote filesystem
capacity asynchronously. This also avoids Solid associating `/var/home` with
the read-only Atomic overlay. Different folders on one filesystem may use
separate jobs, bounded by active/recent views; this avoids synchronous mount
queries while navigating sleeping or disconnected drives. Old job results and
queued notifications from the previously selected location are discarded.

The image's Dolphin exposes a read-only `monetFilesState` method on its existing
`org.kde.dolphin.MainWindow` interface. It captures local folders, active tab/split side,
selected and current paths, expanded directories, scroll offsets/limits, splitter sizes
and custom tab labels. It does not read file contents or enumerate all directory items.
`monetFilesWindows` maps up to 16 main windows in one process to their exact KWin UUIDs
through the existing Wayland surface identity plugin. The helper discovers surviving
D-Bus objects when the first window has closed. Missing/ambiguous identity refuses the
multiwindow capture; the ordinary single-window path does not require the plugin.
Loaded local URLs may differ by a trailing slash; they still identify the same directory.
Loading, remote, ambiguous and oversized states are refused. The existing private native
session remains the restoration path; normal Dolphin session files are untouched.

Build with `sh build.sh OUTPUT` in the final image runtime. The build prepares the matching
distribution source RPM before patching, preserving downstream fixes. Development packages
must leave the captured runtime unchanged. The executable and private library form a pair;
runtime package identities, original hashes, shared-library exports and linked features are
checked before sealing/installing. The executable may directly link the already captured
transitive Wayland client runtime for surface IDs; no other linked-feature changes are accepted.
Corresponding source, build inputs and the source RPM are preserved in `source.tar.xz`.
Install with `python3 bundle.py install OUTPUT` only into
the matching runtime. A mismatch fails the image build.

The image builds and installs this pair against its assembled runtime. Monet validates the
metadata again before writing its private native session and verifies restored view state
before completing a launch. Missing selected/current items and expanded folders are skipped;
scroll offsets clamp to the live range. Matching existing windows retain their newer choices.
Older Dolphin builds retain folder-only accessibility capture when this method is absent;
a native refusal never silently downgrades to that fallback.

Live VM checks cover inactive tabs, unequal split widths, Unicode custom labels, selections,
expanded folders, dangling symlinks, bottom-of-folder scrolling, separate window placement,
missing items/folders, three windows in one process, first-object closure, disabled identity
and repeated recovery. The guest's different system runtime is refused;
the paired build runs in a matching container on the VM's Wayland display. Remote/search
locations, navigation history and broader display/RTL
coverage remain outside this adapter. See docs/RESTORATION.md and docs/TESTING.md in Monet's
source tree for the contract and verification record.

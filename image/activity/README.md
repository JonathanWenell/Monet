# Shared desktop activity

The `org.monet.activity` QML extension shares one native observer across widget
views in each Plasma process. It observes the screen locker, login1 suspend
signals and KWin's per-output DPMS protocol. It never requests locking, sleep or
a display power change. Unsupported display state stays usable rather than
guessing that the screen is off.

On resume, login1 can signal wake before the locker signals that the screen
is locked. A confirmed lock keeps widgets paused. Otherwise the observer
discards the pre-sleep unlock and shares one asynchronous `GetActive` request
across views if the locker is present. A newer signal, owner change or sleep
cycle invalidates the reply. A missing locker or a failed request (two-second
timeout) allows ordinary widgets to run with `lockKnown` false. Views that
require a confirmed unlock stay unavailable. KDE handles authentication.

`NotchAccess` supplies per-window obstruction geometry to Monet's own frames.
It authenticates the native Wayland surface through the existing KWin resolver
and local geometry bridge; neither process IDs alone nor QWindow positions are
used to guess the window. It clears stale geometry on disconnect/fullscreen and
reconnects visible surfaces without polling once connected. Frames move their
controls and title within the existing header, without reserving screen space.

Power consumers share UPower snapshots and property-change subscriptions.
No timer polls hardware. Subscriptions stop when no active view needs them.
The first active consumer after wake triggers a fresh snapshot. Generations
and unique bus owners reject stale replies. Hidden widgets keep the previous
complete battery list and mark it as inactive. Widget timers, sensors and
nonessential reads pause while user writes and active file jobs continue.

The image captures Qt, KWayland and transitive runtime package identities before
adding build headers, then verifies them before building and installing. It
rejects missing dependencies, unresolved symbols, build-directory RPATHs and
damaged bundles. The module, QML metadata, corresponding source and license ship
together. The build does not replace upstream binaries or restart Plasma.

With matching development packages, extract
`/usr/share/doc/monet-activity/source.tar.xz` and run:

```sh
cmake -S monet-activity -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_SKIP_RPATH=ON
cmake --build build --parallel 2
ctest --test-dir build --output-on-failure
```

Tests run on private D-Bus and Wayland servers, including multiple QML engines,
per-display modes, lock races, suspend/resume, cached reads and service/compositor
replacement. `MONET_ACTIVITY_TESTING=1` additionally builds a fixture executable
for rendered widget tests in the disposable test image. That executable and its
test-only controls are not installed in the OS image. Isolated checks do not
replace real laptop lock/display testing or CPU/wakeup comparisons.

#!/bin/sh
# Keep the bounded process change queue private to Task Manager.
set -eu
out="$1"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$out"
python3 "$here/bundle.py" capture "$out/runtime.json"
version="$(rpm -q --qf '%{VERSION}' plasma-systemmonitor)"
release="$(rpm -q --qf '%{NAME}-%{VERSION}-%{RELEASE}' plasma-systemmonitor)"
core_version="$(rpm -q --qf '%{VERSION}' libksysguard.x86_64)"
core_release="$(rpm -q --qf '%{NAME}-%{VERSION}-%{RELEASE}' libksysguard.x86_64)"
dnf5 -y install --setopt=install_weak_deps=False cmake gcc-c++ make tar xz python3 rpm-build dnf5-plugins \
    extra-cmake-modules qt6-qtbase-devel qt6-qtdeclarative-devel kf6-kconfig-devel kf6-kcoreaddons-devel \
    kf6-kcrash-devel kf6-kdbusaddons-devel kf6-kglobalaccel-devel kf6-ki18n-devel kf6-kiconthemes-devel \
    kf6-kio-devel kf6-knewstuff-devel kf6-kservice-devel kf6-kwindowsystem-devel kf6-kpackage-devel \
    kf6-kitemmodels-devel kf6-kirigami-devel kf6-kirigami-addons-devel libksysguard-devel \
    python3-koji patch kf6-kauth-devel kf6-solid-devel zlib-devel libdrm-devel libnl3-devel lm_sensors-devel systemd-devel
python3 "$here/bundle.py" verify "$out/runtime.json"
work="$(mktemp -d "${TMPDIR:-/tmp}/monet-task-manager.XXXXXX")"
helper="$here/download-source-rpm.py"
[ -f "$helper" ] || helper="$here/../download-source-rpm.py"
python3 "$helper" plasma-systemmonitor "$work"
python3 "$helper" libksysguard.x86_64 "$work"
rpm -i --define "_topdir $work/core" "$work/$core_release.src.rpm"
rpmbuild --nodeps -bp --define "_topdir $work/core" "$work/core/SPECS/libksysguard.spec"
core="$work/core/BUILD/libksysguard-$core_version-build/libksysguard-$core_version"
patch --batch --forward --fuzz=0 -p1 -d "$core" < "$here/process-updates.patch"
cp "$here/monet-subscriptions.h" "$core/processcore/"
cmake -S "$core" -B "$work/core-build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    -DCMAKE_SKIP_RPATH=ON -DBUILD_TESTING=OFF
cmake --build "$work/core-build" --target processcore --parallel "${MONET_BUILD_JOBS:-1}"
g++ -std=c++20 -O2 "$here/process-updates-test.cpp" -o "$work/check-process-updates" \
    -I"$core/processcore" -I"$work/core-build/processcore" -I/usr/include/ksysguard \
    $(pkg-config --cflags --libs Qt6Core Qt6Qml) -L"$work/core-build/bin" -lprocesscore
LD_LIBRARY_PATH="$work/core-build/bin" timeout 30 "$work/check-process-updates"
LD_LIBRARY_PATH="$work/core-build/bin" timeout 30 "$work/check-process-updates" --tree
install -m 644 "$work/core-build/bin/libprocesscore.so" "$out/libmonet-processcore.so"
rpm -i --define "_topdir $work/rpm" "$work/$release.src.rpm"
rpmbuild --nodeps -bp --define "_topdir $work/rpm" "$work/rpm/SPECS/plasma-systemmonitor.spec"
source="$work/rpm/BUILD/plasma-systemmonitor-$version-build/plasma-systemmonitor-$version"
python3 "$here/patch.py" "$source" "$out/runtime.json"
cmake -S "$source" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    -DCMAKE_SKIP_RPATH=OFF -DCMAKE_BUILD_WITH_INSTALL_RPATH=ON -DCMAKE_INSTALL_RPATH='$ORIGIN' -DBUILD_TESTING=OFF
cmake --build "$work/build" --target plasma-systemmonitor --parallel "${MONET_BUILD_JOBS:-1}"
install -m 755 "$work/build/bin/plasma-systemmonitor" "$out/plasma-systemmonitor"
page="$(find "$work/build" -name libPlasmaSystemMonitorPage.so -type f)"
test -f "$page"
install -m 755 "$page" "$out/libPlasmaSystemMonitorPage.so"
cp -r "$here" "$work/monet-task-manager"
cp "$helper" "$work/monet-task-manager/download-source-rpm.py"
tar -cJf "$out/source.tar.xz" -C "$work" "$release.src.rpm" "$core_release.src.rpm" monet-task-manager
cp "$here/bundle.py" "$here/README.md" "$out/"
python3 "$here/bundle.py" seal "$out"

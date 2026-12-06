#!/bin/sh
# Rebuild only the native library containing the file-picker delegate.
set -eu
out="$1"
here="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$out"
python3 "$here/bundle.py" capture "$out/runtime.json"
dnf5 -y install --setopt=install_weak_deps=False \
    cmake gcc-c++ make curl tar xz python3 binutils rpm-build dnf5-plugins \
    extra-cmake-modules redhat-rpm-config annobin-plugin-gcc \
    qt6-qtbase-devel qt6-qtbase-private-devel qt6-qtdeclarative-devel qt6-qttools-devel dbus-daemon \
    kf6-kio-devel kf6-kiconthemes-devel kf6-kdbusaddons-devel kf6-karchive-devel \
    kf6-kded-devel kf6-kdoctools-devel kf6-knotifications-devel kf6-kwallet-devel \
    kf6-kcrash-devel libacl-devel libmount-devel libattr-devel libxslt-devel
python3 "$here/bundle.py" verify "$out/runtime.json"
work="$(mktemp -d "${TMPDIR:-/tmp}/monet-file-dialogs.XXXXXX")"
helper="$here/download-source-rpm.py"
[ -f "$helper" ] || helper="$here/../download-source-rpm.py"
python3 "$helper" kf6-kio-core "$work"
srpm="$(rpm -q --qf '%{SOURCERPM}' kf6-kio-core)"
rpm -i --define "_topdir $work/rpm" "$work/$srpm"
rpmbuild --nodeps -bp --define "_topdir $work/rpm" "$work/rpm/SPECS/kf6-kio.spec"
source="$(python3 -c 'from pathlib import Path; import sys; paths=list(Path(sys.argv[1]).rglob("src/widgets/kfileitemdelegate.cpp")); assert len(paths)==1; print(paths[0].parents[2])' "$work/rpm/BUILD")"
python3 "$here/patch.py" "$source"
flags="$(rpm -q --qf '%{OPTFLAGS}' kf6-kio-widgets)"
cmake -S "$source" -B "$work/build" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr \
    -DCMAKE_SKIP_RPATH=ON -DBUILD_TESTING=OFF -DBUILD_QCH=OFF \
    "-DCMAKE_C_FLAGS=$flags" "-DCMAKE_CXX_FLAGS=$flags" \
    -DCMAKE_C_FLAGS_RELEASE=-DNDEBUG -DCMAKE_CXX_FLAGS_RELEASE=-DNDEBUG \
    "-DCMAKE_SHARED_LINKER_FLAGS=$(rpm --eval '%{build_ldflags}')"
cmake --build "$work/build" --target KF6KIOWidgets --parallel "$(nproc)"
name="$(python3 -c 'import json,sys; from pathlib import Path; print(Path(json.load(open(sys.argv[1]))["path"]).name)' "$out/runtime.json")"
install -m 755 "$work/build/bin/$name" "$out/$name"
strip --strip-debug "$out/$name"
cmake -S "$here/tests" -B "$work/tests" -DCMAKE_BUILD_TYPE=Release
cmake --build "$work/tests" --parallel 2
mkdir -p "$work/test-home" "$work/test-config/Kvantum" "$work/test-data" "$work/test-cache" "$work/test-runtime" "$work/test-lib"
chmod 700 "$work/test-runtime"
theme="$here/tests/Monet"
[ -d "$theme" ] || theme="$here/../../linux/share/Kvantum/Monet"
cp -r "$theme" "$work/test-config/Kvantum/Monet"
printf '[General]\ntheme=Monet\n' > "$work/test-config/Kvantum/kvantum.kvconfig"
ln -s "$out/$name" "$work/test-lib/libKF6KIOWidgets.so.6"
dbus-run-session -- env HOME="$work/test-home" XDG_CONFIG_HOME="$work/test-config" \
    XDG_DATA_HOME="$work/test-data" XDG_CACHE_HOME="$work/test-cache" XDG_RUNTIME_DIR="$work/test-runtime" \
    DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent QT_QPA_PLATFORM=offscreen QT_STYLE_OVERRIDE=kvantum \
    LD_LIBRARY_PATH="$work/test-lib" "$work/tests/file-dialog-test"
mkdir "$work/monet-build"
cp "$here/build.sh" "$here/bundle.py" "$here/patch.py" "$here/README.md" "$helper" "$work/monet-build/"
cp -r "$here/tests" "$work/monet-build/tests"
tar -cJf "$out/source.tar.xz" -C "$work" rpm "$srpm" monet-build
cp "$here/bundle.py" "$here/README.md" "$out/"
python3 "$here/bundle.py" seal "$out"

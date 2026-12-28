"""Prepare the stock IBus registry with the engines installed in this image."""
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET


def build(components, *, image=False):
    with tempfile.TemporaryDirectory(prefix="monet-ibus-") as home:
        # Never include the builder's dictionaries, engine preferences or bus.
        registry = Path(home) / "registry"
        env = dict(HOME=home, XDG_RUNTIME_DIR=home, PATH="/usr/bin:/bin",
                   LANG="C.UTF-8", XDG_CURRENT_DESKTOP="KDE",
                   GSETTINGS_BACKEND="memory", IBUS_COMPONENT_PATH=str(components))

        def ibus(command):
            return subprocess.run(["/usr/bin/ibus", command, "--file=" + str(registry)],
                                  env=env, capture_output=True, check=True, timeout=60).stdout

        ibus("write-cache")
        # Some generators print warnings even on success. Check the registry
        # itself, including every installed component with generated engines.
        xml = ibus("read-cache")
        root = ET.fromstring(xml)
        if os.fsencode(home) in xml:
            raise ValueError("IBus included paths from the build account")
        actual = {c.findtext("name"): c for c in root.findall("components/component")}
        for path in components.glob("*.xml"):
            source = ET.parse(path)
            name = source.findtext("name")
            item = actual.get(name)
            if item is None or (source.find("engines") is not None
                                and item.find("engines/engine") is None):
                raise ValueError(f"Incomplete input component: {name}")
        if root.find(".//engine[name='monet-snippets']") is None:
            raise ValueError("Missing Monet input engine")
        if image and any(p.get("mtime") != "0" for p in root.iter("path")):
            raise ValueError("IBus registry contains build-time timestamps")
        data = registry.read_bytes()
        return data, hashlib.sha256(data).hexdigest().encode() + b"\n"


def prepare_image(share):
    components = share / "ibus/component"
    # Only in the image build. Match the timestamps after Atomic deployment,
    # including directories monitored by IBus for new input methods.
    for path in (components, *components.glob("*.xml"), share / "ibus-m17n/default.xml",
                 share / "ibus-libpinyin/default.xml", share / "ibus-anthy/engine/default.xml",
                 share / "m17n", share / "ibus-typing-booster/data"):
        if path.exists():
            os.utime(path, ns=(0, 0), follow_symlinks=False)
            if path.is_dir():
                for directory in path.rglob("*"):
                    if directory.is_dir():
                        os.utime(directory, ns=(0, 0), follow_symlinks=False)
    data, digest = build(components, image=True)
    output = share / "monet/ibus"
    output.mkdir(exist_ok=True)
    (output / "registry").write_bytes(data)
    (output / "registry.sha256").write_bytes(digest)


if __name__ == "__main__":
    if sys.argv[1:] != ["--image"]:
        sys.exit("Only run this inside the Monet image build with --image")
    prepare_image(Path("/usr/share"))

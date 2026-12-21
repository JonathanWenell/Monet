#!/usr/bin/env python3
"""Refresh the offline Windows 11 media pins from a verified Microsoft products.cab.

Pass the SHA-256 from Microsoft's trusted update metadata independently of
the CAB download. No installation media or credentials ship with Monet.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import xml.etree.ElementTree as ET


def catalog(cab, checksum):
    if hashlib.sha256(cab.read_bytes()).hexdigest() != checksum.lower():
        raise ValueError("Microsoft catalog checksum mismatch")
    xml = subprocess.check_output(["cabextract", "-p", "-F", "products.xml", cab])
    media = {}
    prefix = None
    for item in ET.fromstring(xml).iter("File"):
        if item.findtext("Architecture") != "x64":
            continue
        name = item.findtext("FileName", "")
        if "_CLIENTCONSUMER_RET_x64FRE_" not in name:
            continue
        language = item.findtext("LanguageCode").lower()
        release, _, suffix = name.rpartition("_")
        url = item.findtext("FilePath")
        size = int(item.findtext("Size"))
        digest = item.findtext("Sha256").lower()
        match = re.fullmatch(r"https?://dl\.delivery\.mp\.microsoft\.com/filestreamingservice/files/([0-9a-f-]{36})/"
                             + re.escape(name), url)
        if (not match or not re.fullmatch(r"[a-z]{2}(?:-[a-z]{2,4}){1,2}", language)
                or suffix != language + ".esd" or not re.fullmatch("[0-9a-f]{64}", digest)
                or not (4 << 30) <= size <= (10 << 30) or prefix not in (None, release)):
            raise ValueError(f"Unexpected Microsoft consumer media for {language}")
        prefix = release
        record = {"id": match[1], "size": size, "sha256": digest}
        if media.setdefault(language, record) != record:
            raise ValueError(f"Conflicting catalog entries for {language}")
    if not {"en-us", "sv-se"} <= media.keys():
        raise ValueError("Incomplete Windows catalog")
    return {"catalogSha256": checksum.lower(), "release": prefix, "languages": dict(sorted(media.items()))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cab", type=Path)
    parser.add_argument("sha256")
    args = parser.parse_args()
    print(json.dumps(catalog(args.cab, args.sha256), indent=2))

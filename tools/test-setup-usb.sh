#!/bin/bash
# Test the default Windows maker output. Never open a physical drive or mount
# the candidate as root. Each run gets a new file, VM and firmware variables.
set -euo pipefail
if (( $# != 3 )); then
    echo "Usage: $0 SETUP.iso EVIDENCE SETUP_USB_WRITER" >&2
    exit 2
fi
iso=$1
out=$2
writer=$3
tools=$(cd "$(dirname "$0")" && pwd)
scratch=$(mktemp -d /var/tmp/monet-usb-test.XXXXXXXX)
# xorriso preserves the ISO's read-only directory permissions.
trap 'find "$scratch" -type d -exec chmod u+w {} +; rm -rf -- "$scratch"' EXIT
mkdir -p "$out" "$scratch/EFI" "$scratch/images"

# Read the ISO through an independent filesystem implementation. Include the
# live system in the comparison so a successful splash alone cannot qualify it.
xorriso -osirrox on -indev "$iso" \
    -extract /EFI/BOOT "$scratch/EFI/BOOT" \
    -extract /images/pxeboot "$scratch/images/pxeboot" \
    -extract /LiveOS "$scratch/LiveOS"

check_stick() {
    local capacity=$1 secure=$2 file
    local run="$out/$capacity" disk="$scratch/$capacity.img"
    local flags=(--boot-only)
    if [[ $secure == disabled ]]; then flags+=(--plain-uefi); fi
    mkdir "$run"
    "$writer" "$iso" "$disk" "$capacity"
    sfdisk --verify "$disk"
    sfdisk --json "$disk" > "$run/layout.json"
    python3 - "$run/layout.json" <<'PY'
import json, sys
with open(sys.argv[1]) as stream:
    table = json.load(stream)["partitiontable"]
part, = table["partitions"]
if (table["label"] != "gpt" or table["sectorsize"] != 512 or part["start"] != 2048
        or part["type"].upper() != "EBD0A0A2-B9E5-4433-87C0-68B6B72699C7"):
    sys.exit("Expected a writable data partition starting at 1 MiB")
PY
    for file in EFI/BOOT/{BOOTX64.EFI,grubx64.efi,mmx64.efi,grub.cfg} \
                images/pxeboot/{vmlinuz,initrd.img} LiveOS/squashfs.img; do
        mtype -i "$disk@@1048576" "::/$file" | cmp "$scratch/$file" -
    done
    python3 "$tools/vm-test.py" "$disk" "$run/screens" "${flags[@]}" \
        --disk-reserve-gib "${MONET_VM_RESERVE_GIB:-8}"
    grep -aE 'MONET_VM_BOOT .*root=live:LABEL=MONETLIVE([[:space:]]|$)' "$run/vm-work/serial.log"
    if [[ $secure == enabled ]]; then
        grep -aE '^SecureBoot enabled[[:space:]]*$' "$run/vm-work/serial.log"
    elif grep -aE "^This system doesn't support Secure Boot[[:space:]]*$" "$run/vm-work/serial.log"; then
        # Some plain OVMF builds lack Secure Boot support altogether.
        secure=unavailable
    else
        grep -aE '^SecureBoot disabled[[:space:]]*$' "$run/vm-work/serial.log"
    fi
    echo "Monet Setup reached Hello from a $capacity byte stick (Secure Boot $secure)"
    rm -- "$disk"
}

# Cover all four cluster sizes, the smallest supported stick, and a capacity
# that doesn't end on a 4 KiB boundary. A failed boot is never retried.
check_stick 2000000000 disabled
check_stick 16000000000 enabled
check_stick 32000000000 disabled
check_stick 64000000512 enabled

#!/usr/bin/env bash
# Opt-in maintenance for this development checkout, never installed in an OS image.
set -euo pipefail
if (( EUID == 0 )); then echo 'Run as the development account, without sudo.' >&2; exit 1; fi
repo="$(cd "$(dirname "$0")/.." && pwd -P)"
[[ -f "$repo/crates/monet/Cargo.toml" && -f "$repo/VERSION" && "$repo" != *$'\n'* ]]
units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
name=monet-build-cleanup
mkdir -p "$units"
# Install a copy so switching branches cannot replace the scheduled program.
install -Dm755 "$repo/tools/clean-local-builds.py" "$HOME/.local/lib/monet/clean-local-builds.py"
cat > "$units/$name.service" <<EOF
[Unit]
Description=Clean old local Monet build files and untagged build images
ConditionPathExists=${repo//%/%%}/VERSION

[Service]
Type=oneshot
WorkingDirectory=${repo//%/%%}
ExecStart=/usr/bin/python3 -I %h/.local/lib/monet/clean-local-builds.py --apply
Nice=19
CPUWeight=idle
IOSchedulingClass=idle
EOF
cat > "$units/$name.timer" <<'EOF'
[Unit]
Description=Check old Monet development builds each day

[Timer]
OnCalendar=daily
RandomizedDelaySec=30min
Persistent=true

[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now "$name.timer"

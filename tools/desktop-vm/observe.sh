#!/bin/bash
# Injected into a throwaway QEMU disk only. No listener or serial shell.
set -u
export LC_ALL=C
[[ $(systemd-detect-virt --vm) =~ ^(kvm|qemu)$ ]] || exit 1
[[ $(cat /sys/class/dmi/id/product_name) == MonetDesktopLab ]] || exit 1

security() {
    [[ $(getenforce) == Enforcing &&
       $(cat /sys/kernel/security/lockdown) == *'[integrity]'* &&
       $(mokutil --sb-state) == 'SecureBoot enabled' ]]
}

session_bus() {
    # Query the existing session as the unprivileged lab user. Starting
    # two PAM sessions per poll adds load during login and resume.
    setpriv --reuid=lab --regid=lab --clear-groups --no-new-privs \
        env XDG_RUNTIME_DIR=/run/user/1000 \
        DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus \
        busctl --user --timeout=3 --auto-start=no call "$@"
}

echo "MONET security $(getenforce) $(cat /sys/kernel/security/lockdown) $(cat /sys/power/state) $(mokutil --sb-state)"
echo "MONET sleep $(cat /sys/power/mem_sleep)"
security || exit 1
echo MONET verified
attempted=0
reported=0
while true; do
    if (( !reported )) && systemctl is-active --quiet plasmalogin; then
        echo MONET greeter
        reported=1
        unit=monet-login-brightness.service
        echo "MONET brightness $(systemctl show "$unit" -p Result -p ConditionResult -p ExecMainStatus | xargs)"
        if cmp -s /usr/share/monet/greeter/powerdevilrc /var/lib/plasmalogin/.config/powerdevilrc; then
            echo "MONET greeter power defaults $(stat -c '%U %G %a' /var/lib/plasmalogin/.config/powerdevilrc)"
        fi
    fi
    if pgrep -u 1000 -x plasmashell >/dev/null && pgrep -u 1000 -x kwin_wayland >/dev/null; then
        session=$(loginctl show-user 1000 -p Display --value)
        if [[ -n "$session" ]]; then
            locked=$(loginctl show-session "$session" -p LockedHint --value)
            active=$(session_bus org.freedesktop.ScreenSaver /ScreenSaver org.freedesktop.ScreenSaver GetActive)
            if session_bus org.kde.plasmashell /PlasmaShell org.freedesktop.DBus.Peer Ping; then
                echo "MONET desktop $session locked=$locked screensaver=$active"
                if [[ $locked == yes && "$active" == 'b true' ]] && security; then
                    if (( !attempted )); then
                        attempted=1
                        echo MONET suspending
                        systemctl suspend || exit 1
                    else
                        echo MONET locked
                    fi
                fi
            fi
        fi
    fi
    sleep 1
done

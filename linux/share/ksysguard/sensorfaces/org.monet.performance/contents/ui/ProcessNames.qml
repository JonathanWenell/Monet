pragma Singleton
import QtQuick

// Display names only. The original executable stays available in every
// renamed row, and KDE keeps its process model, PID and signal targets.
QtObject {
    function label(executable) {
        switch (String(executable).toLowerCase()) {
        case "kfind": return i18nd("monet", "File Search")
        case "krdc": return i18nd("monet", "Remote Desktop")
        case "krfb": return i18nd("monet", "Screen Sharing")
        case "kjournaldbrowse":
        case "kjournaldbrowser": return i18nd("monet", "System Logs")
        case "soffice.bin":
        case "soffice": return "LibreOffice"
        case "dolphin": return i18nd("monet", "Files")
        case "konsole": return i18nd("monet", "Terminal")
        case "systemsettings": return i18nd("monet", "Settings")
        case "plasma-systemmo": // Linux task names can stop after 15 bytes.
        case "plasma-systemmonitor": return i18nd("monet", "Task Manager")
        case "plasmashell": return i18nd("monet", "Desktop")
        case "kwin_x11":
        case "kwin_wayland": return i18nd("monet", "Window manager")
        case "krunner": return i18nd("monet", "Search")
        case "baloo_file":
        case "baloo_file_extr":
        case "baloo_file_extractor": return i18nd("monet", "File indexing")
        case "pipewire":
        case "pipewire-pulse": return i18nd("monet", "Audio and video")
        case "wireplumber": return i18nd("monet", "Audio devices")
        case "xdg-desktop-por":
        case "xdg-desktop-portal":
        case "xdg-desktop-portal-kde":
        case "xdg-desktop-portal-gtk": return i18nd("monet", "Desktop integration")
        case "networkmanager": return i18nd("monet", "Network")
        case "bluetoothd": return i18nd("monet", "Bluetooth")
        case "cupsd": return i18nd("monet", "Printing")
        case "steamwebhelper": return i18nd("monet", "Steam web content")
        case "steam": return "Steam"
        case "spotify": return "Spotify"
        case "discord": return "Discord"
        case "firefox": return "Firefox"
        case "zen": return "Zen"
        default: return executable
        }
    }

    function subtitle(executable, title, owner) {
        if (executable === title) return owner
        return owner && owner !== title ? owner + " · " + executable : executable
    }
}

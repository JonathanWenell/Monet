//! Keep personal Flatpak operations in the caller's account, outside pkexec.
use std::fs::{self, File, OpenOptions};
use std::os::fd::AsRawFd;
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::PathBuf;
use std::process::Command;

use serde_json::{json, Value};

use crate::{available_app_updates, has, is_root, progress, update_error, Res};

fn lock() -> Res<File> {
    let base = std::env::var_os("XDG_STATE_HOME").filter(|p| !p.is_empty()).map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|p| PathBuf::from(p).join(".local/state")))
        .filter(|p| p.is_absolute()).ok_or("Couldn't find this account's update state folder.")?;
    let directory = base.join("monet");
    fs::create_dir_all(&directory).map_err(|e| format!("Couldn't prepare app updates: {e}"))?;
    let file = OpenOptions::new().write(true).create(true).truncate(false).mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK)
        .open(directory.join("user-update.lock")).map_err(|e| format!("Couldn't lock app updates: {e}"))?;
    let metadata = file.metadata().map_err(|e| e.to_string())?;
    if !metadata.is_file() || metadata.uid() != unsafe { libc::geteuid() } || metadata.nlink() != 1 || metadata.mode() & 0o022 != 0 {
        return Err("The app-update lock isn't a private file owned by this account.".into());
    }
    if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {
        let error = std::io::Error::last_os_error();
        return Err(if error.kind() == std::io::ErrorKind::WouldBlock {
            "Another app update is running for this account. Wait for it to finish, then try again.".into()
        } else { format!("Couldn't lock app updates: {error}") });
    }
    Ok(file)
}

fn pending() -> Res<usize> {
    if !has("flatpak") { return Ok(0); }
    let _lock = lock()?;
    available_app_updates(true)
}

fn admin(args: &[&str]) -> Res<Command> {
    let mut command = Command::new("pkexec");
    command.arg(std::env::current_exe().map_err(|e| e.to_string())?).args(args);
    Ok(command)
}

/// A failed personal remote must neither hide a known update nor say all apps
/// are current. Preserve beta diagnostics and the system helper's own warning.
fn merge(mut report: Value, personal: Res<usize>) -> Res<Value> {
    let system = report.get("system").and_then(Value::as_bool)
        .ok_or("The system updater returned an unrecognized update report.")?;
    let apps = report.get("apps").and_then(Value::as_u64)
        .ok_or("The system updater returned an unrecognized update report.")?;
    match personal {
        Ok(count) => {
            report["apps"] = json!(apps.checked_add(count as u64).ok_or("Invalid app-update count.")?);
            report["userApps"] = json!(count);
        }
        Err(message) => {
            if !system && apps == 0 { return Err(message); }
            report["userApps"] = Value::Null;
            let previous = report.get("message").and_then(Value::as_str).unwrap_or("");
            report["message"] = json!(if previous.is_empty() { message } else { format!("{previous} {message}") });
        }
    }
    Ok(report)
}

pub fn check(as_json: bool, beta: bool) -> Res<()> {
    let mut command = admin(&["helper", "update", "--check", "--json"])?;
    if beta { command.arg("--beta"); }
    let output = command.output().map_err(|e| format!("Couldn't check system updates: {e}"))?;
    if !output.status.success() {
        return Err(update_error("Couldn't check system updates.", &output));
    }
    let report = serde_json::from_slice(&output.stdout)
        .map_err(|_| "The system updater returned an unrecognized update report.")?;
    let report = merge(report, pending())?;
    if as_json { println!("{report}"); return Ok(()); }
    let system = report["system"] == true;
    let apps = report["apps"].as_u64().unwrap_or(0);
    if system { println!("A new version of Monet is ready to install."); }
    if apps > 0 { println!("{apps} app update{} ready to install.", if apps == 1 { " is" } else { "s are" }); }
    if system || apps > 0 { println!("Run `monet update` to install."); }
    else { println!("Monet and your apps are up to date."); }
    if let Some(message) = report["message"].as_str() { eprintln!("{message}"); }
    if beta {
        if let Some(message) = report["betaMessage"].as_str() { eprintln!("{message}"); }
        else if let Some(version) = report["beta"]["version"].as_str() {
            println!("Monet {version} beta {} is out to try. Run `monet update --beta` to install it.", report["beta"]["number"]);
        } else { println!("There's no newer beta right now."); }
    }
    Ok(())
}

pub fn install() -> Res<()> {
    // Capture the root helper's completion text: its success covers only the
    // system installation, not the personal apps still waiting below.
    progress("Checking and installing Monet and system apps…");
    let output = admin(&["helper", "update"])?.output()
        .map_err(|e| format!("Couldn't start system updates: {e}"))?;
    if !output.status.success() { return Err(update_error("The update didn't finish.", &output)); }
    personal(false, false, false).map_err(|detail| {
        // The system may already be staged even though personal apps failed.
        // Settings re-reads that state; terminal users need the same reminder.
        let restart = "Check Settings → Updates for any pending system restart.";
        if detail.is_empty() { restart.to_string() } else { format!("{detail} {restart}") }
    })?;
    // Keep an OS restart message as the final result after both phases succeed.
    if let Some(line) = String::from_utf8_lossy(&output.stdout).lines().rfind(|s| !s.trim().is_empty()) {
        progress(line);
    }
    Ok(())
}

pub fn personal(check: bool, as_json: bool, inhibited: bool) -> Res<()> {
    if is_root() { return Err("Run personal app updates from your own account, without sudo.".into()); }
    if check {
        let count = pending()?;
        if as_json { println!("{}", json!({"apps":count})); }
        else { println!("{count} personal app updates are ready."); }
        return Ok(());
    }
    if !has("flatpak") { return Ok(()); }
    if !inhibited {
        let status = Command::new("systemd-inhibit")
            .args(["--what=sleep", "--mode=block", "--who=Monet", "--why=Updating your apps", "--"])
            .arg(std::env::current_exe().map_err(|e| e.to_string())?)
            .args(["update", "--user-apps", "--inhibited"])
            .status().map_err(|e| format!("Couldn't keep the PC awake for app updates: {e}"))?;
        return if status.success() { Ok(()) } else { Err(String::new()) };
    }
    let _lock = lock()?;
    progress("Updating this account's apps…");
    let output = Command::new("flatpak").args(["update", "--user", "-y", "--noninteractive"])
        .env("LC_ALL", "C").output().map_err(|e| format!("Your personal apps couldn't update. {e}"))?;
    if !output.status.success() { return Err(update_error("Your personal apps couldn't update. Try again.", &output)); }
    if available_app_updates(true).map_err(|message| format!("Couldn't confirm your personal apps are up to date. {message}"))? > 0 {
        return Err("Some personal app updates are still available. Try updating them again.".into());
    }
    progress("This account's apps are up to date.");
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn incomplete_personal_checks_never_claim_everything_is_current() {
        assert!(merge(json!({"system":false,"apps":0}), Err("offline".into())).is_err());
        for system in [false, true] {
            let report = merge(json!({"system":system,"apps":2,"message":"system remote unavailable",
                "beta":{"tag":"0.9.9-2-beta.14"}}), Err("personal remote unavailable".into())).unwrap();
            assert_eq!(report["apps"], 2);
            assert!(report["userApps"].is_null());
            assert_eq!(report["message"], "system remote unavailable personal remote unavailable");
            assert_eq!(report["beta"]["tag"], "0.9.9-2-beta.14");
        }
    }

    #[test]
    fn both_installation_counts_survive_and_malformed_system_reports_fail() {
        assert_eq!(merge(json!({"system":false,"apps":2}), Ok(3)).unwrap()["apps"], 5);
        for report in [json!({}), json!({"system":false,"apps":-1}), json!({"system":1,"apps":2}),
            json!({"system":false,"apps":u64::MAX})] {
            assert!(merge(report, Ok(1)).is_err());
        }
    }
}

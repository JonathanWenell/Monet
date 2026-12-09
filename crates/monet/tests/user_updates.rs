//! Run the real public CLI as a non-root account with private fake executables.
#![cfg(target_os = "linux")]
use std::ffi::CString;
use std::fs;
use std::os::fd::AsRawFd;
use std::os::unix::fs::{symlink, PermissionsExt};
use std::os::unix::process::CommandExt;
use std::path::PathBuf;
use std::process::{Command, Output};
use std::time::{SystemTime, UNIX_EPOCH};

struct Fixture { root: PathBuf, uid: u32 }
impl Drop for Fixture { fn drop(&mut self) { let _ = fs::remove_dir_all(&self.root); } }
impl Fixture {
    fn new() -> Self {
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let root = std::env::temp_dir().join(format!("monet-personal-updates-{}-{stamp}", std::process::id()));
        let uid = unsafe { libc::geteuid() };
        let f = Self { root, uid: if uid == 0 { 65534 } else { uid } };
        fs::create_dir_all(f.root.join("account")).unwrap();
        fs::set_permissions(&f.root, fs::Permissions::from_mode(0o755)).unwrap();
        symlink("/bin/sh", f.root.join("sh")).unwrap();
        if uid == 0 {
            let path = CString::new(f.root.join("account").to_str().unwrap()).unwrap();
            assert_eq!(unsafe { libc::chown(path.as_ptr(), f.uid, f.uid) }, 0);
        }
        f.script("pkexec", r#"
printf 'admin %s\n' "$*" >> "$FIXTURE_LOG"
if [ "$SYSTEM_EXIT" != 0 ]; then printf 'Permission denied\n' >&2; exit "$SYSTEM_EXIT"; fi
case "$*" in
  *--check*) printf '%s\n' "$SYSTEM_REPORT" ;;
  *) printf 'Downloading the newest Monet…\nDone. Restart your PC to use the newest Monet.\n' ;;
esac
"#);
        f.script("flatpak", r#"
printf 'flatpak uid=%s %s\n' "$(/usr/bin/id -u)" "$*" >> "$FIXTURE_LOG"
case "$*" in *--user*) ;; *) exit 91;; esac
if [ "$APPS_EXIT" != 0 ]; then printf 'Fixture app remote unavailable\n' >&2; exit "$APPS_EXIT"; fi
case "$1" in
  remote-ls) if [ ! -e "$FIXTURE_LOG-updated" ]; then printf '%s' "$PERSONAL_APPS"; fi ;;
  update) printf 'Personal apps installed\n'; : > "$FIXTURE_LOG-updated" ;;
  *) exit 92 ;;
esac
"#);
        f.script("systemd-inhibit", r#"
printf 'inhibit %s\n' "$*" >> "$FIXTURE_LOG"
while [ "$1" != -- ]; do shift; done
shift
exec "$@"
"#);
        f
    }
    fn script(&self, name: &str, body: &str) {
        let path = self.root.join(name);
        fs::write(&path, format!("#!/bin/sh\n{body}\n")).unwrap();
        fs::set_permissions(path, fs::Permissions::from_mode(0o755)).unwrap();
    }
    fn command(&self, args: &[&str]) -> Command {
        let mut c = Command::new(env!("CARGO_BIN_EXE_monet"));
        c.args(args).env("PATH", &self.root).env("HOME", self.root.join("account"))
            .env("XDG_STATE_HOME", self.root.join("account/state"))
            .env("FIXTURE_LOG", self.root.join("account/commands"))
            .env("SYSTEM_EXIT", "0").env("APPS_EXIT", "0")
            .env("PERSONAL_APPS", "org.fixture.One\norg.fixture.Two\n")
            .env("SYSTEM_REPORT", r#"{"system":false,"apps":0,"version":null}"#);
        if unsafe { libc::geteuid() } == 0 { c.gid(self.uid).uid(self.uid); }
        c
    }
    fn log(&self) -> String { fs::read_to_string(self.root.join("account/commands")).unwrap_or_default() }
    fn checked(&self) -> Output { self.command(&["update", "--check", "--json"]).output().unwrap() }
}

#[test]
fn personal_apps_are_counted_outside_the_admin_boundary() {
    let f = Fixture::new();
    let result = f.checked();
    assert!(result.status.success(), "{}", String::from_utf8_lossy(&result.stderr));
    let report: serde_json::Value = serde_json::from_slice(&result.stdout).unwrap();
    assert_eq!(report["apps"], 2); assert_eq!(report["userApps"], 2);
    assert_eq!(report["system"], false);
    assert!(f.log().contains(&format!("flatpak uid={} remote-ls --user --updates", f.uid)));
    assert!(!f.log().contains("flatpak uid=0 "));
    assert!(!f.log().contains("flatpak uid=0 update"));
    assert!(!f.log().contains("inhibit"));
}

#[test]
fn a_failed_personal_check_is_not_up_to_date_but_does_not_hide_system_or_beta_offers() {
    let f = Fixture::new();
    let failed = f.command(&["update", "--check", "--json"]).env("APPS_EXIT", "1").output().unwrap();
    assert!(!failed.status.success()); assert!(failed.stdout.is_empty());
    let partial = f.command(&["update", "--check", "--json", "--beta"]).env("APPS_EXIT", "1")
        .env("SYSTEM_REPORT", r#"{"system":true,"apps":1,"beta":{"tag":"0.9.9-2-beta.14"},"betaMessage":null}"#).output().unwrap();
    assert!(partial.status.success());
    let report: serde_json::Value = serde_json::from_slice(&partial.stdout).unwrap();
    assert_eq!(report["apps"], 1); assert!(report["userApps"].is_null());
    assert_eq!(report["beta"]["tag"], "0.9.9-2-beta.14");
    assert!(report["message"].as_str().unwrap().contains("personal app updates couldn't be checked"));
    assert!(f.log().contains("--check --json --beta"));
}

#[test]
fn permission_denial_never_starts_an_app_transaction() {
    let f = Fixture::new();
    for args in [vec!["update"], vec!["update", "--check", "--json"]] {
        let out = f.command(&args).env("SYSTEM_EXIT", "126").output().unwrap();
        assert!(!out.status.success());
        assert!(String::from_utf8_lossy(&out.stderr).contains("Permission denied"));
    }
    assert!(!f.log().contains("flatpak"));
}

#[test]
fn install_keeps_restart_instructions_and_personal_failures_remain_retryable() {
    let f = Fixture::new();
    let failed = f.command(&["update"]).env("APPS_EXIT", "1").output().unwrap();
    assert!(!failed.status.success());
    assert!(!String::from_utf8_lossy(&failed.stdout).contains("up to date"));
    assert!(String::from_utf8_lossy(&failed.stderr).contains("personal apps couldn't update"));
    assert!(String::from_utf8_lossy(&failed.stderr).contains("pending system restart"));
    let retried = f.command(&["update"]).output().unwrap();
    assert!(retried.status.success());
    assert!(String::from_utf8_lossy(&retried.stdout).ends_with("Done. Restart your PC to use the newest Monet.\n"));
    assert!(f.log().contains("--what=sleep --mode=block --who=Monet"));
    assert!(f.log().contains(&format!("flatpak uid={} update --user -y --noninteractive", f.uid)));
    assert!(!f.log().contains("--apply"));
}

#[test]
fn personal_only_updates_never_elevate_or_modify_the_system() {
    let f = Fixture::new();
    let out = f.command(&["update", "--user-apps"]).output().unwrap();
    assert!(out.status.success());
    assert!(!f.log().contains("admin"));
    assert!(!f.log().contains("--system"));
    assert!(!f.log().contains("uninstall"));
}

#[test]
fn a_success_exit_with_updates_left_is_not_completion() {
    let f = Fixture::new();
    f.script("flatpak", r#"
case "$1" in
  update) exit 0 ;;
  remote-ls) printf 'org.fixture.StillWaiting\n' ;;
  *) exit 92 ;;
esac
"#);
    let out = f.command(&["update", "--user-apps"]).output().unwrap();
    assert!(!out.status.success());
    assert!(String::from_utf8_lossy(&out.stderr).contains("updates are still available"));
    assert!(!String::from_utf8_lossy(&out.stdout).contains("up to date"));
}

#[test]
fn overlapping_transactions_recover_and_symlink_locks_never_touch_the_target() {
    let f = Fixture::new();
    assert!(f.checked().status.success());
    let path = f.root.join("account/state/monet/user-update.lock");
    let lock = fs::File::open(&path).unwrap();
    assert_eq!(unsafe { libc::flock(lock.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) }, 0);
    let busy = f.command(&["update", "--user-apps", "--inhibited"]).output().unwrap();
    assert!(!busy.status.success());
    assert!(String::from_utf8_lossy(&busy.stderr).contains("Another app update is running"));
    drop(lock);
    assert!(f.checked().status.success());
    fs::remove_file(&path).unwrap();
    let marker = f.root.join("unrelated"); fs::write(&marker, "keep this").unwrap();
    symlink(&marker, &path).unwrap();
    assert!(!f.checked().status.success());
    assert_eq!(fs::read_to_string(&marker).unwrap(), "keep this");
}

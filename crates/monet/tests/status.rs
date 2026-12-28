//! Status is read-only and can lose its reader while Games is closing.
use std::fs;
use std::os::unix::net::UnixStream;
use std::os::unix::io::OwnedFd;
use std::path::PathBuf;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

use monet_core::efi::GLOBAL_GUID;
use monet_core::load_option::{LoadOption, LOAD_OPTION_ACTIVE};

struct Fixture(PathBuf);

impl Fixture {
    fn new() -> Self {
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_nanos();
        let path = std::env::temp_dir().join(format!("monet-status-{}-{stamp}", std::process::id()));
        fs::create_dir(&path).unwrap();
        Self(path)
    }

    fn command(&self) -> Command {
        let mut command = Command::new(env!("CARGO_BIN_EXE_monet"));
        command.env("MONET_EFIVARS_DIR", &self.0).env("MONET_STATE_DIR", &self.0);
        command
    }

    fn windows(&self) -> String {
        let out = self.command().output().unwrap();
        assert!(out.status.success());
        let text = String::from_utf8(out.stdout).unwrap();
        text.lines().find_map(|line| line.strip_prefix("  Windows   ")).unwrap().to_string()
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

#[test]
fn closing_the_reader_does_not_abort_status() {
    let fixture = Fixture::new();
    let (reader, writer) = UnixStream::pair().unwrap();
    drop(reader);
    let out = fixture.command().stdout(OwnedFd::from(writer)).output().unwrap();
    assert!(out.status.success(), "{}", String::from_utf8_lossy(&out.stderr));
    assert!(out.stderr.is_empty());
}

#[test]
fn missing_unreadable_and_ready_are_distinct_even_outside_boot_order() {
    let fixture = Fixture::new();
    assert_eq!(fixture.windows(), "Not found");
    let entry = fixture.0.join(format!("Boot0004-{GLOBAL_GUID}"));
    fs::write(&entry, [0; 2]).unwrap(); // truncated efivarfs header
    assert_eq!(fixture.windows(), "Unavailable");
    let option = LoadOption {
        attributes: LOAD_OPTION_ACTIVE,
        description: "Windows Boot Manager".into(),
        file_path: Some("\\EFI\\Microsoft\\Boot\\bootmgfw.efi".into()),
        partition_guid: None,
    };
    let mut data = vec![0; 4];
    data.extend(option.encode());
    fs::write(&entry, &data).unwrap();
    assert_eq!(fixture.windows(), "Ready");
    assert_eq!(fs::read(&entry).unwrap(), data);
    assert_eq!(fs::read_dir(&fixture.0).unwrap().count(), 1);
}

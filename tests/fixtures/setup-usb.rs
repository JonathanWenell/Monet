//! Exercise the Windows maker's normal path on Linux. Only a brand new,
//! sparse regular file can stand in for the Windows disk handle.
#![allow(dead_code)]

use std::fs::File;
use std::io::{self, Read};

macro_rules! t {
    ($text:literal) => {
        $text
    };
}

#[path = "../../crates/monet-usb/src/gpt.rs"]
mod gpt;
#[path = "../../crates/monet-usb/src/plan.rs"]
mod plan;
#[path = "../../crates/monet-usb/src/setup.rs"]
mod setup;
#[path = "../../crates/monet-usb/src/writer.rs"]
mod writer;

impl writer::Destination for File {
    fn prepare(&mut self, _: u64) -> io::Result<u64> {
        Ok(self.metadata()?.len())
    }
    fn reset_layout(&mut self, _: u64) -> io::Result<()> {
        Ok(())
    }
    fn sync_media(&mut self) -> io::Result<()> {
        self.sync_all()
    }
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().collect();
    let [_, iso, out, capacity] = args.as_slice() else {
        return Err(io::Error::other("usage: setup-usb ISO NEW_FILE BYTES"));
    };
    let capacity = capacity
        .to_str()
        .and_then(|n| n.parse::<u64>().ok())
        .filter(|n| (plan::MIN_STICK..=2 << 40).contains(n) && n.is_multiple_of(512))
        .ok_or_else(|| io::Error::other("invalid USB capacity"))?;
    let mut image = File::open(iso)?;
    let source = image.metadata()?;
    if !source.is_file() || !plan::bootable_iso(&mut image, source.len())? {
        return Err(io::Error::other("expected a Monet Setup ISO file"));
    }
    let mut ids = [0; 32];
    File::open("/dev/urandom")?.read_exact(&mut ids)?;
    let mut disk = File::options()
        .create_new(true)
        .read(true)
        .write(true)
        .open(out)?;
    disk.set_len(capacity)?;
    writer::write_setup(
        &mut image,
        &mut disk,
        source.len(),
        capacity,
        ids,
        |_, _, _| {},
    )
}

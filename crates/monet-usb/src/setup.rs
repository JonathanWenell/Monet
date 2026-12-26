//! Present the seven files of a checked Monet Setup ISO as a single writable
//! FAT32 USB. Only the occupied prefix is written and verified. All passes
//! read the same locked ISO, without staging another multi-gigabyte file.
use std::io::{self, Read, Seek, SeekFrom};

const BLOCK: u64 = 2048;
use crate::gpt::START;
const RESERVED: u32 = 32;
const LABEL: &[u8; 11] = b"MONETLIVE  ";
const EOC: u32 = 0x0fff_ffff;

fn invalid() -> io::Error {
    io::Error::other(t!(
        "Choose a Monet Setup ISO with MONETLIVE support. Nothing was written."
    ))
}

#[derive(Clone, Copy)]
struct Extent {
    offset: u64,
    size: u32,
}

impl Extent {
    fn record(r: &[u8], dir: bool, limit: u64) -> io::Result<Self> {
        // The build produces contiguous files, no extended attribute blocks,
        // interleaving or multi-extent records. Never follow arbitrary paths.
        if r.len() < 34 || r[1] != 0 || r[25] != if dir { 2 } else { 0 } || r[26..28] != [0, 0] {
            return Err(invalid());
        }
        let block = u32::from_le_bytes(r[2..6].try_into().unwrap());
        let size = u32::from_le_bytes(r[10..14].try_into().unwrap());
        let offset = u64::from(block) * BLOCK;
        if r[6..10] != block.to_be_bytes()
            || r[14..18] != size.to_be_bytes()
            || size == 0
            || offset < 17 * BLOCK
            || offset + u64::from(size) > limit
        {
            return Err(invalid());
        }
        Ok(Self { offset, size })
    }

    fn small(self, iso: &mut (impl Read + Seek)) -> io::Result<Vec<u8>> {
        if self.size > 64 * 1024 {
            return Err(invalid());
        }
        let mut data = vec![0; self.size as usize];
        iso.seek(SeekFrom::Start(self.offset))?;
        iso.read_exact(&mut data)?;
        Ok(data)
    }

    fn child(
        self,
        iso: &mut (impl Read + Seek),
        name: &[u8],
        dir: bool,
        limit: u64,
    ) -> io::Result<Self> {
        let data = self.small(iso)?;
        let mut found = None;
        for mut sector in data.chunks(BLOCK as usize) {
            while let Some(&len) = sector.first().filter(|&&n| n != 0) {
                let r = sector.get(..len as usize).ok_or_else(invalid)?;
                let n = *r.get(32).ok_or_else(invalid)? as usize;
                if r.get(33..33 + n).ok_or_else(invalid)? == name {
                    if found.is_some() {
                        return Err(invalid());
                    }
                    found = Some(Self::record(r, dir, limit)?);
                }
                sector = &sector[len as usize..];
            }
        }
        found.ok_or_else(invalid)
    }
}

// Directory clusters 2..7, in parent-first order. All names fit FAT short names.
const DIRS: [(u32, &[u8], &[u8; 11]); 5] = [
    (2, b"EFI", b"EFI        "),
    (3, b"BOOT", b"BOOT       "),
    (2, b"IMAGES", b"IMAGES     "),
    (5, b"PXEBOOT", b"PXEBOOT    "),
    (2, b"LIVEOS", b"LIVEOS     "),
];
const EFI_BOOT: u32 = 4;
const FILES: [(u32, &[u8], &[u8; 11]); 7] = [
    (EFI_BOOT, b"BOOTX64.EFI;1", b"BOOTX64 EFI"),
    (EFI_BOOT, b"GRUB.CFG;1", b"GRUB    CFG"),
    (EFI_BOOT, b"GRUBX64.EFI;1", b"GRUBX64 EFI"),
    (EFI_BOOT, b"MMX64.EFI;1", b"MMX64   EFI"),
    (6, b"INITRD.IMG;1", b"INITRD  IMG"),
    (6, b"VMLINUZ.;1", b"VMLINUZ    "),
    (7, b"SQUASHFS.IMG;1", b"SQUASHFSIMG"),
];

fn files(iso: &mut (impl Read + Seek), total: u64) -> io::Result<Vec<Extent>> {
    let mut pvd = [0; BLOCK as usize];
    iso.seek(SeekFrom::Start(16 * BLOCK))?;
    iso.read_exact(&mut pvd)?;
    if &pvd[..7] != b"\x01CD001\x01" || pvd[128..132] != [0, 8, 8, 0] {
        return Err(invalid());
    }
    let limit = BLOCK * u64::from(u32::from_le_bytes(pvd[80..84].try_into().unwrap()));
    if limit > total {
        return Err(invalid());
    }
    let mut dirs = vec![Extent::record(&pvd[156..190], true, limit)?];
    for (parent, name, _) in DIRS {
        dirs.push(dirs[(parent - 2) as usize].child(iso, name, true, limit)?);
    }
    let mut files = Vec::new();
    for (parent, name, _) in FILES {
        let file = dirs[(parent - 2) as usize].child(iso, name, false, limit)?;
        if name == b"GRUB.CFG;1" {
            let cfg = file.small(iso)?;
            let cfg = std::str::from_utf8(&cfg).map_err(|_| invalid())?;
            if !cfg.contains("set live_source=\"LABEL=MONETLIVE\"")
                || !cfg.contains("root=live:${live_source}")
            {
                return Err(invalid());
            }
        }
        files.push(file);
    }
    Ok(files)
}

fn entry(dir: &mut Vec<u8>, name: &[u8; 11], attr: u8, cluster: u32, size: u32) {
    let mut record = [0; 32];
    record[..11].copy_from_slice(name);
    record[11] = attr;
    for offset in [16, 18, 24] {
        record[offset..offset + 2].copy_from_slice(&0x21_u16.to_le_bytes()); // FAT epoch
    }
    record[20..22].copy_from_slice(&cluster.to_le_bytes()[2..]);
    record[26..28].copy_from_slice(&cluster.to_le_bytes()[..2]);
    record[28..].copy_from_slice(&size.to_le_bytes());
    dir.extend(record);
}

pub struct Layout {
    metadata: Vec<(u64, Vec<u8>)>,
    payload: Vec<(u64, Extent)>,
    pub len: u64,
    pub backup: Vec<u8>,
}

impl Layout {
    pub fn new(
        iso: &mut (impl Read + Seek),
        total: u64,
        capacity: u64,
        ids: [u8; 32],
    ) -> io::Result<Self> {
        if !(crate::plan::MIN_STICK..=2 << 40).contains(&capacity) || !capacity.is_multiple_of(512)
        {
            return Err(io::Error::other(t!(
                "Use a USB stick between 2 GB and 2 TiB. Nothing was written."
            )));
        }
        let files = files(iso, total)?;
        let sectors = ((capacity / 512) & !7) - 2 * u64::from(START);
        let sectors = sectors as u32;
        // Two FATs, each with 128 entries per sector. Round up to a 4 KiB
        // boundary and include entries 0 and 1. Never exceed 32 KiB clusters.
        let spc = match capacity >> 30 {
            0..=8 => 8,
            9..=16 => 16,
            17..=32 => 32,
            _ => 64,
        };
        let fat_sectors = (sectors - RESERVED + 2 * spc)
            .div_ceil(128 * spc + 2)
            .next_multiple_of(8);
        let clusters = (sectors - RESERVED - 2 * fat_sectors) / spc;
        let cluster_size = u64::from(spc * 512);
        let first_fat = u64::from(START + RESERVED) * 512;
        let fat_size = u64::from(fat_sectors) * 512;
        let data = first_fat + 2 * fat_size;
        let offset = |cluster: u32| data + u64::from(cluster - 2) * cluster_size;
        let mut dirs = vec![Vec::new(); DIRS.len() + 1];
        entry(&mut dirs[0], LABEL, 8, 0, 0);
        for (i, (parent, _, name)) in DIRS.iter().enumerate() {
            let id = i as u32 + 3;
            entry(&mut dirs[(parent - 2) as usize], name, 16, id, 0);
            entry(&mut dirs[i + 1], b".          ", 16, id, 0);
            entry(
                &mut dirs[i + 1],
                b"..         ",
                16,
                if *parent == 2 { 0 } else { *parent },
                0,
            );
        }
        let mut next = dirs.len() as u32 + 2;
        let mut fat = vec![0xff; next as usize * 4];
        fat[..4].copy_from_slice(&0x0fff_fff8u32.to_le_bytes());
        for v in fat[4..].chunks_exact_mut(4) {
            v.copy_from_slice(&EOC.to_le_bytes());
        }
        let mut payload = Vec::new();
        for ((parent, _, name), file) in FILES.into_iter().zip(files) {
            let end = next + file.size.div_ceil(cluster_size as u32);
            if end > clusters + 2 {
                return Err(io::Error::other(t!(
                    "The installer does not fit on this USB device. Nothing was written."
                )));
            }
            entry(&mut dirs[(parent - 2) as usize], name, 32, next, file.size);
            payload.push((offset(next), file));
            for id in next..end {
                fat.extend(if id + 1 == end { EOC } else { id + 1 }.to_le_bytes());
            }
            next = end;
        }

        let serial = u32::from_le_bytes(ids[..4].try_into().unwrap());
        let (head, backup) = crate::gpt::tables(capacity, sectors, ids);
        let mut boot = vec![0; 1024];
        boot[..11].copy_from_slice(b"\xeb\x58\x90MSWIN4.1");
        boot[11..13].copy_from_slice(&512u16.to_le_bytes());
        boot[13] = spc as u8;
        boot[14] = RESERVED as u8;
        boot[16] = 2;
        boot[21] = 0xf8;
        boot[24] = 63;
        boot[26] = 255;
        boot[28..32].copy_from_slice(&START.to_le_bytes());
        boot[32..36].copy_from_slice(&sectors.to_le_bytes());
        boot[36..40].copy_from_slice(&fat_sectors.to_le_bytes());
        boot[44] = 2; // root cluster
        boot[48] = 1; // FSInfo
        boot[50] = 6; // backup boot sector
        boot[64] = 0x80;
        boot[66] = 0x29;
        boot[67..71].copy_from_slice(&serial.max(1).to_le_bytes());
        boot[71..82].copy_from_slice(LABEL);
        boot[82..90].copy_from_slice(b"FAT32   ");
        boot[90..92].copy_from_slice(&[0xeb, 0xfe]);
        boot[510..512].copy_from_slice(&[0x55, 0xaa]);
        boot[512..516].copy_from_slice(b"RRaA");
        boot[996..1000].copy_from_slice(b"rrAa");
        boot[1000..1004].copy_from_slice(&(clusters + 2 - next).to_le_bytes());
        boot[1004..1008].copy_from_slice(&next.to_le_bytes());
        boot[1022..].copy_from_slice(&[0x55, 0xaa]);

        let mut metadata = vec![
            (0, head),
            (u64::from(START) * 512, boot.clone()),
            (u64::from(START + 6) * 512, boot),
            (first_fat, fat.clone()),
            (first_fat + fat_size, fat),
        ];
        for (i, dir) in dirs.into_iter().enumerate() {
            metadata.push((offset(i as u32 + 2), dir));
        }
        Ok(Self {
            metadata,
            payload,
            len: offset(next),
            backup,
        })
    }

    /// Each boot file starts on a cluster boundary. Include the last sector's
    /// padding so the maker can read it through its unbuffered Windows handle.
    pub fn boot_files(&self) -> impl Iterator<Item = std::ops::Range<u64>> + '_ {
        self.payload.iter().zip(FILES)
            .filter(|(_, (parent, _, _))| *parent == EFI_BOOT)
            .map(|(&(start, file), _)| start..start + u64::from(file.size).next_multiple_of(4096))
    }

    pub fn read_at(
        &self,
        iso: &mut (impl Read + Seek),
        start: u64,
        out: &mut [u8],
    ) -> io::Result<()> {
        out.fill(0);
        let end = start + out.len() as u64;
        for (pos, bytes) in &self.metadata {
            let a = start.max(*pos);
            let b = end.min(pos + bytes.len() as u64);
            if a < b {
                out[(a - start) as usize..(b - start) as usize]
                    .copy_from_slice(&bytes[(a - pos) as usize..(b - pos) as usize]);
            }
        }
        for (pos, file) in &self.payload {
            let a = start.max(*pos);
            let b = end.min(pos + u64::from(file.size));
            if a < b {
                iso.seek(SeekFrom::Start(file.offset + (a - pos)))?;
                iso.read_exact(&mut out[(a - start) as usize..(b - start) as usize])?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Cursor;

    fn record(r: &mut [u8], name: &[u8], sector: u32, dir: bool, size: u32) {
        r[0] = (33 + name.len()).next_multiple_of(2) as u8;
        r[2..6].copy_from_slice(&sector.to_le_bytes());
        r[6..10].copy_from_slice(&sector.to_be_bytes());
        r[10..14].copy_from_slice(&size.to_le_bytes());
        r[14..18].copy_from_slice(&size.to_be_bytes());
        r[25] = if dir { 2 } else { 0 };
        r[32] = name.len() as u8;
        r[33..33 + name.len()].copy_from_slice(name);
    }

    fn fixture() -> Vec<u8> {
        let mut iso = crate::plan::test_iso(32);
        record(&mut iso[16 * 2048 + 156..], &[0], 18, true, 2048);
        let mut positions = [0; 6];
        let mut add = |parent: u32, name: &[u8], block: u32, dir: bool| {
            let slot = (parent - 2) as usize;
            let r = &mut iso[(18 + slot) * 2048 + positions[slot]..];
            record(r, name, block, dir, if dir { 2048 } else { 91 });
            positions[slot] += r[0] as usize;
        };
        for (i, (parent, name, _)) in DIRS.iter().enumerate() {
            add(*parent, name, 19 + i as u32, true);
        }
        for (i, (parent, name, _)) in FILES.iter().enumerate() {
            add(*parent, name, 24 + i as u32, false);
        }
        let menu = b"set live_source=\"LABEL=MONETLIVE\"\nlinux /images/pxeboot/vmlinuz root=live:${live_source}";
        iso[25 * 2048..25 * 2048 + menu.len()].copy_from_slice(menu);
        iso[30 * 2048..30 * 2048 + 91].fill(0x5a);
        iso
    }

    #[test]
    fn one_data_partition_with_matching_tables_and_exact_file_boundaries() {
        let mut iso = Cursor::new(fixture());
        for capacity in [crate::plan::MIN_STICK, 16 << 30, (64 << 30) + 512, 2 << 40] {
            let layout = Layout::new(&mut iso, 65536, capacity, [1; 32]).unwrap();
            let boot_files: Vec<_> = layout.boot_files().collect();
            assert_eq!(boot_files.len(), 4);
            for (range, (start, _)) in boot_files.iter().zip(&layout.payload) {
                assert_eq!(range.start, *start);
                assert_eq!(range.start % 4096, 0);
                assert_eq!(range.end, start + 4096);
            }
            let mut first = vec![0; 34 * 512];
            layout.read_at(&mut iso, 0, &mut first).unwrap();
            assert_eq!(first[450], 0xee);
            assert_eq!(&first[512..520], b"EFI PART");
            let entries = &first[1024..];
            assert_eq!(&entries[..4], &[0xa2, 0xa0, 0xd0, 0xeb]);
            assert!(entries[128..].iter().all(|&b| b == 0));
            let tail = layout.backup.len() - 512;
            assert_eq!(entries, &layout.backup[tail - 16384..tail]);
            assert_eq!(&layout.backup[tail..tail + 8], b"EFI PART");
            let start = u64::from_le_bytes(entries[32..40].try_into().unwrap());
            let end = u64::from_le_bytes(entries[40..48].try_into().unwrap());
            assert_eq!(start, 2048);
            assert!((2048..2056).contains(&(capacity / 512 - end - 1)));
            let mut boot = [0; 512];
            layout.read_at(&mut iso, start * 512, &mut boot).unwrap();
            assert_eq!(&boot[71..82], LABEL);
            assert_eq!(
                u64::from(u32::from_le_bytes(boot[32..36].try_into().unwrap())),
                end - start + 1
            );
            let mut partial = [0xff; 64];
            layout
                .read_at(&mut iso, layout.payload[6].0 + 64, &mut partial)
                .unwrap();
            assert_eq!(partial[..27], [0x5a; 27]);
            assert_eq!(partial[27..], [0; 37]);
        }
    }

    #[test]
    fn rejects_bad_geometry_missing_menu_partial_or_ambiguous_source() {
        for capacity in [1 << 30, (32 << 30) + 1, (2 << 40) + 512] {
            assert!(Layout::new(&mut Cursor::new(fixture()), 65536, capacity, [0; 32]).is_err());
        }
        for change in [
            25 * 2048,
            23 * 2048 + 2,
            20 * 2048 + 25,
            20 * 2048 + 32,
            16 * 2048 + 156 + 1,
        ] {
            let mut iso = fixture();
            iso[change] = 0xff;
            assert!(Layout::new(&mut Cursor::new(iso), 65536, 8 << 30, [0; 32]).is_err());
        }
        let mut iso = fixture();
        let size = iso[23 * 2048] as usize;
        iso.copy_within(23 * 2048..23 * 2048 + size, 23 * 2048 + size);
        assert!(Layout::new(&mut Cursor::new(iso), 65536, 8 << 30, [0; 32]).is_err());
        assert!(Layout::new(&mut Cursor::new(fixture()), 60000, 8 << 30, [0; 32]).is_err());
    }
}

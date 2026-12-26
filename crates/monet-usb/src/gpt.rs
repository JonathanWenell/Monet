//! One ordinary Microsoft Basic Data partition. The protective MBR, both
//! partition tables and their checksums describe the actual stick's size.
pub const START: u32 = 2048;
const ENTRY_BYTES: usize = 128 * 128;
const BASIC_DATA: [u8; 16] = [
    162, 160, 208, 235, 229, 185, 51, 68, 135, 192, 104, 182, 183, 38, 153, 199,
];

fn crc32(bytes: &[u8]) -> [u8; 4] {
    let mut crc = !0u32;
    for &byte in bytes {
        crc ^= u32::from(byte);
        for _ in 0..8 {
            crc = (crc >> 1) ^ (0xedb88320 & (0u32.wrapping_sub(crc & 1)));
        }
    }
    (!crc).to_le_bytes()
}

pub fn tables(capacity: u64, sectors: u32, mut ids: [u8; 32]) -> (Vec<u8>, Vec<u8>) {
    let last = capacity / 512 - 1;
    for guid in ids.chunks_exact_mut(16) {
        guid[7] = guid[7] & 15 | 0x40;
        guid[8] = guid[8] & 63 | 0x80;
    }
    let mut entries = vec![0; ENTRY_BYTES];
    entries[..16].copy_from_slice(&BASIC_DATA);
    entries[16..32].copy_from_slice(&ids[16..]);
    entries[32..40].copy_from_slice(&u64::from(START).to_le_bytes());
    entries[40..48].copy_from_slice(&u64::from(START + sectors - 1).to_le_bytes());
    let mut header = [0; 512];
    header[..8].copy_from_slice(b"EFI PART");
    header[10] = 1;
    header[12] = 92;
    header[40..48].copy_from_slice(&34u64.to_le_bytes());
    header[48..56].copy_from_slice(&(last - 33).to_le_bytes());
    header[56..72].copy_from_slice(&ids[..16]);
    header[80] = 128;
    header[84] = 128;
    header[88..92].copy_from_slice(&crc32(&entries));
    let make = |here: u64, other: u64, table: u64| {
        let mut h = header;
        h[24..32].copy_from_slice(&here.to_le_bytes());
        h[32..40].copy_from_slice(&other.to_le_bytes());
        h[72..80].copy_from_slice(&table.to_le_bytes());
        let crc = crc32(&h[..92]);
        h[16..20].copy_from_slice(&crc);
        h
    };
    let mut head = vec![0; 512];
    head[446..454].copy_from_slice(&[0, 0, 2, 0, 0xee, 255, 255, 255]);
    head[454] = 1;
    head[458..462].copy_from_slice(&(last as u32).to_le_bytes());
    head[510..].copy_from_slice(&[0x55, 0xaa]);
    head.extend(make(1, last, 2));
    head.extend(&entries);
    // Reserve the final MiB for backup GPT. Start on a 4 KiB boundary
    // even on sticks with an odd number of 512-byte logical sectors.
    let mut tail = vec![0; 4096 - 512 + (capacity % 4096) as usize];
    tail.extend(entries);
    tail.extend(make(last, 1, last - 32));
    (head, tail)
}

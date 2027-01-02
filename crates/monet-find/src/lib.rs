//! Rank distinct, case-folded labels in the isolated Files search worker.
//! Inputs use Python's Unicode tables. UTF-8 byte order preserves code point
//! order, including surrogate-escaped filenames encoded with surrogatepass.
use std::{cmp::Ordering, slice};

fn number(bytes: &[u8]) -> (&[u8], &[u8]) {
    let end = bytes
        .iter()
        .position(|b| !b.is_ascii_digit())
        .unwrap_or(bytes.len());
    let start = bytes[..end].iter().position(|&b| b != b'0').unwrap_or(end);
    (&bytes[start..end], &bytes[end..])
}

// Match Python's tuple of alternating text and integer parts. A digit
// terminates the current text part, so "a2" precedes even "a!2".
fn natural(mut a: &[u8], mut b: &[u8]) -> Ordering {
    while let (Some(&x), Some(&y)) = (a.first(), b.first()) {
        match (x.is_ascii_digit(), y.is_ascii_digit()) {
            (true, true) => {
                let (left, rest_a) = number(a);
                let (right, rest_b) = number(b);
                // Compare without parsing into a fixed-width integer.
                let order = left.len().cmp(&right.len()).then_with(|| left.cmp(right));
                if order != Ordering::Equal {
                    return order;
                }
                a = rest_a;
                b = rest_b;
            }
            (true, false) => return Ordering::Less,
            (false, true) => return Ordering::Greater,
            (false, false) if x != y => return x.cmp(&y),
            _ => {
                a = &a[1..];
                b = &b[1..];
            }
        }
    }
    a.len().cmp(&b.len())
}

fn rank(data: &[u8], ranks: &mut [u32]) -> bool {
    let mut labels = Vec::with_capacity(ranks.len());
    for label in data.split(|&byte| byte == 0) {
        if labels.len() == ranks.len() {
            return false;
        }
        labels.push((labels.len(), label));
    }
    if labels.len() != ranks.len() {
        return false;
    }
    // The caller supplies raw lexical order as the tiebreaker. Keep it
    // stable when case folding or leading zeroes make two labels equal.
    labels.sort_by(|a, b| natural(a.1, b.1));
    for (position, (index, _)) in labels.into_iter().enumerate() {
        ranks[index] = position as u32;
    }
    true
}

/// Fill one rank per NUL-separated label. Reject inconsistent counts before
/// writing any ranks. The caller retains ownership of both buffers.
///
/// # Safety
/// For the duration of this call, data must point to len readable bytes and
/// ranks to count initialized, aligned, exclusively writable u32s. The two
/// buffers must not overlap.
#[no_mangle]
pub unsafe extern "C" fn monet_find_ranks_v1(
    data: *const u8,
    len: usize,
    ranks: *mut u32,
    count: usize,
) -> bool {
    if data.is_null() || ranks.is_null() || !(1..=60_000).contains(&count) || len > 32 * 1024 * 1024
    {
        return false;
    }
    // SAFETY: the ctypes caller passes a bytes object and a separate u32
    // array with their exact lengths. Neither slice escapes this call.
    unsafe {
        rank(
            slice::from_raw_parts(data, len),
            slice::from_raw_parts_mut(ranks, count),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn leading_zeroes_tie_only_when_the_remaining_parts_also_match() {
        let mut ranks = [0; 6];
        assert!(rank(b"v010\0v02b\0v10\0v2a\0v2b\0v!1", &mut ranks));
        assert_eq!(ranks, [3, 1, 4, 0, 2, 5]);
    }

    #[test]
    fn empty_parent_zero_and_long_runs() {
        let mut ranks = [0; 5];
        assert!(rank(b"\0a\0a0\0a00\0a0b", &mut ranks));
        assert_eq!(ranks, [0, 1, 2, 3, 4]);
        assert_eq!(natural(&[b'9'; 254], &[b'1'; 255]), Ordering::Less);
        assert_eq!(natural(b"0000000", b"0"), Ordering::Equal);
    }

    #[test]
    fn mismatched_input_leaves_output_untouched() {
        let mut ranks = [77; 2];
        assert!(!rank(b"a", &mut ranks));
        assert!(!rank(b"a\0b\0c", &mut ranks));
        assert_eq!(ranks, [77; 2]);
    }
}

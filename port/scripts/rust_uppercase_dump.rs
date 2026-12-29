// Dumps Rust's `char::is_uppercase` (the Unicode `Uppercase` property) for `gest.rust_str`.
// Build with the toolchain that built the oracle (rustc 1.95.0):
//   rustc +1.95.0 -O -o dump port/scripts/rust_uppercase_dump.rs && ./dump > dump.txt
// One line per maximal run of uppercase code points: `<LO HEX> <HI HEX>`, inclusive.
use std::io::Write;

fn main() {
    let out = std::io::stdout();
    let mut w = std::io::BufWriter::new(out.lock());
    let mut start: Option<u32> = None;
    for cp in 0u32..=0x110000 {
        let upper = char::from_u32(cp).map_or(false, |c| c.is_uppercase());
        match (upper, start) {
            (true, None) => start = Some(cp),
            (false, Some(lo)) => {
                writeln!(w, "{:X} {:X}", lo, cp - 1).unwrap();
                start = None;
            }
            _ => {}
        }
    }
}

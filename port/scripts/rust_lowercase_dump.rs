// Dumps how Rust's `str::to_lowercase` treats every code point, for `gest.rust_str`.
// Build with the toolchain that built the oracle (rustc 1.95.0):
//   rustc +1.95.0 -O -o dump port/scripts/rust_lowercase_dump.rs && ./dump > dump.txt
// One line per code point whose behaviour is not the default:
//   <HEX> <lower> <p1><p2><p3>
// <lower> is `=` when `c.to_lowercase()` is `c`, else the hex of each result char joined by `,`.
// p1: "{c}Σ" lowercases to a final `ς`; p2: "A{c}Σ" does; p3: "AΣ{c}" does. These three probes
// expose the Case_Ignorable and Cased tables that Final_Sigma uses. The default is `= 001`.
use std::io::Write;

fn ends_final(s: String) -> u8 {
    if s.to_lowercase().ends_with('ς') { b'1' } else { b'0' }
}

fn main() {
    let out = std::io::stdout();
    let mut w = std::io::BufWriter::new(out.lock());
    for cp in 0u32..=0x10FFFF {
        let Some(c) = char::from_u32(cp) else { continue };
        let lower: Vec<char> = c.to_string().to_lowercase().chars().collect();
        let l = if lower.len() == 1 && lower[0] == c {
            "=".to_string()
        } else {
            lower.iter().map(|x| format!("{:X}", *x as u32)).collect::<Vec<_>>().join(",")
        };
        let p1 = ends_final(format!("{c}Σ"));
        let p2 = ends_final(format!("A{c}Σ"));
        let mut p3s = String::from("AΣ");
        p3s.push(c);
        let p3 = if p3s.to_lowercase().starts_with("aς") { b'1' } else { b'0' };
        let flags = [p1, p2, p3];
        if l == "=" && &flags == b"001" {
            continue;
        }
        writeln!(w, "{:X} {} {}", cp, l, std::str::from_utf8(&flags).unwrap()).unwrap();
    }
}

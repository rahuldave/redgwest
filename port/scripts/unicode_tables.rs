// Prints, for every code point, how rustc's own std writes it with `{:?}`:
//   E c esc      format!("{:?}") escapes c inside a str (the escape follows)
// port/scripts/unicode_tables.py reads the output and writes the table of rust_debug.blood
// (namespace gest.rust_debug). With the argument `vectors` it prints test strings instead.
fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{:02x}", x)).collect()
}

// `vectors`: deterministic test strings, one per line as hex fields: the bytes, their
// `to_lowercase` (valid UTF-8 only, else `-`), `{:?}` of the str (else `-`), `{:?}` of the OsStr.
fn vectors() {
    use std::os::unix::ffi::OsStrExt;
    let pool: Vec<u32> = vec![
        0x41, 0x61, 0x27, 0x22, 0x5c, 0x2e, 0x5f, 0x20, 0x0, 0x9, 0xa, 0xd, 0x1, 0x7f, 0xad, 0xa0,
        0x3a3, 0x3c3, 0x391, 0x130, 0x131, 0x301, 0x307, 0x345, 0x2bc, 0x200b, 0x200d, 0x2028, 0xfeff,
        0xffff, 0x1f600, 0x212a, 0x212b, 0x1e9e, 0xdf, 0x1c5, 0x10400, 0xe9, 0xc9, 0x4e2d, 0xe0100,
        0x10ffff, 0x5b, 0x3a, 0x2019, 0xb7, 0x1f3fb, 0x0345, 0x1d6e, 0x2c00, 0xa7aa, 0x13a0, 0xab70,
    ];
    let bad: Vec<Vec<u8>> = vec![vec![0xff], vec![0xc3], vec![0xe2, 0x82], vec![0xf0, 0x9f, 0x98], vec![0xed, 0xa0, 0x80],
        vec![0xc0, 0x80], vec![0xf4, 0x90, 0x80, 0x80], vec![0x80], vec![0xe0, 0x80, 0x80]];
    let mut seed: u64 = 0x9e3779b97f4a7c15;
    let mut next = |n: u64| { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; seed % n };
    for i in 0..3000 {
        let len = next(8) + 1;
        let mut b: Vec<u8> = Vec::new();
        for _ in 0..len {
            if i % 3 == 0 && next(6) == 0 {
                b.extend(&bad[next(bad.len() as u64) as usize]);
            } else {
                let c = if next(4) == 0 {
                    loop { if let Some(c) = char::from_u32(next(0x110000) as u32) { break c } }
                } else {
                    char::from_u32(pool[next(pool.len() as u64) as usize]).unwrap()
                };
                let mut t = [0u8; 4];
                b.extend(c.encode_utf8(&mut t).as_bytes());
            }
        }
        let os = std::ffi::OsStr::from_bytes(&b);
        let (lo, dbg) = match std::str::from_utf8(&b) {
            Ok(s) => (hex(s.to_lowercase().as_bytes()), hex(format!("{:?}", s).as_bytes())),
            Err(_) => ("-".to_string(), "-".to_string()),
        };
        println!("{}\t{}\t{}\t{}", hex(&b), lo, dbg, hex(format!("{:?}", os).as_bytes()));
    }
}

fn main() {
    if std::env::args().nth(1).as_deref() == Some("vectors") {
        return vectors();
    }
    for u in 0u32..=0x10FFFF {
        let Some(c) = char::from_u32(u) else { continue };
        let mid = format!("{:?}", format!("a{c}"));
        if mid != format!("\"a{c}\"") {
            println!("E {:x} {}", u, &mid[2..mid.len() - 1]);
        }
        let start = format!("{:?}", c.to_string());
        assert_eq!(start != format!("\"{c}\""), mid != format!("\"a{c}\""), "position-dependent escape");
    }
}

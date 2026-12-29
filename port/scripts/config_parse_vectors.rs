// port/scripts/config_parse_vectors.py builds and runs this program. Reads hex-encoded UTF-8 strings, one per line; prints, tab-separated:
// hex, i64 parse ("-" or value), f64 parse ("-" or bits hex), trim (hex), bool parse ("-", "t", "f"), level ("-" or 0-5)
use std::io::{self, BufRead, Write};
fn unhex(s: &str) -> Vec<u8> { (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i+2], 16).unwrap()).collect() }
fn hex(b: &[u8]) -> String { b.iter().map(|x| format!("{:02x}", x)).collect() }
const T: [&str; 6] = ["true", "1", "yes", "y", "on", "enabled"];
const F: [&str; 6] = ["false", "0", "no", "n", "off", "disabled"];
fn main() {
    let stdin = io::stdin(); let mut out = io::BufWriter::new(io::stdout());
    for line in stdin.lock().lines() {
        let line = line.unwrap(); let s = String::from_utf8(unhex(line.trim())).unwrap();
        let i = s.parse::<i64>().map(|v| v.to_string()).unwrap_or("-".into());
        let f = s.parse::<f64>().map(|v| format!("{:016x}", v.to_bits())).unwrap_or("-".into());
        let t = s.trim();
        let b = if t.is_empty() { "f" } else if T.iter().any(|x| x.eq_ignore_ascii_case(t)) { "t" } else if F.iter().any(|x| x.eq_ignore_ascii_case(t)) { "f" } else { "-" };
        let l = match t.to_ascii_lowercase().as_ref() { "off"|"0" => "0", "error"|"1" => "1", "warn"|"2" => "2", "info"|"3" => "3", "debug"|"4" => "4", "trace"|"5" => "5", _ => "-" };
        writeln!(out, "{}\t{}\t{}\t{}\t{}\t{}", line.trim(), i, f, hex(t.as_bytes()), b, l).unwrap();
    }
}

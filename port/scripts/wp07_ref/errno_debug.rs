// Prints, for each errno 1..=200, `Debug` of `io::Error::from_raw_os_error(n)` as Rust's std
// formats it on this OS: `n<TAB>Os { code: n, kind: .., message: ".." }`.
fn main() {
    for n in 1..=200 {
        println!("{}\t{:?}", n, std::io::Error::from_raw_os_error(n));
    }
}

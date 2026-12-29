# WP07 reference programs

These tools make the test data for the update check's proxy and redirect code. Each one uses the
crates that gest 0.6.0 uses, at the versions in gest's `Cargo.lock`. Nothing here goes on the
network.

## What is here

- `src/main.rs` builds the program `rref`.
  - `rref proxy` reads proxy environments and prints what reqwest logs and connects to. It uses
    hyper-util 0.1.21, http 1.5 and rustls-pki-types 1.16.
  - `rref url` reads redirect `Location` values and next-page links. It prints the request that
    reqwest makes next. It uses url 2.5.8 and http 1.5.
- `gen/proxygen.py` and `gen/urlgen.py` make random cases. Each takes a seed and a count.
- `gen/proxy_tsv.py` and `gen/url_tsv.py` join cases and answers into the TSV files the tests
  read.
- `errno_debug.rs` prints Rust's `Debug` of an OS error for each errno from 1 to 200.
  `errno_debug_macos.tsv` holds its output from rustc 1.95 on macOS, and
  `errno_debug_linux.tsv` its output from rustc 1.95 on Linux with glibc 2.44.

## Make the test data again

Run these commands from this folder. The build needs the crates in the local cargo cache.

```sh
cargo build --offline --release
python3 gen/proxygen.py 1 3000 > /tmp/p_in.jsonl
RREF_NO_DNS=1 target/release/rref proxy < /tmp/p_in.jsonl > /tmp/p_out.jsonl
python3 gen/proxy_tsv.py /tmp/p_in.jsonl /tmp/p_out.jsonl > ../../../cli/commands/version_proxy_cases.tsv
python3 gen/urlgen.py 7 2500 > /tmp/u_in.jsonl
target/release/rref url < /tmp/u_in.jsonl > /tmp/u_out.jsonl
python3 gen/url_tsv.py /tmp/u_in.jsonl /tmp/u_out.jsonl > ../../../cli/commands/version_url_cases.tsv
rustc -O errno_debug.rs -o /tmp/errno_debug && /tmp/errno_debug > errno_debug_macos.tsv   # errno_debug_linux.tsv on Linux
```

`RREF_NO_DNS=1` stops `rref` from looking up host names. The test compares the host and port,
not the addresses.

## The tests that read the data

- `extra::version::proxy_environments_match_hyper_util` reads `version_proxy_cases.tsv`.
- `extra::version::redirects_and_next_links_resolve_like_the_url_crate` reads
  `version_url_cases.tsv`.
- `extra::io::io_error_debug_follows_decode_error_kind` reads `errno_debug_macos.tsv` on macOS
  and `errno_debug_linux.tsv` on Linux.

For a bigger run, write more cases to the same file, run the test, and then restore the file.

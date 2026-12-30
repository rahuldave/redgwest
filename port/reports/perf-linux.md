# Speed of grest against Rust on Linux, after the memory fix

## Summary

The run compares the fixed port (`grest` with issue 26) with the Rust oracle on revenant. The
command-line tables are unchanged within the noise, apart from three rows that moved for both
binaries alike. The web server is slower on the pages with large bodies, and it holds much less
memory.

- **Web throughput.** Against the unfixed binary, on the same cores and in the same hour, the fix
  costs 9 % to 46 % of the requests a second on six of the nine pages of the global store. At 16
  clients the search page lost 46 %, `POST note` 39 %, the board 26 %, the dashboard 15 %, the
  artifact 14 % and `/tasks` 9 %. Task details, the iteration board and the local-mode pages did not
  change. The cost does not follow the size of the body. The dashboard body is 0.02 MB, but its
  handler allocates about 9 MB.
- **Web memory.** In the page benchmark the RSS of the unfixed binary was 91 MB to 376 MB, and that
  of the fixed binary 30 MB to 145 MB. In the main run Rust held 48 MB to 200 MB.
- **The cause of the slowdown is the 1 MiB thresholds, not the idle trim.** The unfixed binary with
  both thresholds set to 1 MiB by environment variables served the same requests a second as the
  fixed binary, within the noise, on every page.
- **The environment override costs nothing here.** The fixed binary with `GLIBC_TUNABLES` set served
  every page within the noise of the unfixed binary, apart from `/tasks` at 16 clients (6 %
  slower), and held 51 MB to 218 MB.
- **Against the earlier run** (`perf_linux_final.md`), Rust's web throughput also fell by 5 % to
  38 %. This run pinned the script, the servers and the clients to cores 8 to 15, and the earlier run
  records no pinning. So the change columns of the web table mix the setup with the fix. The table
  "unfixed against fixed" below is the clean comparison.

## Setup

- **Machine.** revenant, as in the header of the full table. The load average was 2.8 at the start
  and 4.4 at the end. Most of that load was this run. sshd refused some connections during the web
  part, which suggests that the machine was busy. Other users' processes used under 4 % of one core.
- **Command.** `taskset -c 8-15 python3 port/scripts/perf_compare.py oracle/gest-rust ./grest --out DIR`
  with the default options, in the private copy. The script needed no change for the rename. Its
  usage line already names `./grest`.
- **Binaries.** The oracle is gest 0.6.0, sha256 778ee62cf1e53662. The port is the fixed `grest`,
  da314226098fdf0a. The unfixed binary is the tree at 446abb1, built in the same copy.
- **Noise.** "Moved beyond noise" marks a change of a median larger than the larger noise of the two
  runs, or 5 %.

## What moved beyond the noise

- **`startup --help`, port +29 % (1.97 ms to 2.55 ms).** The fix does not touch `--help`. The shim of
  the issue 26 test shows that `--help` makes only the runtime's own `mallopt` calls and no trim. The
  other startup rows did not move. I did not find the cause, and a single rerun was not made.
- **Writes and small reads, both binaries 5 % to 16 % faster.** Both sides moved alike, so the
  ratios stayed. The likely cause is the pinning to 8 cores.
- **`local` writes and the YAML import, both binaries 25 % to 77 % slower.** Both sides moved, so
  the ratios stayed within 1.01 to 1.09. These rows write to disk, so the disk of the machine is the
  likely cause. The fix does not run outside `serve`.
- **Web pages.** See the summary and the tables below.

## Full table, with the change against `perf_linux_final.md`


Machine: AMD Ryzen 7 8745HS w/ Radeon 780M Graphics, 16 logical CPUs, 27.2 GB, Linux-7.2.15-4-omarchy-x86_64-with-glibc2.44. Load average at start 2.8, at end 4.4.

| binary | version | size MB | sha256 |
|---|---|---|---|
| rust `~/wp_mem2/oracle/gest-rust` | gest 0.6.0 (rahuldave) | 30.2 | 778ee62cf1e53662 |
| port `~/wp_mem2/grest` | grest 0.6.0 (rahuldave) | 7.6 | da314226098fdf0a |

Each row: 20 runs per binary in 2 rounds with alternating order. Times are wall-clock medians in ms. Ratio = port/rust (above 1: port slower). Noise = largest round-to-round change of one binary's median. A gap within max(noise, 5%) is 'same'. CPU = mean user+sys ms per run; RSS = peak MB.

| group | workload | rust median | port median | ratio | noise | verdict | rust mean / min / sd | port mean / min / sd | rust CPU | port CPU | rust RSS | port RSS | engine | rust change | port change | moved beyond noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| startup | --version | 2.01 | 2.04 | 1.02 | 5% | same (within noise) | 2.00 / 1.73 / 0.14 | 2.09 / 1.60 / 0.33 | 2.53 | 1.94 | 54.6 | 54.6 | internal | -8% | -4% | no |
| startup | --help | 2.04 | 2.55 | 1.25 | 3% | port slower x1.25 | 2.05 / 1.62 / 0.24 | 2.61 / 2.15 / 0.28 | 2.42 | 2.47 | 54.6 | 54.6 | internal | -3% | +29% | port +29% |
| startup | task list (empty project) | 3.61 | 3.81 | 1.05 | 10% | same (within noise) | 3.78 / 3.38 / 0.39 | 3.84 / 3.24 / 0.44 | 4.25 | 3.72 | 54.6 | 54.6 | internal | -7% | -1% | no |
| write | task create (1 task) | 4.08 | 4.10 | 1.01 | 9% | same (within noise) | 4.17 / 3.53 / 0.40 | 4.08 / 3.53 / 0.21 | 4.66 | 3.98 | 54.6 | 54.6 | internal | -5% | -4% | no |
| write | task create, 1000 in a loop (per op) | 4.80 | 4.49 | 0.94 | 1% | port faster x1.07 | 4.83 / 3.55 / 0.59 | 4.48 / 3.67 / 0.32 | 5.33 | 4.38 | 54.6 | 54.6 | internal | -16% | -6% | no |
| write | task note add | 5.79 | 5.96 | 1.03 | 5% | same (within noise) | 5.79 / 5.41 / 0.34 | 5.96 / 5.51 / 0.25 | 6.33 | 5.85 | 54.6 | 54.6 | internal | -6% | -4% | no |
| write | task tag | 3.82 | 4.05 | 1.06 | 3% | port slower x1.06 | 3.93 / 3.53 / 0.33 | 4.07 / 3.80 / 0.20 | 4.42 | 3.97 | 54.6 | 54.6 | internal | -12% | -8% | rust -12%, port -8% |
| write | task link (relates-to) | 3.99 | 4.06 | 1.02 | 1% | same (within noise) | 4.06 / 3.53 / 0.29 | 4.07 / 3.62 / 0.22 | 4.55 | 3.96 | 54.6 | 54.6 | internal | -13% | -11% | rust -13%, port -11% |
| write | task update --status | 4.04 | 4.11 | 1.02 | 0% | same (within noise) | 4.05 / 3.58 / 0.23 | 4.10 / 3.59 / 0.23 | 4.58 | 3.97 | 54.6 | 54.6 | internal | -14% | -8% | rust -14%, port -8% |
| write | artifact create (100 KB Markdown file) | 4.01 | 4.33 | 1.08 | 5% | port slower x1.08 | 4.13 / 3.64 / 0.36 | 4.31 / 3.77 / 0.19 | 4.63 | 4.21 | 54.6 | 54.6 | internal | -16% | -7% | rust -16% |
| write | iteration create | 3.75 | 3.90 | 1.04 | 3% | same (within noise) | 3.77 / 3.40 / 0.20 | 3.91 / 3.71 / 0.13 | 4.31 | 3.82 | 54.6 | 54.6 | internal | -12% | -4% | rust -12% |
| write | iteration add | 3.74 | 3.79 | 1.01 | 1% | same (within noise) | 3.77 / 3.44 / 0.22 | 3.83 / 3.39 / 0.18 | 4.30 | 3.73 | 54.6 | 54.6 | internal | -9% | -9% | rust -9%, port -9% |
| read 100 | task list | 4.27 | 4.68 | 1.10 | 1% | port slower x1.10 | 4.28 / 3.86 / 0.25 | 4.64 / 4.08 / 0.22 | 4.75 | 4.54 | 54.6 | 54.6 | internal | -10% | -4% | rust -10% |
| read 100 | task list --all | 4.40 | 4.69 | 1.06 | 1% | port slower x1.06 | 4.45 / 4.07 / 0.27 | 4.69 / 4.16 / 0.30 | 4.97 | 4.58 | 54.6 | 54.6 | internal | -11% | -9% | rust -11%, port -9% |
| read 100 | task list --json | 4.27 | 4.78 | 1.12 | 3% | port slower x1.12 | 4.25 / 3.79 / 0.27 | 4.78 / 4.36 / 0.18 | 4.76 | 4.65 | 54.6 | 54.6 | internal | -9% | -5% | rust -9% |
| read 100 | task show (2 notes) | 4.17 | 4.13 | 0.99 | 23% | same (within noise) | 4.33 / 3.62 / 0.61 | 4.26 / 3.50 / 0.52 | 4.72 | 4.10 | 54.6 | 54.6 | internal | -6% | -6% | no |
| read 100 | task show (200 notes) | 4.24 | 4.37 | 1.03 | 10% | same (within noise) | 4.26 / 3.85 / 0.25 | 4.56 / 3.85 / 0.48 | 4.66 | 4.41 | 54.6 | 54.6 | internal | -4% | -1% | no |
| read 100 | search alpha | 3.86 | 4.11 | 1.06 | 3% | port slower x1.06 | 3.93 / 3.56 / 0.24 | 4.14 / 3.91 / 0.18 | 4.47 | 4.02 | 54.6 | 54.6 | internal | -11% | -5% | rust -11% |
| read 100 | iteration status | 3.64 | 3.75 | 1.03 | 1% | same (within noise) | 3.66 / 3.31 / 0.24 | 3.81 / 3.35 / 0.31 | 4.16 | 3.70 | 54.6 | 54.6 | internal | -11% | -6% | rust -11%, port -6% |
| read 100 | iteration graph | 3.93 | 3.98 | 1.01 | 3% | same (within noise) | 3.94 / 3.48 / 0.28 | 4.02 / 3.64 / 0.20 | 4.45 | 3.91 | 54.6 | 54.6 | internal | -8% | -5% | rust -8%, port -5% |
| read 100 | artifact show (100 KB Markdown) | 7.23 | 10.4 | 1.44 | 1% | port slower x1.44 | 7.31 / 6.87 / 0.26 | 10.4 / 10.1 / 0.19 | 7.79 | 10.3 | 54.6 | 54.6 | internal | -12% | -6% | rust -12%, port -6% |
| read 5000 | task list | 101.0 | 37.9 | 0.38 | 2% | port faster x2.67 | 101.1 / 100.2 / 0.58 | 37.8 / 37.0 / 0.49 | 101.6 | 37.5 | 54.6 | 54.6 | internal | -2% | -3% | no |
| read 5000 | task list --all | 132.0 | 58.4 | 0.44 | 0% | port faster x2.26 | 132.3 / 130.7 / 1.57 | 58.6 / 57.5 / 0.90 | 132.7 | 58.1 | 54.6 | 54.6 | internal | -2% | -3% | no |
| read 5000 | task list --json | 56.0 | 46.5 | 0.83 | 0% | port faster x1.20 | 56.0 / 55.5 / 0.30 | 46.5 / 45.7 / 0.47 | 56.7 | 46.1 | 54.6 | 54.6 | internal | -1% | -3% | no |
| read 5000 | task show (2 notes) | 70.7 | 10.1 | 0.14 | 1% | port faster x7.03 | 70.8 / 70.1 / 0.51 | 10.1 / 9.63 / 0.25 | 71.3 | 9.97 | 54.6 | 54.6 | internal | -3% | -7% | port -7% |
| read 5000 | task show (200 notes) | 70.8 | 10.5 | 0.15 | 0% | port faster x6.72 | 70.9 / 70.3 / 0.51 | 10.5 / 10.1 / 0.22 | 71.6 | 10.3 | 54.6 | 54.6 | internal | -4% | -4% | no |
| read 5000 | search alpha | 76.1 | 19.7 | 0.26 | 0% | port faster x3.86 | 76.1 / 75.4 / 0.40 | 19.7 / 19.2 / 0.24 | 76.7 | 19.4 | 54.6 | 54.6 | internal | -2% | -7% | port -7% |
| read 5000 | iteration status | 4.23 | 4.34 | 1.03 | 12% | same (within noise) | 4.25 / 3.89 / 0.27 | 4.37 / 3.49 / 0.46 | 4.69 | 4.19 | 54.6 | 54.6 | internal | +3% | +11% | no |
| read 5000 | iteration graph | 4.33 | 4.09 | 0.95 | 11% | same (within noise) | 4.44 / 3.70 / 0.46 | 4.11 / 3.58 / 0.27 | 4.90 | 4.00 | 54.6 | 54.6 | internal | +1% | -9% | no |
| read 5000 | artifact show (100 KB Markdown) | 7.38 | 10.4 | 1.42 | 4% | port slower x1.42 | 7.39 / 6.83 / 0.32 | 10.4 / 9.68 / 0.26 | 7.90 | 10.3 | 54.6 | 54.6 | internal | -7% | -7% | rust -7%, port -7% |
| read 50000 | task list | 7546.8 | 376.0 | 0.05 | 1% | port faster x20.07 | 7536.9 / 7460.3 / 50.7 | 375.8 / 374.1 / 1.18 | 7513.4 | 374.1 | 103.8 | 103.8 | internal | +1% | -0% | no |
| read 50000 | task list --all | - | - | - | - | skipped: gest-rust exit 74 | | | | | | | | - | - | no |
| read 50000 | task list --json | 3022.8 | 1083.0 | 0.36 | 0% | port faster x2.79 | 3022.0 / 3012.5 / 6.11 | 1083.2 / 1080.2 / 2.79 | 3013.9 | 1079.1 | 103.8 | 177.5 | internal | +0% | +2% | no |
| read 50000 | task show (2 notes) | 6427.5 | 66.8 | 0.01 | 1% | port faster x96.25 | 6429.0 / 6350.7 / 66.2 | 67.4 / 66.3 / 1.28 | 6407.6 | 66.8 | 103.8 | 103.8 | internal | +0% | -1% | no |
| read 50000 | task show (200 notes) | 6419.7 | 66.8 | 0.01 | 1% | port faster x96.15 | 6435.0 / 6372.1 / 65.3 | 66.8 / 66.0 / 0.79 | 6414.7 | 66.3 | 103.8 | 103.8 | internal | -0% | -2% | no |
| read 50000 | search alpha | 6538.6 | 178.8 | 0.03 | 1% | port faster x36.56 | 6542.1 / 6479.3 / 44.9 | 178.3 / 175.2 / 2.40 | 6520.6 | 177.2 | 103.8 | 103.8 | internal | +1% | +2% | no |
| read 50000 | iteration status | 3.91 | 3.92 | 1.00 | 3% | same (within noise) | 3.91 / 3.36 / 0.25 | 3.94 / 3.49 / 0.29 | 4.45 | 3.83 | 103.8 | 103.8 | internal | -9% | -0% | rust -9% |
| read 50000 | iteration graph | 4.02 | 4.14 | 1.03 | 1% | same (within noise) | 4.04 / 3.55 / 0.27 | 4.21 / 3.93 / 0.28 | 4.60 | 4.06 | 103.8 | 103.8 | internal | -9% | -5% | rust -9%, port -5% |
| read 50000 | artifact show (100 KB Markdown) | 7.16 | 10.6 | 1.48 | 2% | port slower x1.48 | 7.24 / 6.84 / 0.31 | 10.9 / 10.4 / 0.78 | 7.75 | 10.7 | 103.8 | 103.8 | internal | -10% | -6% | rust -10%, port -6% |
| local | task list (1,000 tasks, YAML in sync) | 151.0 | 167.2 | 1.11 | 1% | port slower x1.11 | 151.1 / 148.2 / 1.90 | 166.9 / 162.9 / 1.71 | 151.4 | 165.9 | 103.8 | 103.8 | internal | -0% | +1% | no |
| local | task show | 206.1 | 161.7 | 0.78 | 69% | same (within noise) | 216.4 / 144.2 / 72.0 | 171.8 / 159.9 / 34.4 | 214.6 | 170.7 | 103.8 | 103.8 | internal | +40% | +1% | no |
| local | task create (export to YAML) | 263.2 | 241.4 | 0.92 | 21% | same (within noise) | 255.5 / 185.9 / 35.3 | 247.2 / 203.9 / 30.6 | 252.2 | 245.5 | 103.8 | 103.8 | internal | +77% | +48% | rust +77%, port +48% |
| local | task note add | 248.2 | 271.7 | 1.09 | 7% | port slower x1.09 | 240.2 / 192.8 / 27.3 | 264.8 / 214.0 / 36.4 | 238.6 | 262.7 | 103.8 | 103.8 | internal | +69% | +67% | rust +69%, port +67% |
| local | task list, import from YAML (no db) | 300.6 | 302.8 | 1.01 | 6% | same (within noise) | 303.0 / 273.6 / 20.2 | 310.8 / 282.5 / 26.8 | 300.6 | 308.6 | 103.8 | 103.8 | internal | +33% | +25% | rust +33%, port +25% |

### Web server (global store, 5000 tasks)

Time to first 200 on `GET /` after start: rust median 36.0 ms (min 31.1), port median 55.2 ms (min 43.8), 10 starts each.

| page | clients | rust p50 / p95 / p99 ms | rust req/s | port p50 / p95 / p99 ms | port req/s | p50 ratio | noise | verdict | rust RSS | port RSS | errors | rust req/s change | port req/s change | port RSS change | p50 ratio before |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dashboard / | 1 | 8.28 / 16.0 / 16.6 | 97 | 17.4 / 33.1 / 36.2 | 46 | 2.10 | 58% | port slower x2.10 | 47.5 | 71.9 | 0/0 | -22% | -36% | -52% | 1.74 |
| dashboard / | 16 | 25.4 / 69.1 / 86.1 | 453 | 59.7 / 137.0 / 156.3 | 210 | 2.36 | 81% | port slower x2.36 | 81.0 | 89.5 | 0/0 | -38% | -54% | -52% | 1.51 |
| task list /tasks | 1 | 112.5 / 161.5 / 169.1 | 8 | 95.6 / 167.4 / 176.9 | 8 | 0.85 | 50% | same (within noise) | 96.8 | 82.2 | 0/0 | -11% | -47% | -85% | 0.57 |
| task list /tasks | 16 | 318.2 / 936.2 / 1131.3 | 39 | 310.4 / 746.5 / 919.5 | 38 | 0.98 | 79% | same (within noise) | 199.9 | 154.6 | 0/0 | -28% | +9% | -76% | 1.59 |
| task detail (2 notes) | 1 | 2.39 / 5.14 / 5.44 | 316 | 3.40 / 5.69 / 7.31 | 253 | 1.42 | 70% | same (within noise) | 138.0 | 48.6 | 0/0 | -26% | -20% | -92% | 1.35 |
| task detail (2 notes) | 16 | 14.1 / 37.9 / 45.1 | 827 | 10.3 / 22.9 / 26.4 | 1215 | 0.73 | 80% | same (within noise) | 138.0 | 39.9 | 0/0 | -13% | -7% | -94% | 0.76 |
| task detail (500 notes) | 1 | 6.76 / 13.1 / 13.5 | 116 | 8.71 / 17.3 / 20.1 | 90 | 1.29 | 60% | same (within noise) | 138.0 | 63.1 | 0/0 | -21% | -22% | -90% | 1.23 |
| task detail (500 notes) | 16 | 25.4 / 76.3 / 95.9 | 435 | 23.0 / 59.1 / 76.3 | 523 | 0.90 | 90% | same (within noise) | 123.6 | 62.0 | 0/0 | -20% | -33% | -90% | 0.70 |
| search ?q=alpha | 1 | 11.3 / 22.3 / 23.1 | 69 | 33.0 / 56.7 / 59.0 | 26 | 2.92 | 62% | port slower x2.92 | 146.2 | 91.5 | 0/0 | -22% | -55% | -85% | 1.54 |
| search ?q=alpha | 16 | 39.1 / 104.9 / 124.8 | 298 | 143.9 / 220.9 / 265.8 | 101 | 3.68 | 80% | port slower x3.68 | 177.8 | 127.8 | 0/0 | -35% | -57% | -80% | 1.97 |
| kanban /tasks/board | 1 | 9.48 / 18.8 / 19.7 | 83 | 24.5 / 41.9 / 46.4 | 35 | 2.59 | 59% | port slower x2.59 | 177.8 | 90.2 | 0/0 | -21% | -45% | -85% | 1.63 |
| kanban /tasks/board | 16 | 31.0 / 76.6 / 94.2 | 385 | 76.5 / 106.7 / 121.8 | 201 | 2.47 | 73% | port slower x2.47 | 177.8 | 106.0 | 0/0 | -33% | -42% | -83% | 1.64 |
| iteration board | 1 | 0.58 / 1.55 / 1.90 | 1226 | 0.77 / 0.97 / 1.07 | 1271 | 1.33 | 82% | same (within noise) | 177.8 | 85.8 | 0/0 | -27% | -5% | -86% | 1.28 |
| iteration board | 16 | 3.41 / 11.6 / 14.8 | 3187 | 3.50 / 4.56 / 5.07 | 4445 | 1.03 | 98% | same (within noise) | 177.8 | 29.6 | 0/0 | -5% | +36% | -95% | 1.01 |
| artifact (100 KB md) | 1 | 3.02 / 6.48 / 7.91 | 239 | 6.31 / 7.46 / 9.07 | 156 | 2.09 | 67% | port slower x2.09 | 177.8 | 72.8 | 0/0 | -31% | -23% | -88% | 1.72 |
| artifact (100 KB md) | 16 | 14.2 / 36.1 / 45.3 | 818 | 19.7 / 27.9 / 31.1 | 777 | 1.39 | 71% | same (within noise) | 177.8 | 92.5 | 0/0 | -30% | -14% | -85% | 1.31 |
| POST note | 1 | 1.10 / 2.96 / 3.59 | 627 | 1.92 / 2.59 / 2.93 | 487 | 1.75 | 85% | same (within noise) | 177.8 | 37.8 | 0/0 | -30% | -45% | -94% | 1.03 |
| POST note | 16 | 18.0 / 39.6 / 42.9 | 654 | 30.0 / 34.8 / 35.9 | 523 | 1.66 | 69% | same (within noise) | 177.8 | 90.8 | 0/0 | -26% | -42% | -85% | 0.97 |

### Web server (local-mode store, 1,000 tasks)

Time to first 200 on `GET /` after start: rust median 126.7 ms (min 124.6), port median 132.3 ms (min 130.7), 10 starts each.

| page | clients | rust p50 / p95 / p99 ms | rust req/s | port p50 / p95 / p99 ms | port req/s | p50 ratio | noise | verdict | rust RSS | port RSS | errors | rust req/s change | port req/s change | port RSS change | p50 ratio before |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| task detail | 1 | 0.87 / 0.99 / 1.16 | 1125 | 1.24 / 1.47 / 1.58 | 810 | 1.43 | 3% | port slower x1.43 | 23.9 | 27.8 | 0/0 | +6% | +4% | -28% | 1.48 |
| task detail | 16 | 4.69 / 6.17 / 7.33 | 3304 | 5.31 / 11.7 / 14.8 | 2664 | 1.13 | 7% | port slower x1.13 | 33.5 | 28.4 | 0/0 | +38% | +21% | -35% | 1.11 |
| POST note (local mode) | 1 | 160.3 / 164.8 / 165.3 | 6 | 181.6 / 188.0 / 224.1 | 5 | 1.13 | 4% | port slower x1.13 | 34.6 | 28.0 | 0/0 | +0% | -17% | -41% | 1.08 |
| POST note (local mode) | 16 | 2550.5 / 2726.3 / 2782.4 | 6 | 2860.0 / 2997.2 / 3016.7 | 6 | 1.12 | 1% | port slower x1.12 | 38.6 | 38.3 | 0/0 | +0% | +0% | -36% | 1.09 |

## Unfixed against fixed, web only

The run used the same machine and the same pinning, 15 minutes after the main run. The command was
`perf_compare.py ./grest.base ./grest --names unfixed,fixed --only web`. "Unfixed" takes the place of
"rust" in the columns.

### Web server (global store, 5000 tasks)

Time to first 200 on `GET /` after start: unfixed median 31.0 ms (min 30.7), fixed median 32.7 ms (min 32.0), 10 starts each.

| page | clients | unfixed p50 / p95 / p99 ms | unfixed req/s | fixed p50 / p95 / p99 ms | fixed req/s | p50 ratio | noise | verdict | unfixed RSS | fixed RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dashboard / | 1 | 13.9 / 14.7 / 18.0 | 71 | 15.8 / 18.5 / 20.5 | 62 | 1.14 | 4% | fixed slower x1.14 | 91.4 | 70.6 | 0/0 |
| dashboard / | 16 | 37.1 / 41.8 / 48.3 | 424 | 44.2 / 49.2 / 53.2 | 359 | 1.19 | 5% | fixed slower x1.19 | 98.1 | 87.2 | 0/0 |
| task list /tasks | 1 | 64.2 / 67.9 / 69.7 | 15 | 72.2 / 77.1 / 78.8 | 14 | 1.12 | 2% | fixed slower x1.12 | 346.8 | 80.5 | 0/0 |
| task list /tasks | 16 | 228.9 / 261.3 / 306.4 | 67 | 249.2 / 299.0 / 341.2 | 61 | 1.09 | 6% | fixed slower x1.09 | 375.9 | 144.8 | 0/0 |
| task detail (2 notes) | 1 | 2.89 / 3.17 / 3.27 | 348 | 3.06 / 3.48 / 3.85 | 327 | 1.06 | 12% | same (within noise) | 360.8 | 49.4 | 0/0 |
| task detail (2 notes) | 16 | 9.76 / 11.1 / 11.5 | 1647 | 9.96 / 11.4 / 11.9 | 1616 | 1.02 | 6% | same (within noise) | 360.9 | 41.9 | 0/0 |
| task detail (500 notes) | 1 | 8.18 / 8.55 / 8.77 | 122 | 8.21 / 9.60 / 10.3 | 120 | 1.00 | 7% | same (within noise) | 360.8 | 61.1 | 0/0 |
| task detail (500 notes) | 16 | 19.7 / 22.5 / 25.3 | 800 | 19.9 / 21.6 / 23.3 | 798 | 1.01 | 3% | same (within noise) | 360.7 | 61.5 | 0/0 |
| search ?q=alpha | 1 | 17.5 / 18.1 / 18.4 | 57 | 27.3 / 30.2 / 33.9 | 36 | 1.56 | 3% | fixed slower x1.56 | 361.9 | 91.6 | 0/0 |
| search ?q=alpha | 16 | 57.6 / 67.5 / 73.1 | 273 | 107.1 / 135.1 / 147.7 | 148 | 1.86 | 9% | fixed slower x1.86 | 365.9 | 135.4 | 0/0 |
| kanban /tasks/board | 1 | 15.6 / 16.1 / 16.4 | 64 | 21.6 / 24.3 / 28.4 | 46 | 1.38 | 3% | fixed slower x1.38 | 361.8 | 91.5 | 0/0 |
| kanban /tasks/board | 16 | 45.0 / 50.9 / 54.9 | 350 | 60.5 / 72.2 / 84.7 | 259 | 1.34 | 2% | fixed slower x1.34 | 366.1 | 108.1 | 0/0 |
| iteration board | 1 | 0.67 / 0.86 / 0.90 | 1433 | 0.72 / 0.89 / 1.00 | 1383 | 1.07 | 8% | same (within noise) | 361.1 | 88.2 | 0/0 |
| iteration board | 16 | 3.31 / 3.98 / 4.67 | 4755 | 3.33 / 3.90 / 4.25 | 4751 | 1.01 | 4% | same (within noise) | 361.1 | 29.7 | 0/0 |
| artifact (100 KB md) | 1 | 4.80 / 5.16 / 5.43 | 209 | 6.09 / 6.96 / 7.87 | 162 | 1.27 | 2% | fixed slower x1.27 | 361.1 | 75.8 | 0/0 |
| artifact (100 KB md) | 16 | 15.3 / 17.8 / 19.4 | 1038 | 17.7 / 21.3 / 27.8 | 888 | 1.15 | 2% | fixed slower x1.15 | 360.7 | 89.2 | 0/0 |
| POST note | 1 | 1.10 / 1.41 / 1.63 | 876 | 1.78 / 2.15 / 2.47 | 545 | 1.62 | 4% | fixed slower x1.62 | 363.2 | 36.8 | 0/0 |
| POST note | 16 | 17.3 / 18.6 / 19.2 | 909 | 28.1 / 30.2 / 31.6 | 558 | 1.63 | 3% | fixed slower x1.63 | 363.6 | 90.8 | 0/0 |

### Web server (local-mode store, 1,000 tasks)

Time to first 200 on `GET /` after start: unfixed median 132.1 ms (min 130.2), fixed median 130.7 ms (min 129.8), 10 starts each.

| page | clients | unfixed p50 / p95 / p99 ms | unfixed req/s | fixed p50 / p95 / p99 ms | fixed req/s | p50 ratio | noise | verdict | unfixed RSS | fixed RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| task detail | 1 | 1.25 / 1.41 / 1.48 | 819 | 1.24 / 1.39 / 1.47 | 824 | 0.99 | 1% | same (within noise) | 29.4 | 27.9 | 0/0 |
| task detail | 16 | 4.81 / 5.45 / 5.82 | 3303 | 4.77 / 5.42 / 5.78 | 3328 | 0.99 | 1% | same (within noise) | 29.8 | 28.5 | 0/0 |
| POST note (local mode) | 1 | 172.9 / 175.1 / 181.3 | 6 | 171.9 / 174.0 / 174.7 | 6 | 0.99 | 1% | same (within noise) | 33.7 | 28.3 | 0/0 |
| POST note (local mode) | 16 | 2793.8 / 2806.1 / 2807.6 | 6 | 2763.3 / 2794.8 / 2797.4 | 6 | 0.99 | 1% | same (within noise) | 39.8 | 38.1 | 0/0 |

## Unfixed with 1 MiB thresholds by environment, against fixed

`grest.base_env` is a shell script that runs the unfixed binary with `MALLOC_MMAP_THRESHOLD_=1048576`
and `MALLOC_TRIM_THRESHOLD_=1048576`. The only difference left is the idle trim.

### Web server (global store, 5000 tasks)

Time to first 200 on `GET /` after start: unfixed1mib median 34.1 ms (min 32.1), fixed median 32.5 ms (min 31.4), 10 starts each.

| page | clients | unfixed1mib p50 / p95 / p99 ms | unfixed1mib req/s | fixed p50 / p95 / p99 ms | fixed req/s | p50 ratio | noise | verdict | unfixed1mib RSS | fixed RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dashboard / | 1 | 15.3 / 16.9 / 19.0 | 65 | 15.4 / 17.8 / 21.4 | 64 | 1.01 | 3% | same (within noise) | 72.0 | 71.1 | 0/0 |
| dashboard / | 16 | 43.2 / 47.7 / 49.8 | 368 | 43.5 / 50.7 / 67.1 | 361 | 1.01 | 2% | same (within noise) | 91.9 | 88.0 | 0/0 |
| task list /tasks | 1 | 69.2 / 72.4 / 74.8 | 14 | 69.6 / 73.6 / 74.8 | 14 | 1.01 | 1% | same (within noise) | 108.9 | 77.8 | 0/0 |
| task list /tasks | 16 | 244.5 / 272.0 / 321.4 | 63 | 246.3 / 281.7 / 336.6 | 63 | 1.01 | 2% | same (within noise) | 147.0 | 142.9 | 0/0 |
| task detail (2 notes) | 1 | 2.89 / 3.17 / 3.33 | 348 | 2.89 / 3.19 / 3.62 | 347 | 1.00 | 1% | same (within noise) | 97.4 | 47.2 | 0/0 |
| task detail (2 notes) | 16 | 9.82 / 11.1 / 11.5 | 1643 | 9.80 / 11.1 / 11.6 | 1645 | 1.00 | 2% | same (within noise) | 92.5 | 41.3 | 0/0 |
| task detail (500 notes) | 1 | 8.13 / 8.53 / 8.72 | 123 | 8.03 / 9.51 / 10.0 | 122 | 0.99 | 1% | same (within noise) | 93.1 | 64.2 | 0/0 |
| task detail (500 notes) | 16 | 19.5 / 21.6 / 23.0 | 811 | 19.5 / 21.7 / 23.5 | 810 | 1.00 | 1% | same (within noise) | 91.0 | 62.4 | 0/0 |
| search ?q=alpha | 1 | 26.5 / 27.5 / 29.1 | 38 | 26.6 / 29.5 / 33.4 | 37 | 1.00 | 1% | same (within noise) | 100.2 | 86.5 | 0/0 |
| search ?q=alpha | 16 | 101.6 / 129.7 / 141.5 | 157 | 108.1 / 134.8 / 144.5 | 147 | 1.06 | 6% | fixed slower x1.06 | 140.6 | 140.0 | 0/0 |
| kanban /tasks/board | 1 | 20.6 / 21.5 / 21.9 | 48 | 20.9 / 23.8 / 27.9 | 47 | 1.02 | 1% | same (within noise) | 93.8 | 92.8 | 0/0 |
| kanban /tasks/board | 16 | 59.9 / 72.4 / 81.3 | 263 | 59.3 / 70.5 / 81.1 | 265 | 0.99 | 2% | same (within noise) | 108.7 | 112.2 | 0/0 |
| iteration board | 1 | 0.68 / 0.86 / 0.90 | 1436 | 0.68 / 0.85 / 0.92 | 1434 | 1.00 | 3% | same (within noise) | 91.0 | 32.4 | 0/0 |
| iteration board | 16 | 3.23 / 3.73 / 4.01 | 4920 | 3.24 / 3.75 / 4.08 | 4896 | 1.00 | 2% | same (within noise) | 91.0 | 31.4 | 0/0 |
| artifact (100 KB md) | 1 | 6.05 / 6.41 / 6.53 | 167 | 6.09 / 7.03 / 8.01 | 162 | 1.01 | 6% | same (within noise) | 93.4 | 74.9 | 0/0 |
| artifact (100 KB md) | 16 | 17.5 / 20.5 / 22.0 | 902 | 17.5 / 20.7 / 22.4 | 903 | 1.00 | 1% | same (within noise) | 106.1 | 92.6 | 0/0 |
| POST note | 1 | 1.73 / 2.04 / 2.39 | 560 | 1.74 / 1.96 / 2.38 | 560 | 1.00 | 0% | same (within noise) | 92.6 | 36.5 | 0/0 |
| POST note | 16 | 27.6 / 29.6 / 30.5 | 569 | 27.8 / 50.5 / 70.2 | 524 | 1.01 | 3% | same (within noise) | 93.3 | 92.1 | 0/0 |

### Web server (local-mode store, 1,000 tasks)

Time to first 200 on `GET /` after start: unfixed1mib median 133.8 ms (min 130.0), fixed median 131.9 ms (min 130.1), 10 starts each.

| page | clients | unfixed1mib p50 / p95 / p99 ms | unfixed1mib req/s | fixed p50 / p95 / p99 ms | fixed req/s | p50 ratio | noise | verdict | unfixed1mib RSS | fixed RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| task detail | 1 | 1.23 / 1.39 / 1.44 | 828 | 1.24 / 1.40 / 1.49 | 818 | 1.01 | 0% | same (within noise) | 28.1 | 27.7 | 0/0 |
| task detail | 16 | 4.79 / 5.50 / 5.96 | 3306 | 4.73 / 5.37 / 5.70 | 3359 | 0.99 | 1% | same (within noise) | 28.5 | 28.3 | 0/0 |
| POST note (local mode) | 1 | 172.0 / 174.6 / 175.2 | 6 | 170.5 / 172.5 / 172.9 | 6 | 0.99 | 1% | same (within noise) | 32.4 | 28.0 | 0/0 |
| POST note (local mode) | 16 | 2764.1 / 2795.7 / 2799.0 | 6 | 2745.4 / 2766.0 / 2767.0 | 6 | 0.99 | 1% | same (within noise) | 38.3 | 38.0 | 0/0 |

## Unfixed against fixed with `GLIBC_TUNABLES` set

`grest.tun` is a shell script that runs the fixed binary with
`GLIBC_TUNABLES=glibc.malloc.tcache_count=7`, the setting that README.md names.

### Web server (global store, 5000 tasks)

Time to first 200 on `GET /` after start: unfixed median 30.6 ms (min 30.1), fixedtun median 34.1 ms (min 32.4), 10 starts each.

| page | clients | unfixed p50 / p95 / p99 ms | unfixed req/s | fixedtun p50 / p95 / p99 ms | fixedtun req/s | p50 ratio | noise | verdict | unfixed RSS | fixedtun RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| dashboard / | 1 | 13.8 / 14.4 / 17.9 | 72 | 13.9 / 16.0 / 18.8 | 71 | 1.01 | 1% | same (within noise) | 91.7 | 90.6 | 0/0 |
| dashboard / | 16 | 37.9 / 41.7 / 45.3 | 418 | 37.2 / 41.0 / 44.0 | 425 | 0.98 | 2% | same (within noise) | 100.1 | 97.2 | 0/0 |
| task list /tasks | 1 | 63.8 / 66.7 / 67.8 | 16 | 66.2 / 71.7 / 73.0 | 15 | 1.04 | 1% | same (within noise) | 344.6 | 107.4 | 0/0 |
| task list /tasks | 16 | 226.3 / 256.6 / 305.0 | 68 | 240.5 / 267.2 / 311.8 | 65 | 1.06 | 2% | fixedtun slower x1.06 | 389.7 | 213.5 | 0/0 |
| task detail (2 notes) | 1 | 2.88 / 3.17 / 3.26 | 349 | 2.88 / 3.19 / 3.62 | 348 | 1.00 | 3% | same (within noise) | 375.3 | 57.2 | 0/0 |
| task detail (2 notes) | 16 | 9.91 / 11.3 / 11.8 | 1628 | 9.93 / 11.1 / 11.6 | 1632 | 1.00 | 5% | same (within noise) | 375.4 | 51.1 | 0/0 |
| task detail (500 notes) | 1 | 8.03 / 8.65 / 9.21 | 123 | 8.03 / 9.40 / 9.99 | 122 | 1.00 | 3% | same (within noise) | 375.4 | 78.7 | 0/0 |
| task detail (500 notes) | 16 | 19.5 / 21.7 / 23.2 | 811 | 19.5 / 21.7 / 23.7 | 809 | 1.00 | 0% | same (within noise) | 375.3 | 75.6 | 0/0 |
| search ?q=alpha | 1 | 17.4 / 18.0 / 18.4 | 57 | 17.7 / 21.0 / 25.8 | 55 | 1.02 | 0% | same (within noise) | 376.6 | 207.5 | 0/0 |
| search ?q=alpha | 16 | 57.8 / 67.1 / 72.8 | 272 | 57.9 / 67.9 / 74.7 | 271 | 1.00 | 1% | same (within noise) | 380.8 | 214.0 | 0/0 |
| kanban /tasks/board | 1 | 15.5 / 16.2 / 16.6 | 64 | 15.6 / 18.3 / 23.5 | 63 | 1.00 | 0% | same (within noise) | 376.3 | 208.0 | 0/0 |
| kanban /tasks/board | 16 | 44.6 / 50.2 / 55.1 | 354 | 44.5 / 50.9 / 56.9 | 353 | 1.00 | 1% | same (within noise) | 381.1 | 211.2 | 0/0 |
| iteration board | 1 | 0.68 / 0.86 / 0.91 | 1424 | 0.69 / 0.87 / 0.92 | 1416 | 1.01 | 1% | same (within noise) | 375.1 | 136.7 | 0/0 |
| iteration board | 16 | 3.31 / 3.83 / 4.16 | 4796 | 3.38 / 3.89 / 4.19 | 4697 | 1.02 | 1% | same (within noise) | 375.1 | 135.1 | 0/0 |
| artifact (100 KB md) | 1 | 4.77 / 5.00 / 5.12 | 211 | 4.67 / 5.24 / 6.74 | 213 | 0.98 | 7% | same (within noise) | 375.1 | 190.6 | 0/0 |
| artifact (100 KB md) | 16 | 15.1 / 17.9 / 19.6 | 1047 | 14.8 / 17.5 / 19.1 | 1070 | 0.98 | 2% | same (within noise) | 374.7 | 217.8 | 0/0 |
| POST note | 1 | 1.10 / 1.39 / 1.61 | 875 | 1.11 / 1.26 / 1.60 | 877 | 1.00 | 1% | same (within noise) | 377.0 | 160.8 | 0/0 |
| POST note | 16 | 17.3 / 18.7 / 19.3 | 910 | 17.3 / 18.8 / 19.4 | 905 | 1.00 | 2% | same (within noise) | 377.5 | 215.7 | 0/0 |

### Web server (local-mode store, 1,000 tasks)

Time to first 200 on `GET /` after start: unfixed median 132.1 ms (min 129.9), fixedtun median 132.4 ms (min 130.5), 10 starts each.

| page | clients | unfixed p50 / p95 / p99 ms | unfixed req/s | fixedtun p50 / p95 / p99 ms | fixedtun req/s | p50 ratio | noise | verdict | unfixed RSS | fixedtun RSS | errors |
|---|---|---|---|---|---|---|---|---|---|---|---|
| task detail | 1 | 1.23 / 1.39 / 1.46 | 827 | 1.23 / 1.39 / 1.48 | 824 | 1.00 | 1% | same (within noise) | 29.2 | 27.6 | 0/0 |
| task detail | 16 | 4.81 / 5.50 / 6.06 | 3297 | 4.91 / 5.54 / 5.88 | 3234 | 1.02 | 1% | same (within noise) | 29.6 | 28.3 | 0/0 |
| POST note (local mode) | 1 | 172.2 / 174.7 / 175.3 | 6 | 170.1 / 171.7 / 172.4 | 6 | 0.99 | 0% | same (within noise) | 33.6 | 27.4 | 0/0 |
| POST note (local mode) | 16 | 2774.3 / 2819.8 / 2827.5 | 6 | 2745.0 / 2764.5 / 2773.3 | 6 | 0.99 | 0% | same (within noise) | 39.3 | 38.0 | 0/0 |

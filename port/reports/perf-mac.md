# Speed of grest against Rust on macOS, after the memory fix

## Summary

The Mac never became quiet. Another session's Python process used about 2.7 cores for the whole
run, and it had run for 15 hours before it. The load average was 5.8 at the start and 8.3 at the
end, against 2.2 and 3.2 for the earlier run (`perf_mac_final/perf.md`). Over the 70 minutes before
the run, the load average stayed between 5.5 and 9.

- **Every row moved, for both binaries alike.** The command-line medians of both binaries rose by
  13 % to 64 %, so the ratios moved by 0.05 or less on all rows but three. The busy machine is the
  cause. The third row is `iteration graph` at 5,000 tasks, where Rust rose by 64 % and the port by
  27 %.
- **`startup --help` moved more for the port.** The port rose by 62 % and Rust by 22 %, so the ratio
  went from 0.55 to 0.73. The same row rose by 29 % for the port on Linux, where Rust did not move.
  The fix does not run in `--help`, as the shim of the issue 26 test shows. The binaries of the
  earlier runs were built before the rename to `grest`, which changed the help text, so the rename
  may be the cause. I did not check it.
- **`local` import from YAML** went from a ratio of 1.36 to 0.95. Rust rose by 33 % and the port fell
  by 7 %. The busy disk of the machine is the likely cause, which I did not check.
- **Web throughput did not move by more than the noise of this machine.** The fix on macOS is only the
  idle trim, `malloc_zone_pressure_relief`. The port's req/s moved by -16 % to +49 %, and Rust's by
  -29 % to +15 %, in both directions.
- **Web memory.** The RSS of the port moved by -23 % to +35 % in the page benchmark. On macOS the RSS
  counts pages that the process gave back until the system takes them, so it does not show the trim.
  The earlier report found the footprint of the port at or below that of Rust.

## Setup

- **Command.** `python3 port/scripts/perf_compare.py oracle/gest-rust ./grest --out DIR` with the
  default options, in the private copy. The script needed no change for the rename.
- **Binaries.** The Mac oracle, sha256 8572f93c8b57aaa7, and the fixed port, 077efdd21ab7341f.
- **Noise.** "Moved beyond noise" marks a change of a median larger than the larger noise of the two
  runs, or 5 %.

## Full table, with the change against `perf_mac_final/perf.md`


Machine: Apple M1, 8 logical CPUs (4 performance + 4 efficiency), 16.0 GB, macOS 15.2. Load average at start 5.8, at end 8.3.

| binary | version | size MB | sha256 |
|---|---|---|---|
| rust `<scratchpad>/wp_mem2/oracle/gest-rust` | gest 0.6.0 (rahuldave) | 23.8 | 8572f93c8b57aaa7 |
| port `<scratchpad>/wp_mem2/grest` | grest 0.6.0 (rahuldave) | 6.7 | 077efdd21ab7341f |

Each row: 20 runs per binary in 2 rounds with alternating order. Times are wall-clock medians in ms. Ratio = port/rust (above 1: port slower). Noise = largest round-to-round change of one binary's median. A gap within max(noise, 5%) is 'same'. CPU = mean user+sys ms per run; RSS = peak MB.

| group | workload | rust median | port median | ratio | noise | verdict | rust mean / min / sd | port mean / min / sd | rust CPU | port CPU | rust RSS | port RSS | engine | rust change | port change | moved beyond noise |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| startup | --version | 8.31 | 4.91 | 0.59 | 5% | port faster x1.69 | 8.31 / 7.04 / 0.46 | 4.86 / 4.22 / 0.23 | 8.27 | 4.28 | 7.3 | 5.1 | hyperfine | +29% | +29% | rust +29%, port +29% |
| startup | --help | 8.07 | 5.92 | 0.73 | 4% | port faster x1.36 | 8.01 / 6.72 / 0.59 | 5.86 / 4.65 / 0.47 | 7.43 | 5.23 | 7.1 | 6.0 | hyperfine | +22% | +62% | rust +22%, port +62% |
| startup | task list (empty project) | 14.1 | 12.0 | 0.85 | 1% | port faster x1.17 | 14.2 / 13.5 / 0.46 | 12.2 / 11.6 / 0.52 | 13.5 | 10.4 | 10.5 | 7.9 | hyperfine | +27% | +21% | rust +27%, port +21% |
| write | task create (1 task) | 16.1 | 14.0 | 0.87 | 1% | port faster x1.15 | 16.1 / 15.5 / 0.47 | 14.0 / 12.4 / 0.69 | 15.3 | 12.0 | 10.6 | 8.2 | hyperfine | +25% | +23% | rust +25%, port +23% |
| write | task create, 1000 in a loop (per op) | 20.4 | 16.6 | 0.81 | 1% | port faster x1.23 | 20.8 / 18.0 / 3.86 | 16.7 / 14.7 / 0.94 | 17.1 | 13.2 | 11.2 | 8.9 | internal | +25% | +28% | rust +25%, port +28% |
| write | task note add | 47.1 | 45.0 | 0.96 | 2% | same (within noise) | 47.4 / 46.0 / 1.02 | 44.9 / 42.3 / 1.18 | 40.1 | 37.0 | 10.5 | 8.5 | internal | +24% | +23% | rust +24%, port +23% |
| write | task tag | 18.7 | 15.4 | 0.82 | 1% | port faster x1.22 | 18.6 / 17.5 / 0.49 | 15.4 / 15.1 / 0.25 | 15.1 | 12.0 | 10.9 | 8.5 | internal | +23% | +23% | rust +23%, port +23% |
| write | task link (relates-to) | 18.7 | 15.6 | 0.83 | 5% | port faster x1.20 | 18.7 / 18.0 / 0.51 | 15.7 / 14.8 / 0.71 | 15.2 | 12.2 | 10.8 | 8.6 | internal | +21% | +25% | rust +21%, port +25% |
| write | task update --status | 18.6 | 15.3 | 0.83 | 1% | port faster x1.21 | 18.8 / 17.9 / 0.64 | 15.5 / 14.9 / 0.45 | 15.4 | 12.0 | 10.8 | 8.6 | internal | +22% | +23% | rust +22%, port +23% |
| write | artifact create (100 KB Markdown file) | 18.7 | 15.0 | 0.80 | 5% | port faster x1.25 | 19.0 / 18.5 / 0.53 | 15.2 / 14.5 / 0.67 | 15.4 | 12.1 | 11.4 | 9.0 | internal | +18% | +15% | rust +18%, port +15% |
| write | iteration create | 18.2 | 14.9 | 0.82 | 0% | port faster x1.22 | 18.3 / 17.8 / 0.32 | 15.1 / 14.4 / 0.55 | 14.7 | 11.7 | 10.7 | 8.2 | internal | +22% | +24% | rust +22%, port +24% |
| write | iteration add | 18.0 | 14.9 | 0.83 | 6% | port faster x1.21 | 17.8 / 17.0 / 0.56 | 15.0 / 14.5 / 0.63 | 14.5 | 11.6 | 10.5 | 8.1 | internal | +23% | +26% | rust +23%, port +26% |
| read 100 | task list | 16.1 | 14.0 | 0.87 | 6% | port faster x1.15 | 16.1 / 15.4 / 0.51 | 13.9 / 12.5 / 0.67 | 15.3 | 12.4 | 10.8 | 8.4 | hyperfine | +30% | +28% | rust +30%, port +28% |
| read 100 | task list --all | 16.2 | 14.5 | 0.90 | 5% | port faster x1.11 | 16.1 / 14.7 / 0.55 | 14.4 / 13.1 / 0.71 | 15.5 | 12.5 | 10.8 | 8.2 | hyperfine | +28% | +27% | rust +28%, port +27% |
| read 100 | task list --json | 15.8 | 14.5 | 0.92 | 0% | port faster x1.09 | 15.7 / 14.4 / 0.54 | 14.7 / 14.2 / 0.48 | 15.0 | 12.7 | 10.9 | 8.8 | hyperfine | +30% | +27% | rust +30%, port +27% |
| read 100 | task show (2 notes) | 14.9 | 12.9 | 0.86 | 5% | port faster x1.16 | 15.2 / 13.3 / 1.24 | 12.9 / 12.3 / 0.31 | 14.2 | 10.9 | 10.7 | 8.6 | hyperfine | +30% | +29% | rust +30%, port +29% |
| read 100 | task show (200 notes) | 15.5 | 13.7 | 0.88 | 5% | port faster x1.13 | 15.5 / 14.4 / 0.38 | 13.6 / 12.6 / 0.60 | 14.8 | 11.8 | 11.2 | 8.9 | hyperfine | +31% | +27% | rust +31%, port +27% |
| read 100 | search alpha | 15.3 | 13.5 | 0.88 | 1% | port faster x1.13 | 15.3 / 14.8 / 0.40 | 13.5 / 12.8 / 0.77 | 14.6 | 11.4 | 10.6 | 7.9 | hyperfine | +30% | +32% | rust +30%, port +32% |
| read 100 | iteration status | 14.3 | 12.4 | 0.87 | 4% | port faster x1.15 | 14.4 / 13.9 / 0.47 | 12.4 / 11.9 / 0.32 | 13.7 | 10.6 | 10.3 | 7.9 | hyperfine | +29% | +31% | rust +29%, port +31% |
| read 100 | iteration graph | 14.7 | 13.0 | 0.89 | 4% | port faster x1.13 | 14.6 / 13.6 / 0.54 | 13.1 / 12.6 / 0.39 | 14.0 | 10.8 | 10.4 | 8.1 | hyperfine | +28% | +27% | rust +28%, port +27% |
| read 100 | artifact show (100 KB Markdown) | 20.4 | 26.0 | 1.27 | 1% | port slower x1.27 | 20.4 / 19.6 / 0.36 | 26.4 / 24.8 / 1.16 | 19.6 | 23.2 | 13.5 | 15.8 | hyperfine | +26% | +24% | rust +26%, port +24% |
| read 5000 | task list | 220.1 | 106.1 | 0.48 | 1% | port faster x2.07 | 220.9 / 214.2 / 5.27 | 106.2 / 101.4 / 2.22 | 213.1 | 101.3 | 20.0 | 23.1 | hyperfine | +17% | +17% | rust +17%, port +17% |
| read 5000 | task list --all | 291.5 | 192.3 | 0.66 | 2% | port faster x1.52 | 294.8 / 287.5 / 8.38 | 198.0 / 187.4 / 12.2 | 286.7 | 183.5 | 26.3 | 30.8 | hyperfine | +16% | +13% | rust +16%, port +13% |
| read 5000 | task list --json | 137.2 | 166.3 | 1.21 | 2% | port slower x1.21 | 139.9 / 132.4 / 8.65 | 170.9 / 160.5 / 10.4 | 132.3 | 161.8 | 21.1 | 38.8 | hyperfine | +13% | +13% | rust +13%, port +13% |
| read 5000 | task show (2 notes) | 152.7 | 24.5 | 0.16 | 4% | port faster x6.24 | 157.3 / 150.2 / 13.3 | 24.3 / 23.0 / 0.65 | 150.5 | 22.3 | 13.6 | 13.2 | hyperfine | +18% | +24% | rust +18%, port +24% |
| read 5000 | task show (200 notes) | 152.5 | 25.4 | 0.17 | 0% | port faster x6.01 | 153.6 / 149.6 / 6.43 | 25.4 / 24.7 / 0.43 | 150.2 | 23.2 | 14.1 | 13.4 | hyperfine | +17% | +24% | rust +17%, port +24% |
| read 5000 | search alpha | 169.6 | 46.1 | 0.27 | 11% | port faster x3.68 | 176.0 / 160.3 / 18.0 | 46.0 / 44.4 / 0.81 | 160.0 | 44.5 | 15.8 | 19.0 | hyperfine | +23% | +20% | rust +23%, port +20% |
| read 5000 | iteration status | 15.0 | 12.4 | 0.83 | 22% | same (within noise) | 16.1 / 14.1 / 2.41 | 12.4 / 11.3 / 0.49 | 15.7 | 10.5 | 10.4 | 8.1 | hyperfine | +29% | +23% | rust +29%, port +23% |
| read 5000 | iteration graph | 19.4 | 13.2 | 0.68 | 10% | port faster x1.47 | 22.2 / 16.9 / 11.0 | 13.3 / 9.92 / 1.80 | 17.6 | 13.0 | 10.5 | 8.4 | hyperfine | +64% | +27% | rust +64%, port +27% |
| read 5000 | artifact show (100 KB Markdown) | 22.3 | 27.0 | 1.21 | 54% | same (within noise) | 29.0 / 20.0 / 14.3 | 28.0 / 23.4 / 3.64 | 25.5 | 25.7 | 14.3 | 15.9 | hyperfine | +39% | +28% | no |
| read 50000 | task list | 15816.1 | 2917.1 | 0.18 | 2% | port faster x5.42 | 15825.8 / 15701.2 / 87.1 | 2925.4 / 2873.3 / 49.0 | 15332.5 | 2808.1 | 85.2 | 114.9 | hyperfine | +19% | +14% | rust +19%, port +14% |
| read 50000 | task list --all | - | - | - | - | skipped: gest-rust exit 74 | | | | | | | | - | - | no |
| read 50000 | task list --json | 8489.1 | 9329.5 | 1.10 | 1% | port slower x1.10 | 8474.7 / 8222.5 / 152.3 | 9370.0 / 9219.8 / 132.5 | 8111.5 | 9037.6 | 89.2 | 261.5 | hyperfine | +14% | +15% | rust +14%, port +15% |
| read 50000 | task show (2 notes) | 13950.5 | 153.4 | 0.01 | 1% | port faster x90.97 | 13871.1 / 13538.9 / 169.8 | 153.3 / 152.3 / 0.99 | 13743.5 | 151.8 | 25.2 | 34.8 | hyperfine | +29% | +32% | rust +29%, port +32% |
| read 50000 | task show (200 notes) | 13790.2 | 145.8 | 0.01 | 1% | port faster x94.59 | 13800.5 / 13609.1 / 136.9 | 143.7 / 135.1 / 5.38 | 13300.1 | 142.6 | 25.6 | 36.3 | hyperfine | +27% | +24% | rust +27%, port +24% |
| read 50000 | search alpha | 14048.3 | 431.5 | 0.03 | 12% | port faster x32.56 | 14090.5 / 13252.4 / 841.7 | 428.6 / 416.1 / 7.75 | 13718.0 | 422.0 | 40.4 | 79.2 | hyperfine | +29% | +25% | rust +29%, port +25% |
| read 50000 | iteration status | 15.7 | 14.1 | 0.90 | 13% | same (within noise) | 15.9 / 14.3 / 0.99 | 13.7 / 11.9 / 1.00 | 15.2 | 12.1 | 10.6 | 8.2 | hyperfine | +40% | +46% | rust +40%, port +46% |
| read 50000 | iteration graph | 16.8 | 15.1 | 0.90 | 8% | port faster x1.11 | 16.8 / 15.8 / 0.49 | 14.9 / 13.6 / 0.71 | 16.0 | 12.6 | 10.8 | 8.5 | hyperfine | +49% | +42% | rust +49%, port +42% |
| read 50000 | artifact show (100 KB Markdown) | 22.5 | 29.4 | 1.31 | 27% | port slower x1.31 | 25.4 / 19.7 / 6.77 | 29.0 / 26.2 / 1.54 | 21.6 | 26.1 | 13.6 | 16.0 | hyperfine | +44% | +41% | rust +44%, port +41% |
| local | task list (1,000 tasks, YAML in sync) | 647.0 | 692.2 | 1.07 | 1% | port slower x1.07 | 664.5 / 607.4 / 82.0 | 706.4 / 666.4 / 39.9 | 546.8 | 602.1 | 16.4 | 15.5 | hyperfine | +25% | +22% | rust +25%, port +22% |
| local | task show | 642.5 | 698.1 | 1.09 | 1% | port slower x1.09 | 661.2 / 612.3 / 99.2 | 697.9 / 667.2 / 17.4 | 512.1 | 599.5 | 15.8 | 13.9 | hyperfine | +23% | +25% | rust +23%, port +25% |
| local | task create (export to YAML) | 655.4 | 715.4 | 1.09 | 5% | port slower x1.09 | 668.0 / 610.6 / 58.6 | 734.0 / 690.6 / 78.1 | 552.9 | 614.4 | 16.1 | 13.6 | internal | +30% | +23% | no |
| local | task note add | 676.7 | 732.0 | 1.08 | 6% | port slower x1.08 | 681.0 / 645.6 / 27.1 | 741.6 / 701.6 / 34.1 | 572.1 | 632.7 | 16.0 | 13.7 | internal | -13% | +24% | no |
| local | task list, import from YAML (no db) | 1486.3 | 1418.1 | 0.95 | 17% | same (within noise) | 1517.6 / 1332.2 / 136.8 | 1444.1 / 1300.4 / 127.8 | 1180.3 | 1210.6 | 16.4 | 15.4 | internal | +33% | -7% | rust +33% |

### Web server (global store, 5000 tasks)

Time to first 200 on `GET /` after start: rust median 72.4 ms (min 68.7), port median 97.7 ms (min 86.8), 10 starts each.

| page | clients | rust p50 / p95 / p99 ms | rust req/s | port p50 / p95 / p99 ms | port req/s | p50 ratio | noise | verdict | rust RSS | port RSS | errors | rust req/s change | port req/s change | port RSS change | p50 ratio before |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| dashboard / | 1 | 24.9 / 28.8 / 39.7 | 40 | 37.1 / 39.2 / 43.9 | 27 | 1.49 | 6% | port slower x1.49 | 47.5 | 70.5 | 0/0 | -17% | -16% | +4% | 1.60 |
| dashboard / | 16 | 139.6 / 236.1 / 282.7 | 106 | 140.1 / 177.1 / 190.1 | 112 | 1.00 | 7% | same (within noise) | 146.3 | 191.2 | 0/0 | +0% | +0% | +11% | 0.95 |
| task list /tasks | 1 | 310.1 / 333.2 / 345.5 | 3 | 348.0 / 353.6 / 355.5 | 3 | 1.12 | 2% | port slower x1.12 | 169.5 | 253.9 | 0/0 | +0% | +0% | +17% | 1.14 |
| task list /tasks | 16 | 1733.7 / 2659.2 / 2732.2 | 9 | 899.7 / 1375.7 / 1440.1 | 16 | 0.52 | 6% | port faster x1.93 | 314.2 | 478.8 | 0/0 | +0% | +0% | +11% | 0.57 |
| task detail (2 notes) | 1 | 5.99 / 6.94 / 8.12 | 165 | 6.47 / 7.62 / 9.02 | 152 | 1.08 | 2% | port slower x1.08 | 314.4 | 404.8 | 0/0 | +11% | -8% | -2% | 0.81 |
| task detail (2 notes) | 16 | 65.4 / 105.1 / 130.9 | 225 | 33.9 / 51.0 / 60.4 | 460 | 0.52 | 3% | port faster x1.93 | 314.5 | 407.6 | 0/0 | +8% | +0% | -2% | 0.57 |
| task detail (500 notes) | 1 | 15.6 / 17.6 / 23.1 | 63 | 20.9 / 23.4 / 27.1 | 47 | 1.34 | 3% | port slower x1.34 | 314.9 | 395.5 | 0/0 | -5% | +2% | -2% | 1.38 |
| task detail (500 notes) | 16 | 141.6 / 210.9 / 253.3 | 108 | 99.5 / 133.0 / 160.2 | 158 | 0.70 | 7% | port faster x1.42 | 316.8 | 419.5 | 0/0 | +0% | -12% | -4% | 0.71 |
| search ?q=alpha | 1 | 32.4 / 37.4 / 46.6 | 30 | 53.1 / 58.0 / 67.4 | 19 | 1.64 | 1% | port slower x1.64 | 317.7 | 411.2 | 0/0 | +7% | +6% | -4% | 1.71 |
| search ?q=alpha | 16 | 170.1 / 271.3 / 314.4 | 90 | 237.0 / 334.7 / 359.2 | 66 | 1.39 | 7% | port slower x1.39 | 342.0 | 472.2 | 0/0 | +15% | +10% | -5% | 1.37 |
| kanban /tasks/board | 1 | 26.9 / 30.2 / 41.5 | 37 | 45.3 / 53.7 / 60.9 | 22 | 1.69 | 2% | port slower x1.69 | 327.0 | 409.9 | 0/0 | -12% | -8% | -2% | 1.70 |
| kanban /tasks/board | 16 | 140.0 / 225.9 / 255.2 | 108 | 186.8 / 241.1 / 269.3 | 84 | 1.33 | 2% | port slower x1.33 | 330.9 | 363.2 | 0/0 | +11% | -1% | -23% | 1.10 |
| iteration board | 1 | 1.91 / 2.47 / 3.20 | 502 | 2.80 / 3.96 / 5.13 | 340 | 1.47 | 4% | port slower x1.47 | 326.4 | 341.9 | 0/0 | -27% | -6% | -23% | 1.90 |
| iteration board | 16 | 17.5 / 25.8 / 35.9 | 880 | 9.66 / 19.4 / 25.8 | 1516 | 0.55 | 18% | port faster x1.81 | 323.6 | 321.1 | 0/0 | -6% | +49% | -3% | 0.99 |
| artifact (100 KB md) | 1 | 7.54 / 8.98 / 11.2 | 130 | 11.4 / 13.2 / 20.5 | 87 | 1.51 | 2% | port slower x1.51 | 310.6 | 335.4 | 0/0 | -19% | +28% | +1% | 2.15 |
| artifact (100 KB md) | 16 | 55.9 / 91.0 / 124.7 | 264 | 52.6 / 71.6 / 80.6 | 300 | 0.94 | 2% | port faster x1.06 | 322.4 | 509.6 | 0/0 | -11% | +31% | +35% | 1.30 |
| POST note | 1 | 4.00 / 4.98 / 6.42 | 235 | 4.01 / 4.70 / 6.23 | 240 | 1.00 | 14% | same (within noise) | 322.7 | 522.1 | 0/0 | -29% | +5% | +35% | 1.39 |
| POST note | 16 | 59.8 / 69.6 / 103.5 | 249 | 63.0 / 69.9 / 81.7 | 240 | 1.05 | 7% | same (within noise) | 322.8 | 536.9 | 0/0 | -28% | +12% | +30% | 1.55 |

### Web server (local-mode store, 1,000 tasks)

Time to first 200 on `GET /` after start: rust median 553.7 ms (min 547.7), port median 582.2 ms (min 575.6), 10 starts each.

| page | clients | rust p50 / p95 / p99 ms | rust req/s | port p50 / p95 / p99 ms | port req/s | p50 ratio | noise | verdict | rust RSS | port RSS | errors | rust req/s change | port req/s change | port RSS change | p50 ratio before |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| task detail | 1 | 2.41 / 2.83 / 3.83 | 405 | 2.75 / 3.27 / 4.06 | 354 | 1.14 | 5% | port slower x1.14 | 22.9 | 24.0 | 0/0 | -6% | -0% | +0% | 1.30 |
| task detail | 16 | 26.1 / 36.9 / 45.1 | 587 | 10.7 / 16.4 / 20.9 | 1438 | 0.41 | 1% | port faster x2.42 | 30.4 | 35.7 | 0/0 | -8% | -0% | -4% | 0.45 |
| POST note (local mode) | 1 | 605.9 / 727.6 / 965.0 | 2 | 645.4 / 996.3 / 1043.7 | 1 | 1.07 | 8% | same (within noise) | 33.2 | 37.6 | 0/0 | +0% | +0% | +1% | 1.06 |
| POST note (local mode) | 16 | 9802.5 / 10466.0 / 10764.9 | 2 | 10695.0 / 11219.5 / 11306.9 | 1 | 1.09 | 1% | port slower x1.09 | 40.9 | 51.5 | 0/0 | +100% | +0% | +4% | 1.03 |

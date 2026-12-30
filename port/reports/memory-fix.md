# The memory fix of `grest serve` (issue 26)

## Summary

`grest serve` on Linux now sets glibc's mmap threshold and trim threshold to 1 MiB before its worker
threads start, and it gives its free heap memory back when it is idle. On a store of 5,000 tasks with
16 clients on 8 cores, its RSS under load fell from 362 MB to 116 MB, and 15 s after the load from
355 MB to 27 MB. Rust holds 137 MB and 113 MB.

The fix costs 30 % to 35 % of the throughput under a load that keeps every worker busy. It served 226
requests a second against 324 at 16 clients, and 133 against 204 at 4 clients. The brief and the earlier report
said about 10 %. Three runs today, in alternating order, gave 30 % to 35 % each time. The 1 MiB
thresholds make the whole cost, and the idle trim costs nothing that the runs could measure.

With `GLIBC_TUNABLES` set, the server keeps glibc's defaults and still trims when idle. It then held
164 MB under load and 43 MB after it, and it served 297 requests a second, 8 % below the old binary.

Both cold gates pass, on the Mac and on revenant. The new Linux memory test passed 20 of 20 runs on
4 cores and fails on the unfixed binary.

## Terms

- **RSS** is the resident set size of a process, `VmRSS` in `/proc/PID/status`.
- **Mmap threshold** is the size from which glibc gives a block its own memory mapping. The block goes
  back to the system when it is freed.
- **Trim threshold** is the free memory that a malloc arena may keep at its top.
- **The runtime's setting** is the 32 MiB + 64 KiB and 64 MiB + 128 KiB that `std.rt.tune_glibc_mmap`
  sets in every Blood process.
- **The unfixed binary** is the tree at commit 446abb1, built in the same copy.

## The change

The files changed in `<repo>`, not committed:

- `c/gest_sys.c` has `gs_web_malloc_tune`. On Linux with glibc it calls `mallopt` for both thresholds.
  It does nothing on macOS and with musl.
- `store/sqlite.blood` declares it in the FFI block of `Lite`.
- `web/server.blood` calls it in `run` before the pool starts, with the constants `WEB_MMAP_THRESHOLD`
  and `WEB_TRIM_THRESHOLD`. The serve loop calls `std.mem.trim_heap()` when no request is in flight,
  an answer went out since the last trim, and 1 s has passed (`TRIM_EVERY_NS`).
- `port/scripts/issue26_mem.py` and `tests/integration/issue26_tests.blood` are new.
- `README.md` has a section "Memory of the web server on Linux".
- `PORTING.md` has a section "Issue 26: the memory of `grest serve` on Linux".

The patch `p13_alloc.diff` applied to the renamed tree without change. I added the skip for the
environment, a skip for a process with more than one thread, and comments that say `grest`.

### The skip condition

`blood show std.rt.env_has_malloc_override` gives the runtime's condition. It skips when an entry of
the environment starts with `MALLOC_MMAP_THRESHOLD_=`, `MALLOC_TRIM_THRESHOLD_=` or `GLIBC_TUNABLES=`.
`rt_knob_env` ignores the environment in a secure process (AT_SECURE). `gs_web_malloc_tune` walks
`environ` with the same three prefixes and the same AT_SECURE rule. So an empty `GLIBC_TUNABLES=` also
makes it skip, as it makes the runtime skip.

The runtime reads the environment that it saved at the
start. The port never calls `setenv` outside a test program, so the two agree.

`mallopt` is not safe with other threads. The function also skips when `/proc/self/task` shows more
than one thread. The shim showed one thread at the call, in global and in local mode. An in-process
server test has more threads, so the call skips there.

### The idle trim with glibc's defaults

I chose to keep the trim when the environment sets glibc's options. A trim only gives free memory
back. The measurement supports the choice. With `GLIBC_TUNABLES` set, the unfixed binary held 141 MB
15 s after a load of 16 clients, and the fixed binary held 43 MB. Both served the same requests a
second within the noise, 294 and 297.

## Measurements on revenant

The tool is `memprobe.py` of the earlier work. The server and the clients ran on cores 8 to 15, so the
server ran 8 workers. The store had 5,000 tasks with 2 notes each, a task with 500 notes and a 100 KB
artifact. Each client cycled through eight pages for 45 s, with a new connection for each request.

"Under load" is the median RSS of the second half of the load, and "after" is 15 s after it. Each
cell is the mean of two rounds in alternating order. Requests per second varied by 3 % or less
between two rounds of one setting. Raw results are in `/tmp/l11m/ab/runs.jsonl` on revenant until the
cleanup, and in `l11_tools/` here.

| binary and setting | 4 clients: under load / after, req/s | 16 clients: under load / after, req/s |
|---|---|---|
| fixed, default (1 MiB and the idle trim) | 102 / 26 MB, 133 | 116 / 27 MB, 226 |
| fixed, `GLIBC_TUNABLES=glibc.malloc.tcache_count=7` | 161 / 63 MB, 188 | 164 / 43 MB, 297 |
| unfixed, `GLIBC_TUNABLES` set | 165 / 134 MB, 189 | 167 / 141 MB, 294 |
| unfixed (the runtime's setting) | 343 / 341 MB, 204 | 362 / 355 MB, 324 |
| Rust gest 0.6.0 | 109 / 104 MB, 184 | 137 / 113 MB, 304 |

A second run, of 30 s loads, separated the two parts of the fix:

| binary and setting | 4 clients: under load / after, req/s | 16 clients: under load / after, req/s |
|---|---|---|
| unfixed | 338 / 339 MB, 204 | 357 / 353 MB, 318 |
| unfixed, both thresholds 1 MiB by environment (no trim) | 103 / 94 MB, 133 | 122 / 94 MB, 227 |
| fixed, thresholds by environment (serve skips its call) | 99 / 26 MB, 132 | 117 / 27 MB, 225 |
| fixed | 104 / 26 MB, 135 | 122 / 26 MB, 226 |

So the 1 MiB thresholds cost the throughput, and the trim brings the memory after the load from
94 MB to 26 MB. The likely cause of the cost is page faults, because each buffer above 1 MiB gets new
pages from the system. I did not profile it. The earlier report measured "mmap 1 MiB, trim 8 MiB" at
276 req/s against 317 for the unfixed binary. Today's runs did not repeat that number, and I did not
find why.

## The cost by page

`perf_compare.py --only web` measures one page at a time, 3 s per page. It compared the unfixed and
the fixed binary on cores 8 to 15 of revenant. At 16 clients the fixed binary lost 46 % on the search
page, 39 % on `POST note`, 26 % on the board, 15 % on the dashboard, 14 % on the artifact and 9 % on
`/tasks`. Task pages, the iteration board and the local-mode pages did not change.

Two more runs confirmed the cause. The unfixed binary with 1 MiB thresholds set by the environment
served every page as fast as the fixed binary, within the noise, so the trim costs nothing. The fixed
binary with `GLIBC_TUNABLES` set served every page as fast as the unfixed binary, apart from `/tasks`
at 16 clients (6 % slower). Its RSS was 51 MB to 218 MB, against 91 MB to 390 MB for the unfixed
binary. `l11_perf_linux.md` has the tables.

## Tests

### `extra::issue26::serve_gives_its_heap_back_after_a_load`

The script makes a store of 10,000 tasks with the binary itself, and starts the server with
`BLOOD_THREADS=4`. Four clients load `/tasks`, `/search?q=alpha`, `/tasks/board` and the artifact for
6 s. On Linux the RSS must fall below 80 MB within 15 s, and the peak (`VmHWM`) must have passed 80 MB,
so a load that is too light fails. Every answer must be 200, and every page must be served twice or
more.

Under `taskset -c 0-3` on revenant the fixed binary passed 20 of 20 runs, in 7 to 8 s each. Its peak
was 154 to 197 MB. The unfixed binary failed both runs, at 282 and 284 MB, in 22 s.

On macOS the test checks only the answers and the stop on SIGTERM. The `mallopt` call does nothing
there, and the RSS counts pages that the process gave back, so a bound would not test the fix.

### `extra::issue26::only_serve_sets_the_malloc_thresholds_and_the_environment_overrides_them`

A small library, built with clang and loaded with `LD_PRELOAD` or `DYLD_INSERT_LIBRARIES`, logs each
`mallopt` call with the count of threads, and each trim. The script checks these rules:

- Serve, in global and in local mode, makes the runtime's two calls and then its own two calls of
  1 MiB, each with one thread.
- With `GLIBC_TUNABLES=glibc.malloc.tcache_count=7`, `MALLOC_MMAP_THRESHOLD_=262144`,
  `MALLOC_TRIM_THRESHOLD_=262144` or an empty `GLIBC_TUNABLES`, serve makes no call.
- Each serve run trims once after one answer and 2.5 s of idle time.
- `task list --all`, `task list --json`, `search alpha`, `artifact show`, `task create` and `--help`
  make only the runtime's two calls and never trim. So the other commands keep the runtime's
  setting.
- On macOS the binary imports no `mallopt`, and serve's trim (`malloc_zone_pressure_relief`) is checked
  in the same way.

The unfixed binary fails it with 10 findings on Linux. On macOS it fails, because it never trims.

### Other checks

| check | Mac | revenant |
|---|---|---|
| cold gate, 16 steps | pass | pass |
| unit suite | 2,356 of 2,356 | 2,356 of 2,356 |
| integration suite | 492 of 492 | 492 of 492 |
| web unit tests, `web_tests.blood web/` | 223 of 223 | 223 of 223 |
| `web_serve_diff.py`, 15 scenarios | 0 differ | 0 differ |
| reconcile | 2,848 compiled, 0 unmarked | pass |

The gates ran on the code as it was copied. The README and PORTING changes came after the Mac gate,
and they change no code.

## Review

Two rounds of an adversarial reviewer found 8 findings, then 4. None could lose or corrupt data or
break a documented behaviour. From round 1 I fixed the comments, the sandbox environment of clang and
`nm`, and added the local-mode serve run, because the main use of serve is a local project. The other
findings are follow-up tasks:

- `answered` also counts a request that waits for the write lock. At most one extra trim follows.
- The comment of `any_job` says "answered but not yet written", but a large response may still be on
  its way to the socket during a trim. The trim is harmless then.
- One line of the C comment is 140 characters long.
- The trim runs on the loop thread. A request that arrives during a trim waits for it. The throughput
  runs showed no cost, but no run timed one trim.
- The rss test reads the RSS at once after the load and stops when it is under the bound. Some runs
  passed at 78 MB to 79 MB before the trim, so the printed value is not the value after the trim. A
  wait of 2 s before the first reading would fix the report.
- The peak floor of 80 MB has about a 2 times margin on revenant on 4 cores.

## Speed against Rust

See `l11_perf_linux.md` and `l11_perf_mac.md`.

## Cleanup

The copy on revenant (`~/wp_mem2`), its results in `/tmp/l11m` and its gate logs are deleted. The raw
results are in `l11_tools/results/`. The Mac copy is deleted at the end of the work.

## Follow-up

The coordinator asked for three more measurements before a decision. They are an option that only
trims, an assessment of a re-exec with `GLIBC_TUNABLES`, and the cause of the slower `--help`. All runs
were on revenant on cores 8 to 15, except the start-up timing on core 10.

The copy `~/wp_mem3` held four builds from one Blood store. They are 012a6fd, 446abb1 (the unfixed
binary), the current tree (the landed fix), and **trim-only**. Trim-only is the landed fix without its
`mallopt` call. It keeps the runtime's 32 MiB and 64 MiB and the idle trim. In the preload shim,
serve made only the runtime's two calls, then trimmed.

### The options side by side

The method is the one of the table "Measurements on revenant" above. It used 5,000 tasks, 8 workers,
45 s loads and 2 rounds in alternating order, and each cell is the mean.

"After" was read 2 s, 5 s and
15 s after the load. The three values were the same in every run, because the trim runs within 1 s
and nothing changes after it. So the table gives one value. The idle trace ran bursts of 4 clients
for 5 s every 30 s for 5 minutes, and read the RSS each second. With samples at equal steps, the mean
of the samples is the mean over time.

| option | 4 clients: under load / after, req/s | 16 clients: under load / after, req/s | idle trace: median / mean / max |
|---|---|---|---|
| unfixed | 371 / 368 MB, 206 | 384 / 378 MB, 324 | 369 / 367 / 377 MB |
| landed fix (1 MiB and the trim) | 100 / 25 MB, 166 | 114 / 26 MB, 271 | 26 / 38 / 117 MB |
| trim-only | 370 / 284 MB, 204 | 389 / 281 MB, 323 | 272 / 285 / 369 MB |
| `GLIBC_TUNABLES` and the trim | 192 / 82 MB, 200 | 195 / 54 MB, 316 | 84 / 102 / 219 MB |
| Rust gest 0.6.0 | 126 / 114 MB, 187 | 166 / 125 MB, 310 | 101 / 111 / 155 MB |

**Trim-only does not work.** It costs no throughput, but it gives back only about 90 MB of the 370
MB. After a load it holds 281 MB to 284 MB, and in the idle trace its mean is 285 MB.

The reason is in
glibc's `malloc_trim`, as I read the glibc source. I did not check this part on the machine. For each
arena it returns the whole free pages inside free chunks. It shrinks the top of an arena only for the
main arena. The top of every other arena shrinks only on a `free`, and only when it is larger than the
trim threshold. With the runtime's 64 MiB, each worker's arena keeps its top, about 30 MB in each of
8 arenas, and that matches the 280 MB.

**The cost of the landed fix varies between sessions.** In this session the landed fix served 19 %
and 16 % fewer requests than the unfixed binary under the mixed load. Earlier today it served 35 % and
30 % fewer. The unfixed binary and Rust gave the same numbers in both sessions, within 2 %. The
per-page benchmark gave the same costs in both sessions. The fix lost 43 % on the search page and
38 % on `POST note` at 16 clients now, and 46 % and 39 % before.

The landed fix gets fresh pages from
the kernel for every buffer above 1 MiB. revenant runs with transparent huge pages set to `always`. So
the state of the kernel's free memory may explain the change, but I did not test that.

**Trim-only against unfixed, one page at a time.** `perf_compare.py --only web` showed every page
within the noise, from 0.97 to 1.06 times the time of the unfixed binary. The RSS of trim-only during
that run was 280 MB to 393 MB, against 355 MB to 385 MB for the unfixed binary.

| page, 16 clients | unfixed req/s | trim-only req/s | landed fix req/s (same session) |
|---|---|---|---|
| search | 268 | 274 | 154 |
| `POST note` | 908 | 899 | 566 |
| board | 355 | 344 | 266 |
| dashboard | 432 | 421 | 380 |
| artifact | 1033 | 1045 | 847 |
| `/tasks` | 67 | 68 | 63 |

### How long one trim takes

A preload shim timed each `malloc_trim` with the monotonic clock. Each server got 16 clients for
20 s. Then a probe sent `GET /static/forms.js` every 2 ms for 4 s, on a new connection each time.

| option | RSS at the end of the load | first trim after the load | later trims | RSS after | probe median, p99 | probe during the first trim |
|---|---|---|---|---|---|---|
| trim-only | 356 MB | 6.5 ms | 0.5 ms to 0.6 ms | 280 MB | 0.15 ms, 0.34 ms | 5.3 ms |
| landed fix | 83 MB | 5.4 ms | 0.5 ms to 0.6 ms | 27 MB | 0.15 ms, 0.34 ms | 4.4 ms |
| `GLIBC_TUNABLES` and the trim | 128 MB | 5.1 ms | 0.5 ms | 65 MB | 0.15 ms, 0.33 ms | 3.5 ms |
| unfixed | 369 MB | none | none | 369 MB | 0.15 ms, 0.31 ms | none |

- **One trim at 360 MB takes about 6.5 ms.** It runs on the loop thread, so a request that arrives
  during it waits. The probe that met the first trim of trim-only took 5.3 ms, against a median of
  0.15 ms. So the delay is at most the length of the trim, about 5 ms to 7 ms, once after each load.
- **The probes kept the trim running once a second.** Each probe is an answer, so the loop trimmed
  again every second. Those trims took 0.5 ms each.
- **Trims during the load were rare.** There were 1 or 2 in 20 s, of 0.2 ms to 4.9 ms. A trim runs
  only when no request is in flight.

### Can serve get glibc's defaults by itself?

Trim-only does not work, so the question in the brief does not arise as asked. I answer it anyway,
because only glibc's defaults give the speed of the unfixed binary with a moderate memory.

The question is whether `serve` could get glibc's adaptive defaults from inside. It would call
`execve("/proc/self/exe", argv, env + GLIBC_TUNABLES=…)` once, at the start of `serve`, before the
runtime tunes and before any thread exists. The PID stays the same. I did not build it. The
assessment comes from the code and from Linux and glibc rules that I know but did not test here.

What a user or a test could see:

- **The environment of child processes.** `serve` starts `curl` for avatars (`store/avatar_cache.blood`)
  and `git config` for the author (`io/git.blood`). Both would get `GLIBC_TUNABLES`. With
  `glibc.malloc.tcache_count=7`, glibc's own default, their malloc does not change, but the variable
  is in their environment, and in the environment of any hook that they run. Rust passes no such
  variable. Removing it after the re-exec with `unsetenv` is risky. The runtime reads its saved copy
  of the environment when it decides whether to tune. If that copy loses the variable, the runtime
  sets its 32 MiB and 64 MiB again, and the re-exec has gained nothing.
- **`/proc/PID/environ`** and `ps e` show the environment block of the last `execve`, so they
  show `GLIBC_TUNABLES` for the life of the server, even after an `unsetenv`.
- **`argv[0]`** stays the same when the call passes the old `argv`, so clap's usage lines do not
  change. `/proc/PID/cmdline` does not change. `/proc/PID/exe` names the same file.
- **A debugger or tracer** sees an exec event. `gdb` started with `run` follows it, but the
  breakpoints set before it must be set again. `strace -f` shows two `execve` calls. `perf record`
  and `ltrace` see a new image. `LD_PRELOAD` and other variables pass through.
- **A deleted or replaced executable.** `/proc/self/exe` can still be executed when the file was
  deleted. If `self-update` replaced the file between the start and the re-exec, the new binary would
  run. The window is a few hundred microseconds at start, so the risk is small, but it exists.
- **A secure process.** Under AT_SECURE glibc drops `GLIBC_TUNABLES` from the environment of a
  set-user-ID program. A re-exec that checks only for the variable would then loop for ever. The
  guard must also skip under AT_SECURE.
- **Other state.** Descriptors without close-on-exec stay open, and descriptors with it close. Ignored
  signals stay ignored, which matches issue 17. A seccomp filter or sandbox that forbids `execve`
  would make `serve` fail where Rust starts.
- **Time.** The start of `serve` would take one more `execve` and one more dynamic link, about 1 ms
  on revenant. The time to the first answer is about 31 ms now.

I do not consider it acceptable as the default. It is a hack around one runtime setting. It
changes the environment of child processes, which the port keeps equal to Rust's elsewhere, and it
adds failure modes (a sandbox, a secure process, an exec loop) that Rust does not have. The upstream
change in the Blood runtime gives the same result without these effects. If the owner wants
glibc's defaults before that, the README's `GLIBC_TUNABLES` start line does it with no new code.

### The slower `--help` and bare start

The cause is the rename, in the help code. It is not noise.

Each binary ran 400 to 500 times on core 10 of revenant, in blocks of 50 that alternated between
the binaries. The program name passed as `argv[0]` was set by copying the binary to a file of that
name. Medians in ms:

| binary | `--help` as `gest` | `--help` as `grest` | bare, as `gest` | bare, as `grest` | `--version` |
|---|---|---|---|---|---|
| 012a6fd, before the rename | 1.423 | 2.004 | 2.198 | 2.202 | 1.508 |
| 446abb1, after the rename | 1.419 | 1.998 | 2.782 | 2.796 | 1.504 |
| current tree, with the fix | - | 1.997 | - | 2.800 | 1.506 |

What the table shows:

- **`--help` costs 0.58 ms more under any name other than `gest`**, before and after the rename.
  `help_text_for` in `cli.blood` returns the stored capture at once only when the program name is
  `gest`. For any other name it builds the clap command tree twice, `tree()` and `tree_for(bin)`,
  to rewrite the usage line. The rename made `grest` the normal name, so every `--help` now takes
  that path. The earlier speed runs timed `./gest`, and this run timed `./grest`.
- **A bare start costs 0.6 ms more after the rename, under any name.** The rename changed
  `print_long_help` from `help_text(...)` to `help_text_for(..., .None)`, and with `.None` the same
  two builds run.
- **`--version` did not change.**

That the time goes to the two tree builds is inferred from the code and from the name test. I did
not profile it. The fix is to build the tree once and only when needed, or to keep the usage lines
of the default name with the captures. Either way the 1.4 ms path of `gest` would return.

# Memory of the web server: the port against the Rust original

## Summary

On Linux the gap is real, and its cause is the allocator, not the data. Under load the port holds 2 to 6
times the resident memory of the Rust binary. It does not give the memory back when the load stops. Almost all of the extra memory is free memory that glibc keeps. The port's live heap is back at 11.5 MB a few seconds after
the load, but glibc still holds 137 MB of free blocks.

The cause is a tuning step in the Blood runtime. Early in every process the runtime calls `mallopt` to set
glibc's mmap threshold to 32 MiB and its trim threshold to 64 MiB. Each response buffer then comes from a
malloc arena, and each arena may keep 64 MiB of free memory at its top. The port does not leak. Its memory
is a plateau that it reaches after the first few heavy requests.

On the Mac the gap is not real. The physical footprint of the port is the same as, or below, that of the
Rust binary. The large RSS numbers on the Mac include the 827 MB. They count pages that the process has
given back to the system and that macOS has not yet taken.

A prototype fix of about 60 lines sets the two thresholds near glibc's defaults when `gest serve`
starts. It also trims the heap when the server goes idle. On a store of 5,000 tasks it cuts the steady RSS
under 16 clients from 370 MB to 110 MB (Rust 171 MB). After the load it returns to 26 MB (Rust 115 MB). It
costs about 10 % of the throughput. All 223 web unit tests, the full suite of 2,353 tests and the
15 scenarios of `web_serve_diff.py` pass with it.

## Terms

- **RSS** is the resident set size, the memory pages of a process that are in RAM. `ps` and
  `/proc/PID/status` report it.
- **Footprint** is the macOS measure of the memory that a process owns and that the system cannot take
  back without a write to swap. `footprint` and `proc_pid_rusage` report it.
- **Live heap** is the bytes of malloc blocks that the program has not freed. A small `LD_PRELOAD` library
  of this work (`memshim.so`) counts it on Linux.
- **Arena** is one of glibc's malloc heaps. glibc gives each thread its own arena, up to eight per core.
- **Mmap threshold** is the size from which glibc gives a block its own memory mapping. Such a block goes
  back to the system at once when the program frees it.
- **Trim threshold** is the free memory that an arena may keep at its top before glibc gives it back.

## Setup

- **Binaries.** The port at the tree of 2026-12-29 23:10, built by `build.sh` in private copies on both
  machines. The Rust binary is `oracle/gest-rust` (gest 0.6.0). Both use the system malloc. On Linux both
  use glibc 2.44.
- **Stores.** `perf_compare.py`'s data sets, made by the Rust binary. The stores have 0, 1,000, 5,000 and
  50,000 tasks with 2 notes each, one task with 500 notes, an iteration and a 100 KB artifact.
- **Load.** Python clients, each with a new connection per request (`connection: close`). Each client
  cycles through eight pages. They are the dashboard, `/tasks`, `/tasks/board`, `/search?q=alpha`, the iteration
  board, the artifact, a task detail and the task with 500 notes. The 0-task store has six of them.
- **Isolation.** Every run had a temporary HOME, XDG directories and TMPDIR, and a sandbox as its
  directory. Servers bound to 127.0.0.1.
- **Linux.** revenant, 16 cores, with the server and clients pinned to cores 8 to 15. So both servers
  ran 8 workers. The port has 11 to 12 threads, the Rust binary 9.
- **Mac.** M1, 8 cores. Another agent kept the load average between 6 and 17 during the runs.

The scripts are `memprobe.py`, `shimprobe.py`, `one.py`, `memshim.c`, `smapsum.py` and `summ.py`, in
`l10_memory_patches/tools/`.

## Linux measurements

Each cell is RSS in MB. "Idle" is 3 s after the start. "Pages" is after one request to each page type.
"Steady" is the median of the second half of a 60 s load, and "peak" is the kernel's high-water mark
(`VmHWM`). "After" is 20 s after the load stopped. The runs were one per cell, so the noise is about 10 %.

| tasks | binary | idle | pages | 1 client steady / peak / after | 4 clients steady / peak / after | 16 clients steady / peak / after |
|---|---|---|---|---|---|---|
| 0 | Rust | 17 | 18 | 24 / 24 / 24 | 28 / 32 / 24 | 25 / 32 / 25 |
| 0 | port | 13 | 20 | 65 / 65 / 65 | 120 / 120 / 120 | 136 / 137 / 137 |
| 1,000 | Rust | 18 | 21 | 33 / 35 / 32 | 48 / 58 / 45 | 50 / 67 / 44 |
| 1,000 | port | 15 | 33 | 76 / 77 / 76 | 82 / 88 / 87 | 99 / 103 / 101 |
| 5,000 | Rust | 20 | 34 | 58 / 68 / 53 | 120 / 144 / 98 | 143 / 180 / 113 |
| 5,000 | port | 22 | 110 | 323 / 328 / 324 | 341 / 351 / 343 | 359 / 372 / 352 |
| 50,000 | Rust | 31 | 64 | 212 / 263 / 212 | 456 / 569 / 456 | 569 / 745 / 532 |
| 50,000 | port | 70 | 307 | 537 / 614 / 543 | 551 / 717 / 497 | 623 / 810 / 549 |

A second run on the 5,000-task store used 45 s loads. Its steady RSS for 1, 4 and 16 clients was 65, 130
and 171 MB for Rust, and 361, 365 and 380 MB for the port.

What the table shows:

- **The gap persists on Linux.** With 5,000 tasks the port holds 5.6 times the RSS of Rust under one
  client and 2.5 times under 16 clients.
- **It is a plateau, not a leak.** The slope of RSS in the second half of a load changes sign from run to
  run, and a load of 300 s (below) shows no growth. The live heap returns to 11.5 MB after every load.
- **It does not return to the baseline.** Twenty seconds after the load the port still holds its peak.
  Rust gives back some memory, for example 180 MB to 113 MB.
- **One client is enough.** The port reaches most of its plateau with one client. A few heavy pages
  fill each arena that serves them, and the arena keeps the memory.
- **The gap grows with the response size more than with the store.** The 0-task store has no big page
  but one 220 KB artifact page, and the port still holds 136 MB to Rust's 25 MB.
- **At 50,000 tasks `/tasks` answers 500 in both binaries.** All errors in that row come from it. I did
  not look for the cause. The search page there has a body of 25 MB.

## Mac measurements

The Mac run used the store of 5,000 tasks and 30 s loads. Each cell is RSS from `ps`, then the footprint,
in MB.

| binary | idle | 1 client steady | 4 clients steady | 16 clients steady / peak | 10 s after |
|---|---|---|---|---|---|
| Rust | 19 / 9 | 115 / 25 | 216 / 36 | 290 / 46, peak 293 / 57 | 291 / 46 |
| port | 23 / 9 | 185 / 17 | 395 / 24 | 579 / 33, peak 617 / 47 | 480 / 21 |
| port with fixes | 23 / 7 | 163 / 17 | 319 / 20 | 356 / 36, peak 375 / 69 | 284 / 16 |

The footprint of the port is below that of Rust at every load, and the same at idle. Its RSS is twice that of Rust. On macOS the
`mallopt` call of fix 1 does nothing. The third row has fix 2 and the idle trim, which calls
`malloc_zone_pressure_relief` there. Its differences from the second row are mostly within the noise of
a busy machine, but its RSS after the load is 284 MB against 480 MB.

Why RSS and footprint differ on the Mac. The Blood runtime gives a free slab back with
`madvise(MADV_FREE_REUSABLE)`, and macOS malloc does the same with its free regions. macOS counts such a
page in RSS until it needs the RAM. It does not count it in the footprint. `vmmap` shows this memory as
`MALLOC_LARGE_REUSABLE` and as `(empty)` malloc regions.

Why one run reached 827 MB. I did not repeat that run, so this answer is inferred. An RSS of 827 MB on
the Mac is mostly reusable pages, and a busy machine makes more of them. Each request takes longer, so
more requests overlap, and each overlap needs its own buffers. macOS reclaims reusable pages only when it
needs RAM, so the count can climb on a machine with free RAM. The footprint is the number to compare on
a Mac.

## Where the port's memory goes on Linux

The numbers come from `memshim.so`, from glibc's `malloc_info` and from `/proc/PID/smaps`, on the store
of 5,000 tasks after 30 s of 16 clients.

| part | Rust | port |
|---|---|---|
| RSS | 119 MB | 156 MB |
| anonymous memory in RSS | 104 MB | 146 MB |
| live malloc heap at the end of the load | 0.2 MB | 11.5 MB |
| largest live malloc heap during the load | 84 MB | 120 MB |
| memory that glibc holds (`malloc_info`, "system current") | not measured | 149 MB |
| of which free blocks (`malloc_info`, "rest") | not measured | 137 MB |
| program text and libraries | 15 MB | 10 MB |
| pages freed lazily (`LazyFree` in smaps) | 0 | 0 |

So about 137 MB of the port's 146 MB of anonymous memory is free memory in glibc's 13 arenas. The live
data is small. In this run the port's RSS was 156 MB. In the other runs, which did not count the live
heap, it was 360 to 380 MB.

### Cause 1, the glibc thresholds that the Blood runtime sets

The Blood standard library has a function `std.rt.tune_glibc_mmap`, and `blood show` prints its source.
Once the heap reaches 128 KiB, and before any worker thread exists, it calls:

```c
mallopt(M_MMAP_THRESHOLD, 32 MiB + 64 KiB);
mallopt(M_TRIM_THRESHOLD, 64 MiB + 128 KiB);
```

The comment says the aim is that repeated buffers of up to 32 MiB grow in place on the warm heap. For a
command that runs once that is a good trade. For a server with 8 worker threads it means that:

- every response body, every rendered page and every copy of them comes from an arena, and
- each of the 9 to 13 arenas keeps up to 64 MiB of free memory, which nothing gives back.

The Rust binary runs with glibc's defaults. The mmap threshold starts at 128 KiB and rises to the size of
the largest freed mapped block, and the trim threshold is twice that. So, by these rules, Rust's arenas
keep about 10 MiB each in this test, not 64 MiB. I did not measure that number.

The runtime skips the call when the environment has `MALLOC_MMAP_THRESHOLD_`, `MALLOC_TRIM_THRESHOLD_` or
`GLIBC_TUNABLES`. I used that to test the cause without a rebuild. With
`GLIBC_TUNABLES=glibc.malloc.tcache_count=7`, which changes nothing else, the port runs with glibc's
defaults, as Rust does. Its steady RSS under 16 clients falls from 380 MB to 195 MB.

### Cause 2, larger transient heap per request

The port's live heap rises more per request than Rust's. The table gives the rise of the live malloc
heap during one request, measured with `memshim.so`.

| page | body | Rust | port |
|---|---|---|---|
| `/tasks` | 4.35 MB | +14.8 MB | +28.0 MB |
| `/search?q=alpha` | 2.42 MB | +7.8 MB | +12.4 MB |
| `/tasks/board` | 1.04 MB | +6.6 MB | +9.0 MB |
| dashboard | 0.02 MB | +6.6 MB | +9.0 MB |
| artifact (100 KB Markdown) | 0.22 MB | +2.5 MB | +5.4 MB |
| task with 500 notes | 0.37 MB | +2.6 MB | +2.6 MB |

The port's numbers are a lower bound. Blood serves blocks of 64 bytes and less from its own slabs, and
blocks of up to 4 KiB from a cache per thread, so `memshim.so` sees only part of them.

I counted the copies of a response body in the code. The port copies a page body about 13 times between
the template and the socket.

- **The handler** renders the content into one string and the page into another, then copies it into
  the body (`Response.html`).
- **The nonce layer and the CSRF layer** each copy the body to a string, replace the placeholder into a
  third string, and copy that back to bytes (`rewrite_html_body` in `web/nonce.blood` and
  `web/csrf.blood`).
- **The server loop** clones the response twice (`job_response`) and the body once (`body_bytes`), then
  copies it into the write buffer.

Rust renders once, replaces each placeholder once, and hyper writes the body from its own buffer. The
prototype removes 7 of the port's copies. It did not lower the peak of the live heap (+28.0 MB for
`/tasks` before and after), so the peak must come before the copies, while the handler loads the rows and
renders them. I did not find which step makes it.

### Cause 3, fixed memory per thread

- **Live heap at idle.** The port has 11 MB of live malloc blocks at idle and Rust 0.2 MB. `heap` on the
  Mac shows eleven blocks of 1 MiB and eleven of 96 KiB, one of each per thread. I did not find what
  they are.
- **Thread stacks.** Each thread has an 8 MiB stack, of which 16 to 96 KiB is resident. Stacks are not a
  cause.
- **Slab chunks.** The runtime maps 1 MiB chunks for small blocks and unmaps a chunk when it is empty.
  On Linux it frees a slab with `MADV_DONTNEED`, so the pages leave RSS at once. On the Mac it uses
  `MADV_FREE_REUSABLE`.

### What is not a cause

- **SQLite.** The port opens a connection per request and closes it, with libsql's `cache_size` of
  2,000 KiB, and `mmap_size` is 0. That Rust does the same is inferred from the port's comments, not
  checked in the Rust source. The system SQLite text is 1.4 MB of RSS. Its heap is part of the live
  heap above, which returns to 11.5 MB after each load.
- **Leaks.** The live heap after each load equals the live heap before it.

## Fixes

The table ranks the fixes by saving for each unit of risk. The numbers come from the 5,000-task store
with 16 clients and 45 s loads. Each is the mean of two rounds in alternating order, except the Rust row,
which is one round. Throughput varied by up to 7 % between two rounds of one binary.

| rank | fix | steady RSS, 16 clients | RSS after load | throughput, 16 clients | throughput, 4 clients | risk |
|---|---|---|---|---|---|---|
| | port as it is | 370 MB | 365 MB | 307 req/s | 198 req/s | |
| | Rust | 171 MB | 115 MB | 304 req/s | 184 req/s | |
| 1 | thresholds and idle trim (`p13_alloc.diff`), with fix 2 | 110 MB | 26 MB | 275 req/s | 173 req/s | low |
| 2 | fewer body copies (`p2_copies.diff`) | 370 MB | 364 MB | 315 req/s | 196 req/s | low |

Fix 1 alone, in a single round, held 115 MB under load, returned to 27 MB, and served 270 req/s.

The same fixes with 1 and 4 clients:

| build | 1 client steady / after | 4 clients steady / after | throughput, 1 and 4 clients |
|---|---|---|---|
| port as it is | 361 / 361 MB | 365 / 362 MB | 62, 200 req/s |
| `p13_alloc.diff` | 70 / 27 MB | 101 / 28 MB | 51, 168 req/s |
| both | 76 / 26 MB | 101 / 27 MB | 55, 186 req/s |
| Rust | 65 / 56 MB | 130 / 132 MB | 51, 184 req/s |

### Fix 1, glibc thresholds and an idle trim

`p13_alloc.diff` changes three files.

- `c/gest_sys.c` gets `gs_web_malloc_tune`, which calls `mallopt` on Linux with glibc and does nothing
  elsewhere.
- `web/server.blood` calls it at the start of `run`, before the pool starts. It sets the mmap threshold
  and the trim threshold to 1 MiB.
- The serve loop calls `std.mem.trim_heap()` (glibc's `malloc_trim(0)`) when no request is in flight, an
  answer went out since the last trim, and 1 s has passed. The loop sets its poll timeout so that the
  trim also happens when no more requests come.

The thresholds stop the growth under load. The trim gives the memory back after the load. Each half was
tested alone with environment variables on the unchanged binary.

| variant, unchanged binary | steady RSS, 16 clients | after | throughput |
|---|---|---|---|
| `MALLOC_TRIM_THRESHOLD_=131072` (glibc's own values, fixed) | 109 MB | 88 MB | 264 req/s |
| `GLIBC_TUNABLES=...` (glibc's defaults, as Rust) | 195 MB | 156 MB | 313 req/s |
| `MALLOC_ARENA_MAX=2` | 173 MB | 168 MB | 110 req/s |
| jemalloc by `LD_PRELOAD` | 360 MB | 359 MB | 311 req/s |

Fix 1 costs about 10 % of the throughput at 4 and at 16 clients. Two more runs, of two rounds each, on
the unchanged binary show where the cost comes from.

| glibc setting by environment | steady RSS, 16 clients | after | throughput, 16 and 4 clients |
|---|---|---|---|
| none (the runtime's 32 MiB and 64 MiB) | 372 MB | 365 MB | 317, 196 req/s |
| mmap 1 MiB, trim 64 MiB | 136 MB | 123 MB | 288, 172 req/s |
| mmap 1 MiB, trim 8 MiB | 138 MB | 123 MB | 276, 172 req/s |
| mmap 4 MiB, trim 1 MiB | 127 MB | 112 MB | 275, 169 req/s |
| mmap 16 MiB, trim 1 MiB | 152 MB | 129 MB | 257, 168 req/s |

Every setting that gives memory back costs 9 % to 19 %. The likely reason, which I did not profile, is
the page faults on fresh pages. The runtime's setting keeps warm pages and reuses them, and that is
why it was chosen.

glibc's own defaults, which Rust uses, held 195 MB and served 313 req/s in one round. So a runtime that left glibc's defaults alone would cost no speed. Add the idle trim, and the memory
after a load would also go back. That last step is inferred, because I could not set glibc's defaults
from inside the port.

The risk is low. The change touches no request path and no output. `mallopt` is not safe to call from
several threads at once, so the call goes before the pool starts. The trim runs on the loop thread only
when no request is in flight.

A better fix is in the Blood runtime. A server could opt out of `tune_glibc_mmap`, or the runtime could
skip it once it starts a thread pool.

### Fix 2, fewer copies of the body

`p2_copies.diff` changes four files.

- `web/server.blood` moves the response out of `Done` and out of `job_response`, and writes the body
  from a view. It also sizes the write buffer once for head and body.
- `web/axum.blood` gets `Response.replace_in_body`, which replaces a placeholder in one pass into one
  buffer. It turns the body into a `str` without a copy (`Bytes.into_str`), and builds the result in a
  `Bytes`.
- `web/nonce.blood` and `web/csrf.blood` use it. Each keeps its rule for `Content-Length`. The nonce
  layer drops it for every UTF-8 body, and the CSRF layer only when it replaced something.

It saves no memory that the tests can see, because the copies come after the peak of each request. It
saves CPU. It is worth having for speed, and for bodies of several MB on a machine with little RAM.

### Fixes not prototyped

- **Render into one buffer.** `Html.out` is a `str`, and a page renders its content into one `str` and
  then copies it into another. A `std.text.Builder` would let the body go to the response without a copy.
  The change touches every template.
- **Find the source of the per-request peak.** The peak of `/tasks` is twice Rust's before any copy of
  the body. `build_task_rows` clones each task while the list is still alive, which is one candidate.
- **Find the 1 MiB block per thread.** It is 11 MB at idle.

## Workers and clients

The run set `TOKIO_WORKER_THREADS` for Rust and `BLOOD_THREADS` for the port to 1, 2, 4 and 16, on the
store of 5,000 tasks with 16 clients and 40 s loads. The machine had 8 cores for the run, and the port's
pool did not grow past 8 threads, so its row for 16 is a row for 8. Each cell is steady RSS in MB, then
the RSS 10 s after the load.

| workers | Rust | port | port with both fixes |
|---|---|---|---|
| 1 | 41 / 41 | 65 / 64 | 24 / 13 |
| 2 | 56 / 44 | 110 / 108 | 37 / 14 |
| 4 | 92 / 75 | 195 / 195 | 62 / 19 |
| 8 (default) | 143 to 171 / 113 to 115 | 359 to 380 / 352 to 373 | 112 / 28 |
| 16 | 315 / 189 | 386 / 381 (8 threads) | 112 / 27 (8 threads) |

The port grows by about 45 MB for each worker, and Rust by about 15 MB. The growth for each worker is
what one arena keeps, so it fits cause 1. The number of clients matters much less. With 8 workers the
port held 323 MB under 1 client and 359 MB under 16 clients (the Linux table above).

## A long load

Each binary served 16 clients for 300 s on the store of 5,000 tasks, over five pages (the dashboard,
`/tasks`, `/tasks/board`, the search and a task detail).

| binary | steady RSS | peak | slope, second half | 20 s after | throughput |
|---|---|---|---|---|---|
| Rust | 168 MB | 235 MB | -3.9 MB/min | 141 MB | 202 req/s |
| port | 396 MB | 406 MB | +0.6 MB/min | 389 MB | 213 req/s |
| port with both fixes | 115 MB | 165 MB | +1.2 MB/min | 27 MB | 198 req/s |

No binary grows over five minutes. The port's memory is a plateau, and with the fixes it returns to
its idle size.

## What a realistic target is

With fix 1 the port on Linux uses about as much memory as Rust under 1 client, and less under 4 and 16
clients. It returns to its idle size after a load, which Rust does not. So parity with Rust is a
realistic target, and the prototype meets it at a cost of about 10 % of the throughput.

The better place for the fix is the Blood runtime. If the runtime left glibc's defaults alone in a
process with a thread pool, the port would get Rust's behaviour at no cost in speed. The idle trim would
still be worth keeping. What remains after either fix is the 11 MB of fixed memory per process, and a
peak per request about twice Rust's. On the Mac there is nothing to fix in the footprint.

## Tests of the prototypes

- **Mac, all fixes.** `blood test web_tests.blood web/` passed 223 of 223. `blood test` passed 2,353 of
  2,353. `port/scripts/web_serve_diff.py` reported 15 scenarios and 0 differences.
- **Linux, all fixes.** `blood test web_tests.blood web/` passed 223 of 223, with the Linux oracle in
  `oracle/gest-rust`. `web_serve_diff.py` reported 15 scenarios and 0 differences for the fixed binary
  and for the unchanged one. I did not run the full suite on Linux.

The web unit tests include `web/server_tests.blood`, which runs `port/scripts/web_diff.py` against the
oracle byte for byte, and `web/server_entities_tests.blood`.

## Speed, for issue 25

- With 1 client on 5,000 tasks the port served 36 to 62 requests a second and Rust 49 to 51.
- With 16 clients the two were within 5 %.
- At 50,000 tasks the port served 47 requests a second with 16 clients and Rust 75.
- Fix 2, which removes 7 copies of each body, raised the throughput by about 3 %, inside the noise.

## What I measured and what I inferred

Measured:

- every RSS, footprint and live-heap number in this report;
- the source of `std.rt.tune_glibc_mmap` and of the slab functions, by `blood show`;
- the effect of each environment variable and each prototype.

Inferred:

- the reason for the 827 MB run, which I did not repeat;
- the count of 13 body copies, which comes from reading the code and not from a profile;
- that Rust's arenas keep about 10 MiB each, which follows from glibc's rules and the 4.35 MB body.

## What I could not determine

- **Allocation sites on Linux.** The port binary has no symbols, and a build with `--symbols` on Linux
  would have taken cores from the measurements. `valgrind` and `heaptrack` are not installed. The Mac's
  `malloc_history` gave stacks for live blocks only, not for the peak.
- **The Rust side of `malloc_info`.** I did not take it.
- **The cause of the 500 on `/tasks` at 50,000 tasks.** Both binaries give it.

## Files

- `l10_memory_patches/p2_copies.diff` and then `l10_memory_patches/p13_alloc.diff` apply to the tree
  with `patch -p1`. Each also applies alone (checked with `patch --dry-run` on the unchanged tree). The
  tree was the one of 2026-12-29 23:10, so check the patches against the current tree first.
- `l10_memory_patches/tools/` has the scripts and the raw results (`*.jsonl`).

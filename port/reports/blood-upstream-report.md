# `std.rt.tune_glibc_mmap` makes long-running multi-threaded programs keep memory

Blood 0.0.19, Linux x86_64, glibc 2.44.

## Summary

On Linux with glibc, the Blood runtime sets glibc's mmap threshold to 32 MiB + 64 KiB and its trim
threshold to 64 MiB + 128 KiB in every process. For a command that runs once, the setting saves time.
For a long-running server with a thread pool, it makes the process keep 2 to 3 times the memory that it
keeps with glibc's defaults, and it does not give the memory back when the load stops. We ask for a way
to opt out, or for the runtime to put glibc's defaults back when a process starts a thread pool.

## What the runtime does

`std.rt.tune_glibc_mmap`, as `blood show` prints it in Blood 0.0.19, runs once per process. When one
allocation or the total heap first reaches 128 KiB, and while the process has one thread, it calls:

```c
mallopt(M_MMAP_THRESHOLD, 32 MiB + 64 KiB);
mallopt(M_TRIM_THRESHOLD, 64 MiB + 128 KiB);
```

It skips the calls when the environment has an entry that starts with `MALLOC_MMAP_THRESHOLD_=`,
`MALLOC_TRIM_THRESHOLD_=` or `GLIBC_TUNABLES=`. It also skips them when a thread pool has already
started. That last rule does not help a real server. A server reads its settings and opens its
database before it starts its pool, so its heap passes 128 KiB while it still has one thread.

The comment in the source gives the aim. Buffers of up to 32 MiB grow in place on the warm `brk`
heap, with no page faults and no `munmap`. For a short command that is a good trade.

## The problem in a server

glibc gives each thread of a pool its own malloc arena, up to 8 arenas per core. With the runtime's
setting, every buffer below 32 MiB comes from an arena, and each arena may keep 64 MiB of free memory
at its top. glibc returns that memory only when the free part passes the trim threshold, or when the
program calls `malloc_trim`.

So in an HTTP server with 8 workers, each worker's arena grows to the size of the largest responses it
built, and it stays at that size. The live heap of the server goes back to about 11 MB after each load,
but its resident memory stays near the peak.

## Measurements

The program is an HTTP server written in Blood. It runs 8 worker threads of `std.tasks`, and it builds
responses of 0.02 MB to 4.4 MB from a SQLite database.

The machine is Linux x86_64 with glibc 2.44, and
the server and its clients were pinned to the same 8 cores. Each load ran 45 s with new connections for
each request, over 8 pages. RSS is in MB. "Steady" is the median of the second half of the load, and
"after" is 15 s after it. Each row is the mean of 2 rounds in alternating order.

| glibc setting | steady RSS, 4 clients | after | req/s | steady RSS, 16 clients | after | req/s |
|---|---|---|---|---|---|---|
| runtime's (32 MiB mmap, 64 MiB trim) | 343 | 341 | 204 | 362 | 355 | 324 |
| glibc's defaults (`GLIBC_TUNABLES` set, so the runtime skips) | 165 | 134 | 189 | 167 | 141 | 294 |
| glibc's defaults and `malloc_trim(0)` when idle | 161 | 63 | 188 | 164 | 43 | 297 |
| both thresholds at 1 MiB, and `malloc_trim(0)` when idle | 102 | 26 | 133 | 116 | 27 | 226 |

What the table shows:

- **The runtime's setting holds twice the memory of glibc's defaults**, and it gives back none after
  the load. The server's memory grew by about 45 MB for each worker thread.
- **The setting is faster.** glibc's defaults cost 7 % to 9 % of the throughput, and thresholds of
  1 MiB cost 30 % to 35 %.
- **An idle `malloc_trim(0)` returns most of the memory at no cost in throughput** when glibc's defaults
  are in force.

The program can change the thresholds itself with `mallopt` before it starts its pool. But it then
needs its own C code, and it must repeat the runtime's rules for the environment variables, so that a
user's `GLIBC_TUNABLES` still wins.

## Request

Any one of these would solve the problem for servers:

1. **Put glibc's defaults back when the first thread pool starts.** A process that starts
   `std.tasks` workers is likely long-running. The runtime would call `mallopt` again just before it
   makes the first worker, while the process still has one thread.
2. **Give an opt-out API.** For example, a function in `std.rt` or `std.mem` that a program calls
   early in `main`, or an attribute on `main`, which keeps glibc's defaults.
3. **Give an API to set the thresholds.** A function that calls `mallopt` safely, with the runtime's
   checks for threads and for the environment. A server could then choose its own trade.

Option 1 needs no change in programs. Option 2 or 3 lets each program choose.

## What a program can do today

- **Start the program with `GLIBC_TUNABLES` set.** Any value makes the runtime skip its tuning. For
  example, `GLIBC_TUNABLES=glibc.malloc.tcache_count=7` sets a tunable to its default value. The user
  of the program must do this, because the program cannot set it for itself after it starts.
- **Call `mallopt` from C before the pool starts**, as the last row of the table does.
- **Call `std.mem.trim_heap()` when the server is idle.** With the runtime's setting this alone
  returned about a quarter of the memory. In a separate run with 16 clients, the server kept 281 MB
  after the load with the call and 378 MB without it.

It would also help if `std.mem.trim_heap` said in its documentation that a long-running program can
call it when idle to return the free memory of all arenas.

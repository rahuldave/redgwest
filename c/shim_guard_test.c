// Guard-buffer test for the C shims (gest_sys.c, gest_sqlite.c). `blood test --asan` instruments
// only the C heap: a shim that writes past the end of an out-buffer that Blood allocated is not
// caught there. This program calls every shim that fills an out-buffer with buffers of each size
// from 0 to past the text's length, each placed between guard bytes, and fails when a guard byte
// changes, or when the bytes it copied are not the ones the shim promises: the prefix that fits
// (`gs_errmsg`, `gs_column_copy`, `gs_column_blob_copy`), or the whole text when it fits and
// nothing otherwise (`gs_home_dir`, `gs_temp_dir`, `gs_rust_backtrace`); `gs_wall_clock` writes
// its 16 bytes or nothing. It also copies each buffer into an exact-size
// malloc block, so a build with -fsanitize=address catches an overrun there too.
//
// It also makes the shims' `realloc` fail on demand (the build renames it to gs_test_realloc):
// gs_open must then close the new connection and fail, so that none stays open that gs_close_all
// does not know of (review finding 10 of round 9).
//
// Build and run (io_tests.blood "extra::io::c_shims_stay_inside_their_out_buffers" does this):
//   clang -g -fsanitize=address,undefined -Drealloc=gs_test_realloc -Ic c/shim_guard_test.c \
//     c/gest_sys.c c/gest_sqlite.c -lsqlite3 -o shim_guard && ./shim_guard
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef realloc
#undef realloc
void *realloc(void *p, size_t n);
#endif
static int realloc_fails = 0;
void *gs_test_realloc(void *p, size_t n) {
  if (realloc_fails) return 0;
  return realloc(p, n);
}
int gs_close_all(void);
int gs_request_begin(void);
int gs_request_end(void);
int gs_request_panic(const uint8_t *loc, size_t nl, const uint8_t *payload, size_t np);
int gs_request_panicked(void);
int64_t gs_request_panic_text(uint8_t *out, size_t cap);
int gs_panic_refuses(const uint8_t *sql, size_t n);

#include <pthread.h>

// A clock panic inside a `gest serve` request (review finding 1 of round 9): recorded for this
// thread only, so the caller drops the connection instead of ending the process, and every SQL
// statement but ROLLBACK is refused until the request ends. Outside a request gs_request_panic
// returns 0: the caller ends the process as the CLI does.
static int refuses(const char *sql) { return gs_panic_refuses((const uint8_t *)sql, strlen(sql)); }

static void *other_thread(void *arg) {
  (void)arg;
  // Another worker sees no panic and runs its SQL.
  return (void *)(intptr_t)(gs_request_panicked() || refuses("INSERT INTO t VALUES (1)"));
}

static int check_request_panic(void) {
  int bad = 0;
  if (gs_request_panic((const uint8_t *)"l", 1, (const uint8_t *)"p", 1) != 0) bad |= 1;
  gs_request_begin();
  if (refuses("INSERT INTO t VALUES (1)")) bad |= 2;
  if (gs_request_panic((const uint8_t *)"loc", 3, (const uint8_t *)"pay", 3) != 1) bad |= 4;
  if (!gs_request_panicked()) bad |= 8;
  if (!refuses("INSERT INTO t VALUES (1)") || !refuses("COMMIT") || !refuses("ROLLBACKX")) bad |= 16;
  if (refuses("ROLLBACK") || refuses("  rollback;") || refuses("Rollback TO sp")) bad |= 32;
  pthread_t th;
  void *other = 0;
  pthread_create(&th, 0, other_thread, 0);
  pthread_join(th, &other);
  if (other) bad |= 64;
  uint8_t text[16];
  if (gs_request_panic_text(text, sizeof text) != 7 || memcmp(text, "loc\0pay", 7) != 0) bad |= 128;
  gs_request_end();
  if (gs_request_panicked() || refuses("INSERT INTO t VALUES (1)")) bad |= 256;
  if (bad) fprintf(stderr, "request panic state: failed checks %#x\n", bad);
  return bad != 0;
}

int64_t gs_home_dir(uint8_t *out, size_t cap);
int64_t gs_temp_dir(uint8_t *out, size_t cap);
int gs_open(const uint8_t *path, size_t len, uint64_t *out);
int gs_exec(uint64_t db, const uint8_t *sql, size_t len);
int64_t gs_errmsg(uint64_t db, uint8_t *out, size_t cap);
int gs_close(uint64_t db);
int gs_prepare(uint64_t db, const uint8_t *sql, size_t len, uint64_t *out, int32_t *tail);
int gs_bind_text(uint64_t st, int i, const uint8_t *p, size_t n);
int gs_bind_blob(uint64_t st, int i, const uint8_t *p, size_t n);
int gs_step(uint64_t st);
int gs_finalize(uint64_t st);
int64_t gs_column_copy(uint64_t st, int i, uint8_t *out, size_t cap);
int64_t gs_column_blob_copy(uint64_t st, int i, uint8_t *out, size_t cap);
int64_t gs_rust_backtrace(uint8_t *out, size_t cap);
int32_t gs_wall_clock(uint8_t *out, size_t cap);

#define GUARD 64
#define GUARD_BYTE 0xA5

static int failures = 0;

typedef int64_t (*fill_fn)(void *ctx, uint8_t *out, size_t cap);

// How a shim fills a buffer that is too small: with the prefix that fits, or not at all.
enum fill_mode { PREFIX, ALL_OR_NOTHING };

// Calls `fill` with every capacity from 0 to `max_cap`, the buffer between two guards, and checks
// that the guards stay intact, that the shim returns the full length, and that the copy is the
// one `mode` promises. The full text is what `fill` writes into a buffer large enough for it.
static void check(const char *name, fill_fn fill, void *ctx, size_t max_cap, enum fill_mode mode) {
  uint8_t *full = malloc(max_cap + 1);
  int64_t len = fill(ctx, full, max_cap + 1);
  if (len < 0 || (size_t)len > max_cap) {
    fprintf(stderr, "%s: no full text within %zu bytes (returned %lld)\n", name, max_cap, (long long)len);
    failures++;
    free(full);
    return;
  }
  for (size_t cap = 0; cap <= max_cap; cap++) {
    uint8_t *block = malloc(cap + 2 * GUARD);
    memset(block, GUARD_BYTE, cap + 2 * GUARD);
    uint8_t *buf = block + GUARD;
    int64_t n = fill(ctx, buf, cap);
    for (size_t i = 0; i < GUARD; i++) {
      if (block[i] != GUARD_BYTE || buf[cap + i] != GUARD_BYTE) {
        fprintf(stderr, "%s: guard byte changed (cap %zu, returned %lld)\n", name, cap, (long long)n);
        failures++;
        break;
      }
    }
    if (n != len) {
      fprintf(stderr, "%s: returned %lld, not the full length %lld (cap %zu)\n", name, (long long)n, (long long)len, cap);
      failures++;
    } else {
      size_t fits = (size_t)len < cap ? (size_t)len : cap;
      int ok = 1;
      if (mode == PREFIX || (size_t)len <= cap) {
        ok = memcmp(buf, full, fits) == 0;
      } else {
        for (size_t i = 0; i < cap; i++) ok = ok && buf[i] == GUARD_BYTE;
      }
      if (!ok) {
        fprintf(stderr, "%s: wrong bytes copied (cap %zu)\n", name, cap);
        failures++;
      }
    }
    // The same call into an exact-size heap block, for AddressSanitizer.
    uint8_t *exact = malloc(cap ? cap : 1);
    fill(ctx, exact, cap);
    free(exact);
    free(block);
  }
  free(full);
}

static int64_t home(void *ctx, uint8_t *out, size_t cap) {
  (void)ctx;
  return gs_home_dir(out, cap);
}

static int64_t temp(void *ctx, uint8_t *out, size_t cap) {
  (void)ctx;
  return gs_temp_dir(out, cap);
}

static int64_t rust_backtrace(void *ctx, uint8_t *out, size_t cap) {
  (void)ctx;
  return gs_rust_backtrace(out, cap);
}

// gs_wall_clock writes 16 bytes or nothing: nothing and -1 below 16 bytes of room.
static void check_wall_clock(void) {
  for (size_t cap = 0; cap <= 32; cap++) {
    uint8_t *block = malloc(cap + 2 * GUARD);
    memset(block, GUARD_BYTE, cap + 2 * GUARD);
    uint8_t *buf = block + GUARD;
    int32_t rc = gs_wall_clock(buf, cap);
    size_t wrote = 0;
    for (size_t i = 0; i < cap; i++) {
      if (buf[i] != GUARD_BYTE) wrote = i + 1;
    }
    int guards = 1;
    for (size_t i = 0; i < GUARD; i++) guards = guards && block[i] == GUARD_BYTE && buf[cap + i] == GUARD_BYTE;
    if (!guards || (cap < 16 && (rc != -1 || wrote != 0)) || (cap >= 16 && (rc != 0 || wrote > 16))) {
      fprintf(stderr, "gs_wall_clock: cap %zu returned %d and wrote %zu bytes\n", cap, rc, wrote);
      failures++;
    }
    uint8_t *exact = malloc(cap ? cap : 1);
    gs_wall_clock(exact, cap);
    free(exact);
    free(block);
  }
}

static int64_t errmsg(void *ctx, uint8_t *out, size_t cap) {
  return gs_errmsg(*(uint64_t *)ctx, out, cap);
}

static int64_t column_text(void *ctx, uint8_t *out, size_t cap) {
  return gs_column_copy(*(uint64_t *)ctx, 0, out, cap);
}

static int64_t column_blob(void *ctx, uint8_t *out, size_t cap) {
  return gs_column_blob_copy(*(uint64_t *)ctx, 0, out, cap);
}

// Prepares `SELECT ?1` on `db`, binds 1,000 bytes as text or as a blob, and checks the column copy
// shim on the row.
static void check_column(uint64_t db, int blob) {
  uint8_t data[1000];
  for (int i = 0; i < 1000; i++) {
    // Text: "é" pairs and ASCII; blob: every byte value, NUL included.
    data[i] = blob ? (uint8_t)(i * 7) : (i % 3 == 2 ? 'x' : (i % 3 == 0 ? 0xc3 : 0xa9));
  }
  uint64_t st = 0;
  int32_t tail = 0;
  const char *sql = "SELECT ?1";
  if (gs_prepare(db, (const uint8_t *)sql, strlen(sql), &st, &tail) != 0) {
    fprintf(stderr, "gs_prepare failed\n");
    failures++;
    return;
  }
  if (blob) gs_bind_blob(st, 1, data, sizeof data);
  else gs_bind_text(st, 1, data, sizeof data);
  if (gs_step(st) != 100) {
    fprintf(stderr, "gs_step gave no row\n");
    failures++;
  } else if (blob) {
    check("gs_column_blob_copy", column_blob, &st, 1100, PREFIX);
  } else {
    check("gs_column_copy", column_text, &st, 1100, PREFIX);
  }
  uint8_t back[1000];
  if ((blob ? column_blob(&st, back, sizeof back) : column_text(&st, back, sizeof back)) != 1000 || memcmp(back, data, sizeof data) != 0) {
    fprintf(stderr, "%s: the copy is not the bound value\n", blob ? "gs_column_blob_copy" : "gs_column_copy");
    failures++;
  }
  gs_finalize(st);
}

int main(void) {
  check("gs_home_dir", home, 0, 1100, ALL_OR_NOTHING);
#if defined(__APPLE__)
  // Elsewhere gs_temp_dir has no text to give: it always returns -1 and writes nothing.
  check("gs_temp_dir", temp, 0, 1100, ALL_OR_NOTHING);
#else
  {
    uint8_t probe[GUARD];
    memset(probe, GUARD_BYTE, sizeof probe);
    int64_t got = gs_temp_dir(probe, sizeof probe);
    for (size_t i = 0; i < sizeof probe; i++) {
      if (probe[i] != GUARD_BYTE) got = 0;
    }
    if (got != -1) {
      fprintf(stderr, "gs_temp_dir: wrote to its buffer or did not return -1 (returned %lld)\n", (long long)got);
      failures++;
    }
  }
#endif
  // A value longer than the first buffer gest gives it (256 bytes).
  char bt[400];
  memset(bt, 'f', sizeof bt - 1);
  bt[sizeof bt - 1] = 0;
  setenv("RUST_BACKTRACE", bt, 1);
  check("gs_rust_backtrace", rust_backtrace, 0, 500, ALL_OR_NOTHING);
  check_wall_clock();

  uint64_t db = 0;
  const char *mem = ":memory:";
  if (gs_open((const uint8_t *)mem, strlen(mem), &db) != 0) {
    fprintf(stderr, "gs_open failed\n");
    return 2;
  }
  // A long message: "no such table: " and 600 two-byte chars.
  char sql[2048] = "SELECT * FROM \"";
  for (int i = 0; i < 600; i++) strcat(sql, "\xc3\xa9");
  strcat(sql, "\"");
  gs_exec(db, (const uint8_t *)sql, strlen(sql));
  check("gs_errmsg", errmsg, &db, 1300, PREFIX);
  check_column(db, 0);
  check_column(db, 1);
  gs_close(db);

  failures += check_request_panic();

  // The list of open connections cannot grow: the open that needs it to fails with
  // SQLITE_NOMEM (7) and gives no connection.
  realloc_fails = 1;
  int refused = 0;
  for (int i = 0; i < 64 && !refused; i++) {
    uint64_t h = 0;
    int rc = gs_open((const uint8_t *)mem, strlen(mem), &h);
    if (rc == 7 && h == 0) {
      refused = 1;
    } else if (rc != 0 || h == 0) {
      fprintf(stderr, "gs_open with realloc failing: rc %d, handle %llu\n", rc, (unsigned long long)h);
      failures++;
      break;
    }
  }
  realloc_fails = 0;
  if (!refused) {
    fprintf(stderr, "gs_open never refused a connection it could not track\n");
    failures++;
  }
  gs_close_all();
  if (gs_open((const uint8_t *)mem, strlen(mem), &db) != 0 || db == 0) {
    fprintf(stderr, "gs_open failed after realloc recovered\n");
    failures++;
  } else {
    gs_close(db);
  }

  if (failures) {
    fprintf(stderr, "%d guard failures\n", failures);
    return 1;
  }
  printf("guards intact\n");
  return 0;
}

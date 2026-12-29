// Thin C shim over the system libsqlite3 for Blood's `extern service`.
// Handles cross as uint64_t; byte buffers cross as (ptr, len) with no NUL terminator.
// The Blood side refuses SQL and paths that hold a NUL byte; the shim checks again, because a C
// string would silently end at the first NUL.
#include <sqlite3.h>
#include <stdint.h>
#include <string.h>
#include <stdlib.h>
#include <unistd.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <sys/stat.h>
#include <pthread.h>

#define GS_NUL_REFUSED SQLITE_MISUSE

// The result of a statement that a panicked `gest serve` request may not run (gs_panic_refuses in
// gest_sys.c). No SQLite result code has these bits; the Blood side turns it into the panic.
#define GS_PANICKED 0x47530000
int gs_panic_refuses(const uint8_t *sql, size_t n);
int gs_request_panicked(void);

static int gs_refused_stmt(sqlite3_stmt *st) {
  if (!gs_request_panicked()) return 0;
  const char *q = st ? sqlite3_sql(st) : 0;
  return gs_panic_refuses((const uint8_t *)(q ? q : ""), q ? strlen(q) : 0);
}

// Copies (ptr, len) into a fresh NUL-terminated string, or returns 0 when the bytes hold a NUL.
static char *cstr(const uint8_t *p, size_t n) {
  if (n > 0 && memchr(p, 0, n)) return 0;
  char *s = malloc(n + 1);
  if (!s) return 0;
  if (n > 0) memcpy(s, p, n);
  s[n] = 0;
  return s;
}

// libsql 0.9.30 bundles SQLite 3.45.1, whose unix VFS has a 512-byte path limit (MAX_PATHNAME).
// Before it opens a database, its pager makes the full path name with `unixFullPathname` into a
// buffer of 513 bytes, and refuses with SQLITE_CANTOPEN (14) when that fails, or when the full
// name plus 8 bytes for the "-journal" suffix is longer than 512. So 504 bytes is the longest
// path that opens. The system library allows longer names, so the shim makes the name the same
// way and refuses as libsql does. The code below follows `unixFullPathname`,
// `appendAllPathElements` and `appendOnePathElement` of that SQLite: the name is made absolute
// from the current directory, `.` is dropped and `..` removes the last element, and each element
// is checked with lstat(2). A symlink, a dangling one too, is replaced by its target (relative to
// the directory that holds it), at most 200 times. lstat failing with anything but ENOENT, or a
// failed readlink, is an error. The bytes are compared as they are: no Unicode normalization.
#define GS_LIBSQL_MAX_PATHNAME 512
#define GS_SQLITE_MAX_SYMLINK 200
#define GS_SQLITE_MAX_PATHLEN FILENAME_MAX

typedef struct {
  int rc;        // non-zero after any error
  int nSymlink;  // symlinks resolved
  char *zOut;    // the name under construction
  int nOut;      // bytes of space in zOut
  int nUsed;     // bytes of zOut in use
} GsDbPath;

static void gs_append_all(GsDbPath *p, const char *zPath);

static void gs_append_one(GsDbPath *p, const char *zName, int nName) {
  if (zName[0] == '.') {
    if (nName == 1) return;
    if (zName[1] == '.' && nName == 2) {
      if (p->nUsed > 1) {
        while (p->zOut[--p->nUsed] != '/') {}
      }
      return;
    }
  }
  if (p->nUsed + nName + 2 >= p->nOut) {
    p->rc = 1;
    return;
  }
  p->zOut[p->nUsed++] = '/';
  memcpy(&p->zOut[p->nUsed], zName, (size_t)nName);
  p->nUsed += nName;
  if (p->rc == 0) {
    struct stat buf;
    p->zOut[p->nUsed] = 0;
    if (lstat(p->zOut, &buf) != 0) {
      if (errno != ENOENT) p->rc = 1;
    } else if (S_ISLNK(buf.st_mode)) {
      char zLnk[GS_SQLITE_MAX_PATHLEN + 2];
      if (p->nSymlink++ > GS_SQLITE_MAX_SYMLINK) {
        p->rc = 1;
        return;
      }
      ssize_t got = readlink(p->zOut, zLnk, sizeof(zLnk) - 2);
      if (got <= 0 || got >= (ssize_t)sizeof(zLnk) - 2) {
        p->rc = 1;
        return;
      }
      zLnk[got] = 0;
      if (zLnk[0] == '/') {
        p->nUsed = 0;
      } else {
        p->nUsed -= nName + 1;
      }
      gs_append_all(p, zLnk);
    }
  }
}

static void gs_append_all(GsDbPath *p, const char *zPath) {
  int i = 0, j = 0;
  do {
    while (zPath[i] && zPath[i] != '/') i++;
    if (i > j) gs_append_one(p, &zPath[j], i - j);
    j = i + 1;
  } while (zPath[i++]);
}

// 1 when libsql's SQLite would refuse to open `path` with SQLITE_CANTOPEN because of its full
// path name, as described above.
static int too_long_for_libsql(const char *path) {
  if (!path[0] || strcmp(path, ":memory:") == 0) return 0;
  char zOut[GS_LIBSQL_MAX_PATHNAME + 1];
  GsDbPath p = {0, 0, zOut, GS_LIBSQL_MAX_PATHNAME + 1, 0};
  if (path[0] != '/') {
    char zPwd[GS_SQLITE_MAX_PATHLEN + 2];
    if (getcwd(zPwd, sizeof(zPwd) - 2) == 0) return 1;
    gs_append_all(&p, zPwd);
  }
  gs_append_all(&p, path);
  zOut[p.nUsed] = 0;
  if (p.rc || p.nUsed < 2) return 1;
  return strlen(zOut) + 8 > GS_LIBSQL_MAX_PATHNAME;
}

// The connections gs_open made and gs_close has not closed, for gs_close_all.
static pthread_mutex_t gs_open_lock = PTHREAD_MUTEX_INITIALIZER;
static sqlite3 **gs_open_dbs = 0;
static size_t gs_open_count = 0;
static size_t gs_open_cap = 0;

// Adds `db` to the list; returns 0, or SQLITE_NOMEM when the list cannot grow. gs_open then
// closes `db` and fails, so every open connection is on the list (review finding 10).
static int gs_track(sqlite3 *db) {
  int rc = SQLITE_OK;
  pthread_mutex_lock(&gs_open_lock);
  if (gs_open_count == gs_open_cap) {
    size_t cap = gs_open_cap ? gs_open_cap * 2 : 8;
    sqlite3 **grown = realloc(gs_open_dbs, cap * sizeof(sqlite3 *));
    if (grown) {
      gs_open_dbs = grown;
      gs_open_cap = cap;
    }
  }
  if (gs_open_count < gs_open_cap) {
    gs_open_dbs[gs_open_count++] = db;
  } else {
    rc = SQLITE_NOMEM;
  }
  pthread_mutex_unlock(&gs_open_lock);
  return rc;
}

static void gs_untrack(sqlite3 *db) {
  pthread_mutex_lock(&gs_open_lock);
  for (size_t i = 0; i < gs_open_count; i++) {
    if (gs_open_dbs[i] == db) {
      gs_open_dbs[i] = gs_open_dbs[--gs_open_count];
      break;
    }
  }
  pthread_mutex_unlock(&gs_open_lock);
}

// A Rust panic of the main thread unwinds before the process ends, and the drops finalize every
// statement and close every connection: an open transaction rolls back, and the last close
// checkpoints the WAL and removes the -wal and -shm files. The port ends such a panic with an
// exit (gest.chrono.RustNow), so it does the same here first.
int gs_close_all(void) {
  pthread_mutex_lock(&gs_open_lock);
  for (size_t i = 0; i < gs_open_count; i++) {
    sqlite3 *db = gs_open_dbs[i];
    sqlite3_stmt *st;
    while ((st = sqlite3_next_stmt(db, 0)) != 0) sqlite3_finalize(st);
    sqlite3_close_v2(db);
  }
  gs_open_count = 0;
  pthread_mutex_unlock(&gs_open_lock);
  return 0;
}

int gs_open(const uint8_t *p, size_t n, uint64_t *out) {
  sqlite3 *db = 0;
  *out = 0;
  char *path = cstr(p, n);
  if (!path) return GS_NUL_REFUSED;
  if (too_long_for_libsql(path)) {
    free(path);
    return SQLITE_CANTOPEN;
  }
  int rc = sqlite3_open_v2(path, &db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE, 0);
  free(path);
  *out = (uint64_t)(uintptr_t)db;
  if (db && gs_track(db) != SQLITE_OK) {
    sqlite3_close_v2(db);
    *out = 0;
    return SQLITE_NOMEM;
  }
  if (db) sqlite3_extended_result_codes(db, 1);
  // macOS's system SQLite keeps the -wal and -shm files after the last connection closes
  // (SQLITE_FCNTL_PERSIST_WAL defaults to 1 there). libsql's bundled SQLite removes them, so the
  // .gest/ directory after a command holds only gest.db, as with the oracle.
  if (db && rc == SQLITE_OK) {
    int persist = 0;
    sqlite3_file_control(db, "main", SQLITE_FCNTL_PERSIST_WAL, &persist);
  }
  return rc;
}

int gs_close(uint64_t db) {
  gs_untrack((sqlite3 *)(uintptr_t)db);
  return sqlite3_close_v2((sqlite3 *)(uintptr_t)db);
}

int gs_busy_timeout(uint64_t db, int ms) { return sqlite3_busy_timeout((sqlite3 *)(uintptr_t)db, ms); }

int gs_get_autocommit(uint64_t db) { return sqlite3_get_autocommit((sqlite3 *)(uintptr_t)db); }

// sqlite3_limit: sets limit `id` to `v` (clamped by SQLite to the compile-time maximum) and returns
// the old value; `v` < 0 only reads it.
int gs_limit(uint64_t db, int id, int v) { return sqlite3_limit((sqlite3 *)(uintptr_t)db, id, v); }

// Runs every statement of a batch, in order, stopping at the first error (libsql `execute_batch`).
int gs_exec(uint64_t db, const uint8_t *p, size_t n) {
  if (gs_panic_refuses(p, n)) return GS_PANICKED;
  char *sql = cstr(p, n);
  if (!sql) return GS_NUL_REFUSED;
  int rc = sqlite3_exec((sqlite3 *)(uintptr_t)db, sql, 0, 0, 0);
  free(sql);
  return rc;
}

// Copies the last error message into out; returns its full length.
int64_t gs_errmsg(uint64_t db, uint8_t *out, size_t cap) {
  const char *m = sqlite3_errmsg((sqlite3 *)(uintptr_t)db);
  size_t n = strlen(m);
  memcpy(out, m, n < cap ? n : cap);
  return (int64_t)n;
}

// Prepares the first statement of sql. `*tail` gets 1 when more SQL than whitespace and comments
// follows that statement, else 0. SQLite's own tokenizer decides: each remaining piece is prepared
// and must yield no statement.
int gs_prepare(uint64_t db, const uint8_t *sql, size_t len, uint64_t *out, int32_t *tail) {
  sqlite3 *h = (sqlite3 *)(uintptr_t)db;
  sqlite3_stmt *st = 0;
  const char *rest = 0;
  *out = 0;
  *tail = 0;
  if (gs_panic_refuses(sql, len)) return GS_PANICKED;
  if (len > 0 && memchr(sql, 0, len)) return GS_NUL_REFUSED;
  if (len > 0x7fffffff) return SQLITE_TOOBIG;
  int rc = sqlite3_prepare_v2(h, (const char *)sql, (int)len, &st, &rest);
  *out = (uint64_t)(uintptr_t)st;
  if (rc != SQLITE_OK || !rest) return rc;
  const char *end = (const char *)sql + len;
  while (rest < end) {
    sqlite3_stmt *more = 0;
    const char *next = 0;
    int rc2 = sqlite3_prepare_v2(h, rest, (int)(end - rest), &more, &next);
    if (rc2 != SQLITE_OK || more) {
      if (more) sqlite3_finalize(more);
      *tail = 1;
      break;
    }
    if (!next || next <= rest) break;
    rest = next;
  }
  return rc;
}

int gs_bind_null(uint64_t st, int i) { return sqlite3_bind_null((sqlite3_stmt *)(uintptr_t)st, i); }
int gs_bind_int64(uint64_t st, int i, int64_t v) { return sqlite3_bind_int64((sqlite3_stmt *)(uintptr_t)st, i, v); }
int gs_bind_double(uint64_t st, int i, double v) { return sqlite3_bind_double((sqlite3_stmt *)(uintptr_t)st, i, v); }
// Explicit length, so embedded NUL bytes are kept. A NULL pointer would bind SQL NULL, so an
// empty value gets a non-NULL pointer.
int gs_bind_text(uint64_t st, int i, const uint8_t *p, size_t n) {
  if (n > 0x7fffffff) return SQLITE_TOOBIG;
  const char *s = (n == 0 || !p) ? "" : (const char *)p;
  return sqlite3_bind_text((sqlite3_stmt *)(uintptr_t)st, i, s, (int)n, SQLITE_TRANSIENT);
}
int gs_bind_blob(uint64_t st, int i, const uint8_t *p, size_t n) {
  sqlite3_stmt *s = (sqlite3_stmt *)(uintptr_t)st;
  if (n > 0x7fffffff) return SQLITE_TOOBIG;
  if (n == 0 || !p) return sqlite3_bind_zeroblob(s, i, 0);
  return sqlite3_bind_blob(s, i, p, (int)n, SQLITE_TRANSIENT);
}
int gs_param_count(uint64_t st) { return sqlite3_bind_parameter_count((sqlite3_stmt *)(uintptr_t)st); }

int gs_step(uint64_t st) {
  if (gs_refused_stmt((sqlite3_stmt *)(uintptr_t)st)) return GS_PANICKED;
  return sqlite3_step((sqlite3_stmt *)(uintptr_t)st);
}
int gs_finalize(uint64_t st) { return sqlite3_finalize((sqlite3_stmt *)(uintptr_t)st); }
int gs_column_count(uint64_t st) { return sqlite3_column_count((sqlite3_stmt *)(uintptr_t)st); }
int gs_column_type(uint64_t st, int i) { return sqlite3_column_type((sqlite3_stmt *)(uintptr_t)st, i); }
int64_t gs_column_int64(uint64_t st, int i) { return sqlite3_column_int64((sqlite3_stmt *)(uintptr_t)st, i); }
double gs_column_double(uint64_t st, int i) { return sqlite3_column_double((sqlite3_stmt *)(uintptr_t)st, i); }

// Text in two calls: length first, then a copy into a buffer of that size.
int64_t gs_column_bytes(uint64_t st, int i) {
  sqlite3_stmt *s = (sqlite3_stmt *)(uintptr_t)st;
  sqlite3_column_text(s, i);
  return sqlite3_column_bytes(s, i);
}
int64_t gs_column_copy(uint64_t st, int i, uint8_t *out, size_t cap) {
  sqlite3_stmt *s = (sqlite3_stmt *)(uintptr_t)st;
  const unsigned char *t = sqlite3_column_text(s, i);
  size_t n = (size_t)sqlite3_column_bytes(s, i);
  if (t) memcpy(out, t, n < cap ? n : cap);
  return (int64_t)n;
}

// A BLOB in two calls, read without any text conversion.
int64_t gs_column_blob_bytes(uint64_t st, int i) {
  sqlite3_stmt *s = (sqlite3_stmt *)(uintptr_t)st;
  sqlite3_column_blob(s, i);
  return sqlite3_column_bytes(s, i);
}
int64_t gs_column_blob_copy(uint64_t st, int i, uint8_t *out, size_t cap) {
  sqlite3_stmt *s = (sqlite3_stmt *)(uintptr_t)st;
  const void *b = sqlite3_column_blob(s, i);
  size_t n = (size_t)sqlite3_column_bytes(s, i);
  if (b && n > 0) memcpy(out, b, n < cap ? n : cap);
  return (int64_t)n;
}

// 1 when the database's `-shm` file exists and cannot be opened for writing, as SQLite's unix VFS
// tries it (O_RDWR). SQLite then maps the WAL index read-only. libsql's bundled SQLite 3.45.1
// refuses every write on such a connection with SQLITE_READONLY, and macOS's 3.43.2 answers
// SQLITE_BUSY; the wrapper uses this to report libsql's error.
int gs_shm_readonly(uint64_t db) {
  const char *f = sqlite3_db_filename((sqlite3 *)(uintptr_t)db, "main");
  if (!f || !*f) return 0;
  size_t n = strlen(f);
  char *p = malloc(n + 5);
  if (!p) return 0;
  memcpy(p, f, n);
  memcpy(p + n, "-shm", 5);
  int ro = 0;
  int fd = open(p, O_RDWR | O_CLOEXEC);
  if (fd >= 0) close(fd);
  else if (errno == EACCES || errno == EPERM || errno == EROFS) ro = 1;
  free(p);
  return ro;
}

int64_t gs_changes(uint64_t db) { return sqlite3_changes64((sqlite3 *)(uintptr_t)db); }

// libsql's `tracing::trace!` lines (`executing `..``, `preparing `..``, `query for prepared
// statement`), which the oracle's logger prints at the trace level. A root turns them on with the
// logger's rendered `TRACE` tag as `prefix` (empty turns them off); each line is then
// `<prefix> <msg>\n` on stderr, written straight to fd 2 like the logger's own lines.
static char *gs_trace_prefix = 0;
static size_t gs_trace_prefix_len = 0;

int gs_set_trace(const uint8_t *p, size_t n) {
  free(gs_trace_prefix);
  gs_trace_prefix = 0;
  gs_trace_prefix_len = 0;
  if (n == 0) return 0;
  gs_trace_prefix = malloc(n);
  if (!gs_trace_prefix) return SQLITE_NOMEM;
  memcpy(gs_trace_prefix, p, n);
  gs_trace_prefix_len = n;
  return 0;
}

int gs_trace_on(void) { return gs_trace_prefix != 0; }

int gs_trace(const uint8_t *p, size_t n) {
  if (!gs_trace_prefix || gs_request_panicked()) return 0;
  size_t len = gs_trace_prefix_len + 1 + n + 1;
  char *line = malloc(len);
  if (!line) return SQLITE_NOMEM;
  memcpy(line, gs_trace_prefix, gs_trace_prefix_len);
  line[gs_trace_prefix_len] = ' ';
  if (n > 0) memcpy(line + gs_trace_prefix_len + 1, p, n);
  line[len - 1] = '\n';
  size_t off = 0;
  while (off < len) {
    ssize_t w = write(2, line + off, len - off);
    if (w < 0) {
      if (errno == EINTR) continue;
      break;
    }
    off += (size_t)w;
  }
  free(line);
  return 0;
}

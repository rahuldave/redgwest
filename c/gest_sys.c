// Small C shim for the process facts Blood's std does not expose: the password database entry of
// the current user (Rust's `std::env::home_dir` fallback), the per-user temp directory (Rust's
// `std::env::temp_dir` fallback on macOS), the OS id of the calling thread (Rust's panic message)
// and, for tests only, a way to point the process's stdin at a file and back. It also holds
// Rust's runtime start for the standard descriptors (gs_open_std_fds).
#include <errno.h>
#include <pwd.h>
#if defined(__linux__)
#include <sys/syscall.h>
#endif
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <pthread.h>
#include <time.h>
#include <dirent.h>
#include <stdio.h>
#if defined(__APPLE__)
#include <mach-o/dyld.h>
#endif

// Rust std `home_dir` fallback on Unix: getpwuid_r(getuid()) with a buffer of
// sysconf(_SC_GETPW_R_SIZE_MAX) bytes, or 512 when that is negative. Copies pw_dir into `out`
// and returns its length; returns -1 when there is no entry or the call fails. When pw_dir does
// not fit, returns its length and copies nothing, so the caller can retry with a bigger buffer.
int64_t gs_home_dir(uint8_t *out, size_t cap) {
  long amt = sysconf(_SC_GETPW_R_SIZE_MAX);
  size_t n = amt < 0 ? 512 : (size_t)amt;
  char *buf = malloc(n);
  if (!buf) return -1;
  struct passwd pw;
  struct passwd *result = 0;
  int rc = getpwuid_r(getuid(), &pw, buf, n, &result);
  if (rc != 0 || result == 0) {
    free(buf);
    return -1;
  }
  size_t len = strlen(result->pw_dir);
  if (len <= cap) memcpy(out, result->pw_dir, len);
  free(buf);
  return (int64_t)len;
}

// Rust std `temp_dir` fallback on Apple targets when TMPDIR is unset:
// confstr(_CS_DARWIN_USER_TEMP_DIR), without the trailing NUL. Copies the text into `out` and
// returns its length; returns -1 when confstr fails or on other targets (Rust then uses /tmp).
// When the text does not fit, returns its length and copies nothing.
int64_t gs_temp_dir(uint8_t *out, size_t cap) {
#if defined(__APPLE__)
  size_t need = confstr(_CS_DARWIN_USER_TEMP_DIR, 0, 0);
  if (need == 0) return -1;
  char *buf = malloc(need);
  if (!buf) return -1;
  size_t got = confstr(_CS_DARWIN_USER_TEMP_DIR, buf, need);
  if (got == 0 || got > need) {
    free(buf);
    return -1;
  }
  size_t len = strlen(buf);
  if (len <= cap) memcpy(out, buf, len);
  free(buf);
  return (int64_t)len;
#else
  (void)out;
  (void)cap;
  return -1;
#endif
}

// The OS id of the calling thread, as Rust 1.95's panic message prints it:
// pthread_threadid_np on Apple targets, gettid on Linux, 0 elsewhere.
uint64_t gs_thread_id(void) {
#if defined(__APPLE__)
  uint64_t tid = 0;
  pthread_threadid_np(0, &tid);
  return tid;
#elif defined(__linux__)
  return (uint64_t)syscall(SYS_gettid);
#else
  return 0;
#endif
}

// Rust std `env::current_exe` on Apple targets: _NSGetExecutablePath as it stands, without
// resolving symlinks or `..` (Blood's std.os.self_path canonicalizes it). Copies the path into
// `out` and returns its length; returns -1 when the call fails or on other targets. When the path
// does not fit, returns its length and copies nothing.
int64_t gs_exec_path(uint8_t *out, size_t cap) {
#if defined(__APPLE__)
  uint32_t need = 0;
  _NSGetExecutablePath(0, &need);
  if (need == 0) return -1;
  char *buf = malloc(need);
  if (!buf) return -1;
  if (_NSGetExecutablePath(buf, &need) != 0) {
    free(buf);
    return -1;
  }
  size_t len = strnlen(buf, need);
  if (len <= cap) memcpy(out, buf, len);
  free(buf);
  return (int64_t)len;
#else
  (void)out;
  (void)cap;
  return -1;
#endif
}

// Tests only: points fd 0 at the file `path` (read only) and returns a duplicate of the old fd 0,
// or -1 on failure.
int32_t gs_stdin_from(const uint8_t *p, size_t n) {
  if (n == 0 || memchr(p, 0, n)) return -1;
  char *path = malloc(n + 1);
  if (!path) return -1;
  memcpy(path, p, n);
  path[n] = 0;
  int fd = open(path, O_RDONLY);
  free(path);
  if (fd < 0) return -1;
  int saved = dup(0);
  if (saved < 0 || dup2(fd, 0) < 0) {
    close(fd);
    if (saved >= 0) close(saved);
    return -1;
  }
  close(fd);
  return saved;
}

// Tests only: restores fd 0 from `saved`, as returned by gs_stdin_from, and closes `saved`.
int32_t gs_stdin_restore(int32_t saved) {
  int rc = dup2(saved, 0);
  close(saved);
  return rc < 0 ? -1 : 0;
}

// Rust std's runtime start, `sanitize_standard_fds` (library/std/src/sys/pal/unix/mod.rs, rustc
// 1.95), as it runs on Apple targets, where poll does not report a closed fd: each of fd 0, 1
// and 2 for which fcntl(F_GETFD) fails with EBADF gets /dev/null, read and write. The first one is
// opened, and each later one is a dup of it. open and dup take the lowest free number, which is
// the closed fd itself, as the loop goes up from 0. Neither sets close-on-exec, so a child such as
// the editor inherits /dev/null on that fd, as it does from Rust. A failed open aborts, as in Rust.
// On Linux Rust polls the three fds first and then fills the same holes in the same order.
int32_t gs_open_std_fds(void) {
  int opened = -1;
  for (int fd = 0; fd < 3; fd++) {
    if (fcntl(fd, F_GETFD) == -1 && errno == EBADF) {
      if (opened != -1 && dup(opened) != -1) continue;
      opened = open("/dev/null", O_RDWR, 0);
      if (opened == -1) abort();
    }
  }
  return 0;
}

// The wall clock as Rust's `SystemTime::now()` reads it on Unix (rustc 1.95,
// library/std/src/sys/pal/unix/time.rs): clock_gettime(CLOCK_REALTIME), whole. Writes tv_sec
// into out[0..8] and tv_nsec into out[8..16], in host byte order, and returns 0; returns -1 when
// `cap` is under 16 or the call fails. chrono's `Utc::now()` reads this (gest.chrono.RustNow).
int32_t gs_wall_clock(uint8_t *out, size_t cap) {
  struct timespec ts;
  if (cap < 16 || clock_gettime(CLOCK_REALTIME, &ts) != 0) return -1;
  int64_t s = (int64_t)ts.tv_sec;
  int64_t n = (int64_t)ts.tv_nsec;
  memcpy(out, &s, 8);
  memcpy(out + 8, &n, 8);
  return 0;
}

// The bytes of the environment variable RUST_BACKTRACE, for a panic text written where Blood's
// environment service cannot be held (the shareable clock layer). Copies them into `out` and
// returns their length, or -1 when it is not set; when they do not fit, returns the length and
// copies nothing.
int64_t gs_rust_backtrace(uint8_t *out, size_t cap) {
  const char *v = getenv("RUST_BACKTRACE");
  if (!v) return -1;
  size_t len = strlen(v);
  if (len <= cap) memcpy(out, v, len);
  return (int64_t)len;
}

// A panic inside one `gest serve` request. In Rust such a panic unwinds that request's task only:
// the hook writes its text, the connection is dropped, and the server goes on. The port's request
// code cannot unwind, so a worker marks each request with gs_request_begin and gs_request_end, and
// a clock read that chrono refuses inside it records the panic here instead of ending the process
// (gest.chrono.RustNow). From then on the thread's request does nothing Rust would not do: SQL
// other than a ROLLBACK is refused (gs_panic_refuses, in gest_sqlite.c), and its log and trace
// lines are dropped. At the end the worker reads the panic and answers as Rust's panicked task.
// The state is per thread, so other workers' requests go on.
static __thread int gs_req_active = 0;
static __thread int gs_req_panicked = 0;
static __thread char *gs_req_panic = 0;
static __thread size_t gs_req_panic_len = 0;

static void gs_req_clear(void) {
  free(gs_req_panic);
  gs_req_panic = 0;
  gs_req_panic_len = 0;
  gs_req_panicked = 0;
}

static void gs_wait_clear(void);

// The calling thread starts a request: no panic recorded yet.
int gs_request_begin(void) {
  gs_req_clear();
  gs_wait_clear();
  gs_req_active = 1;
  return 0;
}

// The calling thread's request ended: forget its panic.
int gs_request_end(void) {
  gs_req_clear();
  gs_wait_clear();
  gs_req_active = 0;
  return 0;
}

// Records a panic at `loc` with `payload` for the calling thread's request. Returns 1 when the
// thread runs a request (the first panic is kept, as the first one ends a Rust task), and 0 when
// it does not: the caller then ends the process as a panic of the main thread does. Also 1 when
// the text cannot be stored: the request must still stop.
int gs_request_panic(const uint8_t *loc, size_t nl, const uint8_t *payload, size_t np) {
  if (!gs_req_active) return 0;
  if (gs_req_panicked) return 1;
  gs_req_panicked = 1;
  char *t = malloc(nl + 1 + np + 1);
  if (!t) return 1;
  if (nl > 0) memcpy(t, loc, nl);
  t[nl] = 0;
  if (np > 0) memcpy(t + nl + 1, payload, np);
  t[nl + 1 + np] = 0;
  gs_req_panic = t;
  gs_req_panic_len = nl + 1 + np;
  return 1;
}

// 1 when the calling thread's request has panicked.
int gs_request_panicked(void) { return gs_req_panicked; }

// The calling thread's panic as the location, a NUL byte and the payload. Copies it into `out`
// and returns its length, or -1 when there is none; when it does not fit, returns the length and
// copies nothing.
int64_t gs_request_panic_text(uint8_t *out, size_t cap) {
  if (!gs_req_panicked) return -1;
  if (gs_req_panic_len <= cap && gs_req_panic_len > 0) memcpy(out, gs_req_panic, gs_req_panic_len);
  return (int64_t)gs_req_panic_len;
}

// A request whose Rust task waits on I/O (the avatar fetch) is polled again later, and that poll
// starts with hyper's date update, which may panic: then nothing after the wait happens. The
// port's worker runs the handler to its end, so from the wait on the thread keeps the request's
// log lines here (gs_defer_line). The serve loop writes them after its own poll for Rust's next
// one, or drops them when that poll panics.
static __thread int gs_req_waited = 0;
static __thread uint8_t *gs_deferred = 0;
static __thread size_t gs_deferred_len = 0, gs_deferred_cap = 0;

static void gs_wait_clear(void) {
  free(gs_deferred);
  gs_deferred = 0;
  gs_deferred_len = gs_deferred_cap = 0;
  gs_req_waited = 0;
}

// The calling thread's request waits on I/O. Returns 1 inside a request, else 0 (no effect).
int gs_request_wait(void) {
  if (!gs_req_active) return 0;
  gs_req_waited = 1;
  return 1;
}

// 1 when the calling thread's request has waited.
int gs_request_waited(void) { return gs_req_waited; }

// Keeps `n` bytes of a log line for the calling thread's request. 0, or -1 when it cannot grow.
int gs_defer_line(const uint8_t *p, size_t n) {
  if (n > SIZE_MAX - gs_deferred_len) return -1;
  if (gs_deferred_len + n > gs_deferred_cap) {
    size_t cap = gs_deferred_cap ? gs_deferred_cap : 256;
    while (cap < gs_deferred_len + n) {
      if (cap > SIZE_MAX / 2) { cap = gs_deferred_len + n; break; }
      cap *= 2;
    }
    uint8_t *q = realloc(gs_deferred, cap);
    if (!q) return -1;
    gs_deferred = q;
    gs_deferred_cap = cap;
  }
  if (n > 0) memcpy(gs_deferred + gs_deferred_len, p, n);
  gs_deferred_len += n;
  return 0;
}

// The kept lines: copies them into `out` and forgets them when they fit, and returns their
// length; when they do not fit, returns the length and copies nothing.
int64_t gs_take_deferred(uint8_t *out, size_t cap) {
  size_t n = gs_deferred_len;
  if (n > cap) return (int64_t)n;
  if (n > 0) memcpy(out, gs_deferred, n);
  gs_deferred_len = 0;
  return (int64_t)n;
}

// 1 when the calling thread's request has panicked and `sql` is not a ROLLBACK: Rust's unwinding
// runs no more SQL but the rollback of a transaction it drops.
int gs_panic_refuses(const uint8_t *sql, size_t n) {
  if (!gs_req_panicked) return 0;
  size_t i = 0;
  while (i < n && (sql[i] == ' ' || sql[i] == '\t' || sql[i] == '\n' || sql[i] == '\r')) i++;
  static const char rb[] = "ROLLBACK";
  if (n - i >= 8) {
    size_t k = 0;
    while (k < 8 && (sql[i + k] == rb[k] || sql[i + k] == rb[k] + 32)) k++;
    if (k == 8 && (n - i == 8 || !((sql[i + 8] >= 'A' && sql[i + 8] <= 'Z') || (sql[i + 8] >= 'a' && sql[i + 8] <= 'z') || (sql[i + 8] >= '0' && sql[i + 8] <= '9') || sql[i + 8] == '_'))) return 0;
  }
  return 1;
}

// Rust's `fs::read_dir(path)` on Unix: the names of the directory's entries in readdir(3) order,
// `.` and `..` left out (rustls-native-certs reads a certificate directory in this order; Blood's
// listing is sorted). The answer is text: `D` and each name as lowercase hex followed by `,`, or,
// when opendir(3) fails, `E` and Rust's `io::Error` text, `<strerror> (os error <n>)`. A failed
// readdir(3) ends the list. Copies the answer into `out` and returns its length; when it does not
// fit, returns the length and copies nothing. -1 when `path` holds a NUL byte or memory runs out.
int64_t gs_read_dir(const uint8_t *p, size_t n, uint8_t *out, size_t cap) {
  if (n > 0 && memchr(p, 0, n)) return -1;
  char *path = malloc(n + 1);
  if (!path) return -1;
  if (n > 0) memcpy(path, p, n);
  path[n] = 0;
  size_t len = 0, room = 256;
  char *ans = malloc(room);
  if (!ans) {
    free(path);
    return -1;
  }
  DIR *d = opendir(path);
  free(path);
  if (!d) {
    int e = errno;
    // strerror(3) gives the text Rust's strerror_r(3) does; gest reads a directory on one thread.
    len = (size_t)snprintf(ans, room, "E%s (os error %d)", strerror(e), e);
    if (len >= room) len = room - 1;
  } else {
    ans[len++] = 'D';
    struct dirent *ent;
    static const char hex[] = "0123456789abcdef";
    while ((ent = readdir(d)) != 0) {
      const char *name = ent->d_name;
      if (strcmp(name, ".") == 0 || strcmp(name, "..") == 0) continue;
      size_t k = strlen(name);
      if (len + 2 * k + 1 > room) {
        while (len + 2 * k + 1 > room) room *= 2;
        char *grown = realloc(ans, room);
        if (!grown) {
          closedir(d);
          free(ans);
          return -1;
        }
        ans = grown;
      }
      for (size_t i = 0; i < k; i++) {
        ans[len++] = hex[(unsigned char)name[i] >> 4];
        ans[len++] = hex[(unsigned char)name[i] & 15];
      }
      ans[len++] = ',';
    }
    closedir(d);
  }
  if (len <= cap) memcpy(out, ans, len);
  free(ans);
  return (int64_t)len;
}

// The web server's glibc heap thresholds (Linux with glibc only). Blood's runtime
// (`std.rt.tune_glibc_mmap`) sets glibc's mmap threshold to 32 MiB + 64 KiB and its trim
// threshold to 64 MiB + 128 KiB once the heap reaches 128 KiB. In `grest serve` every response
// buffer up to 32 MiB then comes from a malloc arena, and each arena (glibc gives each worker
// thread one, up to 8 per core) keeps up to 64 MiB of freed memory. So
// serve sets both thresholds to the values given, before its threads start. A negative value
// leaves that threshold as it is. Rust's gest never calls mallopt; the change is not observable
// apart from memory and speed (PORTING.md, "Issue 26").
//
// It skips under the runtime's own condition (`std.rt.env_has_malloc_override`): an entry of the
// environment starts with `MALLOC_MMAP_THRESHOLD_=`, `MALLOC_TRIM_THRESHOLD_=` or
// `GLIBC_TUNABLES=`. As in the runtime, a secure process (AT_SECURE, for example setuid) ignores
// the environment. The runtime reads the environment it saved at the start, and this reads the
// live `environ`; the two agree because the port never calls setenv. mallopt is not thread-safe, so it also skips when the process has more than
// one thread, or when /proc/self/task cannot be read (`grest serve` calls it with one thread; an
// in-process test of the server has more). Returns 1 when it set the thresholds, 2 when the
// environment made it skip, 3 when other threads made it skip, -1 when mallopt failed, and 0
// where it does nothing (macOS, musl).
#if defined(__linux__) && defined(__GLIBC__)
#include <malloc.h>
#include <sys/auxv.h>
extern char **environ;
static int gs_env_has_prefix(const char *prefix) {
  size_t n = strlen(prefix);
  if (environ == NULL) return 0;
  for (char **e = environ; *e != NULL; e++) {
    if (strncmp(*e, prefix, n) == 0) return 1;
  }
  return 0;
}
static int gs_thread_count(void) {
  DIR *d = opendir("/proc/self/task");
  if (d == NULL) return -1;
  int n = 0;
  struct dirent *e;
  while ((e = readdir(d)) != NULL) {
    if (e->d_name[0] != '.') n++;
  }
  closedir(d);
  return n;
}
#endif
int gs_web_malloc_tune(int64_t mmap_threshold, int64_t trim_threshold) {
#if defined(__linux__) && defined(__GLIBC__)
  if (getauxval(AT_SECURE) == 0 &&
      (gs_env_has_prefix("MALLOC_MMAP_THRESHOLD_=") || gs_env_has_prefix("MALLOC_TRIM_THRESHOLD_=") ||
       gs_env_has_prefix("GLIBC_TUNABLES="))) {
    return 2;
  }
  if (gs_thread_count() != 1) return 3;
  int ok = 1;
  if (mmap_threshold >= 0) ok &= mallopt(M_MMAP_THRESHOLD, (int)mmap_threshold);
  if (trim_threshold >= 0) ok &= mallopt(M_TRIM_THRESHOLD, (int)trim_threshold);
  return ok ? 1 : -1;
#else
  (void)mmap_threshold;
  (void)trim_threshold;
  return 0;
#endif
}

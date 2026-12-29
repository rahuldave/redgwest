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

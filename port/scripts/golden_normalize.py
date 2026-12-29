#!/usr/bin/env python3
"""Normalize raw golden outputs so two runs (Rust oracle, port) can be diffed.

Usage: golden_normalize.py <raw-dir> <out-dir> <tmp-root>

Each step NNN_name has raw files .cmd .out .err .code; this writes <out-dir>/NNN_name.txt and index.tsv.
Rules, applied in this order to every text (command line included). Each rule replaces only the varying
digits or random characters and keeps the shape (separators, digit counts, unit words, plurals), so two binaries
that print a value in different shapes still give different normalized text:
  1. the temp root -> <ROOT>; each other spelling of it keeps its own token, so a binary that prints
     /tmp/... where the other prints /private/tmp/... still differs: <ROOT-/private> (the root without its
     leading /private) and <ROOT+/private> (the root with /private added)
  2. gest ids: a 32-letter k-z id -> <IDn>, its 8-letter short form -> <idn>; n numbers each id by its first
     appearance in the run and is keyed on the whole 32-letter id, so a changed tail gets a new number. A short
     form takes the number of the full id it starts. An 8-letter k-z word is a short id only in context: it
     starts a full id seen anywhere in the run, or the shown prefix is highlighted (ANSI codes inside it), or
     it is a whole stdout (`-q`), or it follows an id label (`id`, `author`, `✓  added note`, `id prefix '`,
     ...); every other occurrence of such a known short id is then replaced too, and an English word such as
     "nonstops" stays as printed. ANSI SGR codes inside an id are kept, moved after the placeholder, so the
     length of the highlighted unique prefix (random, it depends on the ids) is not compared.
  3. RFC 3339 timestamps -> <TSn:{sep}{.fraction digit count}{zone}>, e.g. <TS1:T.6Z>, <TS2:T.6+00:00>; n numbers
     the distinct instants of one step in order of first appearance (the instant, not its spelling, so one
     instant written with Z and with +00:00 keeps one number, and updated_at != created_at shows). A timestamp
     without a fraction (second precision: two events may share a second by chance) -> <TS:...> unnumbered.
     chrono's AutoSi format prints 3 fraction digits when the microseconds are a multiple of 1000 (about 1 in
     1000 stamps), so in a run whose stamps have 6-digit fractions a 3-digit fraction is shown as `.6`; a run
     with no 6-digit fraction keeps `.3`, so a binary that always prints milliseconds still differs. On Linux
     the clock counts nanoseconds and the fractions have 9 digits; AutoSi prints 3 or 6 digits for a whole
     millisecond or microsecond, so in a run with 9-digit fractions a 3- or 6-digit fraction is shown as `.9`.
     Zone text kept verbatim; TZ is fixed. ISO dates -> <DATE>; a date followed by HH:MM -> <DATE> <HH>:<MM>;
     HTTP Date headers in IMF-fixdate form -> <HTTPDATE> (any other form stays as printed)
  4. `revision <git sha>` -> `revision <SHA:len>`; in the build line of `gest version`
     (`v0.6.0 macos-aarch64 (<date> revision <sha>)`) the build date and the revision are masked whatever they
     hold, as `<DATE>` and `<SHA:7>`, because they depend on the build (`unknown` when built outside git or
     without port/scripts/build.sh); the version, the platform and the rest of the line are compared
  5. web: listening port -> <PORT>; CSP nonces -> <NONCE:len>; CSRF tokens and cookies -> <CSRF:len> (a cookie
     made of dot-separated parts -> <CSRF:len.len.len>)
  6. step names containing "files" (listings of .gest/, ordered by random ids) and web_graphs (Mermaid nodes
     ordered by id): ids first seen in the step become <IDnew>, each section (a "=== " block, else a line)
     numbers its own timestamps from 1, then the sections or lines are sorted
  7. relative ages: only the number changes, "3 seconds ago" -> "<N> seconds ago", "1 second ago" ->
     "<N=1> second ago" (so a wrong plural shows); elapsed durations: integer part -> <N>, fraction -> <Fk> with k
     its digit count, only at the end of a request log line ("GET / 200 12ms" -> "GET / 200 <N>ms",
     "... 200 1.5s" -> "... 200 <N>.<F1>s"; "took 12ms" elsewhere stays); thread ids -> <TID>
"""

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port_norm  # noqa: E402

raw, out, root = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
real = os.path.realpath(root)
# Each spelling of the temp root -> its own token. The longest spelling is replaced first.
roots = {real: "<ROOT>"}
for r in (root, real):
    if r.startswith("/private/"):
        roots.setdefault(r[len("/private"):], "<ROOT-/private>")
    else:
        roots.setdefault("/private" + r, "<ROOT+/private>")
    roots.setdefault(r, "<ROOT>")

# The build line of `gest version`: version, platform, then the build date and the revision.
BUILD_LINE = re.compile(r"(?m)^(v\d+\.\d+\.\d+\S* [A-Za-z0-9_-]+ \()[^()\n]* revision [^()\n]*\)$")
SGR = r"(?:\x1b\[[0-9;]*m)"
ID_RE = re.compile(r"(?:(?<=\x1b\[[0-9;]m)|(?<=\x1b\[[0-9;][0-9;]m)|(?<=m)|(?<![A-Za-z0-9_]))((?:[k-z]" + SGR + r"*){8}(?:(?:[k-z]" + SGR + r"*){24})?)(?![A-Za-z0-9_])")
ids = {}  # id key (a full 32-letter id, or "short:" + 8 letters) -> number
FULL_RE = re.compile(r"(?<![A-Za-z0-9_])[k-z]{32}(?![A-Za-z0-9_])")
SHORT_RE = r"(?<![A-Za-z0-9_])([k-z]{8})(?![A-Za-z0-9_])"
# Lines where an 8-letter k-z word can only be a short id (SGR codes removed first).
SHORT_CONTEXTS = [
    re.compile(r"(?m)^\s*(?:id|author|assigned to|assignee|parent|target|task|iteration|artifact|project|note|"
               r"workspace|blocked-by|blocks|blocked by)\s{2,}" + SHORT_RE + r"\s*$"),
    re.compile(r"(?m)^\s*\u2713\s+[a-z]+(?: [a-z]+)*\s{2,}" + SHORT_RE + r"\s*$"),
    re.compile(r"id prefix '" + SHORT_RE + "'"),
    re.compile(r"\"(?:id|short_id|task|iteration|artifact|project|author|parent)\":\s*\"" + SHORT_RE + "\""),
    re.compile(r'class="id-prefix">' + SHORT_RE),
]
RUN_DIGITS = 0  # the longest timestamp fraction of the run, 6 or 9, else 0 (rule 3)
TS_FRACTION_RE = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}\.(\d+)")
full_by_short = {}  # 8 letters -> the first full id seen that starts with them
known_short = set()


def scan_ids(texts):
    """Collect the full ids of the whole run, and the 8-letter words that context shows to be short ids.
    Also notes whether the run prints 6- or 9-digit timestamp fractions (rule 3)."""
    global RUN_DIGITS
    for name, text in texts:
        for f in TS_FRACTION_RE.findall(text):
            if len(f) in (6, 9):
                RUN_DIGITS = max(RUN_DIGITS, len(f))
        plain = re.sub(SGR, "", text)
        for f in FULL_RE.findall(plain):
            full_by_short.setdefault(f[:8], f)
        # a highlighted prefix: ANSI codes between the letters of an 8-letter word
        for m in ID_RE.finditer(text):
            letters = re.sub(SGR, "", m.group(1))
            if len(letters) == 8 and letters != m.group(1):
                known_short.add(letters)
        if name.endswith(".out") and re.fullmatch(r"[k-z]{8}\n?", plain):
            known_short.add(plain.strip())
        for rx in SHORT_CONTEXTS:
            known_short.update(rx.findall(plain))
    known_short.update(full_by_short)


def id_sub(m):
    s = m.group(1)
    before = m.string[max(0, m.start(1) - 24):m.start(1)]
    if before.endswith("m") and not re.search(SGR + "$", before):
        return s  # preceded by a plain letter m, not an escape code
    letters = re.sub(SGR, "", s)
    codes = "".join(re.findall(SGR, s))
    if len(letters) == 32:
        key = letters
    elif len(letters) == 8 and (letters in known_short or letters != s):
        key = full_by_short.get(letters, "short:" + letters)
    else:
        return s
    if key not in ids:
        ids[key] = len(ids) + 1
    n = ids[key]
    return (f"<ID{n}>" if len(letters) == 32 else f"<id{n}>") + codes


PORT = None


class _Ts:
    """A timestamp match with groups 1 date, 2 separator, 3 fraction, 4 zone, 5 time."""

    def __init__(self, m):
        self.g = {1: m.group(1), 2: m.group(2), 3: m.group(4), 4: m.group(5), 5: m.group(3)}

    def group(self, i):
        return self.g[i]


stamps = {}  # instant (date, time, fraction) -> number, reset for each step


def ts_sub(m):
    sep, fraction, zone = m.group(2), m.group(3), m.group(4) or ""
    digits = None if fraction is None else len(fraction)
    if digits is not None and digits < RUN_DIGITS and digits in (3, 6):
        digits = RUN_DIGITS  # chrono AutoSi on a whole millisecond or microsecond (see rule 3)
    shape = f"{sep}{'.' + str(digits) if digits is not None else ''}{zone}"
    if fraction is None:
        return f"<TS:{shape}>"
    key = (m.group(1), m.group(5), fraction.rstrip("0"))
    if key not in stamps:
        stamps[key] = len(stamps) + 1
    return f"<TS{stamps[key]}:{shape}>"


def lens_sub(m):
    """Keep the prefix; a random token becomes <CSRF:len> (dot-separated parts: <CSRF:len.len>)."""
    if m.group(2).startswith("<CSRF:"):
        return m.group(0)  # already normalized (some steps are normalized twice)
    return m.group(1) + "<CSRF:" + ".".join(str(len(p)) for p in m.group(2).split(".")) + ">"


def frac(digits):
    return "" if digits is None else f".<F{len(digits)}>"


def norm(text):
    for r in sorted(roots, key=len, reverse=True):
        text = text.replace(r, roots[r])
    text = BUILD_LINE.sub(r"\1<DATE> revision <SHA:7>)", text)
    text = re.sub(r"\bT_([k-z]{12})\b", lambda m: "T_" + id_sub(re.match(r"(.{8})", m.group(1))) + "<m12>", text)
    text = ID_RE.sub(id_sub, text)
    text = re.sub(r"(\d{4}-\d{2}-\d{2})([T ])(\d{2}:\d{2}:\d{2})(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?",
                  lambda m: ts_sub(_Ts(m)), text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2} \d{2}:\d{2}\b(?!:\d)", "<DATE> <HH>:<MM>", text)
    text = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "<DATE>", text)
    text = re.sub(r"/\d{4}-\d{2}/", "/<YYYY-MM>/", text)
    text = re.sub(r"(?im)^(date: )(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun), \d{2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) "
                  r"\d{4} \d{2}:\d{2}:\d{2} GMT(?=\r?$)", r"\1<HTTPDATE>", text)
    text = re.sub(r"revision ([0-9a-f]{6,40})\b", lambda m: f"revision <SHA:{len(m.group(1))}>", text)
    if PORT:
        text = port_norm.sub_text(text, PORT)
    text = re.sub(r"(nonce-|nonce=\"|nonce=)([A-Za-z0-9+/=_-]{8,})", lambda m: f"{m.group(1)}<NONCE:{len(m.group(2))}>", text)
    text = re.sub(r"(name=\"csrf-token\" content=\"|name=\"_csrf\" value=\"|\"csrf_token\":\s*\")([^\"]+)", lens_sub, text)
    text = re.sub(r"(?im)^(set-cookie: [^=]+=)([^;\s]+)", lens_sub, text)
    text = re.sub(r"(X-CSRF-Token[\"']?\s*[:=]\s*[\"'])([^\"']+)", lens_sub, text)
    text = re.sub(r"\b(\d+)( (?:second|minute|hour|day|week|month|year)s? ago)\b",
                  lambda m: ("<N=1>" if m.group(1) == "1" else "<N>") + m.group(2), text)
    # Only the elapsed time at the end of a request log line varies (web/request_log.rs:
    # `<method> <path> <status> <elapsed>`, `12ms` under a second, else `1.5s`); a duration
    # anywhere else is output and stays as printed.
    text = re.sub(r"(?m)(\b(?:GET|HEAD|POST|PUT|PATCH|DELETE|OPTIONS|CONNECT|TRACE) \S+ \d{3} )(\d+)(?:\.(\d+))?(ms|s)(\x1b\[0m)?(?=\r?$)",
                  lambda m: m.group(1) + "<N>" + frac(m.group(3)) + m.group(4) + (m.group(5) or ""), text)
    text = re.sub(r"thread '([^']*)' \(\d+\)", r"thread '\1' (<TID>)", text)
    return text


TS_NUM = re.compile(r"<TS(\d+):")


def renumber_stamps(part):
    """Number the timestamps of `part` from 1 in order of first appearance."""
    seen = {}
    return TS_NUM.sub(lambda m: f"<TS{seen.setdefault(m.group(1), len(seen) + 1)}:", part)


def sort_sections(stdout, sections):
    """Listings of .gest/ files are ordered by random ids: sort them after normalization. The instants of
    such a step are numbered in that random order, so each section (or line) numbers its own instants."""
    if sections and "=== " in stdout:
        parts = re.split(r"(?m)^(?==== )", stdout)
    else:
        parts = stdout.splitlines(keepends=True)
    parts = [renumber_stamps(p) for p in parts if p]
    return "".join(sorted(parts))


steps = sorted({p.name.rsplit(".", 1)[0] for p in raw.iterdir()})
# find the web port from the serve command line, if any
for s in steps:
    cmd = (raw / f"{s}.cmd").read_text()
    m = re.search(r"127\.0\.0\.1:(\d{4,5})", cmd)
    if m:
        PORT = m.group(1)
        break
scan_ids([(p.name, p.read_bytes().decode("utf-8", "replace")) for p in sorted(raw.iterdir())])
out.mkdir(parents=True, exist_ok=True)
index = ["step\texit\tcommand"]
for s in steps:
    def rd(ext):
        p = raw / f"{s}.{ext}"
        return p.read_bytes().decode("utf-8", "replace") if p.exists() else ""
    stamps.clear()
    cmd, o, e, code = rd("cmd"), rd("out"), rd("err"), rd("code").strip()
    body = f"{cmd}exit: {code}\n--- stdout ---\n{o}" + ("" if o.endswith("\n") or not o else "\n<no newline at end>\n") + \
           f"--- stderr ---\n{e}" + ("" if e.endswith("\n") or not e else "\n<no newline at end>\n")
    if "files" in s or s.endswith("web_graphs"):
        seen = len(ids)
        o = norm(o)
        # ids first seen here are numbered in a random order: give them one name, then sort
        o = re.sub(r"<(ID|id)(\d+)>", lambda m: m.group(0) if int(m.group(2)) <= seen else f"<{m.group(1)}new>", o)
        for k in [k for k, n in ids.items() if n > seen]:
            del ids[k]
        o = sort_sections(o, "files" in s)
        body = f"{cmd}exit: {code}\n--- stdout ---\n{o}--- stderr ---\n{e}"
    body = norm(body)
    (out / f"{s}.txt").write_text(body)
    first = norm(cmd.splitlines()[0]) if cmd else ""
    index.append(f"{s}\t{code}\t{first}")
(out / "index.tsv").write_text("\n".join(index) + "\n")

#!/usr/bin/env python3
"""Differential fuzzer for gest's command line: the Blood port against the Rust oracle.

Usage:
  python3 port/scripts/cli_fuzz.py build-dump OUT_DIR
      Build the instrumented oracle: gest v0.6.0 against a copy of clap_builder 4.6.7 that can dump
      its command model (GEST_DUMP_MODEL=1) and its parse result (GEST_DUMP_MATCHES=1). Needs the
      gest sources at ../gest (or $GEST_SRC), cargo, and the crates in ~/.cargo/registry (offline).
      Prints the path of the binary.
  python3 port/scripts/cli_fuzz.py capture ORACLE
      Regenerate cli/help_styled.blood: every help text in port/cli-help as clap prints it with
      colors (CLICOLOR_FORCE=1), plus the root's long help with an unpainted banner
      (CLICOLOR_FORCE=0). Checks that port/cli-help still matches the oracle.
  python3 port/scripts/cli_fuzz.py build-port-dump OUT
      Build the port's dump binary at OUT: a copy of the tree whose main.blood calls
      gest.cmdline.dump.run, which prints the raw parse result and the typed values of a command
      line that parses (and exits 0) and behaves as gest otherwise. The release binary has no
      dump hook.
  python3 port/scripts/cli_fuzz.py run --oracle ORACLE --dump DUMP --port PORT --port-dump PDUMP
                                       [--n N] [--seed S] [--jobs J] [--keep FILE] [--report FILE]
      Generate N argv vectors (default 20000) from the command model, some with bytes that are not
      UTF-8 and some run under another program name, and compare. An argv the instrumented oracle
      parses is compared by parse result: PDUMP's two lines must equal the oracle's dump (command
      path, every argument id, source and raw values, in clap's order) and the Debug of the derive
      struct clap filled (the typed values, compared value by value). Any other argv (help,
      version, usage error) is run through the real oracle and PORT, and stdout, stderr and exit
      status must be equal. Some vectors run under a color setting (CLICOLOR_FORCE, NO_COLOR,
      CLICOLOR, a pseudo terminal). --keep writes the vectors worth keeping for the corpus.
      Exit 1 on any mismatch.
  python3 port/scripts/cli_fuzz.py rename-corpus --oracle ORACLE [--before SCOPES]
      Map the E records of tests/integration/cli_corpus.txt again after a change of
      port/rename.tsv: run each record in the oracle, through a link named `grest` where the record
      says `gest`, and stop unless the table without the rows of SCOPES (comma-separated, the rows
      that are new) maps its output to the stored bytes; then store the output mapped with the
      whole table. The P records stay. The move to `grest` used it, and then `--before @bare`.
  python3 port/scripts/cli_fuzz.py corpus --oracle ORACLE --dump DUMP [--vectors FILE...]
      Write tests/integration/cli_corpus.txt from the fixed vectors (every command path's -h and
      --help, colour modes, program names, raw bytes, the review's cases) plus the kept ones: the
      oracle's stdout, stderr and exit status per run (E records), and per parsed argv the raw and
      typed parse (P records). See the format note above CORPUS.

Every oracle run is isolated: a fresh temporary HOME, XDG_* directories, TMPDIR and working
directory, no inherited environment, and the network blocked through proxy variables (as
port/scripts/golden.sh does). The fuzzer never runs a command body in the oracle: a vector the
oracle would execute is only parsed, by the instrumented binary, which exits after the dump.
"""

import argparse
import concurrent.futures
import json
import os
import pty
import random
import re
import select
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import rename  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
HELP_DIR = ROOT / "port" / "cli-help"

# ---------------------------------------------------------------------------------------------
# Isolated runs.


def base_env(tmp):
    home = tmp / "home"
    for d in ["home", "home/.config", "home/.local/share", "home/.local/state", "home/.cache", "tmp", "work"]:
        (tmp / d).mkdir(parents=True, exist_ok=True)
    return {
        "PATH": f"{tmp / 'bin'}:/usr/bin:/bin",
        "HOME": str(home),
        "USER": "fuzz",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "TERM": "dumb",
        "COLUMNS": "100",
        "EDITOR": "false",
        "VISUAL": "false",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local/share"),
        "XDG_STATE_HOME": str(home / ".local/state"),
        "XDG_CACHE_HOME": str(home / ".cache"),
        "TMPDIR": str(tmp / "tmp"),
        "HTTPS_PROXY": "http://127.0.0.1:9",
        "HTTP_PROXY": "http://127.0.0.1:9",
        "ALL_PROXY": "http://127.0.0.1:9",
        "https_proxy": "http://127.0.0.1:9",
        "http_proxy": "http://127.0.0.1:9",
    }


def run_isolated(binary, argv, extra_env=None, tty=False, name="grest"):
    """Runs `grest ARGV` (through a symlink named `name`, by default the port's name `grest`: clap
    prints argv[0]'s file name in usage lines) in a fresh sandbox.
    Returns (stdout bytes, stderr bytes, exit status)."""
    tmp = Path(tempfile.mkdtemp(prefix="clifuzz."))
    try:
        (tmp / "bin").mkdir()
        (tmp / "bin" / name).symlink_to(Path(binary).resolve())
        env = base_env(tmp)
        env.update(extra_env or {})
        args = [str(tmp / "bin" / name), *argv]
        if not tty:
            p = subprocess.run(args, env=env, cwd=tmp / "work", stdin=subprocess.DEVNULL,
                               capture_output=True, timeout=60)
            return p.stdout, p.stderr, p.returncode
        return run_tty(args, env, tmp / "work")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def run_tty(args, env, cwd):
    """stdout and stderr on two pseudo terminals in raw mode (no newline translation). The parent
    keeps the terminal ends open until the child exits, so no output is lost to a hangup."""
    import tty as ttymod
    out_m, out_s = pty.openpty()
    err_m, err_s = pty.openpty()
    for fd in (out_s, err_s):
        ttymod.setraw(fd)
    p = subprocess.Popen(args, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out_s, stderr=err_s)
    bufs = {out_m: b"", err_m: b""}

    def drain(timeout):
        r, _, _ = select.select([out_m, err_m], [], [], timeout)
        for fd in r:
            bufs[fd] += os.read(fd, 65536)
        return bool(r)

    while p.poll() is None:
        drain(0.05)
    while drain(0.05):
        pass
    for fd in (out_s, err_s, out_m, err_m):
        os.close(fd)
    return bufs[out_m], bufs[err_m], p.returncode


# ---------------------------------------------------------------------------------------------
# build-dump: the instrumented oracle.

GEST_DUMP_RS = r'''//! Instrumentation for the redgwest port: dumps clap's parse-time model and matches as JSON.
use crate::builder::{ArgAction, ArgPredicate, Command, Styles};
use crate::parser::ArgMatches;

fn esc(s: &str) -> String {
    let mut o = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            '\t' => o.push_str("\\t"),
            '\r' => o.push_str("\\r"),
            c if (c as u32) < 0x20 => o.push_str(&format!("\\u{:04x}", c as u32)),
            c => o.push(c),
        }
    }
    o.push('"');
    o
}

fn list<I: IntoIterator<Item = String>>(it: I) -> String {
    let v: Vec<String> = it.into_iter().collect();
    format!("[{}]", v.join(","))
}

fn action_name(a: &ArgAction) -> &'static str {
    match a {
        ArgAction::Set => "Set",
        ArgAction::Append => "Append",
        ArgAction::SetTrue => "SetTrue",
        ArgAction::SetFalse => "SetFalse",
        ArgAction::Count => "Count",
        ArgAction::Help => "Help",
        ArgAction::HelpShort => "HelpShort",
        ArgAction::HelpLong => "HelpLong",
        ArgAction::Version => "Version",
    }
}

impl Command {
    /// Dump this command (built as the parser builds it) and every subcommand, recursively.
    pub fn gest_dump_model(&mut self) -> String {
        if self.get_bin_name().is_none() {
            self.set_bin_name("gest");
        }
        self._build_self(false);
        self.gest_dump_one()
    }

    fn gest_dump_one(&mut self) -> String {
        let plain = Styles::plain();
        let mut args = Vec::new();
        for a in self.get_arguments() {
            let pvs = crate::parser::get_possible_values_cli(a);
            let pv_json = list(pvs.iter().map(|p| {
                format!(
                    "{{\"name\":{},\"hide\":{},\"aliases\":{}}}",
                    esc(p.get_name()),
                    p.is_hide_set(),
                    list(p.get_name_and_aliases().skip(1).map(esc))
                )
            }));
            let nv = a.get_num_args().unwrap();
            args.push(format!(
                concat!(
                    "{{\"id\":{},\"short\":{},\"long\":{},\"aliases\":{},\"short_aliases\":{},",
                    "\"value_names\":{},\"num_min\":{},\"num_max\":{},\"action\":{},\"index\":{},",
                    "\"required\":{},\"global\":{},\"hide\":{},\"last\":{},\"trailing_var_arg\":{},",
                    "\"allow_hyphen\":{},\"allow_negative\":{},\"require_equals\":{},\"exclusive\":{},",
                    "\"ignore_case\":{},\"delimiter\":{},\"defaults\":{},\"default_missing\":{},",
                    "\"env\":{},\"terminator\":{},\"conflicts\":{},\"overrides\":{},\"groups\":{},",
                    "\"requires\":{},\"r_ifs\":{},\"r_unless\":{},\"r_unless_all\":{},\"default_ifs\":{},",
                    "\"value_parser\":{},\"possible_values\":{},\"display\":{},\"stylized_req\":{},",
                    "\"stylized_opt\":{},\"name_no_brackets\":{},\"help\":{},\"long_help\":{}}}"
                ),
                esc(a.get_id().as_str()),
                a.get_short().map(|c| esc(&c.to_string())).unwrap_or("null".into()),
                a.get_long().map(esc).unwrap_or("null".into()),
                list(a.aliases.iter().map(|(n, v)| format!("[{},{}]", esc(n), v))),
                list(a.short_aliases.iter().map(|(n, v)| format!("[{},{}]", esc(&n.to_string()), v))),
                list(a.val_names.iter().map(|n| esc(n))),
                nv.min_values(),
                if nv.max_values() == usize::MAX { "null".to_string() } else { nv.max_values().to_string() },
                esc(action_name(a.get_action())),
                a.get_index().map(|i| i.to_string()).unwrap_or("null".into()),
                a.is_required_set(),
                a.is_global_set(),
                a.is_hide_set(),
                a.is_last_set(),
                a.is_trailing_var_arg_set(),
                a.is_allow_hyphen_values_set(),
                a.is_allow_negative_numbers_set(),
                a.is_require_equals_set(),
                a.is_exclusive_set(),
                a.is_ignore_case_set(),
                a.get_value_delimiter().map(|c| esc(&c.to_string())).unwrap_or("null".into()),
                list(a.default_vals.iter().map(|v| esc(&v.to_string_lossy()))),
                list(a.default_missing_vals.iter().map(|v| esc(&v.to_string_lossy()))),
                "null",
                a.terminator.as_ref().map(|t| esc(t)).unwrap_or("null".into()),
                list(a.conflicts.iter().map(|i| esc(i.as_str()))),
                list(a.overrides.iter().map(|i| esc(i.as_str()))),
                list(a.groups.iter().map(|i| esc(i.as_str()))),
                list(a.requires.iter().map(|(p, i)| match p {
                    ArgPredicate::IsPresent => format!("[null,{}]", esc(i.as_str())),
                    ArgPredicate::Equals(v) => format!("[{},{}]", esc(&v.to_string_lossy()), esc(i.as_str())),
                })),
                list(a.r_ifs.iter().map(|(i, v)| format!("[{},{}]", esc(i.as_str()), esc(&v.to_string_lossy())))),
                list(a.r_unless.iter().map(|i| esc(i.as_str()))),
                list(a.r_unless_all.iter().map(|i| esc(i.as_str()))),
                a.default_vals_ifs.len(),
                esc(&format!("{:?}", a.get_value_parser())),
                pv_json,
                esc(&a.to_string()),
                esc(&a.stylized(&plain, Some(true)).to_string()),
                esc(&a.stylized(&plain, Some(false)).to_string()),
                esc(&a.name_no_brackets()),
                a.get_help().map(|h| esc(&h.to_string())).unwrap_or("null".into()),
                a.get_long_help().map(|h| esc(&h.to_string())).unwrap_or("null".into()),
            ));
        }
        let groups = list(self.get_groups().map(|g| {
            format!(
                "{{\"id\":{},\"args\":{},\"required\":{},\"requires\":{},\"conflicts\":{},\"multiple\":{}}}",
                esc(g.id.as_str()),
                list(g.args.iter().map(|i| esc(i.as_str()))),
                g.required,
                list(g.requires.iter().map(|i| esc(i.as_str()))),
                list(g.conflicts.iter().map(|i| esc(i.as_str()))),
                g.multiple
            )
        }));
        let names: Vec<String> = self.get_subcommands().map(|s| s.get_name().to_owned()).collect();
        let help_usage = crate::output::Usage::new(self)
            .create_usage_with_title(&[])
            .map(|s| s.to_string())
            .unwrap_or_default();
        let head = format!(
            concat!(
                "{{\"name\":{},\"bin_name\":{},\"usage_name\":{},\"display_name\":{},\"aliases\":{},",
                "\"hide\":{},\"subcommand_required\":{},\"arg_required_else_help\":{},",
                "\"args_conflicts_with_subcommands\":{},\"subcommand_negates_reqs\":{},",
                "\"allow_missing_positional\":{},\"disable_help_subcommand\":{},\"disable_help_flag\":{},",
                "\"disable_version_flag\":{},\"dont_delimit_trailing\":{},\"infer_subcommands\":{},",
                "\"infer_long_args\":{},\"args_override_self\":{},\"subcommand_precedence\":{},",
                "\"allow_external\":{},\"long_help_exists\":{},\"version\":{},\"long_version\":{},",
                "\"about\":{},\"subcommand_value_name\":{},\"help_usage\":{},\"args\":{},\"groups\":{},",
                "\"subcommands\":["
            ),
            esc(self.get_name()),
            self.get_bin_name().map(esc).unwrap_or("null".into()),
            esc(self.get_usage_name_fallback()),
            self.get_display_name().map(esc).unwrap_or("null".into()),
            { let vis: Vec<&str> = self.get_visible_aliases().collect(); list(self.get_all_aliases().map(|n| format!("[{},{}]", esc(n), vis.contains(&n)))) },
            self.is_hide_set(),
            self.is_subcommand_required_set(),
            self.is_arg_required_else_help_set(),
            self.is_args_conflicts_with_subcommands_set(),
            self.is_subcommand_negates_reqs_set(),
            self.is_allow_missing_positional_set(),
            self.is_disable_help_subcommand_set(),
            self.is_disable_help_flag_set(),
            self.is_disable_version_flag_set(),
            self.is_dont_delimit_trailing_values_set(),
            self.is_infer_subcommands_set(),
            self.is_infer_long_args_set(),
            self.is_args_override_self(),
            self.is_subcommand_precedence_over_arg_set(),
            self.is_allow_external_subcommands_set(),
            self.long_help_exists(),
            self.get_version().map(esc).unwrap_or("null".into()),
            self.get_long_version().map(esc).unwrap_or("null".into()),
            self.get_about().map(|s| esc(&s.to_string())).unwrap_or("null".into()),
            self.get_subcommand_value_name().map(esc).unwrap_or("null".into()),
            esc(&help_usage),
            list(args),
            groups,
        );
        let mut subs = Vec::new();
        for n in names {
            let sc = self._build_subcommand(&n).unwrap();
            subs.push(sc.gest_dump_one());
        }
        format!("{}{}]}}", head, subs.join(","))
    }
}

impl ArgMatches {
    /// Dump the matches: each level's args (id, source, raw value groups) and the subcommand.
    pub fn gest_dump(&self) -> String {
        let mut args = Vec::new();
        for (id, m) in self.args.iter() {
            let src = match m.source() {
                Some(crate::parser::ValueSource::DefaultValue) => "default",
                Some(crate::parser::ValueSource::EnvVariable) => "env",
                Some(crate::parser::ValueSource::CommandLine) => "cli",
                None => "none",
            };
            let groups = list(m.raw_vals().map(|g| list(g.iter().map(|v| esc(&v.to_string_lossy())))));
            args.push(format!("[{},{},{}]", esc(id.as_str()), esc(src), groups));
        }
        let sub = match &self.subcommand {
            Some(sc) => format!("[{},{}]", esc(&sc.name), sc.matches.gest_dump()),
            None => "null".into(),
        };
        format!("{{\"args\":{},\"sub\":{}}}", list(args), sub)
    }
}
'''

MAIN_HOOK = r'''  if std::env::var_os("GEST_DUMP_MODEL").is_some() {
    let mut cmd = <App as clap::CommandFactory>::command();
    println!("{}", cmd.gest_dump_model());
    std::process::exit(0);
  }
  let app = if std::env::var_os("GEST_DUMP_MATCHES").is_some() {
    let matches = <App as clap::CommandFactory>::command().get_matches();
    let res = <App as clap::FromArgMatches>::from_arg_matches_mut(&mut matches.clone());
    match res {
      Ok(app) => {
        println!("{}", matches.gest_dump());
        println!("{:?}", app);
        std::process::exit(0);
      }
      Err(e) => e.format(&mut <App as clap::CommandFactory>::command()).exit(),
    }
  } else {
    App::parse()
  };
'''


def build_dump(out_dir):
    src = Path(os.environ.get("GEST_SRC", ROOT.parent / "gest"))
    cargo_home = Path(os.environ.get("CARGO_HOME") or Path.home() / ".cargo")
    reg = sorted(cargo_home.glob("registry/src/*/clap_builder-4.6.7"))
    if not reg:
        sys.exit("clap_builder 4.6.7 is not in %s/registry" % cargo_home)
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    gest = out / "gest"
    clap = out / "clap_builder"
    if not gest.exists():
        shutil.copytree(src, gest, ignore=shutil.ignore_patterns("target", ".git", ".gest"))
    if not clap.exists():
        shutil.copytree(reg[0], clap)
    (clap / "src" / "gest_dump.rs").write_text(GEST_DUMP_RS)
    lib = (clap / "src" / "lib.rs").read_text()
    if "mod gest_dump;" not in lib:
        (clap / "src" / "lib.rs").write_text(lib + "\nmod gest_dump;\n")
    main = (gest / "src" / "main.rs").read_text()
    if "GEST_DUMP_MODEL" not in main:
        main = main.replace("  let app = App::parse();\n", MAIN_HOOK, 1)
        (gest / "src" / "main.rs").write_text(main)
    cargo = (gest / "Cargo.toml").read_text()
    if "[patch.crates-io]" not in cargo:
        (gest / "Cargo.toml").write_text(cargo + '\n[patch.crates-io]\nclap_builder = { path = "../clap_builder" }\n')
    env = dict(os.environ, CARGO_TARGET_DIR=str(out / "target"))
    subprocess.run(["cargo", "build", "--release", "--offline"], cwd=gest, env=env, check=True)
    print(out / "target" / "release" / "gest")


PORT_DUMP_MAIN = """
/// The fuzzers' dump binary, built by port/scripts/cli_fuzz.py build-port-dump from a copy of the
/// tree: the gest binary's parse, then the parse dumps in place of running the command.
pub fn main() -> u8 needs { std.sys.Host } {
    provide { gest.config.dirs.Sys } {
        provide { std.sys.Env = gest.config.dirs.PasswdEnv } {
            gest.cmdline.dump.run()
        }
    }
}
"""


def build_port_dump(out):
    """Build the port's dump binary at OUT: a copy of the tree whose main.blood calls
    gest.cmdline.dump.run(). The gest binary itself never dumps."""
    out = Path(out).resolve()
    tmp = Path(tempfile.mkdtemp(prefix="clidump."))
    try:
        src = tmp / "src"
        subprocess.run(["rsync", "-a", "--exclude", ".blood", "--exclude", ".git", "--exclude", ".gest",
                        "--exclude", "oracle", "--exclude", "spike", "--exclude", "/gest", "--exclude", "/grest", "--exclude", "tests",
                        f"{ROOT}/", f"{src}/"], check=True)
        # Keep the rest of main.blood (other code uses its types); rename the gest entry point
        # and add the dump one.
        main = (src / "main.blood").read_text()
        if main.count("pub fn main() -> u8") != 1:
            raise SystemExit("build-port-dump: main.blood has no single `pub fn main() -> u8`")
        main = main.replace("pub fn main() -> u8", "pub fn release_main() -> u8")
        (src / "main.blood").write_text(main + PORT_DUMP_MAIN)
        env = dict(os.environ, PATH=str(Path.home() / ".blood" / "bin") + ":" + os.environ.get("PATH", ""))
        subprocess.run(["blood", "build", "-o", str(out)], cwd=src, env=env, check=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(out)


# ---------------------------------------------------------------------------------------------
# capture: the styled help texts.


def blood_str(text):
    """A one-line Blood string literal for `text`."""
    out = ['"']
    for ch in text:
        o = ord(ch)
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "$":
            out.append("$$")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\t":
            out.append("\\t")
        elif o < 32 or o == 127:
            out.append("\\x%02x" % o)
        else:
            out.append(ch)
    out.append('"')
    return "".join(out)


def help_files():
    return sorted(p.name for p in HELP_DIR.glob("*.txt") if p.name.endswith((".help.txt", ".h.txt")))


def argv_for(name):
    key, kind = name.split(".", 1)
    path = key.split("_")[1:]
    return [*path, "-h" if kind == "h.txt" else "--help"]


def capture(oracle):
    entries = []
    for name in help_files():
        argv = argv_for(name)
        # The captures are taken as `gest` (the port puts its own program name in their usage line,
        # gest.cmdline.help_text_for); only the styled copy is mapped to the port's name.
        plain, perr, prc = run_isolated(oracle, argv, {"NO_COLOR": "1"}, name="gest")
        want = (HELP_DIR / name).read_text()
        if plain.decode() != want or perr or prc != 0:
            sys.exit(f"port/cli-help/{name} no longer matches the oracle")
        styled, serr, src = run_isolated(oracle, argv, {"CLICOLOR_FORCE": "1"}, name="gest")
        assert src == 0 and not serr, name
        entries.append((name, rename.forward(styled.decode(), argv)))
    nob, _, rc = run_isolated(oracle, ["--help"], {"CLICOLOR_FORCE": "0"}, name="gest")
    assert rc == 0
    entries.append(("gest.nobanner.help.txt", rename.forward(nob.decode(), ["--help"])))
    lines = [
        "namespace gest.cmdline.help_styled",
        "",
        "// Generated by port/scripts/cli_fuzz.py capture; do not edit. Each help text of port/cli-help",
        "// as the oracle prints it with colors (CLICOLOR_FORCE=1), and the root's long help with its",
        "// banner unpainted (CLICOLOR_FORCE=0, clap colored but yansi off). Taken as `gest`, with",
        "// the program name mapped to the port's `grest` by port/rename.tsv outside the usage line.",
        "",
    ]
    for name, text in entries:
        const = re.sub(r"[^A-Za-z0-9]", "_", name).upper()
        lines.append(f"priv const {const}: str = {blood_str(text)}")
        lines.append("")
    lines.append("/// The styled help text named like its plain capture in port/cli-help.")
    lines.append("pub fn asset(path: str) -> Option<str> {")
    lines.append("    match path {")
    for name, _ in entries:
        const = re.sub(r"[^A-Za-z0-9]", "_", name).upper()
        lines.append(f'        "{name}" => .Some({const}),')
    lines.append("        _ => .None,")
    lines.append("    }")
    lines.append("}")
    (ROOT / "cli" / "help_styled.blood").write_text("\n".join(lines) + "\n")
    print(f"{len(entries)} styled help texts")


# ---------------------------------------------------------------------------------------------
# run: generation.

def raw(b):
    """A command-line word of any bytes, held as a str with surrogate escapes; subprocess passes
    it to the child as the original bytes."""
    return b.decode("utf-8", "surrogateescape")


def word_bytes(t):
    return t.encode("utf-8", "surrogateescape")


# Words that are not UTF-8: lone and truncated sequences, overlong forms, surrogates, bytes past
# U+10FFFF, and flags and values built around them.
RAW = [raw(b) for b in [b"\xff", b"a\xc3", b"\xc3(", b"\xe2\x82", b"\xe2\x82x", b"\xf0\x9f\x92", b"\xed\xa0\x80",
                         b"\xc0\xaf", b"\xf4\x90\x80\x80", b"\xff\xfe", b"\x80", b"ok\xf5", b"a,\xff,b", b" \xff ",
                         b"-\xff", b"-v\xffv", b"-p\xff", b"-j\xe2\x82", b"--\xff", b"--tag=\xff", b"--\xffx=1",
                         b"--json=\xff", b"--limit=\xff", b"-\xc3("]]

STRINGS = ["x", "hello world", "", "-", "-x", "--y", "a,b", " a ", "ünï", "日本語", "0", "-1", "+1", "a=b",
           "--", "help", "task", "\t", "\x1b[31mred", "  ", "-h", "--help", "-V", "new", "x\ny", "\x7f", "é,è"]
NUMBERS = ["0", "1", "+5", "-1", "65535", "65536", "4294967295", "4294967296", "18446744073709551615",
           "18446744073709551616", "x", "", "1x", "99999999999999999999x", "-", "+", " 1", "007", "-0"]
PRIORITIES = ["0", "1", "2", "3", "4", "5", "high", "HIGH", "Lowest", "critical", "medium", "low", "x", "-1",
              "+2", "", " 1", "hgh", "255", "256"]
IPS = ["127.0.0.1", "::1", "0.0.0.0", "1.2.3", "1.2.3.4.5", "01.2.3.4", "256.1.1.1", "::", "fe80::1", "1::2::3",
       "::ffff:1.2.3.4", "1:2:3:4:5:6:7:8", "1:2:3:4:5:6:7:8:9", "abcd::", "g::1", "", "localhost", "1.2.3.4:80",
       "::1.2.3.4", "1:2:3:4:5:6:1.2.3.4", "1::1.2.3.4", "FFFF::", "0:0:0:0:0:0:0:0", "12345::"]
PATHS = ["man", "", "/tmp/x", "-", ".", "a b", raw(b"\xff"), raw(b"m\xe2\x82an"), raw(b"\xc0")]
TAGS = ["a", "a,b", " a , b ", "", ",", "a,,b", "-a", "x y", "ü"]
WEIRD = ["", " ", "-", "--", "---", "-=", "--=", "--=x", "=", "-1", "-0.5", "1e3", "ü", "日本", "\x01", "\x1b[0m",
         "a​b", "--no-color=", "-vv", "-h", "-V", "--version", "help", "--help=1", "-hv", "-vh", "-Vh",
         "+", "%s", "$HOME", "'", '"', "\\", "a\tb", "\x7f"] + RAW
ENVS = [None] * 34 + [{"CLICOLOR_FORCE": "1"}] * 4 + [{"CLICOLOR_FORCE": "0"}] + [{"NO_COLOR": "1"}] + \
       [{"CLICOLOR": "0"}] + [{"NO_COLOR": "1", "CLICOLOR_FORCE": "1"}] + ["tty"] * 2 + ["tty-dumb"]


def load_model(dump):
    out, err, rc = run_isolated(dump, [], {"GEST_DUMP_MODEL": "1"})
    if rc != 0:
        sys.exit("the instrumented oracle did not dump its model: " + err.decode())
    return json.loads(out)


def commands(model):
    """Every command as (names path, command dict), the root first; help subcommands included."""
    out = []

    def walk(c, path):
        out.append((path, c))
        for s in c["subcommands"]:
            walk(s, path + [s["name"]])

    walk(model, [])
    return out


def values_for(a):
    return values_of(a) + RAW[:2]


def values_of(a):
    vp = a["value_parser"]
    if a["possible_values"]:
        names = [p["name"] for p in a["possible_values"]]
        return names + [n[:-1] for n in names] + [n.upper() for n in names] + ["", "x"]
    if a["id"] == "priority":
        return PRIORITIES
    if "path_buf" in vp:
        return PATHS
    if a["delimiter"]:
        return TAGS
    if "TypeId" in vp:
        tid = vp.split("TypeId(")[1].rstrip(")")
        table = {
            "0x78cc7dea1abeb6660e467d9bfe359902": ["active", "Active", "cancelled", "completed", "done", "", "x"],
            "0x2b1b93efe980cc14ef150619f1f9e8fe": ["open", "OPEN", "done", "in-progress", "in_progress", "inprogress",
                                                   "cancelled", "closed", "", "ÄB"],
            "0x32ecc65d104134f3aa5e1d8a3db5b734": ["blocks", "blocked-by", "child-of", "parent-of", "relates-to",
                                                   "Relates-To", "rel", ""],
            "0xebef770e3cb640facffe9d2fdb0e83db": ["task", "artifact", "iteration", "Task", "tasks", ""],
            "0x4db319db2f63076c11afe50703397ba1": IPS,
        }
        return table.get(tid, NUMBERS)
    return STRINGS


def typo(rng, tok, n):
    alphabet = "abcdefghijklmnopqrstuvwxyz-"
    t = list(tok)
    for _ in range(n):
        op = rng.randrange(4)
        i = rng.randrange(len(t) + 1)
        if op == 0 or not t:
            t.insert(i, rng.choice(alphabet))
        elif op == 1:
            del t[min(i, len(t) - 1)]
        elif op == 2:
            t[min(i, len(t) - 1)] = rng.choice(alphabet)
        elif len(t) > 1:
            j = min(i, len(t) - 2)
            t[j], t[j + 1] = t[j + 1], t[j]
    return "".join(t)


class Gen:
    def __init__(self, model, seed):
        self.rng = random.Random(seed)
        self.cmds = commands(model)
        self.real = [(p, c) for p, c in self.cmds if "help" not in p]
        self.leaves = [(p, c) for p, c in self.real if not c["subcommands"]]

    def name_of(self, path_cmds):
        """Command tokens for a path, sometimes through aliases."""
        out = []
        for c in path_cmds:
            names = [c["name"]] + [a[0] for a in c["aliases"]]
            out.append(self.rng.choice(names) if self.rng.random() < 0.3 else c["name"])
        return out

    def chain(self, path):
        cur = self.cmds[0][1]
        chain = []
        for n in path:
            cur = next(s for s in cur["subcommands"] if s["name"] == n)
            chain.append(cur)
        return chain

    def arg_tokens(self, a):
        r = self.rng
        if a["action"] == "Help":
            return [r.choice(["-h", "--help"])]
        if a["index"] is not None:
            vals = values_for(a)
            n = 1 if a["num_max"] in (1,) else r.choice([1, 1, 2, 3])
            return [r.choice(vals) for _ in range(n)]
        long = a["long"]
        short = a["short"]
        names = []
        if long:
            names.append("--" + long)
            names += ["--" + al[0] for al in a["aliases"]]
        if short:
            names.append("-" + short)
        flag = r.choice(names)
        takes = a["num_max"] != 0
        if not takes:
            if a["action"] == "Count" and flag.startswith("-") and not flag.startswith("--"):
                return [flag + short * r.randrange(0, 3)]
            if r.random() < 0.05:
                return [flag + "=" + r.choice(["", "1", "x"])]
            return [flag]
        v = r.choice(values_for(a))
        form = r.randrange(5)
        if flag.startswith("--"):
            return [flag + "=" + v] if form < 2 else [flag, v]
        if form == 0:
            return [flag + v]
        if form == 1:
            return [flag + "=" + v]
        return [flag, v]

    def valid(self):
        r = self.rng
        path, c = r.choice(self.leaves if r.random() < 0.8 else self.real)
        chain = self.chain(path)
        toks = []
        levels = [self.cmds[0][1]] + chain
        names = self.name_of(chain)
        for depth, lvl in enumerate(levels):
            if depth > 0:
                toks.append(names[depth - 1])
            own = [a for a in lvl["args"] if a["action"] != "Help"]
            if depth < len(levels) - 1:
                picks = [a for a in own if a["global"] and r.random() < 0.15]
            else:
                picks = [a for a in own if a["required"] or r.random() < 0.3]
            body = []
            for a in picks:
                body.append(self.arg_tokens(a))
            r.shuffle(body)
            for b in body:
                toks += b
        return toks

    def mutate(self, toks):
        r = self.rng
        toks = list(toks)
        for _ in range(r.choice([1, 1, 1, 2, 3])):
            op = r.randrange(15)
            i = r.randrange(len(toks) + 1)
            if op == 0 and toks:
                k = r.randrange(len(toks))
                toks[k] = typo(r, toks[k], r.choice([1, 2]))
            elif op == 1 and toks:
                k = r.randrange(len(toks))
                toks.insert(k, toks[k])
            elif op == 2 and toks:
                del toks[r.randrange(len(toks))]
            elif op == 3:
                toks.insert(i, "--")
            elif op == 4:
                toks.insert(i, r.choice(["--no-color", "--no-pager", "-v", "-vv", "--verbose", "-V", "--version"]))
            elif op == 5:
                toks.insert(i, r.choice(["-h", "--help", "-V", "--version", "help"]))
            elif op == 6:
                toks.insert(i, r.choice(WEIRD))
            elif op == 7 and toks:
                toks[r.randrange(len(toks))] = r.choice(WEIRD + STRINGS)
            elif op == 8:
                toks = toks[:r.randrange(len(toks) + 1)]
            elif op == 9:
                shorts = "hvVjqrpdnistaflbx"
                toks.insert(i, "-" + "".join(r.sample(shorts, r.choice([2, 2, 3]))) + r.choice(["", "", "1", "=1", "x"]))
            elif op == 10:
                toks.insert(i, r.choice(["frobnicate", "tsk", "tasks", "iter", "artefact", "serv", "hlp", "creat", "lst"]))
            elif op == 11 and len(toks) > 1:
                a, b = r.randrange(len(toks)), r.randrange(len(toks))
                toks[a], toks[b] = toks[b], toks[a]
            elif op == 12 and toks:
                k = r.randrange(len(toks))
                t = toks[k]
                if t.startswith("--") and "=" not in t and k + 1 < len(toks):
                    toks[k:k + 2] = [t + "=" + toks[k + 1]]
                elif t.startswith("-") and not t.startswith("--") and k + 1 < len(toks):
                    toks[k:k + 2] = [t + r.choice(["", "="]) + toks[k + 1]]
            elif op == 13 and toks:
                k = r.randrange(len(toks))
                t = toks[k]
                at = r.randrange(len(t) + 1)
                toks[k] = t[:at] + r.choice(RAW[:10]) + t[at:]
            else:
                toks.insert(i, r.choice(["-" + typo(r, "verbose", 1), "--" + typo(r, "no-color", 1),
                                         "--" + typo(r, "priority", r.choice([1, 2])), "--" + typo(r, "json", 1),
                                         "--prio", "--no-colour", "--tags", "--jsn"]))
        return toks

    def help_form(self):
        r = self.rng
        path, c = r.choice(self.real)
        names = self.name_of(self.chain(path))
        cut = r.randrange(len(names) + 1)
        kind = r.randrange(5)
        if kind == 0:
            toks = ["help"] + names
        elif kind == 1:
            toks = names[:cut] + ["help"] + names[cut:]
        elif kind == 2:
            toks = names + [r.choice(["-h", "--help"])]
        elif kind == 3:
            toks = names[:cut] + [r.choice(["-h", "--help", "-V", "--version", "-hv", "-vh", "-Vh"])] + names[cut:]
        else:
            toks = ["help"] + names + [r.choice(["a", "-p", "help", "-h", "x y", ""])]
        if r.random() < 0.3:
            toks = self.mutate(toks)
        return toks

    def vector(self):
        r = self.rng.random()
        if r < 0.35:
            toks = self.valid()
        elif r < 0.8:
            toks = self.mutate(self.valid())
        else:
            toks = self.help_form()
        env = self.rng.choice(ENVS)
        return toks, env


# ---------------------------------------------------------------------------------------------
# run: the typed values. The instrumented oracle prints `{:?}` of the `App` struct clap built
# (second line of its dump); the port's dump binary prints the typed values of every argument per
# level (gest.cmdline.dump.typed). Both become {level: {arg id: [value bytes]}} here.

ENUM_TEXT = {
    "Open": "open", "InProgress": "in-progress", "Done": "done", "Cancelled": "cancelled",
    "Active": "active", "Completed": "completed",
    "Blocks": "blocks", "BlockedBy": "blocked-by", "ChildOf": "child-of", "ParentOf": "parent-of",
    "RelatesTo": "relates-to",
    "Task": "task", "Artifact": "artifact", "Iteration": "iteration",
    "Bash": "bash", "Elvish": "elvish", "Fish": "fish", "PowerShell": "powershell", "Zsh": "zsh",
    "V0_4": "v0.4",
}


class DebugParser:
    """Rust `{:?}` text: structs, tuple variants, unit variants, lists, strings, atoms."""

    def __init__(self, text):
        self.s, self.i = text, 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] == " ":
            self.i += 1

    def eat(self, t):
        self.ws()
        if not self.s.startswith(t, self.i):
            raise ValueError(f"expected {t!r} at {self.i}: {self.s[self.i:self.i + 40]!r}")
        self.i += len(t)

    def string(self):
        self.eat('"')
        out = bytearray()
        while self.s[self.i] != '"':
            c = self.s[self.i]
            if c != "\\":
                out += c.encode()
                self.i += 1
                continue
            e = self.s[self.i + 1]
            self.i += 2
            if e == "x":
                out.append(int(self.s[self.i:self.i + 2], 16))
                self.i += 2
            elif e == "u":
                end = self.s.index("}", self.i)
                out += chr(int(self.s[self.i + 1:end], 16)).encode()
                self.i = end + 1
            else:
                out += {"n": "\n", "r": "\r", "t": "\t", "0": "\0"}.get(e, e).encode()
        self.i += 1
        return ("str", bytes(out))

    def value(self):
        self.ws()
        c = self.s[self.i]
        if c == '"':
            return self.string()
        if c == "[":
            self.i += 1
            items = []
            self.ws()
            while self.s[self.i] != "]":
                items.append(self.value())
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
            self.i += 1
            return ("list", items)
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in " ,()[]{}":
            self.i += 1
        atom = self.s[start:self.i]
        if self.i < len(self.s) and self.s[self.i] == "(":
            self.i += 1
            args = []
            while self.s[self.i] != ")":
                args.append(self.value())
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
            self.i += 1
            return ("ctor", atom, args)
        if self.s.startswith(" {", self.i):
            self.i += 2
            fields = []
            self.ws()
            while self.s[self.i] != "}":
                fs = self.i
                while self.s[self.i] not in ":":
                    self.i += 1
                name = self.s[fs:self.i]
                self.i += 1
                fields.append((name, self.value()))
                self.ws()
                if self.s[self.i] == ",":
                    self.i += 1
                self.ws()
            self.i += 1
            return ("struct", atom, fields)
        return ("atom", atom)


def debug_scalar(v):
    if v[0] == "str":
        return v[1]
    if v[0] == "ctor" and v[1] in ("V4", "V6"):
        return v[2][0][1].encode()
    if v[0] == "atom":
        return ENUM_TEXT.get(v[1], v[1]).encode()
    return repr(v).encode()


def debug_values(v):
    if v == ("atom", "None"):
        return []
    if v[0] == "ctor" and v[1] == "Some":
        return [debug_scalar(v[2][0])]
    if v[0] == "list":
        return [debug_scalar(x) for x in v[1]]
    return [debug_scalar(v)]


def rust_typed(text):
    """The oracle's `App` Debug text as one {arg id: [bytes]} per level of the command path."""
    levels = [{}]

    def walk(st, depth):
        for name, v in st[2]:
            if name in ("command", "subcommand"):
                if v == ("atom", "None"):
                    continue
                if v[0] == "ctor" and v[1] == "Some":
                    v = v[2][0]
                levels.append({})
                inner = v[2][0] if v[0] == "ctor" and v[2] else None
                if inner is not None and inner[0] == "struct":
                    walk(inner, depth + 1)
                continue
            if v[0] == "struct":
                walk(v, depth)
                continue
            levels[depth][name] = debug_values(v)

    walk(DebugParser(text).value(), 0)
    return levels


def port_typed(text):
    return [{aid: [bytes.fromhex(h) for h in vals] for aid, vals in level} for level in json.loads(text)]


def typed_diff(oracle_text, port_text):
    """The differences between the oracle's typed values and the port's, as text ('' if none)."""
    try:
        o = rust_typed(oracle_text)
        p = port_typed(port_text)
    except Exception as e:  # noqa: BLE001 - a dump that does not parse is a difference
        return f"unreadable dump: {e}"
    if len(o) != len(p):
        return f"levels: oracle {len(o)}, port {len(p)}"
    out = []
    for i, (ol, pl) in enumerate(zip(o, p)):
        for k in sorted(set(ol) | set(pl)):
            if ol.get(k) != pl.get(k):
                out.append(f"level {i} {k}: oracle {ol.get(k)!r}, port {pl.get(k)!r}")
    return "; ".join(out)


def same_parse(dout, pout):
    """Whether the port's dump (raw line, typed line) equals the oracle's (raw line, Debug)."""
    d = dout.decode(errors="replace").split("\n")
    p = pout.decode(errors="replace").split("\n")
    if len(d) < 2 or len(p) < 2:
        return False, "short dump"
    if d[0] != p[0]:
        return False, "raw dump differs"
    diff = typed_diff(d[1], p[1])
    return not diff, diff


# ---------------------------------------------------------------------------------------------
# run: comparison.

KINDS = [
    ("unexpected-argument", "unexpected argument"),
    ("unrecognized-subcommand", "unrecognized subcommand"),
    ("value-required", "a value is required"),
    ("invalid-value", "invalid value"),
    ("missing-subcommand", "requires a subcommand"),
    ("used-multiple-times", "cannot be used multiple times"),
    ("conflict", "cannot be used with"),
    ("missing-required", "required arguments were not provided"),
    ("unexpected-value", "unexpected value"),
    ("too-few-values", "values required"),
]


def classify(out, err, rc):
    if rc == 0:
        return "help" if out else "empty"
    text = re.sub(rb"\x1b\[[0-9;]*m", b"", err).decode(errors="replace")
    if not text.startswith("error:"):
        return "help-on-missing"
    first = text.splitlines()[0]
    for k, needle in KINDS:
        if needle in first:
            return "error:" + k
    return "error:other"


def env_for(env):
    if env in ("tty", "tty-dumb"):
        return {"TERM": "dumb" if env == "tty-dumb" else "xterm-256color"}, True
    return dict(env or {}), False


def check(job):
    oracle, dump, port, port_dump, toks, env = job
    extra, tty = env_for(env)
    dout, derr, drc = run_isolated(dump, toks, {**extra, "GEST_DUMP_MATCHES": "1"})
    if drc == 0 and dout.startswith(b'{"args"'):
        pout, perr, prc = run_isolated(port_dump, toks, extra)
        ok, why = same_parse(dout, pout)
        ok = ok and perr == b"" and prc == 0
        return {"argv": toks, "env": env, "class": "parsed", "ok": ok, "why": why,
                "oracle": [dout.decode(errors="replace")],
                "port": [pout.decode(errors="replace"), perr.decode(errors="replace"), prc]}
    oout, oerr, orc = run_isolated(oracle, toks, extra, tty)
    # The oracle's output as the port prints it (port/rename.tsv); the port's is compared as is.
    oout, oerr = rename.forward(oout, toks), rename.forward(oerr, toks)
    pout, perr, prc = run_isolated(port, toks, extra, tty)
    ok = (oout, oerr, orc) == (pout, perr, prc)
    return {"argv": toks, "env": env, "class": classify(oout, oerr, orc), "ok": ok,
            "oracle": [oout.decode(errors="replace"), oerr.decode(errors="replace"), orc],
            "port": [pout.decode(errors="replace"), perr.decode(errors="replace"), prc]}


def vectors_for(a, model):
    gen = Gen(model, a.seed)
    seen = set()
    vectors = []
    for fixed in FIXED:
        vectors.append((fixed, None))
        seen.add((tuple(fixed), "null"))
    while len(vectors) < a.n:
        toks, env = gen.vector()
        key = (tuple(toks), json.dumps(env))
        if key in seen:
            continue
        seen.add(key)
        vectors.append((toks, env))
    return vectors


def fuzz(a):
    model = load_model(a.dump)
    vectors = vectors_for(a, model)
    if a.only:
        vectors = [([raw(bytes.fromhex(h)) for h in json.loads(a.only)], None)]
    jobs = [(a.oracle, a.dump, a.port, a.port_dump, t, e) for t, e in vectors]
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        for res in ex.map(check, jobs, chunksize=8):
            results.append(res)
    by_class = {}
    bad = []
    for res in results:
        c = by_class.setdefault(res["class"], [0, 0])
        c[0] += 1
        if not res["ok"]:
            c[1] += 1
            bad.append(res)
    print(f"vectors: {len(results)}  mismatches: {len(bad)}")
    for k in sorted(by_class):
        print(f"  {k:32} {by_class[k][0]:6} vectors {by_class[k][1]:5} mismatches")
    if a.report:
        with open(a.report, "w") as f:
            for res in bad:
                res = dict(res, argv=[word_bytes(t).hex() for t in res["argv"]])
                f.write(json.dumps(res) + "\n")
    if a.keep:
        keep_vectors(a.keep, results)
    return 1 if bad else 0


def parse_shape(dump):
    """The command path and the ids of the arguments given on the command line, from the
    instrumented oracle's raw dump."""
    try:
        level = json.loads(dump.split("\n")[0])
    except ValueError:
        return dump
    parts = []
    while level:
        parts.append(",".join(sorted(a[0] for a in level["args"] if a[1] == "cli")))
        sub = level.get("sub")
        if not sub:
            break
        parts.append(sub[0])
        level = sub[1]
    return " ".join(parts)


def keep_vectors(path, results):
    """Up to three vectors per (class, first stderr line shape, env, raw bytes or not), one per
    parsed (command path, arguments given), and every fixed one, as JSON lines for
    `corpus --vectors`."""
    counts = {}
    fixed = {json.dumps(f) for f in FIXED}
    out = []
    for res in results:
        if not res["ok"] or res["env"] in ("tty", "tty-dumb"):
            continue
        argv = res["argv"]
        is_raw = any(word_bytes(t) != t.encode("utf-8", "replace") for t in argv)
        if res["class"] == "parsed":
            shape = parse_shape(res["oracle"][0])
        else:
            shape = re.sub(r"'[^']*'", "''", res["oracle"][1].split("\n")[0])
        key = (res["class"], shape, json.dumps(res["env"]), is_raw)
        limit = 1 if res["class"] == "parsed" else 3
        if (json.dumps(argv) in fixed and res["env"] is None) or counts.get(key, 0) < limit:
            counts[key] = counts.get(key, 0) + 1
            out.append({"argv": [word_bytes(t).hex() for t in argv], "env": res["env"] or {}})
    with open(path, "w") as f:
        for v in out:
            f.write(json.dumps(v) + "\n")
    print(f"kept {len(out)} vectors in {path}")


# ---------------------------------------------------------------------------------------------
# corpus: the replay corpus with the oracle's expected bytes, tests/integration/cli_corpus.txt.
#
# One record per line, fields separated by tabs:
#   T <id> <text>            a text, escaped (\\ \n \t \xNN), or `#<len>:<fnv1a-64 hex>` when longer
#                            than 1024 bytes
#   E <bin> <argv> <env> <code> <stdout id> <stderr id>
#                            run the gest binary through a link named <bin>; <argv> and <env> are
#                            comma-separated hex words (env words are NAME=value); the texts are
#                            the oracle's, mapped with port/rename.tsv to the port's name `grest`
#   P <argv> <raw dump> <typed>
#                            the instrumented oracle parses <argv>: its raw dump as
#                            `#<len>:<fnv1a-64 hex>`, and the typed
#                            values per level as `id=hex.hex;id=` joined by `|`, ids sorted
# Read by cli/dump_tests.blood (P) and tests/integration/cli_parity_tests.blood (E).

CORPUS = ROOT / "tests" / "integration" / "cli_corpus.txt"
LONG_TEXT = 1024


def fnv1a64(b):
    h = 0xcbf29ce484222325
    for x in b:
        h ^= x
        h = (h * 0x100000001b3) & 0xFFFFFFFFFFFFFFFF
    return h


def escape_text(b):
    if len(b) > LONG_TEXT:
        return f"#{len(b)}:{fnv1a64(b):016x}"
    out = []
    for x in b:
        if x == 0x23 and not out:
            out.append("\\x23")
        elif x == 0x5c:
            out.append("\\\\")
        elif x == 0x0a:
            out.append("\\n")
        elif x == 0x09:
            out.append("\\t")
        elif x < 0x20 or x >= 0x7f:
            out.append("\\x%02x" % x)
        else:
            out.append(chr(x))
    return "".join(out)


def typed_line(debug_text):
    levels = rust_typed(debug_text)
    return "|".join(";".join(f"{k}={'.'.join(v.hex() for v in level[k])}" for k in sorted(level)) for level in levels)


def mandatory_vectors(model):
    """Every command path's -h and --help in three color modes, the bare and version runs, the
    error of each path under other program names, and words that are not UTF-8."""
    out = []
    envs = [{}, {"CLICOLOR_FORCE": "1"}, {"NO_COLOR": "1", "CLICOLOR_FORCE": "1"}]
    for path, c in commands(model):
        if "help" in path:
            continue
        for flag in ("-h", "--help"):
            for env in envs:
                out.append(("grest", path + [flag], env))
        out.append(("grest", ["help"] + path, {}))
        out.append(("gest-rust", path + ["--help"], {}))
        out.append(("gx", path + ["--bogus"], {}))
        out.append(("grest", path + [raw(b"\xff")], {}))
        out.append(("grest", path + ["--" + raw(b"\xff")], {}))
    for env in envs + [{"CLICOLOR_FORCE": "0"}, {"NO_COLOR": "1"}, {"CLICOLOR": "0"}]:
        out.append(("grest", [], env))
        out.append(("grest", ["--no-color"], env))
        out.append(("grest", ["-V"], env))
        out.append(("grest", ["task"], env))
    for name in ("gest-rust", "gx"):
        out += [(name, [], {}), (name, ["-V"], {}), (name, ["task"], {}), (name, ["help", "help"], {}),
                (name, ["task", "help", "help"], {}), (name, ["tsk"], {})]
    for flag in [["task", "create", "--", raw(b"\xff")], ["task", "create", "-d", raw(b"\xc3"), "x"],
                 ["task", "create", "--tag", raw(b"a\xff")], ["generate", "man-pages", raw(b"\xff")],
                 ["migrate", "--from", "v0.4", "--path", raw(b"\xffdir")], ["migrate", "--from", raw(b"\xff")],
                 ["task", "list", "--limit=+5"], ["serve", "--port", "65535"], ["serve", "--port", "65536"],
                 ["undo", "4294967295"], ["undo", "4294967296"], ["-" + "v" * 300], ["task", "rm", "x"],
                 ["task", "-v" + raw(b"\xff") + "v"], ["--" + raw(b"\xff") + "x=1"]]:
        out.append(("grest", flag, {}))
    return out


def oracle_named(oracle, argv, env, name):
    """The oracle's run of `argv` through a link named `name`, its stdout and stderr mapped with
    port/rename.tsv: what the port must print (PORTING.md, "The binary is grest")."""
    out, err, code = run_isolated(oracle, argv, env, name=name)
    return rename.forward(out, argv), rename.forward(err, argv), code


def corpus(a):
    model = load_model(a.dump)
    vecs = [(name, argv, env) for name, argv, env in mandatory_vectors(model)]
    for f in a.vectors or []:
        for line in open(f):
            v = json.loads(line)
            vecs.append((v.get("bin", "grest"), [raw(bytes.fromhex(h)) for h in v["argv"]], v.get("env") or {}))
    seen = set()
    uniq = []
    for v in vecs:
        key = (v[0], tuple(v[1]), json.dumps(v[2], sort_keys=True))
        if key not in seen:
            seen.add(key)
            uniq.append(v)

    def expect(v):
        name, argv, env = v
        dout, derr, drc = run_isolated(a.dump, argv, {**env, "GEST_DUMP_MATCHES": "1"}, name=name)
        if drc == 0 and dout.startswith(b'{"args"'):
            lines = dout.decode().split("\n")
            parsed = ("P", argv, lines[0].encode(), typed_line(lines[1]))
            # Only the outcomes gest prints without a command body; the rest are bodies.
            pure = argv in ([], ["--no-color"], ["-V"])
            if not pure:
                return [parsed]
            return [parsed, ("E", name, argv, env, oracle_named(a.oracle, argv, env, name))]
        return [("E", name, argv, env, oracle_named(a.oracle, argv, env, name))]

    with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        records = [r for rs in ex.map(expect, uniq, chunksize=4) for r in rs]
    texts = {}
    lines = []

    def text_id(b):
        if b not in texts:
            texts[b] = len(texts)
            lines.append(f"T\t{texts[b]}\t{escape_text(b)}")
        return texts[b]

    hexes = lambda ws: ",".join(word_bytes(w).hex() for w in ws)
    body = []
    for r in records:
        if r[0] == "P":
            body.append(f"P\t{hexes(r[1])}\t#{len(r[2])}:{fnv1a64(r[2]):016x}\t{r[3]}")
        else:
            _, name, argv, env, (out, err, code) = r
            envw = ",".join(f"{k}={v}".encode().hex() for k, v in sorted(env.items()))
            body.append(f"E\t{name}\t{hexes(argv)}\t{envw}\t{code}\t{text_id(out)}\t{text_id(err)}")
    head = ["# Generated by port/scripts/cli_fuzz.py corpus from the oracle; do not edit."]
    Path(a.out).write_text("\n".join(head + lines + body) + "\n")
    print(f"corpus: {sum(1 for b in body if b[0] == 'E')} runs, {sum(1 for b in body if b[0] == 'P')} parses, "
          f"{len(texts)} texts, {Path(a.out).stat().st_size} bytes")


def unescape_text(t):
    """The bytes of an escaped corpus text (the inverse of `escape_text` for short texts)."""
    out = bytearray()
    i = 0
    while i < len(t):
        c = t[i]
        if c != "\\":
            out += c.encode()
            i += 1
            continue
        e = t[i + 1]
        if e == "n":
            out.append(10)
            i += 2
        elif e == "t":
            out.append(9)
            i += 2
        elif e == "x":
            out.append(int(t[i + 2:i + 4], 16))
            i += 4
        else:
            out += e.encode()
            i += 2
    return bytes(out)


def stored_is(text, got):
    """Whether the corpus text `text` (escaped, or `#len:fnv`) is the bytes `got`."""
    if text.startswith("#"):
        return text == f"#{len(got)}:{fnv1a64(got):016x}"
    return unescape_text(text) == got


def rename_corpus(a):
    lines = CORPUS.read_text().split("\n")
    texts = {}
    records = []
    for line in lines:
        f = line.split("\t")
        if f[0] == "T" and len(f) == 3:
            texts[f[1]] = f[2]
        elif f[0] in ("E", "P"):
            records.append(f)

    def word(h):
        return raw(bytes.fromhex(h))

    def redo(f):
        if f[0] != "E":
            return f, None
        _, name, argvw, envw, code, oid, eid = f
        argv = [word(h) for h in argvw.split(",")] if argvw else []
        env = dict(bytes.fromhex(w).decode().split("=", 1) for w in envw.split(",")) if envw else {}
        new = "grest" if name == "gest" else name
        out, err, rc = run_isolated(a.oracle, argv, env, name=new)
        # The stored texts were mapped by an earlier table; `a.before` names the scopes that table
        # did not have, so its map is the present one without them.
        before = [r for r in rename.ROWS if r[0] not in a.before]
        rows, rename.ROWS = rename.ROWS, before
        try:
            old_out, old_err = rename.forward(out, argv), rename.forward(err, argv)
        finally:
            rename.ROWS = rows
        if str(rc) != code or not stored_is(texts[oid], old_out) or not stored_is(texts[eid], old_err):
            return f, f"{name} {argvw}: the oracle no longer prints the stored bytes"
        return ("E", new, argvw, envw, str(rc), rename.forward(out, argv), rename.forward(err, argv)), None

    with concurrent.futures.ThreadPoolExecutor(max_workers=a.jobs) as ex:
        done = list(ex.map(redo, records, chunksize=4))
    bad = [why for _, why in done if why]
    if bad:
        sys.exit("\n".join(bad[:20]) + f"\n{len(bad)} records differ; the corpus is left as it was")
    ids = {}
    tl = []

    def text_id(b):
        if b not in ids:
            ids[b] = len(ids)
            tl.append(f"T\t{ids[b]}\t{escape_text(b)}")
        return ids[b]

    body = []
    for r_, _ in done:
        if r_[0] == "P":
            body.append("\t".join(r_))
        else:
            body.append("\t".join([*r_[:5], str(text_id(r_[5])), str(text_id(r_[6]))]))
    head = ["# Generated by port/scripts/cli_fuzz.py corpus from the oracle; do not edit."]
    CORPUS.write_text("\n".join(head + tl + body) + "\n")
    print(f"rename-corpus: {sum(1 for b in body if b[0] == 'E')} runs, {len(ids)} texts")


# The open differences of the earlier parser, always in the run.
FIXED = [
    ["task", "create", "x", "--tag", "-a"], ["task", "create", "--tag", "--", "x"], ["help", "-p"],
    ["help", "task", "new", "a"], ["help", "help"], ["help", "-V", "task"], ["--no-color="], ["--no-pager=x"],
    ["--verbose=1"], ["task", "create", "--prio", "1"], ["--no-colour"], ["task", "crate"], ["-V", ""],
    ["--version", "task"], ["t"], ["t", "new", "x"], ["-hv"], ["-vh"], ["task", "-vh"], ["-vj"], ["-p=1"],
    ["task", "-v"], ["--no-pager", "task", "--no-pager"], ["task", "create", "-p", "bad", "x", "y"],
    ["task", "create", "-j", "--bogus"], ["-v", "--no-color=x"], ["task", "create", "-j", "--raw=1"],
    ["task", "new", "--=x"], ["task", "--", "-p"], [], ["-v"], ["--no-color"], ["help"],
    ["task", "create", "-p=1", "x"], ["task", "create", "-p1", "x"], ["task", "create", "--phase", "2"],
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build-dump")
    b.add_argument("out")
    bp = sub.add_parser("build-port-dump")
    bp.add_argument("out")
    co = sub.add_parser("corpus")
    co.add_argument("--oracle", required=True)
    co.add_argument("--dump", required=True)
    co.add_argument("--vectors", nargs="*")
    co.add_argument("--out", default=str(CORPUS))
    co.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    rc = sub.add_parser("rename-corpus")
    rc.add_argument("--oracle", required=True)
    rc.add_argument("--jobs", type=int, default=4)
    rc.add_argument("--before", type=lambda v: set(v.split(",")) if v else set(), default=set(),
                    help="the scopes of port/rename.tsv that the table which mapped the stored texts lacked")
    c = sub.add_parser("capture")
    c.add_argument("oracle")
    r = sub.add_parser("run")
    r.add_argument("--oracle", required=True)
    r.add_argument("--dump", required=True)
    r.add_argument("--port", required=True)
    r.add_argument("--port-dump", required=True)
    r.add_argument("--n", type=int, default=20000)
    r.add_argument("--seed", type=int, default=1)
    r.add_argument("--jobs", type=int, default=os.cpu_count() or 4)
    r.add_argument("--keep", help="write the vectors to keep for the corpus here")
    r.add_argument("--report")
    r.add_argument("--only", help="run only the argv given as a JSON list of hex words")
    a = ap.parse_args()
    if a.cmd == "build-dump":
        build_dump(a.out)
    elif a.cmd == "build-port-dump":
        build_port_dump(a.out)
    elif a.cmd == "corpus":
        corpus(a)
    elif a.cmd == "rename-corpus":
        rename_corpus(a)
    elif a.cmd == "capture":
        capture(a.oracle)
    else:
        sys.exit(fuzz(a))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Check that port_norm masks the listening port only where the text names it as a port.

Usage: port/scripts/port_norm_selftest.py

Prints one line per failing case and exits 1 when any case fails, else prints `ok N cases`.
The cases pin port 2233 against the CSRF key `00112233…`, which the old clean-up corrupted.
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import port_norm  # noqa: E402
import web_diff  # noqa: E402
import web_serve_diff  # noqa: E402

KEY = "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff"
CASES = [
    # (text, port, expected)
    (f'[serve]\ncsrf_signing_key = "{KEY}"\n', 2233, f'[serve]\ncsrf_signing_key = "{KEY}"\n'),
    ("starting web server at http://127.0.0.1:2233\n", 2233, "starting web server at http://127.0.0.1:<PORT>\n"),
    ("listening on [::1]:2233.\n", 2233, "listening on [::1]:<PORT>.\n"),
    ("[serve]\nport = 2233\n", 2233, "[serve]\nport = <PORT>\n"),
    ("port=2233&x", 2233, "port=<PORT>&x"),
    ("http://127.0.0.1:22330/", 2233, "http://127.0.0.1:22330/"),
    ("id 2233 and token ab:2233cd", 2233, "id 2233 and token ab:<PORT>cd"),
    ("12:2233 4:2233", 2233, "12:<PORT> 4:<PORT>"),
]


def main():
    bad = 0
    for text, port, want in CASES:
        for got in (port_norm.sub_text(text, port), port_norm.sub_bytes(text.encode(), port).decode()):
            if got != want:
                print(f"FAIL port_norm {port} {text!r}: got {got!r}, want {want!r}")
                bad += 1
    # The two web normalisers, end to end: the key must reach their key masks intact.
    cfg = f'[serve]\ncsrf_signing_key = "{KEY}"\nport = 2233\n'
    got = web_serve_diff.norm(cfg, "/nowhere", 2233)
    want = '[serve]\ncsrf_signing_key = "<KEY>"\nport = <PORT>\n'
    if got != want:
        print(f"FAIL web_serve_diff.norm: got {got!r}, want {want!r}")
        bad += 1
    raw = f"HTTP/1.1 200 OK\r\nlocation: http://127.0.0.1:2233/\r\n\r\n{KEY}".encode()
    got = web_diff.normalise(raw, 2233)
    want = f"HTTP/1.1 200 OK\r\nlocation: http://127.0.0.1:<PORT>/\r\n\r\n{KEY}".encode()
    if got != want:
        print(f"FAIL web_diff.normalise: got {got!r}, want {want!r}")
        bad += 1
    if bad:
        sys.exit(1)
    print(f"ok {2 * len(CASES) + 2} cases")


if __name__ == "__main__":
    main()

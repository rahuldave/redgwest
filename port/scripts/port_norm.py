"""Replace a server's listening port with <PORT> only where the text names it as a port.

The oracle comparisons pick a free port per run, so its digits must be masked. Masking every run
of those digits also hits keys, tokens and ids that happen to contain them: port 2233 turned the
CSRF key `00112233…` into `0011<PORT>…`. A port is named after a colon (`127.0.0.1:2233`,
`[::1]:2233`, `host: x:2233`) or as a config value (`port = 2233`, `port=2233`), and is never
followed by another digit.
"""
import re


def _pattern(port):
    p = re.escape(str(port))
    return rf"(?:(?<=:)|(?<=port = )|(?<=port=)){p}(?![0-9])"


def sub_text(text, port):
    """`text` (str) with each port mention of `port` replaced by `<PORT>`."""
    return re.sub(_pattern(port), "<PORT>", text)


def sub_bytes(raw, port):
    """`raw` (bytes) with each port mention of `port` replaced by `<PORT>`."""
    return re.sub(_pattern(port).encode(), b"<PORT>", raw)

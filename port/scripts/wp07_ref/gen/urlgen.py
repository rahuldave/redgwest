# Generates redirect Location cases (base, location bytes) and pagination links, as JSONL for
# the reference program. Usage: urlgen.py SEED N
import json, random, sys
R = random.Random(int(sys.argv[1])); N = int(sys.argv[2])
bases = ["https://api.github.com/repos/rahuldave/gest/releases?per_page=100",
         "http://127.0.0.1:8080/repos/x/releases?per_page=100", "https://h.example/a/b/c?q=1",
         "http://h/", "https://[::1]:8443/a/b", "http://u:p@h:81/x/y/"]
schemes = ["", "", "", "http:", "https:", "HTTP:", "HtTpS:", "ftp:", "mailto:", "file:", "ws:", "wss:",
           "javascript:", "h:", "a+b:", "1x:", "data:", "blob:", "git+ssh:", "http::"]
slashes = ["", "", "//", "/", "///", "\\", "\\\\", "/\\", "\\/", "////"]
users = ["", "", "", "u@", "u:p@", ":@", "@", "u%40:p%3a@", "é:p@", "u:p w@", "a@b@", "%zz@", "u;x@"]
hosts = ["example.com", "EXAMPLE.COM", "127.1", "0x7f.1", "0177.0.0.1", "1.2.3.4.5", "256.1.1.1", "1.2.3",
         "[::1]", "[::ffff:1.2.3.4]", "[1:2:3:4:5:6:7:8]", "[::]", "[0:0::1:0]", "[1::2:3]", "[::1", "::1]",
         "xn--nxasmq6b", "xn--a", "xn--", "bücher.de", "ＥＸＡＭＰＬＥ.com", "a_b", "%41.com", "a%2eb",
         "-x", "x-", "a b", "h", "a..b", "a.", ".a", "", "1.1.1.1.", "0x100000000", "4294967295",
         "4294967296", "a{b}", "a\"b", "a'b", "a!b", "a*b", "a|b", "a^b", "a<b", "faß.de", "ǅ.com",
         "\u200d.com", "a\u00adb", "\u0130.com", "例え.テスト", "xn--r8jz45g", "١٢٣", "a.b.c.d.e.f.g"]
ports = ["", "", "", ":80", ":443", ":0", ":65535", ":65536", ":", ":+1", ":08", ":x", ":-1", ":99999999999999999999"]
paths = ["", "/", "/ok", "/ok with space", "/a/../b", "/./x", "/%2e%2E/x", "/é", "/%zz", "/a;b", "/a|b",
         "/a^b", "/{x}", "/a\\b", "/a\tb", "/..", "/.", "/a/b/..", "/a/./", "/`x`", "/a\"b", "/<>",
         "/%2F", "/C:/x", "/c|/x", "/\x7f", "/~a", "/a%", "/a%2", "/a b/../c", "/ok\\x", "/../../x"]
queries = ["", "", "", "?", "?a=b", "?a b", "?é", "?'x'", "?\"x\"", "?<x>", "?{x}", "?a#b", "?%zz", "?\\", "?`"]
frags = ["", "", "", "#", "#f", "#a b", "#é", "#`", "#<x>", "#%zz"]
rels = ["ok", "../x", "./", "?x", "#f", "", ".", "..", "x:y", "http:ok", "http:/ok", "https:ok", "\\ok",
        "/ok\\x", "//x", "///x", "a/b", ";x", "%2e", "%2e%2e/x", "C:", "c|", "/ok with space", "http:",
        "http://", "https:///x", "..\\x", " ok", "ok ", "\tok", "o\tk", "o\nk"]
alphabet = list("%@:/\\[]?# \t.\"'<>^|`{}~!$&()*+,;=_-") + ["é", "\u00a0", "\u3002", "\uff0e", "\x7f", "\x01"]
def build():
    if R.random() < 0.3:
        s = R.choice(rels) + (R.choice(paths) if R.random() < 0.3 else "") + R.choice(queries) + R.choice(frags)
    else:
        s = R.choice(schemes) + R.choice(slashes) + R.choice(users) + R.choice(hosts) + R.choice(ports) + R.choice(paths) + R.choice(queries) + R.choice(frags)
    for _ in range(R.choice([0, 0, 0, 1, 1, 2])):
        if s:
            i = R.randrange(len(s) + 1); s = s[:i] + R.choice(alphabet) + s[i:]
    return s
def header_bytes(s):
    b = s.encode("utf-8")
    if R.random() < 0.03:
        i = R.randrange(len(b) + 1); b = b[:i] + bytes([R.choice([0x80, 0xff, 0xc3, 0xe9])]) + b[i:]
    # bytes httparse keeps in a value: HTAB, 0x20-0x7E, 0x80-0xFF; it trims SP/HTAB at both ends.
    b = bytes(x for x in b if x == 9 or 0x20 <= x <= 0x7e or x >= 0x80)
    return b.strip(b" \t")
for k in range(N):
    if k % 5 == 4:
        s = build()
        print(json.dumps({"next": s}))
    else:
        print(json.dumps({"base": R.choice(bases), "loc_hex": header_bytes(build()).hex()}))

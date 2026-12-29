# Generates proxy environments as JSONL for `rref proxy`: the reviewer's round-2 value grammar
# (schemes, user parts, hosts, ports, paths, one random byte changed), NO_PROXY lists, the CGI
# REQUEST_METHOD rule, and the request URL (`_DST`). Usage: proxygen.py SEED N
import json, random, sys
R = random.Random(int(sys.argv[1])); N = int(sys.argv[2])
schemes = ["", "http://", "http://", "http://", "https://", "https://", "HTTP://", "https://", "HtTpS://", "socks5://", "socks5h://", "socks4://", "SOCKS5://",
           "ftp://", "a+b://", "http:/", "http:", "//", "http:///", "x:/", "é://"]
users = ["", "u@", "u:p@", "u:sekrit@", "u%40x:p%3a@", "%zz:p@", "u:p@q@", ":p@", "u:@", "@", "\u00e9:p@",
         "u:p w@", "%C3%A9:%FF@", "u:p:q@", "a%3Ab:c@"]
hosts = ["127.0.0.1", "localhost", "LocalHost", "[::1]", "::1", "127.1", "[::ffff:127.0.0.1]", "[::1%25lo0]", "a b",
         "", "[::1", "::1]", "127.0.0.1:9:9", "\u00e9", "*", "a_b", "-a", "a-", "x.0x1f", "1.2.3", "h.example."]
ports = ["", ":9", ":", ":99999", ":65536", ":65535", ":0", ":09", ":abc", ":-1", ":9 ", " :9", ":+81", ":/x"]
paths = ["", "/", "/x", "?q", "#f", "/a b", "/%2F", "/\u00e9", "?a b", "/[x]", "/{}", "/`", "/é"]
nos = ["*", "github.com", ".github.com", "ub.com", "api.github.com", "API.GITHUB.COM", "github.com.", "127.0.0.1",
       "127.0.0.0/8", "::1", "::1/128", "0.0.0.0/0", "::/0", " github.com ", "github.com,", "*,x", ".com", "com",
       "hub.com", "x,github.com", "1.2.3.4/33", "api.github.com:443", "\u00a0github.com", "github.com\u2003", "  ",
       "", ",", ".", "*.github.com", "h.example", "[::1]", "é.com", "ex\u00e9.com"]
dsts = ["https://api.github.com/repos/rahuldave/gest/releases?per_page=100"] * 6 + [
        "http://127.0.0.1:8080/r?p=1", "https://[::1]:8443/a", "http://h.example/x", "https://H.Example:443/",
        "http://u:p@h.example:81/", "https://xn--bcher-kva.example/", "http://[::ffff:7f00:1]/"]
names = ["HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"]

def val():
    if R.random() < 0.08:
        return R.choice(["", "x", " ", "\t", "http://127.0.0.1:9 ", " http://127.0.0.1:9", "é", "x:/é", ":é"])
    v = R.choice(schemes) + R.choice(users) + R.choice(hosts) + R.choice(ports) + R.choice(paths)
    if R.random() < 0.1 and v:
        i = R.randrange(len(v)); v = v[:i] + R.choice("%@:/[]?# \x7f\"<>\\^|é") + v[i + 1:]
    return v

for _ in range(N):
    e = {}
    for n in names:
        if R.random() < 0.55:
            e[n] = val()
    for n in ["NO_PROXY", "no_proxy"]:
        if R.random() < 0.15:
            e[n] = ",".join(R.choice(nos) for _ in range(R.randint(1, 3)))
    if R.random() < 0.03:
        e["REQUEST_METHOD"] = R.choice(["GET", ""])
    e["_DST"] = R.choice(dsts)
    print(json.dumps(e))

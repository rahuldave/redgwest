# Joins proxygen cases with `rref proxy` answers into the TSV the Blood test reads, one case a
# line, every field hex: the environment as NAME=VALUE lines (`_DST` the request URL), the
# `starting new connection` line, the `proxy(...)` line or "", the decision (direct,
# fail_scheme, fail_name, connect), and for connect `scheme host port auth` (auth "-" if none).
import json, sys
ins = open(sys.argv[1]).read().splitlines(); outs = open(sys.argv[2]).read().splitlines()
assert len(ins) == len(outs)
h = lambda s: s.encode().hex()
for a, b in zip(ins, outs):
    e = json.loads(a); r = json.loads(b)
    env = "\n".join("%s=%s" % kv for kv in e.items())
    conn = ""
    if r["decision"] == "connect":
        conn = "%s %s %d %s" % (r["scheme"], r["host"], r["port"], r["auth"] or "-")
    print("\t".join([h(env), h(r["start"]), h(r.get("proxy", "")), h(r["decision"]), h(conn)]))

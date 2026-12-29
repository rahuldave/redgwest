# Joins urlgen cases with rref answers into the TSV the Blood test reads:
# kind (r = redirect, n = next link), base (hex), value (hex), then `ok <uri> <host> <port>`, or `err` and for a redirect
# `kept`, `refused` or `scheme`.
import json, sys
ins = open(sys.argv[1]).read().splitlines(); outs = open(sys.argv[2]).read().splitlines()
assert len(ins) == len(outs)
for a, b in zip(ins, outs):
    c = json.loads(a); r = json.loads(b)
    if "err" in r:
        # A redirect that is not followed: kept (the 3xx is final), refused (builder error), or
        # followed to a scheme reqwest refuses. A next link reqwest refuses is plain `err`.
        exp = "err" if "next" in c else "err " + {"stop": "kept", "builder": "refused", "scheme": "scheme"}[r["err"]]
    else:
        exp = "ok %s %s %d" % (r["ok"], r["host"], r["port"])
    if "next" in c:
        print("n\t\t%s\t%s" % (c["next"].encode().hex(), exp.encode().hex()))
    else:
        print("r\t%s\t%s\t%s" % (c["base"].encode().hex(), c["loc_hex"], exp.encode().hex()))

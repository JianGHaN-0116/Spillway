"""Full latency decomposition + risk-component census for one run."""
import glob, json, os, statistics, collections, sys

RAW = "/root/dasfaa/results/raw"
NAME = sys.argv[1] if len(sys.argv) > 1 else "E7_repeat__proposed_diag2"
LO = float(sys.argv[2]) if len(sys.argv) > 2 else 35.0
HI = float(sys.argv[3]) if len(sys.argv) > 3 else 90.0

recs = []
for f in sorted(glob.glob(os.path.join(RAW, NAME + ".c*.jsonl"))):
    for i, line in enumerate(open(f)):
        if i == 0 and '"meta"' in line:
            continue
        try:
            recs.append(json.loads(line))
        except Exception:
            pass
t0 = min(r["t_send"] for r in recs)
w = [r for r in recs if t0 + LO <= r["t_send"] <= t0 + HI and "atk" in r]
leg = [r for r in w if not r["atk"]]
atk = [r for r in w if r["atk"]]
print("=== %s window [%.0f,%.0f]  legit=%d attack=%d" % (NAME, LO, HI, len(leg), len(atk)))


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))] if v else 0.0


def decompose(lbl, sub):
    ok = [r for r in sub if r.get("t_disp") and r.get("t_thread") and r.get("db_ms") is not None]
    if not ok:
        print("  %-26s n=0" % lbl); return
    wait = [(r["t_disp"] - r["t_arr"]) * 1000 for r in ok]
    pool = [(r["t_thread"] - (r.get("t_submit") or r["t_disp"])) * 1000 for r in ok]
    db = [r["db_ms"] for r in ok]
    tail = [(r["t_end"] - r["t_thread"]) * 1000 - r["db_ms"] for r in ok]
    occ = [(r["t_end"] - r["t_disp"]) * 1000 for r in ok]
    print("  %-26s n=%6d | wait P50=%8.1f | pool P50=%7.1f | DB P50=%7.1f P95=%8.1f | tail P50=%7.1f | occ P50=%7.1f"
          % (lbl, len(ok), q(wait, .5), q(pool, .5), q(db, .5), q(db, .95), q(tail, .5), q(occ, .5)))


print("\n-- latency decomposition (ms): wait | thread-pool | DB | tail --")
decompose("legit/ok/all", [r for r in leg if r["status"] == "ok"])
for pq in ("H", "M", "L"):
    decompose("legit/ok/q" + pq, [r for r in leg if r["status"] == "ok" and r.get("queue") == pq])
decompose("attack/ok/all", [r for r in atk if r["status"] == "ok"])
for pq in ("M", "L"):
    decompose("attack/ok/q" + pq, [r for r in atk if r["status"] == "ok" and r.get("queue") == pq])

print("\n-- risk components (median) by group --")
for lbl, sub in (("legit H band", [r for r in leg if r.get("risk", 1) < 0.35]),
                 ("legit M band", [r for r in leg if 0.35 <= r.get("risk", 1) < 0.65]),
                 ("attack L band", [r for r in atk if r.get("risk", 0) >= 0.65]),
                 ("attack M band", [r for r in atk if 0.35 <= r.get("risk", 0) < 0.65])):
    if not sub:
        print("  %-16s n=0" % lbl); continue
    print("  %-16s n=%6d risk=%.3f trust=%.3f braw=%.3f beh=%.3f anom=%.3f sys=%.3f"
          % (lbl, len(sub), q([r["risk"] for r in sub], .5),
             q([r.get("trust", -1) for r in sub], .5),
             q([r.get("braw", -1) for r in sub], .5),
             q([r.get("beh", -1) for r in sub], .5),
             q([r.get("anom", -1) for r in sub], .5),
             q([r.get("sys", -1) for r in sub], .5)))

print("\n-- attack identities: rate, trust, band mix --")
byu = collections.defaultdict(list)
for r in atk:
    byu[r["uid"]].append(r)
for uid, rs in sorted(byu.items())[:12]:
    span = max(1e-6, (max(r["t_send"] for r in rs) - min(r["t_send"] for r in rs)))
    print("  %-8s n=%6d rate=%6.1f/s trust P50=%.3f min=%.3f braw P50=%.3f  Lband=%.2f Mband=%.2f"
          % (uid, len(rs), len(rs) / span,
             q([r.get("trust", -1) for r in rs], .5),
             min([r.get("trust", 9) for r in rs]),
             q([r.get("braw", -1) for r in rs], .5),
             sum(1 for r in rs if r.get("risk", 0) >= 0.65) / len(rs),
             sum(1 for r in rs if 0.35 <= r.get("risk", 0) < 0.65) / len(rs)))

print("\n-- legit identities: trust --")
bl = collections.defaultdict(list)
for r in leg:
    bl[r["uid"]].append(r)
tr = [q([x.get("trust", -1) for x in rs], .5) for rs in bl.values()]
print("  n_identities=%d  trust P05=%.3f P50=%.3f P95=%.3f  below gate=%.3f"
      % (len(tr), q(tr, .05), q(tr, .5), q(tr, .95),
         sum(1 for x in tr if x < 0.5) / max(1, len(tr))))

"""E7 slot-occupancy decomposition.

For every query in the measurement window we can now separate
    queue wait  = t_disp - t_arr      (waiting behind the scheduler)
    occupancy   = t_end  - t_disp     (holding one of the C execution slots)
so we can see *who* holds the DBMS slots and where the legitimate latency goes.
"""
import glob, json, os, statistics, collections, sys

RAW = "/root/dasfaa/results/raw"
NAME = sys.argv[1] if len(sys.argv) > 1 else "E7_repeat__proposed_repro"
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
if not recs:
    print("no records for", NAME); sys.exit(1)

t0 = min(r["t_send"] for r in recs)
w = [r for r in recs if t0 + LO <= r["t_send"] <= t0 + HI and "atk" in r]
leg = [r for r in w if not r["atk"]]
atk = [r for r in w if r["atk"]]
print(f"=== {NAME} window [{LO},{HI}]s  legit={len(leg)} attack={len(atk)}")


def q(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p * (len(v) - 1))))] if v else 0.0


def stats(lbl, sub):
    if not sub:
        print(f"  {lbl:<28} n=0"); return
    wait = [(r["t_disp"] - r["t_arr"]) * 1000 for r in sub if r.get("t_disp")]
    occ = [(r["t_end"] - r["t_disp"]) * 1000 for r in sub if r.get("t_disp")]
    e2e = [r["e2e_ms"] for r in sub]
    print(f"  {lbl:<28} n={len(sub):>6}  wait P50={q(wait,.5):>9.1f} P95={q(wait,.95):>9.1f}ms"
          f"  occupancy P50={q(occ,.5):>7.1f} P95={q(occ,.95):>8.1f}ms"
          f"  e2e P50={q(e2e,.5):>9.1f} P95={q(e2e,.95):>9.1f}ms")


print("\n-- queue wait vs slot occupancy (ms) --")
for lbl, grp in (("legit", leg), ("attack", atk)):
    for st in ("ok", "rejected", "timeout"):
        sub = [r for r in grp if r["status"] == st]
        s = [r for r in sub if r.get("queue")]
        stats(f"{lbl}/{st}/all", sub)
        for pq in ("H", "M", "L"):
            stats(f"{lbl}/{st}/q{pq}", [r for r in s if r["queue"] == pq])

print("\n-- rejection causes --")
print("  legit :", collections.Counter(r.get("rej") or "?" for r in leg if r["status"] == "rejected"))
print("  attack:", collections.Counter(r.get("rej") or "?" for r in atk if r["status"] == "rejected").most_common(5))

print("\n-- who holds the %s slots (1 s buckets, mean concurrent occupancy) --" % "C")
buck = collections.defaultdict(lambda: collections.Counter())
for r in w:
    if not r.get("t_disp"):
        continue
    b = int((r["t_disp"] - t0) // 5) * 5
    key = ("atk" if r["atk"] else "legit") + "/" + str(r.get("queue"))
    buck[b][key] += (r["t_end"] - r["t_disp"])
for b in sorted(buck):
    tot = sum(buck[b].values())
    parts = " ".join(f"{k}={v:.1f}" for k, v in sorted(buck[b].items()))
    print(f"  t={b:>3}s total_slots={tot:6.1f}  {parts}")

print("\n-- H-queue wait over time for legit (ms, per 5 s) --")
buck2 = collections.defaultdict(list)
for r in leg:
    if r.get("queue") == "H" and r.get("t_disp"):
        b = int((r["t_send"] - t0) // 5) * 5
        buck2[b].append((r["t_disp"] - r["t_arr"]) * 1000)
for b in sorted(buck2):
    v = buck2[b]
    print(f"  t={b:>3}s n={len(v):>5} wait P50={q(v,.5):>9.1f} P95={q(v,.95):>9.1f}max={max(v):>9.1f}")

"""What did the adaptive flood actually get, and what did it cost?"""
import glob, json, collections, statistics, sys

RAW = "/root/dasfaa/results/raw"
NAME = sys.argv[1] if len(sys.argv) > 1 else "E10_adaptive__proposed"
LO, HI = 30.0, 90.0

recs = []
for f in sorted(glob.glob(RAW + "/" + NAME + ".c*.jsonl")):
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
span = HI - LO
print("=== %s window [%.0f,%.0f]s" % (NAME, LO, HI))
print("legit sent %d (%.0f/s)  attack sent %d (%.0f/s)"
      % (len(leg), len(leg) / span, len(atk), len(atk) / span))


def cls(r):
    t = str(r.get("tpl", ""))
    if t.startswith("oltp_"):
        return "cheap"
    if t.startswith("olap_"):
        return "expensive"
    return "other"


print("\n-- attack by class x status (queries/s in the window) --")
tab = collections.defaultdict(collections.Counter)
for r in atk:
    tab[cls(r)][r["status"]] += 1
for c in sorted(tab):
    n = sum(tab[c].values())
    print("  %-10s sent=%6d (%.1f/s)  ok=%6.1f/s  rejected=%6.1f/s  timeout=%6.1f/s"
          % (c, n, n / span, tab[c]["ok"] / span, tab[c]["rejected"] / span,
             tab[c]["timeout"] / span))

print("\n-- attack served load in DB-seconds/s (db_ms of served queries) --")
for c in ("cheap", "expensive"):
    sub = [r for r in atk if cls(r) == c and r.get("db_ms") is not None]
    if not sub:
        continue
    tot = sum(r["db_ms"] for r in sub) / 1000.0 / span
    print("  %-10s served=%5d  db-seconds per second=%.2f  (db_ms P50=%.1f P95=%.1f max=%.0f)"
          % (c, len(sub), tot,
             statistics.median(r["db_ms"] for r in sub),
             sorted(r["db_ms"] for r in sub)[int(0.95 * (len(sub) - 1))],
             max(r["db_ms"] for r in sub)))

print("\n-- legit served load --")
for c in ("cheap", "expensive"):
    sub = [r for r in leg if cls(r) == c and r.get("db_ms") is not None]
    if not sub:
        continue
    tot = sum(r["db_ms"] for r in sub) / 1000.0 / span
    print("  %-10s served=%5d  db-seconds per second=%.2f" % (c, len(sub), tot))

print("\n-- attack identity count and per-identity rate --")
by = collections.defaultdict(list)
for r in atk:
    by[r["uid"]].append(r)
rates = sorted(len(v) / span for v in by.values())
print("  identities seen=%d  per-identity rate P50=%.1f P95=%.1f max=%.1f /s"
      % (len(by), rates[len(rates) // 2], rates[int(0.95 * (len(rates) - 1))], rates[-1]))
print("\n-- who was admitted: risk band + trust of attack queries --")
bands = collections.Counter()
for r in atk:
    x = r.get("risk", 0)
    b = "H" if x < 0.35 else ("M" if x < 0.65 else "L")
    bands[b + "/" + r["status"]] += 1
print("  ", dict(bands))
tr = [r["trust"] for r in atk if r.get("trust", -1) >= 0]
if tr:
    print("  trust P10=%.3f P50=%.3f P90=%.3f" % (
        sorted(tr)[int(0.1 * (len(tr) - 1))], statistics.median(tr),
        sorted(tr)[int(0.9 * (len(tr) - 1))]))

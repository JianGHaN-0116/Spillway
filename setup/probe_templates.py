"""Measure EXPLAIN cost and wall-clock latency of every workload template."""
import json
import random
import statistics
import sys
import time

sys.path.insert(0, "/root/dasfaa")

from dbdefense import config, db
from dbdefense.cost import CostModel
from dbdefense.parser import semantic_features, template_id
from traffic import workload


def main():
    rng = random.Random(11)
    conn = db.connect()
    cm = CostModel(config.DSN)

    pools = [("oltp", workload.OLTP), ("olap", workload.OLAP)]
    for kind in workload.ATTACK:
        pools.append(("atk_" + kind, workload.ATTACK[kind]))

    rows = []
    for pool_name, pool in pools:
        for name, fn in pool:
            sqls = [workload.adapt(fn(rng)) for _ in range(3)]
            costs, lats = [], []
            for sql in sqls:
                acc = cm.explain(sql)
                costs.append(acc["cost_raw"])
                cur = conn.cursor()
                t0 = time.perf_counter()
                try:
                    cur.execute(sql)
                    if cur.description:
                        cur.fetchall()
                    lat = (time.perf_counter() - t0) * 1000.0
                except Exception as e:
                    conn.rollback()
                    lat = -1.0
                    print("  ERR %s: %s" % (name, str(e)[:80]))
                cur.close()
                lats.append(lat)
            sem = semantic_features(sqls[0], template_id(sqls[0]))
            ok = [l for l in lats if l >= 0]
            rows.append({
                "pool": pool_name, "name": name,
                "cost": statistics.mean(costs),
                "total_cost": acc["total_cost"],
                "lat_ms": statistics.mean(ok) if ok else -1,
                "n_tables": sem["n_tables"], "n_joins": sem["n_joins"],
                "sensitive": sem["sensitive"], "point": sem["point"],
            })
            ok = [l for l in lats if l >= 0]
            print("%-22s %-24s cost=%6.2f  planner=%10.0f  lat=%8.1f ms"
                  % (pool_name, name, statistics.mean(costs), acc["total_cost"],
                     statistics.mean(ok) if ok else -1), flush=True)

    out = "/root/dasfaa/results/template_probe%s.json" % (
        "_mysql" if db.ENGINE == "mysql" else "")
    with open(out, "w") as f:
        json.dump(rows, f, indent=2)


if __name__ == "__main__":
    main()

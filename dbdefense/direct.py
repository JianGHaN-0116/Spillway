#!/usr/bin/env python3
"""Raw PostgreSQL server used only for the overhead experiment.

Speaks the proxy protocol but executes every statement immediately through a
large thread pool, i.e. no admission control, no feature extraction, no
priority queues.  This is the "database only" reference point.
"""
import argparse
import asyncio
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, "/root/dasfaa")
import psycopg2

from dbdefense import config


class Direct:
    def __init__(self, port, workers=64):
        self.port = port
        self.pool = ThreadPoolExecutor(max_workers=workers)
        self._local = threading.local()
        self.n = 0

    def _conn(self):
        c = getattr(self._local, "conn", None)
        if c is None:
            c = psycopg2.connect(config.DSN)
            c.autocommit = True
            self._local.conn = c
        return c

    def run(self, sql):
        conn = self._conn()
        cur = conn.cursor()
        cur.execute(sql)
        n = 0
        if cur.description:
            n = len(cur.fetchall())
        cur.close()
        return n

    async def handle(self, reader, writer):
        loop = asyncio.get_event_loop()
        while True:
            try:
                line = await reader.readline()
            except Exception:
                break
            if not line:
                break
            try:
                req = json.loads(line)
            except Exception:
                continue
            t0 = time.time()
            self.n += 1
            asyncio.ensure_future(self.one(req, writer, t0))

    async def one(self, req, writer, t0):
        loop = asyncio.get_event_loop()
        try:
            n = await loop.run_in_executor(self.pool, self.run, req["sql"])
            st = "ok"
        except Exception:
            n, st = 0, "error"
        try:
            writer.write((json.dumps({
                "qid": req["qid"], "status": st,
                "lat_ms": round((time.time() - t0) * 1000.0, 3),
                "queue": "H", "cls": "fast", "risk": 0.0, "cost": 0.0,
                "n": n, "t_arr": t0}) + "\n").encode())
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9200)
    ap.add_argument("--duration", type=float, default=0)
    ap.add_argument("--workers", type=int, default=64)
    a = ap.parse_args()

    async def go():
        d = Direct(a.port, a.workers)
        server = await asyncio.start_server(d.handle, "127.0.0.1", a.port,
                                            backlog=2048)
        print("[direct] ready on %d" % a.port, flush=True)
        if a.duration:
            await asyncio.sleep(a.duration)
            server.close()
        else:
            async with server:
                await server.serve_forever()

    asyncio.run(go())


if __name__ == "__main__":
    main()

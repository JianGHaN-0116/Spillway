"""Loopback JSON-lines benchmark proxy; only built-in read-only queries are accepted."""

import argparse
import asyncio
import ctypes as c
import json
import statistics
import time
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from benchmark_live_admission import CoreAdmission, Postgres, Query, ROWS, Scheduler

POLICIES = ('fifo', 'cost_fair', 'adaptive_slots', 'bouncer', 'spillway_core')
CLOCK = time.perf_counter


def wire(value):
    return (json.dumps(value, separators=(',', ':'), allow_nan=False) + '\n').encode()


class PgError(RuntimeError):
    def __init__(self, state, message):
        super().__init__(message)
        self.state = state


class ResultPostgres(Postgres):
    def __init__(self, libpq, port):
        super().__init__(libpq, port)
        for name, args in [('PQntuples', [c.c_void_p]), ('PQnfields', [c.c_void_p]),
                           ('PQgetisnull', [c.c_void_p, c.c_int, c.c_int])]:
            fn = getattr(self.lib, name)
            fn.argtypes, fn.restype = args, c.c_int
        self.lib.PQresultErrorField.argtypes = [c.c_void_p, c.c_int]
        self.lib.PQresultErrorField.restype = c.c_char_p

    def rows(self, conn, sql):
        started = CLOCK()
        result = self.lib.PQexec(conn, sql.encode())
        returned = CLOCK()  # full PGresult received by libpq
        try:
            if not result or self.lib.PQresultStatus(result) != 2:
                state = self.lib.PQresultErrorField(result, ord('C')) if result else None
                error = PgError(state, self.lib.PQerrorMessage(conn).decode(errors='replace'))
                error.started, error.returned = started, returned
                raise error
            fields = self.lib.PQnfields(result)
            values = [[None if self.lib.PQgetisnull(result, i, j) else
                       self.lib.PQgetvalue(result, i, j).decode()
                       for j in range(fields)] for i in range(self.lib.PQntuples(result))]
            return values, started, returned
        finally:
            if result:
                self.lib.PQclear(result)

    def reader(self, timeout_ms):
        conn = self.open()
        try:
            for sql in ('SET max_parallel_workers_per_gather = 0',
                        'SET default_transaction_read_only = on',
                        f'SET statement_timeout = {int(timeout_ms)}'):
                self.sql(conn, sql)
        except BaseException:
            self.lib.PQfinish(conn)
            raise
        return conn


def decode_reference(ref):
    return ({cls: ref['calibration'][name] for cls, name in
             [(False, 'oltp'), (True, 'olap')]},
            {(row[0], row[1]): row[2] for row in ref['scores']})


@dataclass
class Job:
    query: Query
    log: dict
    item: object = None
    finish: float = 0
    fixture: str = ''


class Trial:
    def __init__(self, db, ref, policy, slots, wait, timeout_ms, smoke=False):
        self.db, self.policy, self.slots, self.wait = db, policy, slots, wait
        self.timeout_ms, self.smoke = timeout_ms, smoke
        self.calibration, scores = decode_reference(ref)
        self.cost = {cls: statistics.median(xs) for cls, xs in self.calibration.items()}
        self.history = {cls: deque(xs, maxlen=128) for cls, xs in self.calibration.items()}
        self.core = None
        self.gate_checks = Counter()
        self.band_counts = Counter()
        self.gate_triggers = Counter()
        self.max_running = 0
        self.initial = CLOCK()
        if policy == 'spillway_core':
            trace = [Query(**row) for row in ref['fit_trace']]
            self.scheduler = Scheduler(C=slots)
            self.core = CoreAdmission(CoreAdmission.fit(trace, scores), scores, self.scheduler)
            self.original_low = self.core.feedback.admit_low
            self.core.feedback.admit_low = self.check_low
        self.pending, self.running, self.logs = [], {}, []
        self.slow_slots = slots // 2
        self.next_adjustment = 0.
        self.virtual_clock = 0.
        self.tail = {False: 0., True: 0.}
        self.idle = []
        self.jobs_by_item = {}
        self.wakeup = asyncio.Event()
        self.seen = set()
        self.ended = False

    def check_low(self):
        self.gate_checks['low_feedback'] += 1
        answer = self.original_low()
        if not answer:
            self.gate_triggers['low_feedback'] += 1
        return answer

    def gate(self, job):
        q = job.query
        if self.core:
            before = self.core.bands.copy()
            low_reject = self.gate_triggers['low_feedback']
            depth_reject = self.scheduler.n_reject
            job.item = self.core.admit(q, self.initial)
            band = next(b for b in ('H', 'M', 'L') if self.core.bands[b] > before[b])
            job.log['band'] = band
            self.band_counts[band] += 1
            if band != 'H':
                self.gate_checks['identity_bucket'] += 1
            if job.item is not None or self.scheduler.n_reject != depth_reject:
                self.gate_checks['queue_depth'] += 1
            if job.item is not None:
                self.jobs_by_item[job.item] = job
            elif self.scheduler.n_reject != depth_reject:
                self.gate_triggers['queue_depth'] += 1
                return 'queue_depth_' + band
            elif self.gate_triggers['low_feedback'] != low_reject:
                return 'low_feedback'
            else:
                self.gate_triggers['identity_bucket'] += 1
                return 'identity_bucket'
        elif self.policy == 'bouncer':
            self.gate_checks['predicted_slo'] += 1
            means = {cls: statistics.mean(history) for cls, history in self.history.items()}
            wait = sum(means[p.query.analytical] for p in self.pending) / self.slots
            samples = sorted(self.history[q.analytical])
            import math
            p50, p90 = (samples[math.ceil(p * len(samples)) - 1] for p in (.5, .9))
            if wait + p50 > q.target / 2 or wait + p90 > q.target:
                self.gate_triggers['predicted_slo'] += 1
                return 'predicted_slo'
        return None

    def submit(self, msg, writer):
        received = CLOCK()
        rid, cls, param, uid = (msg[k] for k in ('id', 'analytical', 'parameter', 'identity'))
        if (type(rid) is not str or not rid or rid in self.seen or type(cls) is not bool
                or type(param) is not int or not (0 <= param < 30 if cls else 1 <= param <= ROWS)
                or type(uid) is not int or not 0 <= uid < 424):
            raise ValueError('invalid benchmark request')
        self.seen.add(rid)
        log = dict(id=rid, received=received, decided=None, enqueued=None, dispatched=None,
                   db_started=None, db_returned=None, response_queued=None, responded=None,
                   band=None, gate=None, status=None)
        self.logs.append(log)
        q = Query(received - self.initial, cls, param, uid)
        job = Job(q, log, fixture=msg.get('fixture', '') if self.smoke else '')
        denial = 'smoke_fixture' if job.fixture == 'reject' else self.gate(job)
        log['decided'] = CLOCK()
        if denial:
            log['gate'] = denial
            self.respond(writer, job, 'rejected')
            return
        log['enqueued'] = CLOCK()
        if self.policy == 'cost_fair':
            job.finish = max(self.virtual_clock, self.tail[cls]) + self.cost[cls]
            self.tail[cls] = job.finish
        self.pending.append(job)
        self.wakeup.set()

    def respond(self, writer, job, status, rows=None, error=None):
        log = job.log
        msg = {'id': log['id'], 'status': status}
        if rows is not None:
            msg['rows'] = rows
        if error is not None:
            log['error'] = error
        payload = wire(msg)
        log['response_queued'] = CLOCK()
        writer.write(payload)
        log['responded'] = CLOCK()  # complete frame handed to asyncio transport, not a client receipt
        log['response_bytes'] = len(payload)
        log['status'] = status

    def pick(self, now):
        if self.core:
            pick = self.scheduler._eligible()
            if pick is None:
                return None
            item = self.scheduler.q[pick[0]][pick[1]].popleft()
            self.scheduler.inflight[pick[0]][pick[1]] += 1
            self.scheduler.total_inflight += 1
            return self.jobs_by_item.pop(item)
        active = [p for p in self.pending if p.fixture != 'queue_timeout']
        if not active:
            return None
        if self.policy == 'cost_fair':
            job = min(active, key=lambda p: p.finish)
            self.virtual_clock = max(self.virtual_clock, job.finish)
            return job
        if self.policy == 'adaptive_slots':
            if now >= self.next_adjustment:
                work = [sum(self.cost[cls] for p in active if p.query.analytical == cls)
                        for cls in (False, True)]
                self.slow_slots = min(self.slots - 1, max(1, round(self.slots * work[1] / sum(work))))
                self.next_adjustment = now + .1
            n_slow = sum(p.query.analytical for p in self.running.values())
            n_fast = len(self.running) - n_slow
            for p in active:
                if n_slow < self.slow_slots if p.query.analytical else n_fast < self.slots - self.slow_slots:
                    return p
        return active[0]

    def execute(self, conn, job):
        sql = job.query.sql
        if job.fixture == 'statement_timeout':
            sql = 'SELECT pg_sleep(1)'
        return self.db.rows(conn, sql)

    async def dispatch(self, writer, pool):
        loop = asyncio.get_running_loop()
        while self.pending or self.running or not self.ended:
            self.wakeup.clear()
            now = CLOCK()
            for future, job in list(self.running.items()):
                if not future.done():
                    continue
                del self.running[future]
                self.idle.append(future.conn)
                if job.item is not None:
                    self.scheduler.complete(job.item)
                try:
                    rows, started, returned = future.result()
                except PgError as exc:
                    job.log.update(db_started=exc.started, db_returned=exc.returned)
                    status = 'statement_timeout' if exc.state == b'57014' else 'other_error'
                    self.respond(writer, job, status, error=str(exc).strip())
                else:
                    job.log.update(db_started=started, db_returned=returned)
                    if self.policy == 'bouncer':
                        self.history[job.query.analytical].append(returned - started)
                    self.respond(writer, job, 'ok', rows)
            if self.core and (self.pending or self.running):
                self.core.tick()
            for job in self.pending[:]:
                if now - job.log['enqueued'] >= self.wait:
                    self.pending.remove(job)
                    if job.item is not None:
                        self.scheduler.q[job.item.queue][job.item.cls].remove(job.item)
                        del self.jobs_by_item[job.item]
                    self.respond(writer, job, 'queue_timeout')
            while self.idle and self.pending:
                job = self.pick(now)
                if job is None:
                    break
                self.pending.remove(job)
                conn = self.idle.pop()
                job.log['dispatched'] = CLOCK()
                future = loop.run_in_executor(pool, self.execute, conn, job)
                future.conn = conn
                self.running[future] = job
                self.max_running = max(self.max_running, len(self.running))
                future.add_done_callback(lambda _: self.wakeup.set())
            if not self.ended or self.pending or self.running:
                remaining = min((p.log['enqueued'] + self.wait - CLOCK() for p in self.pending), default=.025)
                try:
                    await asyncio.wait_for(self.wakeup.wait(), max(.001, min(.025, remaining)))
                except TimeoutError:
                    pass

    async def session(self, reader, writer, pool):
        writer.write(wire({'ready': True}))
        await writer.drain()
        scheduler = asyncio.create_task(self.dispatch(writer, pool))
        try:
            while not scheduler.done():
                frame = asyncio.create_task(reader.readline())
                done, _ = await asyncio.wait((frame, scheduler), return_when=asyncio.FIRST_COMPLETED)
                if scheduler in done:
                    frame.cancel()
                    await asyncio.gather(frame, return_exceptions=True)
                    await scheduler
                    break
                raw = frame.result()
                if not raw:
                    break
                msg = json.loads(raw)
                if msg == {'end': True}:
                    break
                self.submit(msg, writer)
            self.ended = True
            self.wakeup.set()
            await scheduler
            writer.write(wire({'end': True}))
            await writer.drain()
        finally:
            self.ended = True
            self.wakeup.set()
            try:
                await scheduler
            finally:
                writer.close()
                await writer.wait_closed()


async def serve(args):
    ref = json.loads(args.reference.read_text(encoding='utf-8'))
    db = ResultPostgres(args.libpq.resolve(), args.pg_port)
    trial = Trial(db, ref, args.policy, args.slots, args.wait, args.statement_ms, args.smoke)
    connections = []
    try:
        for _ in range(args.slots):
            connections.append(db.reader(args.statement_ms))
        if args.smoke:
            for conn in connections:
                db.rows(conn, 'SELECT 1')
        else:
            # Identical sequence once per run: full-range aggregate plus indexed point lookup.
            for conn in connections:
                for analytical, parameter in ((True, 0), (False, ROWS // 2)):
                    db.rows(conn, Query(0, analytical, parameter).sql)
        trial.idle[:] = connections
        finished = asyncio.get_running_loop().create_future()
        claimed = False
        with ThreadPoolExecutor(max_workers=args.slots) as pool:
            async def accept(reader, writer):
                nonlocal claimed
                if claimed:
                    writer.close()
                    await writer.wait_closed()
                    return
                claimed = True
                try:
                    await trial.session(reader, writer, pool)
                except Exception as exc:
                    finished.set_exception(exc)
                else:
                    finished.set_result(None)

            server = await asyncio.start_server(accept, '127.0.0.1', 0, limit=16384)
            async with server:
                print(json.dumps({'port': server.sockets[0].getsockname()[1]}), flush=True)
                await finished
    finally:
        for conn in connections:
            db.lib.PQfinish(conn)
        args.output.write_text(json.dumps(dict(requests=trial.logs, gate_checks=trial.gate_checks,
                                             band_counts=trial.band_counts, gate_triggers=trial.gate_triggers,
                                             max_running=trial.max_running), indent=None), encoding='utf-8')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--libpq', type=Path, required=True)
    p.add_argument('--pg-port', type=int, required=True)
    p.add_argument('--reference', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--policy', choices=POLICIES, required=True)
    p.add_argument('--slots', type=int, required=True)
    p.add_argument('--wait', type=float, required=True)
    p.add_argument('--statement-ms', type=int, required=True)
    p.add_argument('--smoke', action='store_true')
    asyncio.run(serve(p.parse_args()))


if __name__ == '__main__':
    main()

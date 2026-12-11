import math
import random
import tempfile
import time
import tracemalloc
from pathlib import Path
from statistics import median

from ..handoff.service import Desk
from .httpdesk import dispatch, serve


def load_demo(desk, tape):
    desk.apply('register', {'tape': tape, 'rate': 2, 'restricted': [], 'markers': [
        {'name': 'bell', 'tick': 8, 'earliest': 10, 'latest': 10},
        {'name': 'motor', 'tick': 10, 'earliest': 12, 'latest': 12},
    ]})
    desk.apply('append', {'tape': tape, 'strip': {'start': 16, 'samples': [-13, 16, -2, 0, 44, -50]}})


def demo():
    desk = Desk(':memory:')
    try:
        load_demo(desk, 'mill')
        data = {'tape': 'mill', 'ticket': 'operator', 'window': [10, 13]}
        diagnosis = desk.apply('diagnose', data)
        desk.apply('draft', data)
        desk.apply('issue', data)
        product = desk.apply('play', dict(data, target='listen'))
        return {'diagnosis': diagnosis, 'audio': product['audio'], 'station_seconds': product['positions']}
    finally:
        desk.close()


def positive(value, cap):
    if not 1 <= value <= cap:
        raise ValueError(f'expected size from 1 to {cap}')
    return value


def bench(size):
    count = positive(size, 4096)
    with tempfile.TemporaryDirectory() as folder:
        desk = Desk(str(Path(folder) / 'bench.sqlite'))
        try:
            load_demo(desk, 'bench')
            latencies = []
            tracemalloc.start()
            started = time.perf_counter()
            try:
                for index in range(count):
                    stamp = time.perf_counter_ns()
                    data = {'tape': 'bench', 'ticket': f'excerpt-{index}', 'window': [10, 13]}
                    desk.apply('draft', data)
                    desk.apply('issue', data)
                    latencies.append((time.perf_counter_ns() - stamp) / 1_000_000)
                elapsed = time.perf_counter() - started
                _, peak = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
        finally:
            desk.close()
    ordered = sorted(latencies)
    return {'clips': count, 'clips_per_second': count / elapsed, 'median_ms': median(ordered),
            'p95_ms': ordered[math.ceil(count * .95) - 1], 'peak_bytes': peak}


def replay(seed, size):
    count = positive(size, 512)
    rng = random.Random(seed)
    shifts = []
    desk = Desk(':memory:')
    try:
        for index in range(count):
            tape = f'capture-{index}'
            offset = rng.randint(-20, 20)
            source = rng.randint(-60, 600)
            design = [{'name': f'marker-{tick}', 'tick': tick, 'earliest': tick + offset,
                       'latest': tick + offset} for tick in (source, source + 1)]
            rng.shuffle(design)
            desk.apply('register', {'tape': tape, 'rate': 1, 'markers': design, 'restricted': []})
            parts = [(source, 42), (source + 1, -111)]
            rng.shuffle(parts)
            for tick, sample in parts:
                append = {'tape': tape, 'strip': {'start': tick, 'samples': [sample]}}
                desk.apply('append', append)
                if desk.apply('append', append)['changed']:
                    raise AssertionError('strip retransmission changed source')
            data = {'tape': tape, 'ticket': 'replay', 'window': [source + offset, source + offset + 2]}
            preview = desk.apply('draft', data)
            if preview['holes'] or preview['audio']['peak'] != 111 or preview['offset'] != offset:
                raise AssertionError('reordered capture distorted excerpt')
            desk.apply('issue', data)
            shifts.append(preview['offset'])
    finally:
        desk.close()
    return {'cases': count, 'seed': seed, 'lowest_offset': min(shifts), 'highest_offset': max(shifts)}


__all__ = ['dispatch', 'serve', 'demo', 'bench', 'replay']

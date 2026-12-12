import random
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from jacquard import InspectionConsole, ConsoleViewer, FRONT, BACK
from jacquard.samples import generate_pair
from jacquard.interleave import interleave_schedule


def percentile(values, pct):
    ordered = sorted(values)
    index = min(len(ordered) - 1,
                int(round((pct / 100.0) * (len(ordered) - 1))))
    return ordered[index]


def run_pair(spec, seed):
    """Two physical reader threads interleave bytes onto one console while
    a viewer flips between sides. Latency covers seal event -> flipped view
    of that side being fully readable."""
    rng = random.Random(seed)
    schedule = interleave_schedule(
        spec.front_stream, spec.back_stream, spec.seal_order, rng)
    per_side = {FRONT: [], BACK: []}
    for side, chunk in schedule:
        per_side[side].append(chunk)

    console = InspectionConsole()
    viewer = ConsoleViewer(console)
    latencies = []
    latency_lock = threading.Lock()

    def reader(side):
        local = console._channels  # touch shared state under real threading
        for chunk in per_side[side]:
            sealed_before = console.is_sealed(side)
            events = console.feed(side, chunk)
            if not sealed_before and any(e.kind == "seal" for e in events):
                t0 = time.perf_counter()
                if viewer.showing != side:
                    viewer.flip()
                view = viewer.view_side(side)
                assert view.sealed
                assert view.seal_weft == console.seal_weft(side)
                pattern = (spec.front_pattern if side == FRONT
                           else spec.back_pattern)
                # Rows already committed at seal time must match the final
                # pattern exactly; rows still in flight are allowed pending.
                for weft, cells in view.rows.items():
                    assert cells == pattern[weft]
                with latency_lock:
                    latencies.append((time.perf_counter() - t0) * 1000.0)
            assert local is console._channels

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(reader, FRONT), pool.submit(reader, BACK)]
        for future in futures:
            future.result()
    elapsed = time.perf_counter() - t0

    assert len(latencies) == 2
    for side, pattern in ((FRONT, spec.front_pattern),
                          (BACK, spec.back_pattern)):
        assert console.grid(side, spec.nrows) == [bytes(r) for r in pattern]
        assert console.is_sealed(side)
    assert len(console.seal_events()) == 2
    return latencies, elapsed


def benchmark(pairs=300, workers=2, p95_limit_ms=90.0):
    rng = random.Random(20261212)
    specs = [generate_pair(1000 + i, rng) for i in range(pairs)]
    seeds = [rng.randrange(1 << 30) for _ in range(pairs)]

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as outer:
        results = list(outer.map(run_pair, specs, seeds))
    wall = time.perf_counter() - started

    all_latencies = [value for latencies, _ in results for value in latencies]
    pair_elapsed = [elapsed for _, elapsed in results]
    summary = {
        "pairs": pairs,
        "workers": workers,
        "wall_s": wall,
        "pair_total_s": sum(pair_elapsed),
        "p50_ms": percentile(all_latencies, 50),
        "p95_ms": percentile(all_latencies, 95),
        "max_ms": max(all_latencies),
        "limit_ms": p95_limit_ms,
        "passed": percentile(all_latencies, 95) < p95_limit_ms,
    }
    return summary


if __name__ == "__main__":
    result = benchmark()
    print("double-core concurrent double-sided tapes: %d pairs, %d outer "
          "workers (2 reader threads per pair)"
          % (result["pairs"], result["workers"]))
    print("wall time: %.3fs, summed pair time: %.3fs"
          % (result["wall_s"], result["pair_total_s"]))
    print("seal -> flip-view latency  P50=%.3fms  P95=%.3fms  max=%.3fms "
          "(limit %.1fms)"
          % (result["p50_ms"], result["p95_ms"], result["max_ms"],
             result["limit_ms"]))
    print("RESULT:", "PASS" if result["passed"] else "FAIL")
    raise SystemExit(0 if result["passed"] else 1)

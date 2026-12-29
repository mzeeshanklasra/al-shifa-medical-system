"""Benchmark Al Shifa hashed-index live search (v2.3).

Run:  python benchmark_search.py
Seeds a throwaway database with the 1,042-product catalogue, warms the
hashed index, then measures per-keystroke lookups in nanoseconds
(uncached = first time that exact query is typed; cached = repeat /
backspace to a query already seen). GUI rendering is not included.
"""
import os, statistics, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alshifa.core import Store

QUERIES = ["p", "pa", "pan", "pana", "panad", "panadol", "paracetamol",
           "bukhar", "nadol", "augmentin 625"]


def bench(store, query, rounds=300):
    uncached = []
    for _ in range(rounds):
        store._search_index._cache.clear()
        t = time.perf_counter_ns()
        rows = store.search_products(query, 60)
        uncached.append(time.perf_counter_ns() - t)
    cached = []
    for _ in range(rounds):
        t = time.perf_counter_ns()
        store.search_products(query, 60)
        cached.append(time.perf_counter_ns() - t)
    uncached.sort(); cached.sort()
    return len(rows), int(statistics.median(uncached)), \
        uncached[int(0.95 * len(uncached))], int(statistics.median(cached))


def main():
    tmp = tempfile.mkdtemp()
    store = Store(os.path.join(tmp, "bench.db"))
    store.seed_if_empty()
    t = time.perf_counter_ns()
    store.search_products("warm")
    build_ms = (time.perf_counter_ns() - t) / 1e6
    print(f"Catalogue: {store.product_count()} products | "
          f"index build (once): {build_ms:.1f} ms | {store.search_index_stats()}")
    print(f"{'query':<16}{'results':>8}{'median ns':>14}{'p95 ns':>14}"
          f"{'median µs':>11}{'cached ns':>12}")
    for q in QUERIES:
        n, med, p95, cached = bench(store, q)
        print(f"{q:<16}{n:>8}{med:>14,}{p95:>14,}{med/1000:>11.1f}{cached:>12,}")
    store.close()


if __name__ == "__main__":
    main()

"""v2.3 hashed-index live search: per-character matching, ranking,
invalidation after stock/price/product changes, and timing sanity."""
import os, statistics, sys, tempfile, time, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from alshifa.core import Store
from alshifa.search_index import HashedSearchIndex, normalize


class FastSearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = Store(os.path.join(cls.tmp.name, "search.db"))
        cls.store.seed_if_empty()

    @classmethod
    def tearDownClass(cls):
        cls.store.close(); cls.tmp.cleanup()

    def test_index_is_hashed_buckets(self):
        stats = self.store.search_index_stats()
        self.assertEqual(stats["products"], 1042)
        self.assertGreater(stats["prefix_keys"], 1000)
        self.assertGreater(stats["ngram_keys"], 1000)
        idx = self.store._search_index
        self.assertIsInstance(idx, HashedSearchIndex)
        self.assertTrue(idx.prefix["pan"])          # O(1) hash bucket
        self.assertTrue(idx.brand_prefix["panadol"])

    def test_live_character_by_character_narrows(self):
        counts = []
        for q in ("p", "pa", "pan", "pana", "panad", "panado", "panadol"):
            rows = self.store.search_products(q, 2000)
            counts.append(len(rows))
            self.assertTrue(rows, q)
        self.assertEqual(counts, sorted(counts, reverse=True), counts)
        self.assertLess(counts[-1], counts[0])
        top = self.store.search_products("panadol")[0]
        self.assertTrue(top["brand"].startswith("Panadol"))

    def test_second_character_updates_results(self):
        first = {r["id"] for r in self.store.search_products("p", 2000)}
        second_rows = self.store.search_products("pa", 2000)
        second = {r["id"] for r in second_rows}
        self.assertNotEqual(second, first)          # results updated
        self.assertLess(len(second), len(first))    # and narrowed
        self.assertTrue(all("pa" in (r["brand"] + r["generic"] + r["company"]
                                     + r["synonyms"]).lower()
                            for r in second_rows[:20]))

    def test_generic_synonym_substring_barcode_code(self):
        self.assertTrue(self.store.search_products("paracetamol"))
        self.assertTrue(self.store.search_products("bukhar"))       # Roman-Urdu
        sub = self.store.search_products("nadol")                    # substring
        self.assertTrue(any("Panadol" in r["brand"] for r in sub))
        panadol = self.store.search_products("Panadol 500mg Tablet")[0]
        self.assertEqual(self.store.search_products(panadol["barcode"])[0]["id"],
                         panadol["id"])
        self.assertEqual(self.store.search_products(panadol["code"])[0]["id"],
                         panadol["id"])

    def test_multi_token_and_junk(self):
        rows = self.store.search_products("Augmentin 625mg")
        self.assertTrue(rows and "Augmentin" in rows[0]["brand"])
        self.assertEqual(self.store.search_products("' OR 1=1 --"), [])
        self.assertEqual(self.store.search_products("zzzzqq"), [])
        self.assertTrue(self.store.search_products("", 10))

    def test_normalize(self):
        self.assertEqual(normalize("  Panadol® 500MG! "), "panadol 500mg")

    def test_cache_repeat_is_fast_and_consistent(self):
        a = [r["id"] for r in self.store.search_products("panadol", 60)]
        b = [r["id"] for r in self.store.search_products("panadol", 60)]
        self.assertEqual(a, b)

    def test_timing_median_sub_millisecond(self):
        # Warm index, then measure uncached per-keystroke lookups.
        self.store.search_products("warm")
        for q in ("pa", "pan", "panadol", "bukhar"):
            times = []
            for _ in range(100):
                self.store._search_index._cache.clear()
                t = time.perf_counter_ns()
                self.store.search_products(q, 60)
                times.append(time.perf_counter_ns() - t)
            median = statistics.median(times)
            self.assertLess(median, 1_000_000, f"{q} median {median} ns")
            self.assertGreater(self.store.last_search_ns, 0)

    def test_invalidation_after_price_add_and_sale(self):
        st = self.store
        panadol = st.search_products("Panadol 500mg Tablet")[0]
        st.edit_price("owner", "owner", panadol["id"], 30.0, "search test")
        self.assertEqual(st.search_products("Panadol 500mg Tablet")[0]["sale_price"],
                         30.0)
        pid = st.add_product("owner", "owner",
                             {"brand": "Zztestol 10mg Tablet", "generic": "Testol",
                              "company": "TestCo", "sale_price": 50})
        self.assertEqual(st.search_products("zztestol")[0]["id"], pid)
        before = st.search_products("Panadol 500mg Tablet")[0]["sellable"]
        shift = st.current_shift("owner")
        if not shift:
            counter = st.list_counters()[0]
            shift = st.open_shift("owner", "owner", counter["id"], 0)
        st.checkout("owner", "owner", [{"product_id": panadol["id"], "qty": 1}],
                    counter_id=shift["counter_id"], shift_id=shift["id"],
                    paid=10000)
        after = st.search_products("Panadol 500mg Tablet")[0]["sellable"]
        self.assertEqual(after, before - 1)


if __name__ == "__main__":
    unittest.main()

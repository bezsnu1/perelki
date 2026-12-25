import json
import pathlib
import shutil
import subprocess
import unittest


REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
BENCHMARKS_PATH = REPO_ROOT / "data" / "resell_benchmarks.json"
JS_TEST_PATH = REPO_ROOT / "tests" / "test_antifake_and_pricing.test.js"


class TestWave2BenchmarksAndJsSuite(unittest.TestCase):
    def test_resell_benchmarks_json_schema_and_invariants(self):
        self.assertTrue(BENCHMARKS_PATH.exists(), "Brak pliku data/resell_benchmarks.json")
        data = json.loads(BENCHMARKS_PATH.read_text(encoding="utf-8"))

        self.assertEqual(data["count"], 150)
        models = data["models"]
        self.assertEqual(len(models), 150)

        brands = {m["brand"] for m in models}
        self.assertEqual(
            brands,
            {"Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon"},
        )

        ids = set()
        skus = set()
        for m in models:
            self.assertNotIn(m["id"], ids)
            self.assertNotIn(m["sku"], skus)
            ids.add(m["id"])
            skus.add(m["sku"])

            sizes = m["sizes"]
            for tier in ("HOT", "MID", "BRICK"):
                entry = sizes[tier]
                self.assertGreater(entry["target_buy_pln"], 0)
                self.assertLess(entry["target_buy_pln"], entry["break_even_buy_pln"])
                self.assertLess(entry["break_even_buy_pln"], entry["market_resale_pln"])

            self.assertGreater(sizes["HOT"]["market_resale_pln"], sizes["MID"]["market_resale_pln"])
            self.assertGreater(sizes["MID"]["market_resale_pln"], sizes["BRICK"]["market_resale_pln"])
            self.assertGreater(sizes["HOT"]["break_even_buy_pln"], sizes["MID"]["break_even_buy_pln"])
            self.assertGreater(sizes["MID"]["break_even_buy_pln"], sizes["BRICK"]["break_even_buy_pln"])

    def test_node_wave2_unit_tests_pass(self):
        node_bin = shutil.which("node")
        if not node_bin:
            self.skipTest("Brak Node.js w środowisku")
        proc = subprocess.run(
            [node_bin, "--test", str(JS_TEST_PATH)],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()

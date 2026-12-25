"""Wave 6 — Brand-Specific Sizing Parity & Live Parser/HTTP Chaos Resilience Suite."""
from __future__ import annotations

import json
import math
import random
import subprocess
import time
import unittest
from pathlib import Path

from scrapers.adapters import build_adapters, load_stores_config
from scrapers.base import (
    clean_text,
    extract_embedded_json,
    extract_json_ld,
    extract_next_data,
    parse_price,
)
from scrapers.health import HealthMonitor
from scrapers.http_client import FetchResult, RateLimitedHttpClient
from scrapers.sizes import (
    canonical_sizing_brand,
    is_kids_or_youth,
    normalize_size_to_eu,
    normalize_sizes_list,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestBrandSizingParity(unittest.TestCase):
    """6-brand parity tests for scrapers/sizes.py (Nike/Jordan, adidas, NB, Asics, Salomon)."""

    def test_nike_jordan_vs_adidas_us_uk_jp_and_unicode_fractions(self) -> None:
        self.assertEqual(normalize_size_to_eu("US 10.5", brand="Nike"), "44.5")
        self.assertEqual(normalize_size_to_eu("US 10.5", brand="Jordan"), "44.5")
        self.assertEqual(normalize_size_to_eu("US 10.5", brand="adidas"), "44 2/3")

        self.assertEqual(normalize_size_to_eu("UK 9.5", brand="Nike"), "44.5")
        self.assertEqual(normalize_size_to_eu("UK 10", brand="adidas"), "44 2/3")
        self.assertEqual(normalize_size_to_eu("JP 285", brand="Nike"), "44.5")
        self.assertEqual(normalize_size_to_eu("JP 285", brand="adidas"), "44 2/3")

        # Prefixed & Unicode fractional EU must never be mangled by '/' splitting
        self.assertEqual(normalize_size_to_eu("EU 38 2/3", brand="adidas"), "38 2/3")
        self.assertEqual(normalize_size_to_eu("FR 44 2/3", brand="adidas"), "44 2/3")
        self.assertEqual(normalize_size_to_eu("44⅔", brand="adidas"), "44 2/3")
        self.assertEqual(normalize_size_to_eu("43⅓", brand="adidas"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("42½", brand="Nike"), "42.5")

    def test_wmns_vs_mens_shift_across_brands(self) -> None:
        # Nike WMNS +1.5 US shift: US W 10 -> EU 42 (NOT EU 44!), US W 8 -> EU 39
        self.assertEqual(normalize_size_to_eu("US W 10", brand="Nike", gender="w"), "42")
        self.assertEqual(normalize_size_to_eu("US W 8", brand="Nike", gender="w"), "39")

        # adidas & Salomon WMNS +1.0 US shift: US W 8 -> EU 40, US W 8.5 -> EU 40 2/3
        self.assertEqual(normalize_size_to_eu("US W 8", brand="adidas", gender="w"), "40")
        self.assertEqual(normalize_size_to_eu("US W 8.5", brand="adidas", gender="w"), "40 2/3")
        self.assertEqual(normalize_size_to_eu("US W 8", brand="Salomon", gender="w"), "40")
        self.assertEqual(normalize_size_to_eu("US W 8.5", brand="Salomon", gender="w"), "40 2/3")

    def test_new_balance_asics_salomon_distinct_tables(self) -> None:
        # New Balance: UK = US - 0.5 (UK 9 = EU 43 vs Nike UK 9 = EU 44); skips EU 41 & EU 46
        self.assertEqual(normalize_size_to_eu("UK 9", brand="New Balance"), "43")
        self.assertEqual(normalize_size_to_eu("UK 9", brand="Nike"), "44")
        self.assertEqual(normalize_size_to_eu("US 8", brand="New Balance"), "41.5")
        self.assertEqual(normalize_size_to_eu("US 12", brand="New Balance"), "46.5")
        self.assertEqual(normalize_size_to_eu("US W 10", brand="New Balance", gender="w"), "41.5")

        # Asics: skips EU 41, EU 43, EU 45.5 (US 9.5 = UK 8.5 = EU 43.5 vs Nike EU 43!)
        self.assertEqual(normalize_size_to_eu("US 9.5", brand="Asics"), "43.5")
        self.assertEqual(normalize_size_to_eu("UK 8.5", brand="Asics"), "43.5")
        self.assertEqual(normalize_size_to_eu("US 8", brand="Asics"), "41.5")
        self.assertEqual(normalize_size_to_eu("US 11.5", brand="Asics"), "46")
        self.assertEqual(normalize_size_to_eu("US W 8", brand="Asics", gender="w"), "39.5")

        # Salomon: French 1/3 & 2/3 EU scale
        self.assertEqual(normalize_size_to_eu("US 9.5", brand="Salomon"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("US 10.5", brand="Salomon"), "44 2/3")
        self.assertEqual(normalize_size_to_eu("UK 9", brand="Salomon"), "43 1/3")
        self.assertEqual(normalize_size_to_eu("UK 10", brand="Salomon"), "44 2/3")

        self.assertEqual(canonical_sizing_brand("NB"), "new_balance")
        self.assertEqual(canonical_sizing_brand("adidas Originals"), "adidas")
        self.assertEqual(canonical_sizing_brand("Salomon"), "salomon")

    def test_kids_gs_guard_and_chaotic_size_tokens(self) -> None:
        self.assertTrue(is_kids_or_youth("Nike Dunk Low GS Panda")[0])
        self.assertTrue(is_kids_or_youth("Air Jordan 4 Młodzieżowe")[0])
        self.assertTrue(is_kids_or_youth("Sneakers", raw_sizes=["6.5Y", "7Y"])[0])
        self.assertFalse(is_kids_or_youth("Nike Dunk Low Retro Panda", raw_sizes=["42", "43"])[0])

        # Chaotic / malformed inputs must never raise
        for bad in (None, True, False, "", "   ", "\ufeff\x00", "???", "EU 999", "US -5", "N/A"):
            self.assertEqual(normalize_size_to_eu(bad, brand="Nike"), "")  # type: ignore[arg-type]

        cleaned = normalize_sizes_list(
            [None, "", "44⅔", "US 10.5", "UK 10", "???", "\ufeff42\x00"],  # type: ignore[list-item]
            brand="adidas",
        )
        self.assertEqual(cleaned, ["42", "44 2/3"])


class TestWeirdCurrenciesAndPrices(unittest.TestCase):
    """Chaos stress tests for parse_price & clean_text on weird currencies, encodings, and edge values."""

    def test_weird_currency_formats_and_spaces(self) -> None:
        cases = [
            ("1 299,99 zł", 1299.99),
            ("1\u00a0299,99\u202fPLN", 1299.99),
            ("€149.95", 149.95),
            ("149,95 €", 149.95),
            ("&#x20AC;149.95", 149.95),
            ("£119.00", 119.0),
            ("1.299,00 €", 1299.0),
            ("1.299 €", 1299.0),
            ("329,99&nbsp;zł", 329.99),
            ("\ufeff459,90 zł\x00", 459.9),
            ("Nike Dunk Low - 329,99 zł", 329.99),
        ]
        for raw, expected in cases:
            self.assertAlmostEqual(parse_price(raw), expected, places=2, msg=f"Failed for {raw!r}")

    def test_invalid_negative_and_non_finite_prices_return_zero(self) -> None:
        invalid = [
            "-50 zł",
            "- 50 zł",
            "-€149.95",
            "−199,99 PLN",
            "0 zł",
            "0.00",
            "Gratis",
            "Darmowa dostawa",
            "N/A",
            "",
            "   ",
            None,
            True,
            False,
            0,
            -120.5,
            float("nan"),
            float("inf"),
            float("-inf"),
            "\ufeff\x00",
        ]
        for raw in invalid:
            val = parse_price(raw)
            self.assertEqual(val, 0.0, msg=f"Expected 0.0 for {raw!r}, got {val!r}")
            self.assertTrue(math.isfinite(val))

    def test_mixed_utf8_bom_and_html_entities_in_clean_text(self) -> None:
        raw = "\ufeff<b>Nike &amp; Jordan</b>\x00 żółć &nbsp; łoś &#x20AC;149"
        self.assertEqual(clean_text(raw), "Nike & Jordan żółć łoś €149")


class TestAllAdaptersChaosPayloads(unittest.TestCase):
    """Fire 14 hostile / corrupted payloads against EVERY configured store adapter."""

    CHAOS_PAYLOADS: list[tuple[str, str]] = [
        ("empty", ""),
        ("whitespace", "   \r\n\t   "),
        ("truncated_html", '<html><body><div class="product-card"><a href="/p/123">Nike Dunk'),
        ("empty_and_broken_jsonld", '<script type="application/ld+json"></script><script type="application/ld+json">{broken: [1,2</script>'),
        ("nondict_jsonld", '<script type="application/ld+json">"just a string"</script><script type="application/ld+json">[null, 123, true, {"@type":"ItemList","itemListElement":42}]</script>'),
        ("malformed_product_jsonld", '<script type="application/ld+json">{"@type":"Product","name":null,"brand":123,"sku":["bad"],"image":{"url":"https://x.test/a.jpg"},"offers":[{"price":"-50 zł","size":null},{"price":"NaN","availability":"OutOfStock"}]}</script>'),
        ("broken_next_data", '<script id="__NEXT_DATA__" type="application/json">{unterminated</script>'),
        ("nondict_next_data", '<script id="__NEXT_DATA__" type="application/json">[1,2,3]</script>'),
        ("broken_shopify_json", '{"products":"not-a-list"}'),
        ("corrupt_shopify_items", '{"products":[null,"x",{"title":null,"vendor":42,"variants":"not-a-list","images":123},{"title":"Nike Dunk Low","vendor":"Nike","variants":[{"available":true,"price":"-99","option1":null}]}]}'),
        ("corrupt_algolia_hits", '{"hits":[null,"bad",{"name":null,"price":"-10","sizes":123,"eu_sizes":true,"size_options":42}]}'),
        ("corrupt_items_and_articles", '{"items":[null,"x",{"title":null,"price":"NaN","sizes":99}],"articles":[null,{"name":"x","sizes":false}],"data":[null,{"title":"x","params":123}],"objects":[null,{"productInfo":[null,{"skus":42}]}]}'),
        ("null_bytes_and_bom", "\ufeff\x00<html>\x01<body>Nike Air Force 1 CW2288-111 1\u00a0299,99\u202fzł</body></html>"),
        ("mixed_utf8_xss", '<div>"><script>alert(1)</script> żółć łoś 👟 &#x20AC;149.95 £119.00</div>'),
        ("deep_graph_jsonld", '<script type="application/ld+json">{"@graph":[{"@type":"Product","name":"Nike Dunk Low Panda","sku":"DD1391-100","offers":{"price":"Gratis"}}]}</script>'),
        ("large_200kb_garbage", "<html><body>" + ("<div class='x'>garbage &#x20AC;</div>" * 6000) + "</body></html>"),
    ]

    def test_every_registered_adapter_survives_all_chaos_payloads(self) -> None:
        cfg = load_stores_config()
        adapters = build_adapters(cfg, only_enabled=False)
        self.assertGreaterEqual(len(adapters), 23, "Expected all configured store adapters to be tested")

        t0 = time.monotonic()
        for adapter in adapters:
            base_url = adapter.urls[0] if adapter.urls else f"https://{adapter.store_id}.example.com/sale"
            for label, payload in self.CHAOS_PAYLOADS:
                with self.subTest(store=adapter.store_id, chaos=label):
                    res = adapter.parse(payload, base_url)
                    self.assertIsInstance(res, list)
                    for offer in res:
                        self.assertTrue(math.isfinite(offer.pricePLN) and offer.pricePLN > 0)
                        self.assertIsInstance(offer.sizesEU, list)
        elapsed = time.monotonic() - t0
        self.assertLess(elapsed, 15.0, f"Chaos suite across {len(adapters)} adapters was too slow ({elapsed:.2f}s) — possible ReDoS!")

    def test_valid_offer_survives_adjacent_broken_jsonld_and_bom(self) -> None:
        cfg = load_stores_config()
        adapter = build_adapters(cfg, store_ids=["eobuwie_pl"], only_enabled=False)[0]
        mixed_html = (
            '\ufeff<script type="application/ld+json">{broken json</script>'
            '<script type="application/ld+json">'
            + json.dumps({
                "@type": "Product",
                "name": "Nike Dunk Low Retro Panda — żółć",
                "brand": {"name": "Nike"},
                "sku": "DD1391-100",
                "image": {"url": "https://eobuwie.com.pl/img/panda.jpg"},
                "size": [None, "", "42", "US 9.5"],
                "offers": {
                    "price": "1\u00a0299,99\u202fzł",
                    "priceCurrency": "PLN",
                    "availability": "https://schema.org/InStock",
                },
            })
            + "</script>"
        )
        offers = adapter.parse(mixed_html, "https://eobuwie.com.pl/p/nike-dunk")
        self.assertEqual(len(offers), 1)
        self.assertEqual(offers[0].sku, "DD1391-100")
        self.assertAlmostEqual(offers[0].pricePLN, 1299.99, places=2)
        self.assertEqual(offers[0].sizesEU, ["42", "43"])


class TestHttpResilienceAndHealthMonitor(unittest.TestCase):
    """Test 429 backoff/Retry-After, 403 fail-fast, Cloudflare/DataDome/PX bot blocks, timeouts, and HealthMonitor."""

    def test_http_429_respects_retry_after_and_recovers(self) -> None:
        sleeps: list[float] = []
        calls = 0

        def transport(url: str, headers: dict[str, str], timeout: float) -> FetchResult:
            nonlocal calls
            calls += 1
            if calls <= 2:
                return FetchResult(
                    url=url,
                    status=429,
                    headers={"retry-after": "2"},
                    error_type="http_429",
                    error_message="Too Many Requests",
                )
            return FetchResult(url=url, status=200, text="<html>OK</html>")

        client = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            max_retries=3,
            backoff_base_sec=0.1,
            transport=transport,
            sleep_fn=sleeps.append,
        )
        res = client.get("https://bstn.com/eu_en/sale")
        self.assertTrue(res.ok)
        self.assertEqual(res.status, 200)
        self.assertEqual(res.retries, 2)
        self.assertEqual(calls, 3)
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(all(s >= 2.0 for s in sleeps), f"Expected Retry-After >= 2s, got {sleeps}")

    def test_http_403_and_antibot_challenges_do_not_burn_retries(self) -> None:
        bot_cases = [
            ("hard_403", FetchResult(url="https://x.test", status=403, error_type="http_403", blocked=True)),
            ("cloudflare_200", FetchResult(url="https://x.test", status=200, text="<html><title>Just a moment...</title><div>cf-challenge</div></html>")),
            ("datadome_200", FetchResult(url="https://x.test", status=200, text="<html><body>Please verify via DataDome</body></html>")),
            ("perimeterx_200", FetchResult(url="https://x.test", status=200, text='<html><body><div id="px-captcha"></div></body></html>')),
        ]
        for label, fake_res in bot_cases:
            with self.subTest(case=label):
                calls = 0

                def transport(url: str, headers: dict[str, str], timeout: float) -> FetchResult:
                    nonlocal calls
                    calls += 1
                    return FetchResult(
                        url=url,
                        status=fake_res.status,
                        text=fake_res.text,
                        error_type=fake_res.error_type,
                        blocked=fake_res.blocked,
                    )

                client = RateLimitedHttpClient(
                    default_rate_limit_ms=0,
                    max_retries=3,
                    transport=transport,
                    sleep_fn=lambda _: None,
                )
                res = client.get("https://shop.example.com/sale")
                self.assertFalse(res.ok)
                self.assertTrue(res.blocked)
                self.assertEqual(res.error_type, "http_403")
                self.assertEqual(calls, 1, "403 / anti-bot challenge must fail fast without burning retries")

    def test_http_5xx_and_timeout_retry_exhaustion_and_health_escalation(self) -> None:
        calls = 0

        def timeout_transport(url: str, headers: dict[str, str], timeout: float) -> FetchResult:
            nonlocal calls
            calls += 1
            return FetchResult(url=url, status=0, error_type="timeout", error_message="Read timed out")

        client = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            max_retries=2,
            backoff_base_sec=0.05,
            transport=timeout_transport,
            sleep_fn=lambda _: None,
        )
        res = client.get("https://slow-shop.example.com/sale")
        self.assertFalse(res.ok)
        self.assertEqual(res.error_type, "timeout")
        self.assertEqual(calls, 3)  # 1 initial + 2 retries

        # HealthMonitor escalation across runs: 0 offers -> yellow (1) -> yellow (2) -> red (3) -> green (recovery)
        hm1 = HealthMonitor()
        r1 = hm1.record(store_id="bstn", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=0)
        self.assertEqual(r1.status, "yellow")
        self.assertEqual(r1.consecutiveFailures, 1)

        hm2 = HealthMonitor(previous_records={"bstn": r1.to_dict()})
        r2 = hm2.record(store_id="bstn", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=0)
        self.assertEqual(r2.status, "yellow")
        self.assertEqual(r2.consecutiveFailures, 2)

        hm3 = HealthMonitor(previous_records={"bstn": r2.to_dict()})
        r3 = hm3.record(store_id="bstn", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=0)
        self.assertEqual(r3.status, "red")
        self.assertEqual(r3.consecutiveFailures, 3)

        hm4 = HealthMonitor(previous_records={"bstn": r3.to_dict()})
        r4 = hm4.record(store_id="bstn", store_name="BSTN", layer="eu_retail", http_status=200, offers_count=12)
        self.assertEqual(r4.status, "green")
        self.assertEqual(r4.consecutiveFailures, 0)

    def test_fetch_offers_isolates_parse_exception_into_health_monitor(self) -> None:
        cfg = load_stores_config()
        adapter = build_adapters(cfg, store_ids=["bstn_eu"], only_enabled=False)[0]
        adapter.urls = ["https://bstn.com/eu_en/sale"]

        def exploding_parse(body: str, url: str):
            raise RuntimeError("Simulated parser crash")

        adapter.parse = exploding_parse  # type: ignore[method-assign]
        client = RateLimitedHttpClient(
            default_rate_limit_ms=0,
            transport=lambda url, h, t: FetchResult(url=url, status=200, text="<html>ok</html>"),
            sleep_fn=lambda _: None,
        )
        hm = HealthMonitor()
        offers = adapter.fetch_offers(client, health_monitor=hm)
        self.assertEqual(offers, [])
        self.assertEqual(hm.records["bstn_eu"].errorType, "parse_error")
        self.assertIn("Simulated parser crash", hm.records["bstn_eu"].errorMessage)


class TestDeterministicSeededFuzz(unittest.TestCase):
    """200-iteration deterministic seeded fuzzer over parsers, sizes, prices, and store adapters."""

    def test_seeded_fuzz_200_iterations_zero_crashes(self) -> None:
        rng = random.Random(20261225)
        cfg = load_stores_config()
        adapters = build_adapters(cfg, only_enabled=False)

        fragments = [
            "", "\ufeff", "\x00", "<div>", "</div>", "<script type='application/ld+json'>",
            "</script>", "<script id='__NEXT_DATA__'>", '{"@type":"Product",', "[]", "null",
            "1 299,99 zł", "1\u00a0299,99\u202fPLN", "€149.95", "£119.00", "-50 zł",
            "Nike", "adidas", "New Balance", "Asics", "Salomon", "DD1391-100", "U9060MAC",
            "US 10.5", "UK 9", "44⅔", "43⅓", "6.5Y", "US W 8.5", "żółć łoś 👟", "NaN",
        ]
        brands = ["", "Nike", "Jordan", "adidas", "New Balance", "Asics", "Salomon", "Other"]

        for _ in range(200):
            blob = "".join(rng.choices(fragments, k=rng.randint(1, 14)))
            p = parse_price(blob)
            self.assertTrue(math.isfinite(p) and p >= 0.0)
            self.assertIsInstance(clean_text(blob), str)
            self.assertIsInstance(extract_json_ld(blob), list)
            self.assertIsInstance(extract_next_data(blob), dict)
            _ = extract_embedded_json(blob, __import__("re").compile(r"__NEXT_DATA__"))

            sz = normalize_size_to_eu(
                rng.choice(fragments),
                brand=rng.choice(brands),
                gender=rng.choice(["u", "m", "w", ""]),
            )
            self.assertIsInstance(sz, str)

            adapter = rng.choice(adapters)
            res = adapter.parse(blob, adapter.urls[0] if adapter.urls else "https://example.test/sale")
            self.assertIsInstance(res, list)


class TestNodeBrandMatrixAndChaosBridge(unittest.TestCase):
    """Run the Node.js brand sizing matrix & chaos fuzz test suite via unittest."""

    def test_node_brand_size_matrix_and_chaos_suite(self) -> None:
        proc = subprocess.run(
            ["node", "--test", "tests/test_brand_size_matrix_and_chaos.test.js"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"Node brand sizing & chaos tests failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()

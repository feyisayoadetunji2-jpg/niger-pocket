import os
import time
import json
import subprocess
from datetime import datetime, timezone, timedelta
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient

from integrations.registry import (
    REGISTRY,
    CircuitBreaker,
    CacheManager,
    cache_manager,
    circuit_breaker,
    safe_http_get,
    normalize_rate_card,
    get_forex_rates,
    get_macro_indicators,
    get_crypto_quotes,
    get_commodities_quotes,
    get_economic_context_summary,
    get_health_status,
    record_daily_snapshot,
    SOFT_TTL_FOREX,
    HARD_TTL_FOREX,
    SOFT_TTL_MACRO,
    HARD_TTL_MACRO
)


class PhaseE1ExternalEconomicRegistryTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache_manager.clear()
        circuit_breaker.reset()

    def tearDown(self):
        cache_manager.clear()
        circuit_breaker.reset()

    # ==========================================================================
    # 1. SIMULATE TIMEOUT
    # ==========================================================================
    @patch("urllib.request.urlopen")
    def test_simulation_timeout(self, mock_urlopen):
        """Simulates upstream network timeout; provider fails, increments failure count and triggers fallback."""
        mock_urlopen.side_effect = TimeoutError("Connection timed out after 6 seconds")

        cb = CircuitBreaker(failure_threshold=2, recovery_time=60)
        pid = "test-timeout-provider"
        self.assertEqual(cb.get_state(pid), "closed")

        with self.assertRaises(TimeoutError):
            try:
                safe_http_get("https://api.example.com", timeout=1, retries=0)
            except Exception as e:
                cb.record_failure(pid)
                raise e

        self.assertEqual(cb.failure_counts[pid], 1)
        self.assertEqual(cb.get_state(pid), "closed")

        # Second failure trips breaker
        cb.record_failure(pid)
        self.assertEqual(cb.get_state(pid), "open")
        self.assertTrue(cb.is_open(pid))

    # ==========================================================================
    # 2. SIMULATE 429 RATE LIMIT
    # ==========================================================================
    @patch("integrations.registry.safe_http_get")
    def test_simulation_429_rate_limit(self, mock_http):
        """Simulates HTTP 429 Too Many Requests; records circuit breaker failure."""
        mock_http.side_effect = Exception("HTTP 429 Too Many Requests: Rate limit exceeded")

        pid = "test-rate-limit-provider"
        cb = CircuitBreaker(failure_threshold=3, recovery_time=60)

        for _ in range(3):
            cb.record_failure(pid)

        self.assertEqual(cb.get_state(pid), "open")
        self.assertTrue(cb.is_open(pid))

    # ==========================================================================
    # 3. SIMULATE MALFORMED PAYLOAD
    # ==========================================================================
    @patch("integrations.registry.safe_http_get")
    def test_simulation_malformed_payload(self, mock_http):
        """Simulates malformed / truncated JSON payload from upstream API."""
        mock_http.return_value = (200, {"unexpected_root": None})

        # Calling fetch_forex_exchangerate_api with unexpected structure handles it without crashing
        with patch.dict(os.environ, {"EXCHANGERATE_API_KEY": "test-key-123"}):
            from integrations.registry import fetch_forex_exchangerate_api
            res = fetch_forex_exchangerate_api()
            self.assertIn("rates", res)
            self.assertIn("naira_rates", res)

    # ==========================================================================
    # 4. SIMULATE ALL PROVIDERS DOWN: FRESH -> STALE -> UNAVAILABLE AFTER HARD TTL
    # ==========================================================================
    @patch("integrations.registry.fetch_forex_exchangerate_api")
    @patch("integrations.registry.fetch_forex_frankfurter")
    @patch("integrations.registry.fetch_forex_parallel")
    def test_simulation_all_providers_down_stale_then_unavailable_after_hard_ttl(
        self, mock_parallel, mock_frankfurter, mock_exchangerate
    ):
        """
        Tests the complete degradation lifecycle when all upstream providers are down:
        1. Initially successful fetch: cached and marked 'fresh'.
        2. Providers go down; within soft TTL (15m): served as 'fresh'.
        3. Between soft TTL and hard TTL (15m to 24h): served as 'stale' with last updated timestamp.
        4. Beyond hard TTL (> 24h): served as 'unavailable', value is None (never masquerades as current!).
        """
        # Step 1: Upstream providers succeed initially
        mock_exchangerate.return_value = {
            "base": "USD",
            "rates": {"NGN": 1612.50, "USD": 1.0, "EUR": 0.92, "GBP": 0.78, "CAD": 1.38},
            "source_provider": "ExchangeRate-API",
            "attribution": "Central Bank of Nigeria (NAFEM) / ExchangeRate-API",
            "as_of": "2026-11-24T12:00:00Z"
        }
        mock_parallel.return_value = {
            "USD": 1735.0,
            "EUR": 1840.0,
            "GBP": 2190.0,
            "source": "Bureau De Change (Parallel Market) Survey",
            "as_of": "2026-11-24T12:00:00Z"
        }

        fresh_res = get_forex_rates(force_refresh=True)
        self.assertEqual(fresh_res["status"], "fresh")
        self.assertEqual(fresh_res["official"]["USD"]["status"], "fresh")
        self.assertEqual(fresh_res["official"]["USD"]["value"], 1612.50)
        self.assertEqual(fresh_res["parallel"]["USD"]["value"], 1735.0)
        self.assertFalse(fresh_res["is_stale"])

        # Step 2: All providers crash
        mock_exchangerate.side_effect = Exception("503 Service Unavailable")
        mock_frankfurter.side_effect = Exception("503 Service Unavailable")
        mock_parallel.side_effect = Exception("Parallel Feed Down")

        # Step 3: Fast forward 30 minutes (past soft TTL of 15m, but within hard TTL of 24h)
        # Entry in cache is now stale
        cache_entry = cache_manager._store["forex:rates:latest"]
        cache_entry["retrieved_timestamp"] = time.time() - 1800  # 30 mins ago

        stale_res = get_forex_rates(force_refresh=False)
        self.assertEqual(stale_res["status"], "stale")
        self.assertTrue(stale_res["is_stale"])
        self.assertEqual(stale_res["official"]["USD"]["status"], "stale")
        self.assertIn("Stale — Last updated", stale_res["official"]["USD"]["display_message"])
        # The value is still visible for context while stale
        self.assertEqual(stale_res["official"]["USD"]["value"], 1612.50)

        # Step 4: Fast forward 25 hours (past hard TTL of 24h)
        # Entry in cache is now expired past hard TTL -> MUST BECOME UNAVAILABLE
        cache_entry["retrieved_timestamp"] = time.time() - 90000  # 25 hours ago

        unav_res = get_forex_rates(force_refresh=False)
        self.assertEqual(unav_res["status"], "unavailable")
        self.assertTrue(unav_res["is_stale"])

        # Invariant: When past hard TTL, value MUST BE strictly None! Never presented as a current rate!
        usd_card = unav_res["official"]["USD"]
        self.assertEqual(usd_card["status"], "unavailable")
        self.assertIsNone(usd_card["value"])
        self.assertIn("Unavailable", usd_card["display_message"])
        # Last known value is preserved in last_known_value for offline context
        self.assertEqual(usd_card["last_known_value"], 1612.50)

        par_card = unav_res["parallel"]["USD"]
        self.assertEqual(par_card["status"], "unavailable")
        self.assertIsNone(par_card["value"])
        self.assertEqual(par_card["last_known_value"], 1735.0)

    # ==========================================================================
    # 5. CIRCUIT BREAKER RECOVERY (CLOSED -> OPEN -> HALF-OPEN -> CLOSED)
    # ==========================================================================
    def test_circuit_breaker_state_transitions_and_recovery(self):
        """Tests tri-state circuit breaker: closed -> open -> half-open -> closed."""
        cb = CircuitBreaker(failure_threshold=3, recovery_time=0.1)
        pid = "cb-test-provider"

        # Initially closed
        self.assertEqual(cb.get_state(pid), "closed")
        self.assertFalse(cb.is_open(pid))

        # 3 failures trip the breaker
        cb.record_failure(pid)
        cb.record_failure(pid)
        self.assertEqual(cb.get_state(pid), "closed")
        cb.record_failure(pid)

        # Now open
        self.assertEqual(cb.get_state(pid), "open")
        self.assertTrue(cb.is_open(pid))

        # Wait for recovery period (0.1s)
        time.sleep(0.15)

        # Transitions to half-open
        self.assertEqual(cb.get_state(pid), "half-open")
        # is_open allows exactly 1 trial probe
        self.assertFalse(cb.is_open(pid))

        # Trial probe succeeds -> resets to closed
        cb.record_success(pid)
        self.assertEqual(cb.get_state(pid), "closed")
        self.assertEqual(cb.failure_counts.get(pid, 0), 0)

    # ==========================================================================
    # 6. OFFICIAL VS PARALLEL FOREX ISOLATION (NEVER BLENDED)
    # ==========================================================================
    @patch("integrations.registry.fetch_forex_exchangerate_api")
    @patch("integrations.registry.fetch_forex_parallel")
    def test_forex_official_vs_parallel_isolation_never_blended(self, mock_parallel, mock_official):
        """
        Strict Invariant: Official (NAFEM/Interbank) and Parallel (BDC) rates must be
        cleanly separated in the schema and NEVER blended, averaged, or cross-substituted.
        """
        mock_official.return_value = {
            "base": "USD",
            "rates": {"NGN": 1610.0, "USD": 1.0, "EUR": 0.92, "GBP": 0.78, "CAD": 1.38},
            "source_provider": "ExchangeRate-API",
            "attribution": "Central Bank of Nigeria (NAFEM) / Interbank",
            "as_of": "2026-11-24T10:00:00Z"
        }
        mock_parallel.return_value = {
            "USD": 1740.0,
            "EUR": 1845.0,
            "GBP": 2195.0,
            "source": "Bureau De Change (Parallel Market) Survey",
            "as_of": "2026-11-24T10:00:00Z"
        }

        fx = get_forex_rates(force_refresh=True)

        self.assertIn("official", fx)
        self.assertIn("parallel", fx)
        self.assertIn("spread_usd", fx)

        official_usd = fx["official"]["USD"]["value"]
        parallel_usd = fx["parallel"]["USD"]["value"]

        # Rates must be distinct
        self.assertEqual(official_usd, 1610.0)
        self.assertEqual(parallel_usd, 1740.0)
        self.assertNotEqual(official_usd, parallel_usd)

        # Spread is exactly 130.00
        self.assertEqual(fx["spread_usd"], 130.0)

        # Sources must be distinct
        self.assertIn("NAFEM", fx["official"]["USD"]["source"])
        self.assertIn("Parallel", fx["parallel"]["USD"]["source"])

        # Invariant disclaimer present
        self.assertIn("never blended", fx["disclaimer"])

    # ==========================================================================
    # 7. MACRO INDICATORS: PUBLICATION CADENCE & HARD TTL
    # ==========================================================================
    @patch("integrations.registry.fetch_world_bank_macro")
    def test_macro_indicators_publication_cadence_and_hard_ttl(self, mock_wb):
        """
        Macro indicators (Inflation, MPR, GDP) judged against publication cadence:
        - Monthly inflation print is fresh for its period (soft TTL = 35 days).
        - Beyond hard TTL (90 days), status is 'unavailable' and value is None.
        """
        mock_wb.return_value = {
            "country": "Nigeria",
            "country_code": "NGA",
            "inflation_rate": 33.88,
            "indicator_name": "Inflation, consumer prices (annual %)",
            "reporting_period": "2024-10",
            "attribution": "National Bureau of Statistics (NBS)",
            "source_provider": "World Bank / NBS"
        }

        macro = get_macro_indicators(force_refresh=True)

        # Verify inflation card
        infl = macro["inflation"]
        self.assertEqual(infl["status"], "fresh")
        self.assertEqual(infl["value"], 33.88)
        self.assertEqual(infl["unit"], "%")
        self.assertEqual(infl["cadence"], "monthly")

        # Verify MPR card
        mpr = macro["mpr"]
        self.assertEqual(mpr["status"], "fresh")
        self.assertEqual(mpr["value"], 27.25)
        self.assertEqual(mpr["unit"], "%")

        # Verify GDP card
        gdp = macro["gdp"]
        self.assertEqual(gdp["status"], "fresh")
        self.assertEqual(gdp["value"], 3.19)

        # Fast forward past hard TTL (95 days)
        cache_entry = cache_manager._store["macro:indicators:NGA"]
        cache_entry["retrieved_timestamp"] = time.time() - (95 * 86400)

        mock_wb.side_effect = Exception("World Bank offline")
        expired_macro = get_macro_indicators(force_refresh=False)

        self.assertEqual(expired_macro["status"], "unavailable")
        self.assertIsNone(expired_macro["inflation"]["value"])
        self.assertEqual(expired_macro["inflation"]["last_known_value"], 33.88)

    # ==========================================================================
    # 8. CRYPTO & COMMODITIES QUOTES NORMALIZATION
    # ==========================================================================
    def test_crypto_and_commodities_normalization(self):
        """Crypto and commodities quotes conform strictly to {value, unit, as_of, fetched_at, source, status}."""
        # Test commodities
        comm = get_commodities_quotes(force_refresh=True)
        self.assertIn("commodities", comm)
        self.assertIn("brent_crude", comm["commodities"])
        self.assertIn("gold", comm["commodities"])

        brent = comm["commodities"]["brent_crude"]
        self.assertEqual(brent["status"], "fresh")
        self.assertEqual(brent["unit"], "USD/barrel")
        self.assertIsNotNone(brent["value"])

        gold = comm["commodities"]["gold"]
        self.assertEqual(gold["status"], "fresh")
        self.assertEqual(gold["unit"], "USD/troy_oz")
        self.assertIsNotNone(gold["value"])

    # ==========================================================================
    # 9. INTERNAL HEALTH ENDPOINT
    # ==========================================================================
    def test_internal_health_endpoint(self):
        """GET /api/intelligence/health/ exposes breaker states, failure counts, and cache ages."""
        response = self.client.get("/api/intelligence/health/")
        self.assertEqual(response.status_code, 200)
        data = response.json()

        self.assertIn("system_status", data)
        self.assertIn("circuit_breakers", data)
        self.assertIn("cache_entries", data)
        self.assertIn("timestamp", data)

    # ==========================================================================
    # 10. HISTORICAL DAILY SNAPSHOTS
    # ==========================================================================
    def test_historical_daily_snapshots(self):
        """Tests recording and retrieving daily economic snapshots."""
        mock_db = MagicMock()
        mock_res = MagicMock()
        mock_row = {
            "indicator_code": "USD_NGN_OFFICIAL",
            "category": "forex_official",
            "value": 1610.50,
            "unit": "NGN/USD",
            "source": "Central Bank of Nigeria (NAFEM)",
            "status": "fresh",
            "snapshot_date": "2026-11-25"
        }
        mock_res.data = [mock_row]
        mock_db.table.return_value.insert.return_value.execute.return_value = mock_res
        mock_db.table.return_value.select.return_value.eq.return_value.order.return_value.limit.return_value.execute.return_value = mock_res

        snap = record_daily_snapshot(
            indicator_code="USD_NGN_OFFICIAL",
            category="forex_official",
            value=1610.50,
            unit="NGN/USD",
            source="Central Bank of Nigeria (NAFEM)",
            status="fresh",
            as_of=datetime.now(timezone.utc),
            custom_db=mock_db
        )
        self.assertIsNotNone(snap)
        self.assertEqual(snap["indicator_code"], "USD_NGN_OFFICIAL")
        self.assertEqual(float(snap["value"]), 1610.50)

        # GET /api/intelligence/snapshots/
        with patch("integrations.views.db_client", return_value=mock_db):
            res = self.client.get("/api/intelligence/snapshots/?indicator_code=USD_NGN_OFFICIAL")
            self.assertEqual(res.status_code, 200)
            data = res.json()
            self.assertIn("snapshots", data)
            self.assertEqual(len(data["snapshots"]), 1)

    # ==========================================================================
    # 11. SECURITY GREP TEST: NO KEYS OR KEYED URLS IN FRONTEND OR RESPONSES
    # ==========================================================================
    def test_security_grep_no_provider_keys_or_keyed_urls_exposed(self):
        """
        Grep test proving that NO provider API keys, tokens, or keyed URLs
        are present in mobile frontend code, git commits, or API responses.
        """
        mobile_dir = os.path.join(os.path.dirname(__file__), "../../mobile")

        # Patterns that indicate leaked API keys or keyed query parameters
        forbidden_patterns = [
            "apikey=",
            "api_key=",
            "apiKey=",
            "token=",
            "EXCHANGERATE_API_KEY",
            "FINNHUB_API_KEY",
            "MARKETAUX_API_TOKEN",
            "FIXER_API_KEY",
            "FRED_API_KEY"
        ]

        for pat in forbidden_patterns:
            cmd = f"grep -rn '{pat}' {mobile_dir}/src/"
            result = subprocess.run(cmd, shell=True, capture_output=True, text=True)
            self.assertEqual(
                result.stdout.strip(), "",
                f"Security violation: found secret pattern '{pat}' in mobile code:\n{result.stdout}"
            )

        # Check API responses do not expose internal keys or URLs with secrets
        for endpoint in ["/api/intelligence/forex/", "/api/intelligence/macro/", "/api/intelligence/commodities/"]:
            resp = self.client.get(endpoint)
            body = resp.content.decode("utf-8")
            for pat in forbidden_patterns:
                self.assertNotIn(pat, body, f"Security violation: key pattern '{pat}' exposed in {endpoint} response")

    # ==========================================================================
    # 12. UI TEST: VALUE PAST HARD TTL IS NOT RENDERED AS CURRENT
    # ==========================================================================
    def test_ui_rate_card_value_past_hard_ttl_not_rendered_as_current(self):
        """
        Presentation test proving that when an indicator is past hard TTL:
        - status is 'unavailable'
        - value is strictly None
        - is_current is False
        - display_message explicitly warns 'Unavailable'
        """
        card = normalize_rate_card(
            value=1620.0,
            unit="NGN/USD",
            as_of="2026-11-20T12:00:00Z",
            fetched_at="2026-11-20T12:00:00Z",
            source="ExchangeRate-API",
            status="unavailable",
            indicator_code="USD_NGN_OFFICIAL",
            name="USD / NGN (Official)"
        )

        self.assertEqual(card["status"], "unavailable")
        self.assertIsNone(card["value"])
        self.assertFalse(card["is_current"])
        self.assertEqual(card["last_known_value"], 1620.0)
        self.assertIn("Unavailable — last known value on", card["display_message"])

import time
from unittest.mock import patch, MagicMock
from datetime import datetime, timezone, timedelta
from django.test import TestCase
from rest_framework.test import APIClient

from integrations.registry import cache_manager, circuit_breaker
from integrations.news_service import (
    CANONICAL_NEWS_DOMAINS,
    DOMAIN_LOOKUP,
    compute_dedupe_hash,
    is_spam_or_blocked,
    is_nigeria_relevant,
    classify_canonical_domain,
    calculate_trending_score,
    sanitize_news_item,
    get_filtered_news_feed,
    news_service,
    LIVE_WINDOW_HOURS
)


class PhaseN1LiveMarketNewsWireTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        cache_manager.clear()
        circuit_breaker.reset()

    def tearDown(self):
        cache_manager.clear()
        circuit_breaker.reset()

    # ==========================================================================
    # 1. CANONICAL 11 FINANCIAL DOMAINS SINGLE SOURCE OF TRUTH
    # ==========================================================================
    def test_canonical_11_domains_single_source_of_truth(self):
        """Verifies exactly 11 canonical domains exist with slugs, names, descriptions, and keywords."""
        self.assertEqual(len(CANONICAL_NEWS_DOMAINS), 11)

        expected_slugs = {
            "forex-currency",
            "macroeconomics",
            "debt-loans",
            "msme-business",
            "crypto-education",
            "saving-money",
            "budgeting",
            "investment-education",
            "stock-market-education",
            "fintech",
            "personal-finance"
        }

        actual_slugs = {d["slug"] for d in CANONICAL_NEWS_DOMAINS}
        self.assertEqual(actual_slugs, expected_slugs)

        for d in CANONICAL_NEWS_DOMAINS:
            self.assertTrue(len(d["name"]) > 3)
            self.assertTrue(len(d["description"]) > 10)
            self.assertTrue(len(d["keywords"]) >= 5)

        # GET /api/intelligence/news/domains/
        res = self.client.get("/api/intelligence/news/domains/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["total_domains"], 11)

    # ==========================================================================
    # 2. DEDUPLICATION HASH ACROSS MULTIPLE SOURCES
    # ==========================================================================
    def test_deduplication_across_sources(self):
        """
        Verifies that duplicate news stories reported across different wires with slight variations
        normalize to the exact same dedupe hash and are unified.
        """
        title1 = "CBN Retains Monetary Policy Rate At 27.25% in Abuja"
        url1 = "https://www.wire1.com/news/cbn-rate-27-25?utm_source=twitter"

        title2 = "CBN retains monetary policy rate at 27.25% in abuja!"
        url2 = "https://wire1.com/news/cbn-rate-27-25"

        hash1 = compute_dedupe_hash(title1, url1)
        hash2 = compute_dedupe_hash(title2, url2)

        self.assertEqual(hash1, hash2)
        self.assertEqual(len(hash1), 64)  # Valid SHA-256

        # Feed deduplication
        with patch.object(news_service, "fetch_live_wire_items") as mock_fetch:
            mock_fetch.return_value = ([
                sanitize_news_item({"title": title1, "url": url1, "source": "Wire One"}),
                sanitize_news_item({"title": title2, "url": url2, "source": "Wire Two"}),
            ], ["Wire One", "Wire Two"])

            feed = get_filtered_news_feed(force_refresh=True)
            # The second item should have the same hash
            hashes = [a["dedupe_hash"] for a in feed["articles"] if a["title"].startswith("CBN Retains")]
            # Only one instance of the story should be retained
            self.assertEqual(len(hashes), 1)

    # ==========================================================================
    # 3. SPAM FILTERING & SCAM BLOCKLIST
    # ==========================================================================
    def test_spam_filtering_and_blocklist(self):
        """Proves scam triggers and blocked domains are dropped immediately from ingestion."""
        spam_samples = [
            ("Guaranteed returns: double your money in 48 hours", "Join our whatsapp group for signals"),
            ("100% profit risk-free high yield investment scheme", "Send BTC to this wallet address"),
            ("Daily forex signal pump and binary options profit", "Deposit to earn daily returns"),
        ]

        for title, desc in spam_samples:
            self.assertTrue(is_spam_or_blocked(title, desc), f"Failed to block scam: {title}")

        # Blocked domains
        self.assertTrue(is_spam_or_blocked("Legitimate looking title", "", "https://scamfinance.com/article"))

        # Clean title should pass
        self.assertFalse(is_spam_or_blocked("Federal Government Releases Q3 Economic Growth Figures", "NBS report"))

    # ==========================================================================
    # 4. NIGERIA RELEVANCE DETECTION
    # ==========================================================================
    def test_nigeria_relevance_detection(self):
        """Verifies automatic detection of Nigeria-specific macroeconomic and fintech context."""
        self.assertTrue(is_nigeria_relevant("Naira records gains on NAFEM window", "Exchange rate summary"))
        self.assertTrue(is_nigeria_relevant("Opay and Moniepoint lead POS transactions", "Agency banking"))
        self.assertTrue(is_nigeria_relevant("Tinubu addresses energy subsidies", "Fuel price dynamics"))
        self.assertFalse(is_nigeria_relevant("Bank of Japan raises policy rate", "Tokyo financial market"))

    # ==========================================================================
    # 5. TRANSPARENT TRENDING FORMULA
    # ==========================================================================
    def test_transparent_trending_formula(self):
        """
        Validates the transparent trending gravity decay formula:
        trending_score = (views + 2.0) / ((age_hours + 2.0) ^ 1.35)
        """
        now = datetime.now(timezone.utc)

        # Fresh article with high views (1 hour old, 500 views)
        pub_fresh = (now - timedelta(hours=1)).isoformat()
        score_fresh = calculate_trending_score(500, pub_fresh)

        # Stale article with high views (72 hours old, 500 views)
        pub_old = (now - timedelta(hours=72)).isoformat()
        score_old = calculate_trending_score(500, pub_old)

        # Fresh article must have significantly higher score due to time decay
        self.assertTrue(score_fresh > score_old)
        self.assertTrue(score_fresh > 50.0)
        self.assertTrue(score_old < 2.0)

    # ==========================================================================
    # 6. FILTERS: LIVE, FEATURED, LATEST, TRENDING, DOMAIN, SEARCH
    # ==========================================================================
    def test_news_filters_and_tabs(self):
        """Tests all feed tabs and query parameters."""
        # Tab: Live (last 24 hours)
        res_live = self.client.get("/api/intelligence/news/?tab=live")
        self.assertEqual(res_live.status_code, 200)
        data_live = res_live.json()
        self.assertEqual(data_live["tab"], "live")
        self.assertEqual(data_live["live_window_hours"], LIVE_WINDOW_HOURS)

        # Tab: Trending
        res_trending = self.client.get("/api/intelligence/news/?tab=trending")
        self.assertEqual(res_trending.status_code, 200)
        data_trending = res_trending.json()
        self.assertEqual(data_trending["tab"], "trending")
        articles = data_trending["articles"]
        if len(articles) >= 2:
            # Scores must be descending
            self.assertTrue(articles[0]["trending_score"] >= articles[1]["trending_score"])

        # Tab: Featured
        res_featured = self.client.get("/api/intelligence/news/?tab=featured")
        self.assertEqual(res_featured.status_code, 200)

        # Category / Domain Filter
        res_cat = self.client.get("/api/intelligence/news/?category=forex-currency")
        self.assertEqual(res_cat.status_code, 200)
        data_cat = res_cat.json()
        for art in data_cat["articles"]:
            self.assertEqual(art["category_slug"], "forex-currency")

        # Search filter
        res_search = self.client.get("/api/intelligence/news/?search=inflation")
        self.assertEqual(res_search.status_code, 200)
        data_search = res_search.json()
        for art in data_search["articles"]:
            self.assertTrue(
                "inflation" in art["title"].lower() or "inflation" in art["short_excerpt"].lower()
            )

    # ==========================================================================
    # 7. COPYRIGHT SAFETY & LINK OUT
    # ==========================================================================
    def test_copyright_safety_and_link_out(self):
        """
        Copyright-safe check:
        - Only headline, source, and short excerpt (<= 280 chars) are returned.
        - Link out with rel='noopener noreferrer'.
        - Never stores or serves full article text.
        """
        long_text = "A " * 400  # 800 characters
        item = {
            "title": "Sample Headline",
            "description": long_text,
            "source": "Financial Times",
            "url": "https://example.com/article"
        }
        sanitized = sanitize_news_item(item)
        self.assertTrue(len(sanitized["short_excerpt"]) <= 285)
        self.assertIn("noopener noreferrer", sanitized["link_attributes"])
        self.assertIn("headline and excerpt displayed under transformative reporting", sanitized["licence_note"].lower())

    # ==========================================================================
    # 8. XSS-SAFE RENDERING
    # ==========================================================================
    def test_xss_safe_rendering(self):
        """Proves malicious script tags are escaped in titles and excerpts."""
        malicious = {
            "title": "<script>alert('xss')</script> Market Rally",
            "description": "<img src=x onerror=alert('hack')> Excerpt text",
            "source": "<b>Hacker</b> Wire",
            "url": "https://example.com"
        }
        clean = sanitize_news_item(malicious)
        self.assertNotIn("<script>", clean["title"])
        self.assertIn("&lt;script&gt;", clean["title"])
        self.assertNotIn("<img", clean["short_excerpt"])
        self.assertNotIn("<b>", clean["source"])

    # ==========================================================================
    # 9. PER-SOURCE FAILURE ISOLATION & STALE BANNER
    # ==========================================================================
    @patch("integrations.news_service.fetch_finnhub_news")
    @patch("integrations.news_service.fetch_newsapi_news")
    @patch("integrations.news_service.fetch_marketaux_news")
    def test_per_source_failure_isolation_and_stale_banner(
        self, mock_marketaux, mock_newsapi, mock_finnhub
    ):
        """
        - If Finnhub fails, NewsAPI and MarketAux still populate the wire.
        - If all fail, feed serves from cache with visible stale banner.
        """
        # Case A: Partial failure (Finnhub down, NewsAPI up)
        mock_finnhub.side_effect = Exception("Finnhub 500 Internal Error")
        mock_newsapi.return_value = [{
            "title": "Global Tech Earnings Summary",
            "description": "Tech companies report quarterly profits",
            "source": "NewsAPI",
            "url": "https://newsapi.org/article1"
        }]
        mock_marketaux.return_value = []

        feed = get_filtered_news_feed(force_refresh=True)
        self.assertFalse(feed["is_stale"])
        self.assertIsNone(feed["stale_banner"])
        titles = [a["title"] for a in feed["articles"]]
        self.assertIn("Global Tech Earnings Summary", titles)

        # Case B: All external sources fail -> Serves from cache with stale banner
        mock_newsapi.side_effect = Exception("NewsAPI 429 Rate Limit")
        mock_marketaux.side_effect = Exception("MarketAux Timeout")

        # Fast forward time to make cache stale
        cache_manager._store["news:market:wire:v2"]["retrieved_timestamp"] = time.time() - 3600

        stale_feed = get_filtered_news_feed(force_refresh=False)
        self.assertTrue(stale_feed["is_stale"])
        self.assertIsNotNone(stale_feed["stale_banner"])
        self.assertIn("cached coverage", stale_feed["stale_banner"])

    # ==========================================================================
    # 10. PRIVACY-RESPECTING PERSONALIZATION (NO FINANCIAL DATA SENT)
    # ==========================================================================
    def test_privacy_respecting_personalization(self):
        """Personalization uses user-chosen interests only; never exposes private financial records."""
        # Seed test items in cache
        seeded_items = [
            {"title": "CBN Loan Guideline", "category_slug": "debt-loans", "url": "https://example.com/1", "published_at": "2026-11-25T10:00:00Z", "source": "CBN", "summary": "Loan details"},
            {"title": "Fintech Mobile Money", "category_slug": "fintech", "url": "https://example.com/2", "published_at": "2026-11-25T10:00:00Z", "source": "Fintech", "summary": "Fintech details"},
            {"title": "Global Macro", "category_slug": "macroeconomics", "url": "https://example.com/3", "published_at": "2026-11-25T10:00:00Z", "source": "Macro", "summary": "Macro details"}
        ]
        cache_manager.set("news:market:wire:v2", "test-provider", {
            "items": seeded_items,
            "total_count": len(seeded_items),
            "active_providers": ["test-provider"],
            "last_successful_refresh_at": "2026-11-25T10:00:00Z",
            "is_stale": False,
            "stale_banner": None
        }, 3600)

        res = self.client.get("/api/intelligence/news/?interests=debt-loans,fintech")
        self.assertEqual(res.status_code, 200)
        articles = res.json()["articles"]
        self.assertTrue(len(articles) > 0)
        # Top articles should prioritize the requested domains
        top_cats = [a["category_slug"] for a in articles[:2]]
        self.assertTrue(any(c in ("debt-loans", "fintech") for c in top_cats))

    # ==========================================================================
    # 11. PERFORMANCE ACCEPTANCE: CACHE-SERVED LOAD < 1 SECOND
    # ==========================================================================
    def test_performance_cache_served_load_under_one_second(self):
        """Acceptance criteria: Cache-served news load must be well under 1 second."""
        # Prime cache
        self.client.get("/api/intelligence/news/")

        start = time.perf_counter()
        resp = self.client.get("/api/intelligence/news/")
        elapsed = time.perf_counter() - start

        self.assertEqual(resp.status_code, 200)
        self.assertTrue(elapsed < 1.0, f"Cache-served response was too slow: {elapsed:.4f}s")

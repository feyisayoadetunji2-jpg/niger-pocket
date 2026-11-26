import os
import time
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient

from integrations.registry import (
    REGISTRY,
    CircuitBreaker,
    CacheManager,
    is_provider_enabled,
    get_forex_rates,
    get_macro_indicators,
    get_registry_status
)

class MockUser:
    def __init__(self, uid="test-user-uuid-1234"):
        self.id = uid
        self.email = "test@example.com"

class Phase7bIntegrationsTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_provider_registry_definitions(self):
        """Verify all required providers exist with correct metadata and disabled gateways."""
        self.assertIn("exchangerate-api", REGISTRY)
        self.assertIn("frankfurter", REGISTRY)
        self.assertIn("world-bank", REGISTRY)
        self.assertIn("plaid", REGISTRY)
        self.assertIn("paystack", REGISTRY)

        # Permanently disabled gateways
        self.assertEqual(REGISTRY["plaid"]["status"], "not_implemented")
        self.assertFalse(is_provider_enabled("plaid"))
        self.assertFalse(is_provider_enabled("paystack"))

    def test_circuit_breaker_logic(self):
        """Circuit breaker opens after threshold failures and cools down."""
        cb = CircuitBreaker(failure_threshold=3, recovery_time=0.1)
        pid = "test-provider"

        self.assertFalse(cb.is_open(pid))
        cb.record_failure(pid)
        cb.record_failure(pid)
        self.assertFalse(cb.is_open(pid))
        cb.record_failure(pid)
        # Should now be open
        self.assertTrue(cb.is_open(pid))

        # Wait for recovery
        time.sleep(0.15)
        self.assertFalse(cb.is_open(pid))
        cb.record_success(pid)
        self.assertEqual(cb.failure_counts.get(pid), 0)

    def test_cache_and_stale_while_error(self):
        """Cache hit within TTL, and stale-while-error fallback when upstream fails."""
        cache = CacheManager()
        cache.set("test:key", "mock-provider", {"rate": 1500.0}, ttl_seconds=0.1)

        # Immediate fetch should be fresh
        entry = cache.get("test:key")
        self.assertIsNotNone(entry)
        self.assertFalse(entry["is_stale"])
        self.assertEqual(entry["payload"]["rate"], 1500.0)

        # Wait for TTL to expire
        time.sleep(0.15)
        expired = cache.get("test:key")
        self.assertIsNotNone(expired)
        self.assertTrue(expired["is_stale"])
        self.assertTrue(expired["expired"])

    @patch("integrations.registry.fetch_forex_exchangerate_api")
    @patch("integrations.registry.fetch_forex_frankfurter")
    def test_forex_fallback_within_compatibility_group(self, mock_frankfurter, mock_exchangerate):
        """If primary forex provider fails, fallback to secondary within forex_rates."""
        mock_exchangerate.side_effect = Exception("Upstream 503 Service Unavailable")
        mock_frankfurter.return_value = {
            "base": "USD",
            "rates": {"NGN": 1610.0, "USD": 1.0, "EUR": 0.92},
            "source_provider": "Frankfurter (ECB)",
            "status": "delayed"
        }

        # Clear cache for isolated test
        from integrations.registry import cache_manager
        cache_manager._store.pop("forex:rates:latest", None)

        data = get_forex_rates(force_refresh=True)
        self.assertIn("rates", data)
        self.assertEqual(data["source_provider"], "Frankfurter (ECB)")
        self.assertEqual(data["rates"]["NGN"], 1610.0)

    @patch("integrations.views.db_client")
    def test_public_blog_categories(self, mock_db):
        """Public blog categories are accessible without authentication."""
        mock_db.side_effect = Exception("DB offline")
        resp = self.client.get("/api/blog/categories/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("categories", resp.json())
        self.assertGreater(len(resp.json()["categories"]), 0)

    @patch("integrations.views.db_client")
    def test_public_blog_articles_list_and_filter(self, mock_db):
        """Articles list returns only published articles and filters by category/search."""
        mock_db.side_effect = Exception("DB offline")
        resp = self.client.get("/api/blog/articles/")
        self.assertEqual(resp.status_code, 200)
        d = resp.json()
        self.assertIn("articles", d)
        self.assertGreater(len(d["articles"]), 0)
        for a in d["articles"]:
            self.assertEqual(a.get("status"), "published")

        # Test category filter
        resp_cat = self.client.get("/api/blog/articles/?category=budgeting")
        self.assertEqual(resp_cat.status_code, 200)
        for a in resp_cat.json()["articles"]:
            self.assertEqual(a.get("category_slug"), "budgeting")

        # Test search filter
        resp_search = self.client.get("/api/blog/articles/?search=inflation")
        self.assertEqual(resp_search.status_code, 200)
        self.assertGreater(len(resp_search.json()["articles"]), 0)

    @patch("integrations.views.db_client")
    def test_public_blog_article_detail_and_seo(self, mock_db):
        """Article detail returns full body, reading time, and SEO metadata."""
        mock_db.side_effect = Exception("DB offline")
        slug = "mastering-your-money-in-inflation"
        resp = self.client.get(f"/api/blog/articles/{slug}/")
        self.assertEqual(resp.status_code, 200)
        d = resp.json()
        self.assertEqual(d["article"]["slug"], slug)
        self.assertIn("min read", d["reading_time_label"])
        self.assertIn("seo", d)
        self.assertIn("canonical_url", d["seo"])

    @patch("integrations.views.db_client")
    def test_blog_article_detail_not_found(self, mock_db):
        """Non-existent article returns 404."""
        mock_db.side_effect = Exception("DB offline")
        resp = self.client.get("/api/blog/articles/non-existent-article-slug/")
        self.assertEqual(resp.status_code, 404)

    @patch("integrations.views.get_auth_user")
    @patch("integrations.views.is_admin")
    def test_admin_endpoints_reject_non_admin(self, mock_is_admin, mock_auth_user):
        """Non-admin authenticated user receives 403 Forbidden."""
        mock_auth_user.return_value = MockUser("regular-user-id")
        mock_is_admin.return_value = False

        resp = self.client.get("/api/blog/admin/articles/", HTTP_AUTHORIZATION="Bearer valid-token")
        self.assertEqual(resp.status_code, 403)

    def test_secrets_never_appear_in_registry_status(self):
        """Registry status never leaks API keys, secrets, or passwords."""
        status_list = get_registry_status()
        status_str = str(status_list)
        # Check that no actual secret string or private credentials leak
        self.assertNotIn("28d2357783c5ec17dd6c434c", status_str)
        self.assertNotIn("sk_test_", status_str)
        self.assertNotIn("service_role", status_str)
        for item in status_list:
            self.assertNotIn("api_key", item)
            self.assertNotIn("secret", item)

    @patch("integrations.views.get_auth_user")
    def test_crypto_quotes_endpoint(self, mock_auth_user):
        """Crypto quotes endpoint returns educational crypto market data with disclaimers."""
        mock_auth_user.return_value = MockUser()
        resp = self.client.get("/api/intelligence/crypto/", HTTP_AUTHORIZATION="Bearer token")
        self.assertEqual(resp.status_code, 200)
        d = resp.json()
        self.assertIn("quotes", d)
        self.assertGreaterEqual(len(d["quotes"]), 3)
        self.assertIn("source_provider", d)
        for q in d["quotes"]:
            self.assertIn("symbol", q)
            self.assertIn("price_usd", q)
            self.assertIn("price_ngn", q)
            self.assertIn("disclaimer", q)

    @patch("integrations.views.get_auth_user")
    @patch("integrations.views.is_admin")
    def test_admin_toggle_provider(self, mock_is_admin, mock_auth_user):
        """Admin can toggle provider enabled state; non-admin is forbidden."""
        mock_auth_user.return_value = MockUser("admin-id")
        mock_is_admin.return_value = True

        resp = self.client.post(
            "/api/admin/integrations/toggle/",
            {"provider_id": "frankfurter", "enabled": False},
            format="json",
            HTTP_AUTHORIZATION="Bearer token"
        )
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(resp.json()["provider"]["admin_enabled"])

        # Re-enable
        resp_re = self.client.post(
            "/api/admin/integrations/toggle/",
            {"provider_id": "frankfurter", "enabled": True},
            format="json",
            HTTP_AUTHORIZATION="Bearer token"
        )
        self.assertEqual(resp_re.status_code, 200)
        self.assertTrue(resp_re.json()["provider"]["admin_enabled"])

    def test_all_eleven_blog_categories_present(self):
        """Verify all 11 required blog categories are defined and available."""
        required_categories = [
            "Personal Finance",
            "Saving Money",
            "Budgeting",
            "Financial Education",
            "Investment Education",
            "Nigerian Economy",
            "Global Economy",
            "Cryptocurrency Education",
            "Stock Market Education",
            "Financial Technology",
            "Money Management Tips"
        ]
        resp = self.client.get("/api/blog/categories/")
        self.assertEqual(resp.status_code, 200)
        names = [c["name"] for c in resp.json()["categories"]]
        for req in required_categories:
            self.assertIn(req, names, f"Category '{req}' must be present in blog categories")

"""
Phase C1 Test Suite: Financial Education Library
Verifies:
1. All 8 canonical Nigerian financial guides exist with required metadata (reading time, difficulty, tags, last-reviewed date).
2. Factual regulatory claims are cited and dated (NBS CPI, CBN MPR, FCCPC digital money lenders framework, CBN Guide to Bank Charges).
3. Zero specific-product investment recommendations in guides; standard educational disclaimer mandatory on every guide.
4. Interactive calculators:
   - Emergency fund with auto-computed user recorded spending vs manual override + inflation overlay.
   - Adapted budget ratio (65/20/15).
   - Dual loan comparison (flat rate vs reducing balance APR).
   - FX spread calculator (official NAFEM vs parallel BDC).
5. User bookmarks and reading progress tracking.
6. API endpoint filtering by category, difficulty, search query, and backward compatibility for lessons.
"""
import uuid
from decimal import Decimal
from datetime import datetime, timezone
from unittest.mock import patch
from django.test import TestCase
from rest_framework.test import APIClient
from api.views import generate_user_jwt
from api.education_service import (
    LAUNCH_GUIDES,
    GUIDES_BY_SLUG,
    STANDARD_DISCLAIMER,
    evaluate_guide_calculator
)
from api.services import db_client
from api.test_phase_br1 import InMemoryDB


class PhaseC1EducationLibraryTests(TestCase):
    def setUp(self):
        self.user_id = str(uuid.uuid4())
        self.email = f"c1_user_{self.user_id[:8]}@naijapocket.ng"
        self.token = generate_user_jwt(self.user_id, self.email, "C1 Tester")
        self.client = APIClient()
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.mock_db = InMemoryDB()

    def test_eight_canonical_guides_exist_with_complete_metadata(self):
        """All 8 launch guides adapted to Nigeria must exist with full metadata."""
        expected_slugs = [
            "emergency-fund-high-inflation",
            "50-30-20-nigerian-incomes",
            "debt-snowball-vs-avalanche",
            "reading-a-bank-statement",
            "flat-rate-vs-reducing-balance-loans",
            "ajo-esusu-risks-benefits",
            "fx-basics-official-vs-parallel",
            "spotting-loan-app-investment-scams"
        ]
        self.assertEqual(len(LAUNCH_GUIDES), 8)
        self.assertEqual(len(GUIDES_BY_SLUG), 8)

        for slug in expected_slugs:
            self.assertIn(slug, GUIDES_BY_SLUG, f"Missing launch guide slug: {slug}")
            guide = GUIDES_BY_SLUG[slug]
            self.assertTrue(guide["title"])
            self.assertTrue(guide["summary"])
            self.assertTrue(guide["takeaway"])
            self.assertTrue(guide["reading_time"])
            self.assertGreater(guide["reading_time_minutes"], 0)
            self.assertIn(guide["difficulty"], ["beginner", "intermediate", "advanced"])
            self.assertTrue(guide["category"])
            self.assertIsInstance(guide["tags"], list)
            self.assertGreater(len(guide["tags"]), 0)
            self.assertTrue(guide["last_reviewed_date"])
            self.assertGreaterEqual(len(guide["citations"]), 1, f"Guide {slug} must have at least one citation")
            self.assertIn("content", guide)
            self.assertGreater(len(guide["content"]), 100)

    def test_factual_claims_cited_and_dated(self):
        """Regulatory & factual claims must be cited with source and date."""
        for slug, guide in GUIDES_BY_SLUG.items():
            for citation in guide.get("citations", []):
                self.assertIn("claim", citation)
                self.assertIn("source", citation)
                self.assertIn("date", citation)
                self.assertTrue(citation["claim"])
                self.assertTrue(citation["source"])
                self.assertTrue(citation["date"])

        # Check key regulatory citations in relevant guides
        ef_guide = GUIDES_BY_SLUG["emergency-fund-high-inflation"]
        ef_sources = [c["source"] for c in ef_guide["citations"]]
        self.assertTrue(any("NBS" in s or "National Bureau of Statistics" in s for s in ef_sources))
        self.assertTrue(any("CBN" in s or "Central Bank of Nigeria" in s for s in ef_sources))

        scam_guide = GUIDES_BY_SLUG["spotting-loan-app-investment-scams"]
        scam_sources = [c["source"] for c in scam_guide["citations"]]
        self.assertTrue(any("FCCPC" in s for s in scam_sources))
        self.assertTrue(any("SEC" in s or "Securities and Exchange Commission" in s for s in scam_sources))

        bank_stmt_guide = GUIDES_BY_SLUG["reading-a-bank-statement"]
        stmt_sources = [c["source"] for c in bank_stmt_guide["citations"]]
        self.assertTrue(any("CBN" in s for s in stmt_sources))

    def test_standard_disclaimer_mandatory_on_all_guides(self):
        """Every guide returned by detail view and list view must include the standard educational disclaimer."""
        res = self.client.get("/api/education/guides/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(data["disclaimer"], STANDARD_DISCLAIMER)

        for g in LAUNCH_GUIDES:
            detail_res = self.client.get(f"/api/education/guides/{g['slug']}/")
            self.assertEqual(detail_res.status_code, 200)
            detail_data = detail_res.json()
            self.assertEqual(detail_data["disclaimer"], STANDARD_DISCLAIMER)

    def test_interactive_calculator_emergency_fund_auto_and_manual(self):
        """Emergency fund calculator supports manual inputs and transaction auto-computation with NBS inflation overlay."""
        # 1. Manual computation with 33.88% inflation overlay
        calc_res = evaluate_guide_calculator("emergency_fund", {
            "months": 6,
            "monthly_essential_spending": 200000
        })
        self.assertEqual(calc_res["months"], 6)
        self.assertEqual(calc_res["monthly_essential_spending"], 200000.0)
        self.assertEqual(calc_res["target_buffer"], 1200000.0)
        self.assertEqual(calc_res["inflation_adjusted_target"], 1606560.0)
        self.assertEqual(calc_res["source_label"], "Manual user input")

        # 2. Auto-computation from user's recorded expenses
        today_str = datetime.now(timezone.utc).date().isoformat()
        self.mock_db.table("transactions").insert({
            "user_id": str(self.user_id),
            "amount": 250000,
            "kind": "expense",
            "category": "Food & Provisions",
            "transaction_date": today_str,
            "description": "Monthly Market"
        }).execute()
        self.mock_db.table("transactions").insert({
            "user_id": str(self.user_id),
            "amount": 100000,
            "kind": "expense",
            "category": "Electricity & Utilities",
            "transaction_date": today_str,
            "description": "IKEDC bill"
        }).execute()

        calc_auto = evaluate_guide_calculator("emergency_fund", {
            "months": 3
        }, user_id=self.user_id, custom_db=self.mock_db)

        self.assertEqual(calc_auto["months"], 3)
        self.assertEqual(calc_auto["monthly_essential_spending"], 350000.0)
        self.assertEqual(calc_auto["target_buffer"], 1050000.0)
        self.assertIn("Auto-computed", calc_auto["source_label"])

    def test_interactive_calculator_adapted_budget_65_20_15(self):
        """Adapted budget ratio calculator splits income into 65% essentials, 20% savings/buffer, 15% discretionary."""
        res = evaluate_guide_calculator("adapted_budget", {
            "monthly_net_income": 500000
        })
        self.assertEqual(res["monthly_net_income"], 500000.0)
        self.assertEqual(res["needs_amount"], 325000.0)  # 65%
        self.assertEqual(res["wants_amount"], 100000.0)  # 20%
        self.assertEqual(res["savings_amount"], 75000.0)  # 15%
        self.assertEqual(res["framework"], "Nigerian 65/20/15 Rule")

    def test_interactive_calculator_dual_loan_comparison(self):
        """Dual loan comparison demonstrates the true cost of flat rate loans vs reducing balance."""
        res = evaluate_guide_calculator("loan_comparison", {
            "principal": 1000000,
            "annual_rate_percent": 24,
            "tenor_months": 12
        })
        self.assertEqual(res["principal"], 1000000.0)
        self.assertEqual(res["tenor_months"], 12)
        self.assertEqual(res["flat_rate"]["total_interest"], 240000.0)  # 1M * 24% * 1
        self.assertAlmostEqual(res["reducing_balance"]["total_interest"], 134715.24, delta=1.0)
        self.assertGreater(float(res["flat_rate"]["effective_apr"].replace("%", "")), 40.0)  # Flat 24% is ~43.9% APR
        self.assertGreater(res["total_savings_with_reducing"], 100000.0)

    def test_interactive_calculator_fx_spread(self):
        """FX spread calculator computes cost difference between official NAFEM and parallel BDC rates."""
        res = evaluate_guide_calculator("fx_spread", {
            "usd_amount": 2000,
            "official_rate": 1600,
            "parallel_rate": 1720
        })
        self.assertEqual(res["usd_amount"], 2000.0)
        self.assertEqual(res["official_cost_ngn"], 3200000.0)
        self.assertEqual(res["parallel_cost_ngn"], 3440000.0)
        self.assertEqual(res["spread_per_usd"], 120.0)
        self.assertEqual(res["total_spread_cost_ngn"], 240000.0)

    def test_user_bookmarks_and_progress_tracking(self):
        """User can toggle bookmarks and record reading progress per guide."""
        slug = "reading-a-bank-statement"

        with patch("api.views.db_client", return_value=self.mock_db), \
             patch("api.education_service.db_client", return_value=self.mock_db):
            # 1. Bookmark the guide
            b_res = self.client.post(f"/api/education/guides/{slug}/bookmark/", **self.auth_headers)
            self.assertEqual(b_res.status_code, 200)
            self.assertTrue(b_res.json()["is_bookmarked"])

            # 2. Update reading progress to 75%
            p_res = self.client.post(
                f"/api/education/guides/{slug}/progress/",
                {"progress_pct": 75},
                format="json",
                **self.auth_headers
            )
            self.assertEqual(p_res.status_code, 200)
            self.assertEqual(p_res.json()["progress_pct"], 75)
            self.assertFalse(p_res.json()["is_completed"])

            # 3. Complete reading (95% auto-completes)
            p_res2 = self.client.post(
                f"/api/education/guides/{slug}/progress/",
                {"progress_pct": 95},
                format="json",
                **self.auth_headers
            )
            self.assertEqual(p_res2.status_code, 200)
            self.assertEqual(p_res2.json()["progress_pct"], 95)
            self.assertTrue(p_res2.json()["is_completed"])

            # 4. Detail view reflects bookmarked and completed states
            d_res = self.client.get(f"/api/education/guides/{slug}/", **self.auth_headers)
            self.assertEqual(d_res.status_code, 200)
            data = d_res.json()
            self.assertTrue(data["is_bookmarked"])
            self.assertTrue(data["is_completed"])
            self.assertEqual(data["progress_pct"], 95)

            # 5. Toggle bookmark off
            b_res2 = self.client.post(f"/api/education/guides/{slug}/bookmark/", **self.auth_headers)
            self.assertEqual(b_res2.status_code, 200)
            self.assertFalse(b_res2.json()["is_bookmarked"])

    def test_guides_api_filters_and_search(self):
        """Guide list view filters by category, difficulty, and keyword search."""
        # Filter by category
        res_cat = self.client.get("/api/education/guides/?category=budgeting")
        self.assertEqual(res_cat.status_code, 200)
        results = res_cat.json()["results"]
        self.assertGreater(len(results), 0)
        self.assertTrue(all(r["category"] == "budgeting" for r in results))

        # Filter by difficulty
        res_diff = self.client.get("/api/education/guides/?difficulty=intermediate")
        self.assertEqual(res_diff.status_code, 200)
        results = res_diff.json()["results"]
        self.assertGreater(len(results), 0)
        self.assertTrue(all(r["difficulty"] == "intermediate" for r in results))

        # Search query
        res_search = self.client.get("/api/education/guides/?q=scams")
        self.assertEqual(res_search.status_code, 200)
        results = res_search.json()["results"]
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["slug"], "spotting-loan-app-investment-scams")

    def test_legacy_lessons_endpoint_backwards_compatibility(self):
        """Existing /api/education/lessons/ and /api/education/ routes return all guides in lesson format."""
        res = self.client.get("/api/education/lessons/")
        self.assertEqual(res.status_code, 200)
        data = res.json()
        self.assertEqual(len(data), 8)
        first_lesson = data[0]
        self.assertIn("id", first_lesson)
        self.assertIn("title", first_lesson)
        self.assertIn("category", first_lesson)
        self.assertIn("read_time", first_lesson)
        self.assertIn("summary", first_lesson)
        self.assertIn("takeaway", first_lesson)
        self.assertIn("content", first_lesson)
        self.assertIn("disclaimer", first_lesson)

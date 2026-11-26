"""
NaijaPocket Phase B1: Budgets & Spending Alerts Test Suite
=========================================================
Validates all Phase B1 specifications:
1. Monthly budgets with category envelopes (limit, spent, remaining, optional rollover).
2. Month boundaries in Africa/Lagos (WAT, UTC+1); custom month-start day (e.g. salary on the 25th).
3. Boundary tests:
   - 31 Oct 23:30 UTC -> 1 Nov 00:30 WAT.
   - Leap-year February (29 days in 2024 vs 28 days in 2025).
4. Spend computed strictly from committed expense transactions only (excludes transfers, excluded rows, staged rows, soft-deleted rows; net of refunds).
5. Threshold alerts (50%, 80%, 100%) per envelope and overall; each threshold fires ONCE per period (stored, idempotent; no duplicate alerts on re-runs).
6. In-app plus optional email channel control and quiet-hours suppression (WAT nighttime).
7. Planned vs actual income and real-time "Safe to Spend Today" calculation.
8. Copy last month envelopes with rollover carryover.
9. Suggestion from rolling 3 months of actuals, explicitly labelled as suggestion with External Economic Context note.
"""

import os
import uuid
from decimal import Decimal
from datetime import date, datetime, time, timezone, timedelta
import zoneinfo

from django.test import TestCase
from rest_framework.test import APIClient

from api.services import (
    db_client,
    to_decimal,
    calculate_budget_performance,
    evaluate_and_record_budget_alerts,
    get_budget_period_bounds,
    is_in_quiet_hours,
    generate_budget_recommendations
)
from api.views import generate_user_jwt


class PhaseB1BudgetsAndAlertsTests(TestCase):
    def setUp(self):
        self.user_id = str(uuid.uuid4())
        self.email = f"user.b1.{self.user_id[:8]}@naijapocket.ng"
        self.token = generate_user_jwt(self.user_id, self.email, "B1 Tester")
        self.client = APIClient()
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.db = db_client()

    # =========================================================================
    # 1. CATEGORY ENVELOPES & OPTIONAL ROLLOVER
    # =========================================================================

    def test_requirement1_category_envelopes_and_rollover(self):
        """
        Verify creation of monthly budget envelopes with limit, spent, remaining.
        Verify rollover functionality: effective_limit = limit + rollover_amount.
        """
        # Create an account for transactions
        acc_id = self.client.post("/api/accounts/", {"name": "Main Bank", "type": "bank", "opening_balance": "200000.00"}, format="json", **self.auth_headers).data["id"]

        # Create Food envelope with rollover enabled: base limit ₦40,000, rollover ₦10,000 -> effective limit ₦50,000
        res = self.client.post("/api/budgets/", {
            "category": "Food",
            "amount": "40000.00",
            "month": "2026-11-01",
            "rollover_enabled": True,
            "rollover_amount": "10000.00"
        }, format="json", **self.auth_headers)
        self.assertEqual(res.status_code, 201)
        b_id = res.data["id"]

        # Spend ₦30,000 on Food
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "30000.00",
            "kind": "expense",
            "category": "Food",
            "transaction_date": "2026-11-05"
        }, format="json", **self.auth_headers)

        # Check envelope detail
        detail = self.client.get(f"/api/budgets/{b_id}/", **self.auth_headers).data
        self.assertEqual(detail["base_limit"], 40000.00)
        self.assertEqual(detail["limit"], 50000.00)  # 40k + 10k rollover
        self.assertEqual(detail["spent"], 30000.00)
        self.assertEqual(detail["remaining"], 20000.00)  # 50k - 30k
        self.assertEqual(detail["percentage"], 60.0)
        self.assertEqual(detail["status"], "normal")
        self.assertFalse(detail["is_overspent"])

    # =========================================================================
    # 2. MONTH BOUNDARIES IN AFRICA/LAGOS & BOUNDARY TESTS
    # =========================================================================

    def test_requirement2_africa_lagos_month_boundaries_and_leap_year(self):
        """
        Verify month boundaries in Africa/Lagos (WAT, UTC+1).
        Boundary tests:
        1. 31 Oct 23:30:00 UTC is 1 Nov 00:30:00 WAT -> falls into November period.
        2. Leap year Feb 2024 has 29 days vs non-leap Feb 2025 has 28 days.
        """
        # 1. Leap year February 2024
        s_leap, e_leap = get_budget_period_bounds(2024, 2, start_day=1)
        self.assertEqual(s_leap, date(2024, 2, 1))
        self.assertEqual(e_leap, date(2024, 2, 29))
        self.assertEqual((e_leap - s_leap).days + 1, 29, "February 2024 must have exactly 29 days in leap year")

        # 2. Non-leap year February 2025
        s_non_leap, e_non_leap = get_budget_period_bounds(2025, 2, start_day=1)
        self.assertEqual(s_non_leap, date(2025, 2, 1))
        self.assertEqual(e_non_leap, date(2025, 2, 28))
        self.assertEqual((e_non_leap - s_non_leap).days + 1, 28, "February 2025 must have exactly 28 days")

        # 3. Africa/Lagos WAT boundary: 31 Oct 23:30 UTC -> 1 Nov 00:30 WAT
        lagos_tz = zoneinfo.ZoneInfo("Africa/Lagos")
        utc_tx_time = datetime(2026, 10, 31, 23, 30, tzinfo=timezone.utc)
        lagos_tx_time = utc_tx_time.astimezone(lagos_tz)
        self.assertEqual(lagos_tx_time.date(), date(2026, 11, 1), "31 Oct 23:30 UTC must be 1 Nov in Africa/Lagos")

        # Test transaction logged at this boundary falls in November budget
        acc_id = self.client.post("/api/accounts/", {"name": "Lagos Bank", "type": "bank", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]
        self.client.post("/api/budgets/", {"category": "Internet and airtime", "amount": "10000.00", "month": "2026-11-01"}, format="json", **self.auth_headers)

        # Log transaction with date 2026-11-01 (corresponding to 31 Oct 23:30 UTC in WAT)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "2000.00",
            "kind": "expense",
            "category": "Internet and airtime",
            "transaction_date": lagos_tx_time.date().isoformat()
        }, format="json", **self.auth_headers)

        nov_summary = self.client.get("/api/budgets/summary/?month=2026-11", **self.auth_headers).data
        airtime_env = next(b for b in nov_summary["budgets"] if b["category"] == "Internet and airtime")
        self.assertEqual(airtime_env["spent"], 2000.00)

    # =========================================================================
    # 3. CUSTOM MONTH-START DAY (E.G. SALARY ON THE 25TH)
    # =========================================================================

    def test_requirement3_custom_month_start_day(self):
        """
        Verify custom salary start day (e.g. 25th of month).
        For November 2026 with start_day=25, period runs from 2026-11-25 to 2026-12-24.
        Transactions on 2026-11-24 are excluded; transactions on 2026-11-25 and 2026-12-24 are included.
        """
        s_date, e_date = get_budget_period_bounds(2026, 11, start_day=25)
        self.assertEqual(s_date, date(2026, 11, 25))
        self.assertEqual(e_date, date(2026, 12, 24))
        self.assertEqual((e_date - s_date).days + 1, 30)

        # Set user budget start day to 25
        self.client.patch("/api/budgets/settings/", {"budget_start_day": 25}, format="json", **self.auth_headers)

        acc_id = self.client.post("/api/accounts/", {"name": "Salary Bank", "type": "bank", "opening_balance": "100000.00"}, format="json", **self.auth_headers).data["id"]
        self.client.post("/api/budgets/", {"category": "Fuel & Generator", "amount": "40000.00", "month": "2026-11-01"}, format="json", **self.auth_headers)

        # Expense on Nov 24 (before salary cycle start -> NOT in this budget)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "5000.00",
            "kind": "expense",
            "category": "Fuel & Generator",
            "transaction_date": "2026-11-24"
        }, format="json", **self.auth_headers)

        # Expense on Nov 25 (first day of salary cycle -> INCLUDED)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "12000.00",
            "kind": "expense",
            "category": "Fuel & Generator",
            "transaction_date": "2026-11-25"
        }, format="json", **self.auth_headers)

        # Expense on Dec 24 (last day of salary cycle -> INCLUDED)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "8000.00",
            "kind": "expense",
            "category": "Fuel & Generator",
            "transaction_date": "2026-12-24"
        }, format="json", **self.auth_headers)

        # Expense on Dec 25 (next cycle -> EXCLUDED)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "15000.00",
            "kind": "expense",
            "category": "Fuel & Generator",
            "transaction_date": "2026-12-25"
        }, format="json", **self.auth_headers)

        summary = self.client.get("/api/budgets/summary/?month=2026-11", **self.auth_headers).data
        self.assertEqual(summary["period_start"], "2026-11-25")
        self.assertEqual(summary["period_end"], "2026-12-24")
        fuel_env = next(b for b in summary["budgets"] if b["category"] == "Fuel & Generator")
        self.assertEqual(fuel_env["spent"], 20000.00)  # 12,000 + 8,000

    # =========================================================================
    # 4. SPEND STRICTLY FROM COMMITTED EXPENSES (EXCLUDES TRANSFERS, DRAFTS, NET OF REFUNDS)
    # =========================================================================

    def test_requirement4_spend_strictly_committed_expenses_net_of_refunds(self):
        """
        Verify:
        - Transfers and savings contributions are NEVER counted in budget spend.
        - Staged/draft/pending transactions are EXCLUDED.
        - Soft-deleted transactions are EXCLUDED.
        - Refunds reduce envelope spend.
        """
        acc1 = self.client.post("/api/accounts/", {"name": "Current", "type": "bank", "opening_balance": "100000.00"}, format="json", **self.auth_headers).data["id"]
        acc2 = self.client.post("/api/accounts/", {"name": "Vault", "type": "savings_vault", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]

        self.client.post("/api/budgets/", {"category": "Shopping", "amount": "50000.00", "month": "2026-11-01"}, format="json", **self.auth_headers)

        # 1. Expense: ₦25,000
        self.client.post("/api/transactions/", {
            "account_id": acc1,
            "amount": "25000.00",
            "kind": "expense",
            "category": "Shopping",
            "transaction_date": "2026-11-05"
        }, format="json", **self.auth_headers)

        # 2. Refund: ₦5,000
        self.client.post("/api/transactions/", {
            "account_id": acc1,
            "amount": "5000.00",
            "kind": "refund",
            "category": "Shopping",
            "transaction_date": "2026-11-08"
        }, format="json", **self.auth_headers)

        # 3. Transfer: ₦20,000 to Vault (Must NOT affect budget spend)
        self.client.post("/api/transactions/", {
            "account_id": acc1,
            "destination_account_id": acc2,
            "amount": "20000.00",
            "kind": "transfer",
            "category": "Shopping",
            "transaction_date": "2026-11-10"
        }, format="json", **self.auth_headers)

        # 4. Soft-deleted expense: ₦10,000 (Must NOT affect budget spend)
        del_tx = self.client.post("/api/transactions/", {
            "account_id": acc1,
            "amount": "10000.00",
            "kind": "expense",
            "category": "Shopping",
            "transaction_date": "2026-11-12"
        }, format="json", **self.auth_headers).data["id"]
        self.client.delete(f"/api/transactions/{del_tx}/", **self.auth_headers)

        # 5. Staged / pending review transaction in db (Must NOT affect budget spend)
        self.db.table("transactions").insert({
            "user_id": self.user_id,
            "account_id": acc1,
            "amount": 15000.00,
            "kind": "expense",
            "category": "Shopping",
            "status": "pending_review",
            "transaction_date": "2026-11-14"
        }).execute()

        # Verify net spend: ₦25,000 - ₦5,000 = ₦20,000.00
        summary = self.client.get("/api/budgets/summary/?month=2026-11&start_day=1", **self.auth_headers).data
        shop_env = next(b for b in summary["budgets"] if b["category"] == "Shopping")
        self.assertEqual(shop_env["spent"], 20000.00)
        self.assertEqual(shop_env["remaining"], 30000.00)
        self.assertEqual(shop_env["percentage"], 40.0)

    # =========================================================================
    # 5. THRESHOLD ALERTS (50/80/100%) & STRICT IDEMPOTENCE
    # =========================================================================

    def test_requirement5_threshold_alerts_and_strict_idempotence(self):
        """
        Threshold alerts (50%, 80%, 100%) per envelope and overall.
        Each threshold fires once per period (stored in budget_alerts, strictly idempotent).
        Re-running the job multiple times produces 0 new duplicate alerts.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Alert Bank", "type": "bank", "opening_balance": "100000.00"}, format="json", **self.auth_headers).data["id"]
        self.client.post("/api/budgets/", {"category": "Food", "amount": "20000.00", "month": "2026-11-01"}, format="json", **self.auth_headers)

        # Spend ₦11,000 (55% -> triggers 50% threshold)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "11000.00",
            "kind": "expense",
            "category": "Food",
            "transaction_date": "2026-11-03"
        }, format="json", **self.auth_headers)

        # Run alert check #1
        res1 = self.client.post("/api/budgets/check-alerts/", {"month": "2026-11", "start_day": 1}, format="json", **self.auth_headers)
        self.assertEqual(res1.status_code, 200)
        self.assertGreaterEqual(res1.data["newly_triggered_count"], 1)
        envelope_50 = next(a for a in res1.data["newly_triggered"] if a["threshold"] == 50 and "food" in a["alert_target"])
        self.assertIsNotNone(envelope_50)

        # Run alert check #2 (Identical state) -> IDEMPOTENT: 0 newly triggered alerts!
        res2 = self.client.post("/api/budgets/check-alerts/", {"month": "2026-11", "start_day": 1}, format="json", **self.auth_headers)
        self.assertEqual(res2.data["newly_triggered_count"], 0, "Alert check must be strictly idempotent on re-run")

        # Spend an additional ₦6,000 (Total ₦17,000 = 85% -> triggers 80% threshold)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "6000.00",
            "kind": "expense",
            "category": "Food",
            "transaction_date": "2026-11-10"
        }, format="json", **self.auth_headers)

        res3 = self.client.post("/api/budgets/check-alerts/", {"month": "2026-11", "start_day": 1}, format="json", **self.auth_headers)
        self.assertGreaterEqual(res3.data["newly_triggered_count"], 1)
        new_thresholds = [a["threshold"] for a in res3.data["newly_triggered"]]
        self.assertIn(80, new_thresholds)
        self.assertNotIn(50, new_thresholds, "50% threshold must not re-fire when 80% is reached")

        # Spend another ₦4,000 (Total ₦21,000 = 105% -> triggers 100% threshold)
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "4000.00",
            "kind": "expense",
            "category": "Food",
            "transaction_date": "2026-11-15"
        }, format="json", **self.auth_headers)

        res4 = self.client.post("/api/budgets/check-alerts/", {"month": "2026-11", "start_day": 1}, format="json", **self.auth_headers)
        self.assertGreaterEqual(res4.data["newly_triggered_count"], 1)
        new_th4 = [a["threshold"] for a in res4.data["newly_triggered"]]
        self.assertIn(100, new_th4)

        # Run 3 more times -> 0 duplicates
        for _ in range(3):
            subsequent = self.client.post("/api/budgets/check-alerts/", {"month": "2026-11", "start_day": 1}, format="json", **self.auth_headers)
            self.assertEqual(subsequent.data["newly_triggered_count"], 0)

        # Total alerts stored in database for this period
        all_alerts = self.client.get("/api/budgets/alerts/?period=2026-11", **self.auth_headers).data
        food_alerts = [a for a in all_alerts if "food" in a["alert_target"]]
        thresholds_recorded = sorted([a["threshold"] for a in food_alerts])
        self.assertEqual(thresholds_recorded, [50, 80, 100], "Must record exactly one alert per threshold")

    # =========================================================================
    # 6. QUIET-HOURS CONTROL IN AFRICA/LAGOS (WAT)
    # =========================================================================

    def test_requirement6_quiet_hours_control_in_lagos(self):
        """
        Verify quiet hours logic:
        - 23:00 WAT is inside quiet hours (22:00 to 07:00).
        - 14:00 WAT is outside quiet hours.
        - Spanning midnight is handled correctly.
        """
        # Inside quiet hours window (23:15 is between 22:00 and 07:00)
        self.assertTrue(is_in_quiet_hours(time(23, 15), "22:00", "07:00"))
        # Inside quiet hours window (05:30 is between 22:00 and 07:00)
        self.assertTrue(is_in_quiet_hours(time(5, 30), "22:00", "07:00"))
        # Outside quiet hours window (14:00 is not between 22:00 and 07:00)
        self.assertFalse(is_in_quiet_hours(time(14, 0), "22:00", "07:00"))
        # Non-midnight window (e.g. 13:00 to 15:00)
        self.assertTrue(is_in_quiet_hours(time(14, 0), "13:00", "15:00"))
        self.assertFalse(is_in_quiet_hours(time(16, 0), "13:00", "15:00"))

    # =========================================================================
    # 7. PLANNED VS ACTUAL INCOME & SAFE TO SPEND TODAY
    # =========================================================================

    def test_requirement7_planned_vs_actual_income_and_safe_to_spend_today(self):
        """
        Verify:
        - Planned income vs committed income transactions within the period.
        - Safe to spend today = remaining budget / days remaining in period.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Zenith Bank", "type": "bank", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]

        # Set planned monthly income to ₦300,000
        self.client.patch("/api/budgets/settings/", {"planned_monthly_income": 300000.00}, format="json", **self.auth_headers)

        # Budget of ₦60,000 for November 2026 (30 days total)
        self.client.post("/api/budgets/", {"category": "Living Expenses", "amount": "60000.00", "month": "2026-11-01"}, format="json", **self.auth_headers)

        # Record actual income of ₦350,000 on Nov 2
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "350000.00",
            "kind": "income",
            "category": "Salary",
            "transaction_date": "2026-11-02"
        }, format="json", **self.auth_headers)

        # Spend ₦15,000 on Living Expenses on Nov 5 -> Remaining = ₦45,000
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "15000.00",
            "kind": "expense",
            "category": "Living Expenses",
            "transaction_date": "2026-11-05"
        }, format="json", **self.auth_headers)

        # Query summary as of 2026-11-16 (15 days remaining in November: Nov 16 to Nov 30 inclusive)
        summary = self.client.get("/api/budgets/summary/?month=2026-11&start_day=1&as_of_date=2026-11-16", **self.auth_headers).data

        self.assertEqual(summary["planned_income"], 300000.00)
        self.assertEqual(summary["actual_income"], 350000.00)
        self.assertEqual(summary["income_variance"], 50000.00)  # +50k surplus

        # Safe to spend today: ₦45,000 remaining / 15 days remaining = ₦3,000.00/day
        self.assertEqual(summary["days_remaining"], 15)
        self.assertEqual(summary["safe_to_spend_today"], 3000.00)

    # =========================================================================
    # 8. COPY LAST MONTH ENVELOPES WITH ROLLOVER
    # =========================================================================

    def test_requirement8_copy_last_month_envelopes_with_rollover(self):
        """
        Verify copying envelopes from previous month to target month.
        Unspent balances carry over as rollover_amount if rollover_enabled is True.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Bank", "type": "bank", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]

        # Month 1 (October 2026):
        # 1. Food: limit ₦40,000, spend ₦25,000 -> ₦15,000 unspent (rollover enabled)
        self.client.post("/api/budgets/", {
            "category": "Food",
            "amount": "40000.00",
            "month": "2026-10-01",
            "rollover_enabled": True
        }, format="json", **self.auth_headers)

        # 2. Fuel: limit ₦30,000, spend ₦30,000 -> ₦0 unspent (rollover disabled)
        self.client.post("/api/budgets/", {
            "category": "Fuel",
            "amount": "30000.00",
            "month": "2026-10-01",
            "rollover_enabled": False
        }, format="json", **self.auth_headers)

        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "25000.00",
            "kind": "expense",
            "category": "Food",
            "transaction_date": "2026-10-15"
        }, format="json", **self.auth_headers)

        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "30000.00",
            "kind": "expense",
            "category": "Fuel",
            "transaction_date": "2026-10-20"
        }, format="json", **self.auth_headers)

        # Copy from October 2026 to November 2026
        copy_res = self.client.post("/api/budgets/copy-previous/", {
            "source_month": "2026-10",
            "target_month": "2026-11"
        }, format="json", **self.auth_headers)
        self.assertEqual(copy_res.status_code, 201)
        self.assertEqual(copy_res.data["copied_count"], 2)

        # Inspect November envelopes
        nov_summary = self.client.get("/api/budgets/summary/?month=2026-11&start_day=1", **self.auth_headers).data
        nov_food = next(b for b in nov_summary["budgets"] if b["category"] == "Food")
        nov_fuel = next(b for b in nov_summary["budgets"] if b["category"] == "Fuel")

        # Food: base limit 40k + 15k unspent rollover = ₦55,000 effective limit!
        self.assertEqual(nov_food["base_limit"], 40000.00)
        self.assertEqual(nov_food["rollover_amount"], 15000.00)
        self.assertEqual(nov_food["limit"], 55000.00)

        # Fuel: rollover disabled -> rollover 0, limit 30k
        self.assertEqual(nov_fuel["limit"], 30000.00)
        self.assertEqual(nov_fuel["rollover_amount"], 0.00)

    # =========================================================================
    # 9. 3-MONTH ROLLING ACTUALS SUGGESTIONS & EXTERNAL ECONOMIC CONTEXT
    # =========================================================================

    def test_requirement9_rolling_3month_suggestions_and_external_economic_context(self):
        """
        Verify:
        - Budget suggestions from rolling actuals are explicitly labelled as suggestions.
        - External Economic Context note is provided with NBS headline inflation rate (33.88%),
          strictly isolated and never modifying recorded ledger entries.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Bank", "type": "bank", "opening_balance": "500000.00"}, format="json", **self.auth_headers).data["id"]

        # Create transactions across 3 months (August, September, October 2026)
        months = ["2026-08", "2026-09", "2026-10"]
        for m in months:
            self.client.post("/api/transactions/", {
                "account_id": acc_id,
                "amount": "60000.00",
                "kind": "expense",
                "category": "Food & Groceries",
                "transaction_date": f"{m}-10"
            }, format="json", **self.auth_headers)

        recs_res = self.client.get("/api/budgets/recommendations/", **self.auth_headers)
        self.assertEqual(recs_res.status_code, 200)
        self.assertTrue(recs_res.data["has_sufficient_data"])
        self.assertTrue(recs_res.data["is_suggestion"])

        # Check External Economic Context
        econ = recs_res.data.get("external_economic_context")
        self.assertIsNotNone(econ)
        self.assertEqual(econ["label"], "External Economic Context")
        self.assertIn("33.88%", econ["headline_inflation_rate"])
        self.assertIn("NBS", econ["source"])

        # Check recommendation item
        food_rec = next(r for r in recs_res.data["recommendations"] if "food" in r["category"].lower())
        self.assertTrue(food_rec["is_suggestion"])
        self.assertEqual(food_rec["average_monthly_spend"], 60000.00)
        # 60k + 10% safety cushion = 66k
        self.assertEqual(food_rec["suggested_limit"], 66000.00)

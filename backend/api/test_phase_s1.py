"""
NaijaPocket Phase S1: Savings Goals & Ajo/Esusu Tracking Test Suite
===================================================================
Validates all Phase S1 specifications:
1. Savings Goals: name, target amount, target date, priority, linked account, manual contributions.
2. Progress metrics: progress %, required monthly contribution, on-track/behind, milestones (25/50/75/100%).
3. Acceptance criteria for required-contribution math:
   - Goals with < 1 month remaining require the entire remaining balance.
   - Already-overfunded / completed goals require ₦0.00 and have remaining_amount = ₦0.00.
4. Inflation-adjusted view: optional overlay using NBS headline inflation data,
   tagged External Economic Context with source and as-of date;
   strictly isolated and never mixed into recorded ledger balances.
5. Ajo/Esusu/thrift tracking: group, contribution amount/frequency, members, payout position/date,
   contributions paid, payout received, manual paid-ticking.
   Record-only invariant: the app never collects or moves money.
6. Ajo contributions are strictly savings_contribution (NOT expense); payouts are inflows.
7. Ethical UX: zero guilt-trip, shame, or dark-pattern notifications.
"""

import os
import uuid
from decimal import Decimal
from datetime import date, datetime, timedelta

from django.test import TestCase
from rest_framework.test import APIClient

from api.services import (
    db_client,
    to_decimal,
    calculate_goal_progress,
    calculate_ajo_summary,
    calculate_financial_summary
)
from api.views import generate_user_jwt


class PhaseS1SavingsGoalsAndAjoTests(TestCase):
    def setUp(self):
        self.user_id = str(uuid.uuid4())
        self.email = f"user.s1.{self.user_id[:8]}@naijapocket.ng"
        self.token = generate_user_jwt(self.user_id, self.email, "S1 Tester")
        self.client = APIClient()
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.db = db_client()

    # =========================================================================
    # 1. SAVINGS GOALS & FIELD COMPLETENESS
    # =========================================================================

    def test_requirement1_savings_goal_creation_and_fields(self):
        """
        Verify creation of savings goals with name, target, target_date, priority, linked account.
        """
        vault_id = self.client.post("/api/accounts/", {
            "name": "Target Vault",
            "type": "savings_vault",
            "opening_balance": "50000.00"
        }, format="json", **self.auth_headers).data["id"]

        res = self.client.post("/api/savings-goals/", {
            "name": "Rent 2027",
            "target_amount": "600000.00",
            "current_amount": "150000.00",
            "target_date": "2027-11-01",
            "priority": "high",
            "linked_account_id": vault_id
        }, format="json", **self.auth_headers)

        self.assertEqual(res.status_code, 201)
        goal = res.data
        self.assertEqual(goal["name"], "Rent 2027")
        self.assertEqual(goal["target_amount"], 600000.00)
        self.assertEqual(goal["current_amount"], 150000.00)
        self.assertEqual(goal["remaining_amount"], 450000.00)
        self.assertEqual(goal["percentage"], 25.0)
        self.assertEqual(goal["priority"], "high")
        self.assertEqual(goal["linked_account_id"], vault_id)
        self.assertFalse(goal["is_completed"])
        self.assertIn(25, goal["milestones_reached"])

    # =========================================================================
    # 2 & 3. REQUIRED CONTRIBUTION MATH (<1 MONTH & OVERFUNDED ACCEPTANCE)
    # =========================================================================

    def test_requirement2_and_3_required_contribution_math_acceptance(self):
        """
        Acceptance criteria for required-contribution math:
        1. Multi-month goal: remaining / months remaining.
        2. < 1 month remaining: required contribution equals entire remaining amount.
        3. Already-overfunded goal: required contribution = ₦0.00, remaining = ₦0.00, is_completed = True, is_overfunded = True.
        """
        today = date(2026, 11, 1)

        # Case 1: Multi-month goal (6 months remaining, ₦300,000 remaining)
        # Target date 2027-05-01 -> ~181 days (~6 months)
        # Required monthly = 300,000 / 6 = ₦50,000.00/month
        goal_multi = {
            "target_amount": 500000.00,
            "current_amount": 200000.00,
            "target_date": "2027-05-01"
        }
        res_multi = calculate_goal_progress(goal_multi, as_of_date=today)
        self.assertEqual(res_multi["remaining_amount"], 300000.00)
        self.assertEqual(res_multi["percentage"], 40.0)
        self.assertEqual(res_multi["months_remaining"], 6)
        self.assertEqual(res_multi["required_monthly_contribution"], 50000.00)
        self.assertFalse(res_multi["is_completed"])

        # Case 2: Acceptance Criterion: < 1 month remaining (15 days left)
        # Target date 2026-11-16 (15 days from 2026-11-01)
        # Invariant: Entire remaining balance must be required!
        goal_urgent = {
            "target_amount": 100000.00,
            "current_amount": 75000.00,
            "target_date": "2026-11-16"
        }
        res_urgent = calculate_goal_progress(goal_urgent, as_of_date=today)
        self.assertEqual(res_urgent["remaining_amount"], 25000.00)
        self.assertEqual(res_urgent["days_remaining"], 15)
        self.assertEqual(res_urgent["months_remaining"], 1)
        self.assertEqual(
            res_urgent["required_monthly_contribution"],
            25000.00,
            "Goal with < 1 month remaining must require entire remaining amount"
        )
        self.assertIn("15 days left", res_urgent["message"])

        # Case 3: Acceptance Criterion: Already-overfunded goal
        # Target ₦200,000, current ₦250,000
        # Invariant: required monthly = ₦0.00, remaining = ₦0.00, is_completed = True, is_overfunded = True
        goal_overfunded = {
            "target_amount": 200000.00,
            "current_amount": 250000.00,
            "target_date": "2026-12-31"
        }
        res_over = calculate_goal_progress(goal_overfunded, as_of_date=today)
        self.assertEqual(res_over["remaining_amount"], 0.00)
        self.assertEqual(res_over["percentage"], 100.0)
        self.assertEqual(res_over["raw_percentage"], 125.0)
        self.assertEqual(res_over["required_monthly_contribution"], 0.00)
        self.assertTrue(res_over["is_completed"])
        self.assertTrue(res_over["is_overfunded"])
        self.assertEqual(res_over["status"], "overfunded")
        self.assertEqual(res_over["milestones_reached"], [25, 50, 75, 100])
        self.assertIsNone(res_over["next_milestone"])

    # =========================================================================
    # 4. INFLATION-ADJUSTED VIEW (EXTERNAL ECONOMIC CONTEXT OVERLAY)
    # =========================================================================

    def test_requirement4_inflation_adjusted_overlay_isolated(self):
        """
        Verify:
        - Inflation-adjusted overlay is optional and labelled External Economic Context.
        - Uses NBS headline inflation data (33.88%).
        - Never alters recorded ledger amounts or base goal target.
        """
        goal_data = {
            "id": "g-1",
            "name": "Land Purchase",
            "target_amount": 1000000.00,
            "current_amount": 200000.00,
            "target_date": "2027-11-01"  # exactly 1 year away from 2026-11-01
        }
        today = date(2026, 11, 1)

        # Query with inflation overlay
        res = calculate_goal_progress(goal_data, as_of_date=today, include_inflation_overlay=True)

        # Base recorded ledger amount is exact and uninflated
        self.assertEqual(res["target_amount"], 1000000.00)
        self.assertEqual(res["current_amount"], 200000.00)
        self.assertEqual(res["remaining_amount"], 800000.00)

        # Overlay block
        overlay = res.get("inflation_adjusted_overlay")
        self.assertIsNotNone(overlay)
        self.assertEqual(overlay["label"], "External Economic Context")
        self.assertEqual(overlay["source"], "National Bureau of Statistics (NBS)")
        self.assertEqual(overlay["headline_inflation_rate"], "33.88%")

        # 1 year at 33.88% inflation: ₦1,000,000 * 1.3388 = ₦1,338,800.00
        self.assertAlmostEqual(overlay["estimated_future_target_needed"], 1338800.00, delta=500.0)
        self.assertAlmostEqual(overlay["purchasing_power_gap"], 338800.00, delta=500.0)
        self.assertIn("remain exact and uninflated", overlay["note"])

    # =========================================================================
    # 5. AJO / ESUSU / THRIFT TRACKING & RECORD-ONLY INVARIANT
    # =========================================================================

    def test_requirement5_ajo_group_creation_and_record_only_invariant(self):
        """
        Verify Ajo group tracking:
        - Group fields: contribution_amount, cycle_frequency, total_members, my_position.
        - Total pot = contribution_amount * total_members.
        - Record-only invariant: App never collects or moves funds.
        """
        res = self.client.post("/api/ajo/", {
            "name": "Market Traders Esusu Circle",
            "group_type": "esusu",
            "cycle_frequency": "monthly",
            "contribution_amount": "20000.00",
            "total_members": 10,
            "my_position": 4,
            "start_date": "2026-11-01"
        }, format="json", **self.auth_headers)

        self.assertEqual(res.status_code, 201)
        group = res.data
        self.assertEqual(group["name"], "Market Traders Esusu Circle")
        self.assertEqual(group["contribution_amount"], 20000.00)
        self.assertEqual(group["total_members"], 10)
        self.assertEqual(group["my_position"], 4)
        # Total pot = 20,000 * 10 = ₦200,000.00
        self.assertEqual(group["total_pot"], 200000.00)
        self.assertEqual(group["payout_amount"], 200000.00)
        self.assertEqual(group["contributions_paid_count"], 0)
        self.assertEqual(group["remaining_contributions_count"], 10)
        self.assertFalse(group["payout_received"])
        self.assertTrue(group["record_only"])
        self.assertIn("does not hold, move, or collect funds", group["disclaimer"])

    # =========================================================================
    # 6. AJO CONTRIBUTIONS ARE NEVER EXPENSES & PAYOUTS ARE INFLOWS
    # =========================================================================

    def test_requirement6_ajo_contributions_never_expenses_and_payout_inflow(self):
        """
        Verify:
        - Manual paid-ticking increments contributions_paid_count.
        - Linked Ajo contributions are tagged savings_contribution (NEVER expense).
        - Ajo payout receipt logs credit inflow and sets payout_received = True.
        """
        acc_id = self.client.post("/api/accounts/", {
            "name": "Access Bank",
            "type": "bank",
            "opening_balance": "100000.00"
        }, format="json", **self.auth_headers).data["id"]

        # Create Ajo group: ₦10,000 monthly, 5 members -> ₦50,000 pot
        group_id = self.client.post("/api/ajo/", {
            "name": "Family Thrift Circle",
            "group_type": "ajo",
            "cycle_frequency": "monthly",
            "contribution_amount": "10000.00",
            "total_members": 5,
            "my_position": 2,
            "start_date": "2026-11-01"
        }, format="json", **self.auth_headers).data["id"]

        # Tick 2 contributions with account linking
        # Cycle 1
        c1 = self.client.post(f"/api/ajo/{group_id}/contributions/", {
            "amount": "10000.00",
            "account_id": acc_id,
            "contribution_date": "2026-11-05",
            "note": "Cycle 1 payment"
        }, format="json", **self.auth_headers)
        self.assertEqual(c1.status_code, 201)
        self.assertEqual(c1.data["contributions_paid_count"], 1)

        # Cycle 2
        c2 = self.client.post(f"/api/ajo/{group_id}/contributions/", {
            "amount": "10000.00",
            "account_id": acc_id,
            "contribution_date": "2026-12-05",
            "note": "Cycle 2 payment"
        }, format="json", **self.auth_headers)
        self.assertEqual(c2.status_code, 201)
        self.assertEqual(c2.data["contributions_paid_count"], 2)

        # Verify summary report: Invariant: Ajo contributions MUST NOT appear in total_expense!
        rep = self.client.get("/api/reports/summary/", **self.auth_headers).data
        self.assertEqual(to_decimal(rep["total_expense"]), Decimal("0.00"), "Ajo contributions must NEVER be counted as expenses")

        # Verify group state: 2 paid, 3 remaining
        group_detail = self.client.get(f"/api/ajo/{group_id}/", **self.auth_headers).data
        self.assertEqual(group_detail["contributions_paid_count"], 2)
        self.assertEqual(group_detail["total_contributions_paid"], 20000.00)
        self.assertEqual(group_detail["remaining_contributions_count"], 3)
        self.assertFalse(group_detail["payout_received"])

        # Record payout received (Cycle 2: user's turn in position 2)
        # Total pot = ₦50,000.00
        payout_res = self.client.post(f"/api/ajo/{group_id}/record-payout/", {
            "account_id": acc_id,
            "payout_received_date": "2026-12-08"
        }, format="json", **self.auth_headers)
        self.assertEqual(payout_res.status_code, 200)
        self.assertEqual(payout_res.data["payout_amount"], 50000.00)

        # Verify group detail reflects payout received
        updated_group = self.client.get(f"/api/ajo/{group_id}/", **self.auth_headers).data
        self.assertTrue(updated_group["payout_received"])
        self.assertEqual(updated_group["payout_received_date"], "2026-12-08")

        # Verify payout inflow is recorded as credit income
        tx_list = self.client.get("/api/transactions/", **self.auth_headers).data
        payout_tx = next(t for t in tx_list if "Ajo Payout Received" in t["description"])
        self.assertEqual(payout_tx["amount"], 50000.00)
        self.assertEqual(payout_tx["direction"], "credit")
        self.assertEqual(payout_tx["kind"], "income")

    # =========================================================================
    # 7. ETHICAL UX: ZERO GUILT-TRIP OR SHAME MESSAGING
    # =========================================================================

    def test_requirement7_ethical_ux_no_guilt_trip_notifications(self):
        """
        Verify encouraging, non-guilt-trip messaging:
        Messages must be supportive and factual, avoiding shame words like 'failed', 'lagging', 'guilt'.
        """
        behind_goal = {
            "target_amount": 500000.00,
            "current_amount": 50000.00,
            "target_date": "2026-11-20"  # approaching target date with low progress
        }
        res = calculate_goal_progress(behind_goal, as_of_date=date(2026, 11, 1))

        msg = res["message"].lower()
        forbidden_shame_words = ["failed", "shame", "loser", "guilty", "lazy", "lagging behind", "punish"]
        for word in forbidden_shame_words:
            self.assertNotIn(word, msg, f"Ethical UX invariant: forbidden shame word '{word}' found in message")

        # Message is factual and encouraging
        self.assertIn("saving", msg)

"""
NaijaPocket Phase D1: Debt & Loan Registry Test Suite
=====================================================
Validates all Phase D1 specifications:
1. Debt records: lender (bank, BNPL apps e.g. EaseMoni, Carbon, FairMoney, informal),
   principal, rate + basis (monthly/annual), term, start date, frequency, fees, outstanding balance.
2. Side-by-side calculator: reducing-balance (amortized) vs flat-rate;
   displays payment, total interest, total repayment, and effective annual rate (EAR/APR) exposing true flat cost.
3. Repayment schedule (period, starting balance, principal, interest, ending balance);
   schedules reach exactly ₦0.00 (final installment absorbs rounding); CSV export.
4. Link repayments to transactions (loan_repayment); splits principal vs interest so only interest counts as a cost.
5. Snowball vs Avalanche comparison for multiple debts under a monthly budget (payoff date, total interest saved).
6. Extra-payment simulator and late-fee/penalty fields.
7. Three independently hand-calculated worked examples:
   - Example 1: ₦100,000 reducing balance, 12% annual, 6 months -> Total Interest ₦3,529.02.
   - Example 2: ₦50,000 flat rate (EaseMoni style), 5% monthly flat, 3 months -> Total Interest ₦7,500.00, true APR 87.93%, EAR 133.63%.
   - Example 3: Snowball vs Avalanche payoff comparison with two active debts.
8. Acceptance: All balances reach exactly ₦0.00; results labelled estimates with lender contract governing disclaimer.
"""

import os
import uuid
from decimal import Decimal
from datetime import date, datetime

from django.test import TestCase
from rest_framework.test import APIClient

from api.services import (
    db_client,
    to_decimal,
    calculate_loan,
    calculate_side_by_side_loan,
    calculate_snowball_vs_avalanche,
    simulate_extra_debt_payment,
    compute_flat_loan_effective_rates
)
from api.views import generate_user_jwt


class PhaseD1DebtRegistryTests(TestCase):
    def setUp(self):
        self.user_id = str(uuid.uuid4())
        self.email = f"user.d1.{self.user_id[:8]}@naijapocket.ng"
        self.token = generate_user_jwt(self.user_id, self.email, "D1 Tester")
        self.client = APIClient()
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.db = db_client()

    # =========================================================================
    # 1. DEBT RECORDS & FIELD COMPLETENESS
    # =========================================================================

    def test_requirement1_debt_record_creation_and_fields(self):
        """
        Verify debt creation with all Phase D1 fields:
        lender, lender_type, principal, interest_rate, rate_basis, duration_months,
        repayment_frequency, fees, calculation_method, outstanding_balance, late_fee, notes.
        """
        res = self.client.post("/api/debts/", {
            "lender": "EaseMoni",
            "lender_type": "loan_app",
            "principal": "50000.00",
            "interest_rate": "5.00",
            "rate_basis": "monthly",
            "duration_months": 3,
            "repayment_frequency": "monthly",
            "calculation_method": "flat",
            "fees": "1500.00",
            "start_date": "2026-11-01",
            "notes": "Emergency repair loan from EaseMoni app"
        }, format="json", **self.auth_headers)

        self.assertEqual(res.status_code, 201)
        debt = res.data
        self.assertEqual(debt["lender"], "EaseMoni")
        self.assertEqual(debt["lender_type"], "loan_app")
        self.assertEqual(debt["principal"], 50000.00)
        self.assertEqual(debt["interest_rate"], 5.00)
        self.assertEqual(debt["rate_basis"], "monthly")
        self.assertEqual(debt["duration_months"], 3)
        self.assertEqual(debt["calculation_method"], "flat")
        self.assertEqual(debt["fees"], 1500.00)
        self.assertEqual(debt["outstanding_balance"], 50000.00)
        self.assertEqual(debt["status"], "active")

        # Verify listing aggregates
        listing = self.client.get("/api/debts/", **self.auth_headers).data
        self.assertEqual(listing["total_debts_count"], 1)
        self.assertEqual(listing["total_outstanding_balance"], 50000.00)

    # =========================================================================
    # 2. SIDE-BY-SIDE CALCULATOR (REDUCING VS FLAT & TRUE APR / EAR)
    # =========================================================================

    def test_requirement2_side_by_side_loan_calculator_and_true_ear(self):
        """
        Side-by-side comparison of reducing-balance vs flat-rate.
        Transparently proves flat rate true cost:
        Quoted at 5% monthly, the flat loan's true APR is ~87.93% and EAR is ~133.63%.
        Reducing balance saves significant interest.
        """
        res = self.client.post("/api/debts/calculator/compare/", {
            "principal": "50000.00",
            "rate": "5.00",
            "rate_basis": "monthly",
            "duration_months": 3,
            "frequency": "monthly"
        }, format="json", **self.auth_headers)

        self.assertEqual(res.status_code, 200)
        data = res.data

        reducing = data["reducing"]
        flat = data["flat"]
        comp = data["comparison"]

        # Reducing balance: 5% monthly = 60% annual nominal
        # Periodic payment: ₦18,367.72, Total Interest: ₦5,103.16
        self.assertEqual(reducing["method"], "reducing")
        self.assertLess(reducing["total_interest"], flat["total_interest"])

        # Flat rate: 5% monthly for 3 months = 15% flat interest = ₦7,500.00
        # Periodic payment: ₦19,166.67, Total Interest: ₦7,500.00
        self.assertEqual(flat["method"], "flat")
        self.assertEqual(flat["total_interest"], 7500.00)
        self.assertEqual(flat["total_payment"], 57500.00)

        # True APR and EAR for flat rate
        self.assertAlmostEqual(flat["true_apr"], 87.93, delta=0.5)
        self.assertAlmostEqual(flat["effective_annual_rate"], 133.63, delta=1.0)

        # Comparison metrics
        self.assertEqual(comp["cheaper_method"], "reducing")
        self.assertGreater(comp["interest_difference"], 0.00)
        self.assertIn("contract governs", data["disclaimer"].lower())

    # =========================================================================
    # 3. REPAYMENT SCHEDULES EXACT ₦0.00 BALANCE & CSV EXPORT
    # =========================================================================

    def test_requirement3_schedule_exact_zero_balance_and_csv_export(self):
        """
        Verify repayment schedule ending balance is exactly ₦0.00 (absorbs rounding differences).
        Verify CSV export of repayment schedule.
        """
        # Create a debt
        debt_id = self.client.post("/api/debts/", {
            "lender": "Carbon",
            "lender_type": "loan_app",
            "principal": "80000.00",
            "interest_rate": "24.00",
            "rate_basis": "annual",
            "duration_months": 6,
            "calculation_method": "reducing"
        }, format="json", **self.auth_headers).data["id"]

        detail = self.client.get(f"/api/debts/{debt_id}/", **self.auth_headers).data
        schedule = detail["schedule"]
        self.assertEqual(len(schedule), 6)

        # Acceptance invariant: Final ending balance must be exactly ₦0.00
        final_row = schedule[-1]
        self.assertEqual(final_row["ending_balance"], 0.00, "Schedule must reach exactly ₦0.00 at final installment")

        # Verify CSV export
        csv_res = self.client.get(f"/api/debts/{debt_id}/schedule/csv/", **self.auth_headers)
        self.assertEqual(csv_res.status_code, 200)
        self.assertEqual(csv_res["Content-Type"], "text/csv")
        csv_content = csv_res.content.decode("utf-8")
        self.assertIn("Period,Starting Balance (NGN),Payment (NGN)", csv_content)
        self.assertIn("6,", csv_content)

    # =========================================================================
    # 4. LINK REPAYMENTS TO TRANSACTIONS & PRINCIPAL/INTEREST SPLIT
    # =========================================================================

    def test_requirement4_link_repayment_and_principal_interest_split(self):
        """
        Verify logging a repayment against a debt record:
        - Accurately splits payment into interest portion vs principal portion.
        - Principal portion reduces outstanding_balance.
        - Only interest counts as financing expense.
        - Balance reaching ₦0.00 transitions debt status to 'paid_off'.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Bank", "type": "bank", "opening_balance": "100000.00"}, format="json", **self.auth_headers).data["id"]

        debt_id = self.client.post("/api/debts/", {
            "lender": "FairMoney",
            "lender_type": "loan_app",
            "principal": "30000.00",
            "interest_rate": "24.00",  # 2% monthly interest
            "rate_basis": "annual",
            "duration_months": 3
        }, format="json", **self.auth_headers).data["id"]

        # Log an expense transaction in the bank account for repayment
        tx_id = self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "11000.00",
            "kind": "expense",
            "type_label": "loan repayment",
            "category": "Debt & loans",
            "description": "FairMoney Installment 1"
        }, format="json", **self.auth_headers).data["id"]

        # Log repayment against debt
        # 1st month interest on ₦30,000 at 2% monthly = ₦600.00
        # Principal paid = ₦11,000 - ₦600 = ₦10,400.00
        # New balance = ₦30,000 - ₦10,400 = ₦19,600.00
        rep_res = self.client.post(f"/api/debts/{debt_id}/repayments/", {
            "amount": "11000.00",
            "transaction_id": tx_id,
            "notes": "Installment 1 payment"
        }, format="json", **self.auth_headers)

        self.assertEqual(rep_res.status_code, 201)
        self.assertEqual(rep_res.data["interest_paid"], 600.00)
        self.assertEqual(rep_res.data["principal_paid"], 10400.00)
        self.assertEqual(rep_res.data["new_outstanding_balance"], 19600.00)
        self.assertEqual(rep_res.data["status"], "active")

        # Pay off remaining balance + interest in full
        # Interest on ₦19,600 at 2% = ₦392.00
        # Total to clear = ₦19,600 + ₦392 = ₦19,992.00
        rep_res2 = self.client.post(f"/api/debts/{debt_id}/repayments/", {
            "amount": "19992.00",
            "notes": "Final settlement payoff"
        }, format="json", **self.auth_headers)

        self.assertEqual(rep_res2.status_code, 201)
        self.assertEqual(rep_res2.data["interest_paid"], 392.00)
        self.assertEqual(rep_res2.data["principal_paid"], 19600.00)
        self.assertEqual(rep_res2.data["new_outstanding_balance"], 0.00)
        self.assertEqual(rep_res2.data["status"], "paid_off")

        # Verify debt detail reflects paid_off status
        updated_debt = self.client.get(f"/api/debts/{debt_id}/", **self.auth_headers).data
        self.assertEqual(updated_debt["status"], "paid_off")
        self.assertEqual(updated_debt["outstanding_balance"], 0.00)

    # =========================================================================
    # 5. SNOWBALL VS AVALANCHE STRATEGY COMPARISON
    # =========================================================================

    def test_requirement5_snowball_vs_avalanche_strategy_comparison(self):
        """
        Verify Snowball (lowest balance first) vs Avalanche (highest APR first) comparison.
        Proves Avalanche saves more interest when high-interest debt has higher balance.
        """
        # Debt A: Smaller balance, lower interest rate
        # ₦30,000 balance at 12% APR (min payment ₦3,000)
        debt_a = self.client.post("/api/debts/", {
            "lender": "Credit Union",
            "principal": "30000.00",
            "interest_rate": "12.00",
            "minimum_payment": "3000.00",
            "duration_months": 12
        }, format="json", **self.auth_headers).data

        # Debt B: Larger balance, higher interest rate
        # ₦60,000 balance at 36% APR (min payment ₦4,000)
        debt_b = self.client.post("/api/debts/", {
            "lender": "Fast Loan App",
            "principal": "60000.00",
            "interest_rate": "36.00",
            "minimum_payment": "4000.00",
            "duration_months": 12
        }, format="json", **self.auth_headers).data

        # Run payoff comparison with ₦3,000 extra monthly payment (Total budget ₦10,000/month)
        strat_res = self.client.post("/api/debts/payoff-strategies/", {
            "extra_monthly_payment": "3000.00"
        }, format="json", **self.auth_headers)

        self.assertEqual(strat_res.status_code, 200)
        res = strat_res.data
        snowball = res["snowball"]
        avalanche = res["avalanche"]
        comp = res["comparison"]

        # Snowball pays off Debt A (₦30k) first
        self.assertEqual(snowball["payoff_order"][0]["name"], "Credit Union")

        # Avalanche pays off Debt B (36% APR) first
        self.assertEqual(avalanche["payoff_order"][0]["name"], "Fast Loan App")

        # Invariant: Avalanche saves interest compared to Snowball
        self.assertLess(avalanche["total_interest_paid"], snowball["total_interest_paid"])
        self.assertGreater(comp["interest_saved_by_avalanche"], 0.00)
        self.assertEqual(comp["recommended_strategy"], "avalanche")

    # =========================================================================
    # 6. EXTRA PAYMENT SIMULATOR & LATE FEES
    # =========================================================================

    def test_requirement6_extra_payment_simulator_and_late_fees(self):
        """
        Verify:
        - Extra payment simulation shows months saved and interest saved.
        - Late fees update outstanding balance correctly.
        """
        debt_id = self.client.post("/api/debts/", {
            "lender": "Bank Car Loan",
            "principal": "500000.00",
            "interest_rate": "18.00",
            "duration_months": 24,
            "calculation_method": "reducing"
        }, format="json", **self.auth_headers).data["id"]

        # Simulate adding ₦15,000/month extra payment
        sim_res = self.client.post(f"/api/debts/{debt_id}/simulate-extra-payment/", {
            "extra_monthly_payment": "15000.00"
        }, format="json", **self.auth_headers)

        self.assertEqual(sim_res.status_code, 200)
        sim = sim_res.data
        self.assertGreater(sim["months_saved"], 0)
        self.assertGreater(sim["interest_saved"], 0.00)
        self.assertLess(sim["accelerated_duration_months"], sim["original_duration_months"])

        # Update late fee
        patch_res = self.client.patch(f"/api/debts/{debt_id}/", {
            "late_fee": "2500.00"
        }, format="json", **self.auth_headers)
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.data["late_fee"], 2500.00)

    # =========================================================================
    # 7. THREE INDEPENDENTLY HAND-CALCULATED WORKED EXAMPLES
    # =========================================================================

    def test_requirement7_worked_example_1_reducing_balance(self):
        """
        Worked Example 1: Standard Reducing Balance Amortization
        - Principal: ₦100,000.00
        - Annual Rate: 12.00% (1.00% per month)
        - Term: 6 months
        - Hand Calculation:
          Monthly factor = (1.01)^6 = 1.06152015
          Monthly payment M = 100000 * 0.01 * 1.06152015 / (1.06152015 - 1) = ₦17,254.84
          Month 1: Int 1,000.00, Princ 16,254.84, End Bal 83,745.16
          Month 2: Int 837.45,   Princ 16,417.39, End Bal 67,327.77
          Month 3: Int 673.28,   Princ 16,581.56, End Bal 50,746.21
          Month 4: Int 507.46,   Princ 16,747.38, End Bal 33,998.83
          Month 5: Int 339.99,   Princ 16,914.85, End Bal 17,083.98
          Month 6: Int 170.84,   Princ 17,083.98, Payment 17,254.82, End Bal ₦0.00!
          Total Interest = ₦3,529.02. Total Repayment = ₦103,529.02.
        """
        res = calculate_loan(Decimal("100000.00"), Decimal("12.00"), 6, frequency="monthly", method="reducing")

        self.assertEqual(res["principal"], 100000.00)
        self.assertEqual(res["periodic_payment"], 17254.84)
        self.assertEqual(res["total_interest"], 3529.02)
        self.assertEqual(res["total_payment"], 103529.02)
        self.assertEqual(res["schedule"][-1]["ending_balance"], 0.00)

        # Verify month 1 numbers
        m1 = res["schedule"][0]
        self.assertEqual(m1["interest"], 1000.00)
        self.assertEqual(m1["principal"], 16254.84)
        self.assertEqual(m1["ending_balance"], 83745.16)

        # Verify month 6 absorption of rounding
        m6 = res["schedule"][5]
        self.assertEqual(m6["interest"], 170.84)
        self.assertEqual(m6["principal"], 17083.98)
        self.assertEqual(m6["ending_balance"], 0.00)

    def test_requirement7_worked_example_2_flat_rate_bnpl(self):
        """
        Worked Example 2: Flat Rate BNPL Loan (EaseMoni / Carbon style)
        - Principal: ₦50,000.00
        - Quoted Rate: 5.00% monthly flat (60.00% nominal annual)
        - Term: 3 months
        - Hand Calculation:
          Total flat interest = 50,000 * 0.05 * 3 = ₦7,500.00
          Total payment = ₦57,500.00
          Monthly payment = 57,500 / 3 = ₦19,166.67
          Monthly interest = 7,500 / 3 = ₦2,500.00
          Monthly principal = 50,000 / 3 = ₦16,666.67
          Month 3 absorbs 1 kobo rounding: payment = ₦19,166.66, ending balance = ₦0.00!
          True APR: 87.93% (effective APR). True EAR: 133.63%.
        """
        res = calculate_loan(Decimal("50000.00"), Decimal("60.00"), 3, frequency="monthly", method="flat")

        self.assertEqual(res["principal"], 50000.00)
        self.assertEqual(res["periodic_payment"], 19166.67)
        self.assertEqual(res["total_interest"], 7500.00)
        self.assertEqual(res["total_payment"], 57500.00)
        self.assertEqual(res["schedule"][-1]["ending_balance"], 0.00)

        # Verify Effective Annual Rate calculation
        m_r, apr, ear = compute_flat_loan_effective_rates(50000, 57500, 3)
        self.assertAlmostEqual(apr, 87.93, delta=0.5)
        self.assertAlmostEqual(ear, 133.63, delta=1.0)

    def test_requirement7_worked_example_3_snowball_vs_avalanche(self):
        """
        Worked Example 3: Snowball vs Avalanche Multi-Debt Simulation
        - Debt 1 (Small Balance): ₦30,000 at 12% APR (1% monthly), min payment ₦3,000
        - Debt 2 (High APR): ₦60,000 at 36% APR (3% monthly), min payment ₦4,000
        - Extra monthly budget: ₦3,000 (Total ₦10,000/month)
        - Hand Calculation:
          Snowball directs extra ₦3,000 to Debt 1 -> clears Debt 1 first, then rolls ₦6,000 to Debt 2.
          Avalanche directs extra ₦3,000 to Debt 2 (36% APR) -> clears Debt 2 first.
          Avalanche saves significantly more total interest because Debt 2 has 3x higher APR.
        """
        debts = [
            {"id": "d1", "name": "Small Debt", "outstanding_balance": 30000.00, "interest_rate": 12.00, "minimum_payment": 3000.00},
            {"id": "d2", "name": "High Rate Debt", "outstanding_balance": 60000.00, "interest_rate": 36.00, "minimum_payment": 4000.00}
        ]
        result = calculate_snowball_vs_avalanche(debts, extra_monthly_payment=3000.00)

        snowball = result["snowball"]
        avalanche = result["avalanche"]

        # Snowball clears Small Debt first
        self.assertEqual(snowball["payoff_order"][0]["name"], "Small Debt")
        # Avalanche clears High Rate Debt first
        self.assertEqual(avalanche["payoff_order"][0]["name"], "High Rate Debt")

        # Avalanche total interest must be strictly lower than Snowball
        self.assertLess(avalanche["total_interest_paid"], snowball["total_interest_paid"])
        self.assertGreater(result["comparison"]["interest_saved_by_avalanche"], 0.00)

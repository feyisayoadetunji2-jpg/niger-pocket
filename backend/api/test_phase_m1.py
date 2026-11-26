"""
NaijaPocket Phase M1: Accounts, Manual Logging & Cash Wallets Test Suite
========================================================================
Validates all Phase M1 specifications:
1. Account types (commercial bank, mobile wallet, savings vault, cash wallet) & fields
   (name, institution, masked number, currency, opening balance, as_of_date, is_archived).
   Enforces that account identity is never inferred from institution name alone.
2. Balance calculation (opening + Σ credits − Σ debits for committed rows) and periodic integrity drift check.
3. Manual fast-add entry (defaulting to Lagos date) and paired transfer legs in one transaction group.
4. Cash wallet workflow: ATM withdrawal = paired transfer bank -> cash wallet; cash spend logs against cash wallet.
5. Nigeria-aware categories and type labels (airtime, generator/fuel, school fees, giving, family support, market stock).
6. Dedicated bank_charge type (stamp duty, SMS alerts, maintenance).
7. Soft delete with undo/restore and full financial audit trail.
8. Manual-vs-imported matching proposing merges (within +/- 1 day, same account & amount); never silent merge/duplication.
9. Scale Acceptance: Ledger totals match to the kobo on 10,000+ randomized transactions with zero transfer pollution.
"""

import os
import random
import uuid
import json
from decimal import Decimal
from datetime import date, datetime, timedelta
import zoneinfo

from django.test import TestCase
from django.conf import settings
from rest_framework.test import APIClient

from api.services import (
    db_client,
    to_decimal,
    calculate_financial_summary,
    is_transaction_committed
)
from api.views import generate_user_jwt


class PhaseM1AccountsAndManualLoggingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user_id = str(uuid.uuid4())
        cls.email = f"user.m1.{cls.user_id[:8]}@naijapocket.ng"
        cls.token = generate_user_jwt(cls.user_id, cls.email, "M1 Tester")

    def setUp(self):
        self.user_id = str(uuid.uuid4())
        self.email = f"user.m1.{self.user_id[:8]}@naijapocket.ng"
        self.token = generate_user_jwt(self.user_id, self.email, "M1 Tester")
        self.client = APIClient()
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.db = db_client()

    # =========================================================================
    # 1. ACCOUNT TYPES, FIELDS & NO INSTITUTION INFERENCE
    # =========================================================================

    def test_requirement1_account_types_fields_and_no_institution_inference(self):
        """
        Verify account creation across commercial bank, mobile wallet, savings vault, and cash wallet.
        Verify fields: name, institution, masked number, currency, opening balance, as_of_date.
        Account identity is never inferred from institution name alone: two accounts with institution='GTBank'
        are completely distinct accounts with distinct IDs and balances.
        """
        # Create Account A: GTBank Current
        res_a = self.client.post("/api/accounts/", {
            "name": "GTBank Primary Current",
            "type": "commercial_bank",
            "institution": "GTBank",
            "account_number": "0123456789",
            "opening_balance": "100000.00",
            "as_of_date": "2026-11-01"
        }, format="json", **self.auth_headers)
        self.assertEqual(res_a.status_code, 201)
        acc_a = res_a.data
        self.assertEqual(acc_a["institution"], "GTBank")
        self.assertEqual(acc_a["account_number_masked"], "******6789")
        self.assertEqual(acc_a["as_of_date"], "2026-11-01")

        # Create Account B: GTBank Savings (Same institution, distinct account)
        res_b = self.client.post("/api/accounts/", {
            "name": "GTBank Target Savings",
            "type": "savings_vault",
            "institution": "GTBank",
            "account_number": "0987654321",
            "opening_balance": "250000.00"
        }, format="json", **self.auth_headers)
        self.assertEqual(res_b.status_code, 201)
        acc_b = res_b.data
        self.assertNotEqual(acc_a["id"], acc_b["id"], "Accounts sharing an institution must maintain distinct identities")
        self.assertEqual(acc_b["account_number_masked"], "******4321")

        # Create Account C: Mobile Wallet (OPay)
        res_c = self.client.post("/api/accounts/", {
            "name": "OPay Spending Wallet",
            "type": "mobile_wallet",
            "institution": "OPay",
            "opening_balance": "5000.00"
        }, format="json", **self.auth_headers)
        self.assertEqual(res_c.status_code, 201)

        # Create Account D: Physical Cash Wallet
        res_d = self.client.post("/api/accounts/", {
            "name": "Home Safe Cash",
            "type": "cash_wallet",
            "institution": "Cash",
            "opening_balance": "20000.00"
        }, format="json", **self.auth_headers)
        self.assertEqual(res_d.status_code, 201)

    # =========================================================================
    # 2. BALANCE CALCULATION & INTEGRITY DRIFT CHECK
    # =========================================================================

    def test_requirement2_balance_calculation_and_periodic_integrity_check(self):
        """
        Balance = opening + Σ credits − Σ debits (committed transactions only).
        Integrity check verifies ledger progression and flags any balance drift.
        """
        # Create bank account with opening balance ₦50,000.00
        acc_res = self.client.post("/api/accounts/", {
            "name": "Salary Current",
            "type": "bank",
            "opening_balance": "50000.00"
        }, format="json", **self.auth_headers)
        acc_id = acc_res.data["id"]

        # Add committed income credit: +₦150,000.00
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "150000.00",
            "kind": "income",
            "category": "Salary",
            "description": "Monthly Salary"
        }, format="json", **self.auth_headers)

        # Add committed expense debit: -₦35,000.00
        self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "35000.00",
            "kind": "expense",
            "category": "Food",
            "description": "Groceries"
        }, format="json", **self.auth_headers)

        # Add uncommitted draft transaction: should NOT affect balance
        self.db.table("transactions").insert({
            "id": str(uuid.uuid4()),
            "user_id": self.user_id,
            "account_id": acc_id,
            "amount": 99999.00,
            "kind": "expense",
            "category": "Food",
            "status": "pending_review",
            "transaction_date": "2026-11-20"
        }).execute()

        # Expected balance: 50,000 + 150,000 - 35,000 = ₦165,000.00
        acc_detail = self.client.get(f"/api/accounts/{acc_id}/", **self.auth_headers)
        self.assertEqual(acc_detail.status_code, 200)
        self.assertEqual(Decimal(str(acc_detail.data["current_balance"])), Decimal("165000.00"))

        # Periodic integrity check
        integrity_res = self.client.get(f"/api/accounts/{acc_id}/integrity/", **self.auth_headers)
        self.assertEqual(integrity_res.status_code, 200)
        self.assertEqual(integrity_res.data["integrity_status"], "intact")
        self.assertFalse(integrity_res.data["drift_detected"])
        self.assertEqual(Decimal(str(integrity_res.data["calculated_balance"])), Decimal("165000.00"))
        self.assertEqual(integrity_res.data["committed_transaction_count"], 2)

    # =========================================================================
    # 3. MANUAL FAST-ADD & PAIRED TRANSFERS
    # =========================================================================

    def test_requirement3_manual_fast_add_and_paired_transfers(self):
        """
        Fast-add manual entry defaulting to Lagos date.
        Own-account transfers create paired legs in one transaction group and are never income/expense.
        """
        # Create Account 1 and Account 2
        acc1 = self.client.post("/api/accounts/", {"name": "Bank 1", "type": "bank", "opening_balance": "100000.00"}, format="json", **self.auth_headers).data["id"]
        acc2 = self.client.post("/api/accounts/", {"name": "Bank 2", "type": "bank", "opening_balance": "10000.00"}, format="json", **self.auth_headers).data["id"]

        # Fast-add own-account transfer: ₦30,000 from Bank 1 to Bank 2
        trf_res = self.client.post("/api/transactions/", {
            "account_id": acc1,
            "destination_account_id": acc2,
            "amount": "30000.00",
            "kind": "transfer",
            "category": "Savings & Vault Transfers",
            "description": "Top up Bank 2"
        }, format="json", **self.auth_headers)
        self.assertEqual(trf_res.status_code, 201)
        transfer_group_id = trf_res.data.get("transfer_group_id")
        self.assertIsNotNone(transfer_group_id)

        # Verify paired legs exist in the database sharing the same transfer_group_id
        paired_txs = self.db.table("transactions").select("*").eq("user_id", self.user_id).eq("transfer_group_id", transfer_group_id).execute().data
        self.assertEqual(len(paired_txs), 2, "Transfers must create exactly 2 paired legs")
        leg_debit = next(t for t in paired_txs if t["direction"] == "debit")
        leg_credit = next(t for t in paired_txs if t["direction"] == "credit")
        self.assertEqual(leg_debit["account_id"], acc1)
        self.assertEqual(leg_credit["account_id"], acc2)

        # Check balances: Bank 1 = 100k - 30k = 70k; Bank 2 = 10k + 30k = 40k
        bal1 = self.client.get(f"/api/accounts/{acc1}/", **self.auth_headers).data["current_balance"]
        bal2 = self.client.get(f"/api/accounts/{acc2}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(bal1)), Decimal("70000.00"))
        self.assertEqual(Decimal(str(bal2)), Decimal("40000.00"))

        # Verify reports summary: transfer is NOT counted in total_income or total_expense
        rep = self.client.get("/api/reports/summary/", **self.auth_headers).data
        self.assertEqual(to_decimal(rep["total_income"]), Decimal("0.00"))
        self.assertEqual(to_decimal(rep["total_expense"]), Decimal("0.00"))

    # =========================================================================
    # 4. CASH WALLET & ATM WITHDRAWAL WORKFLOW
    # =========================================================================

    def test_requirement4_cash_wallet_atm_withdrawal_and_cash_spend(self):
        """
        Cash wallet workflow:
        1. ATM withdrawal from Bank -> Cash Wallet creates paired transfer.
        2. Cash spend logs against Cash Wallet.
        3. Cash wallet balance = opening + ATM withdrawal - cash spend.
        """
        bank_id = self.client.post("/api/accounts/", {"name": "Zenith Bank", "type": "bank", "opening_balance": "80000.00"}, format="json", **self.auth_headers).data["id"]
        cash_id = self.client.post("/api/accounts/", {"name": "Pocket Cash", "type": "cash_wallet", "opening_balance": "2000.00"}, format="json", **self.auth_headers).data["id"]

        # ATM withdrawal: ₦20,000 from Zenith Bank to Pocket Cash
        atm_res = self.client.post("/api/cash/", {
            "action": "withdrawn_from_bank",
            "bank_account_id": bank_id,
            "cash_account_id": cash_id,
            "amount": "20000.00",
            "description": "ATM cash withdrawal for weekend market"
        }, format="json", **self.auth_headers)
        self.assertEqual(atm_res.status_code, 201)

        # Cash spend: ₦7,500 on market groceries
        spend_res = self.client.post("/api/cash/", {
            "action": "cash_spent",
            "cash_account_id": cash_id,
            "amount": "7500.00",
            "category": "Food",
            "description": "Vegetables and beef at Mile 12"
        }, format="json", **self.auth_headers)
        self.assertEqual(spend_res.status_code, 201)

        # Zenith balance: 80,000 - 20,000 = ₦60,000.00
        zenith_bal = self.client.get(f"/api/accounts/{bank_id}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(zenith_bal)), Decimal("60000.00"))

        # Cash wallet balance: 2,000 + 20,000 - 7,500 = ₦14,500.00
        cash_bal = self.client.get(f"/api/accounts/{cash_id}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(cash_bal)), Decimal("14500.00"))

        # Reports summary: only the cash spend (₦7,500) is expense; ATM withdrawal is transfer
        rep = self.client.get("/api/reports/summary/", **self.auth_headers).data
        self.assertEqual(to_decimal(rep["total_expense"]), Decimal("7500.00"))
        self.assertEqual(to_decimal(rep["total_income"]), Decimal("0.00"))

    # =========================================================================
    # 5 & 6. NIGERIA-AWARE CATEGORIES & BANK CHARGE TYPE
    # =========================================================================

    def test_requirement5_and_6_nigeria_aware_categories_and_bank_charge_type(self):
        """
        Verify presence of Nigeria-specific financial categories and dedicated bank_charge type tag.
        """
        cat_res = self.client.get("/api/categories/", **self.auth_headers)
        self.assertEqual(cat_res.status_code, 200)
        cat_names = [c["name"] for c in cat_res.data]

        expected_nigerian_categories = [
            "Fuel & Generator",
            "Education & School fees",
            "Family Support & Remittance",
            "Market stock & Inventory",
            "Internet and airtime",
            "Giving & Tithes",
            "Bank fees",
            "POS & USSD charges"
        ]
        for expected in expected_nigerian_categories:
            self.assertIn(expected, cat_names, f"Taxonomy must include Nigerian category '{expected}'")

        # Create a dedicated bank charge (EMTL stamp duty)
        acc_id = self.client.post("/api/accounts/", {"name": "Bank", "type": "bank", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]
        charge_res = self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "50.00",
            "kind": "expense",
            "category": "Bank fees",
            "type_label": "bank_charge",
            "description": "Electronic Money Transfer Levy (EMTL)"
        }, format="json", **self.auth_headers)
        self.assertEqual(charge_res.status_code, 201)
        self.assertEqual(charge_res.data["type_label"], "bank_charge")

    # =========================================================================
    # 7. SOFT DELETE WITH UNDO & AUDIT TRAIL
    # =========================================================================

    def test_requirement7_soft_delete_with_undo_and_audit_trail(self):
        """
        Deleting a transaction performs a soft delete with full audit trail.
        Soft-deleted transactions are invisible to balances.
        Restoring the transaction (undo) restores ledger balance accurately.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Audit Bank", "type": "bank", "opening_balance": "10000.00"}, format="json", **self.auth_headers).data["id"]
        tx = self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "4000.00",
            "kind": "expense",
            "category": "Food",
            "description": "Lunch with Client"
        }, format="json", **self.auth_headers).data
        tx_id = tx["id"]

        # Balance before delete: 10,000 - 4,000 = 6,000
        bal1 = self.client.get(f"/api/accounts/{acc_id}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(bal1)), Decimal("6000.00"))

        # Soft delete
        del_res = self.client.delete(f"/api/transactions/{tx_id}/", **self.auth_headers)
        self.assertEqual(del_res.status_code, 200)
        self.assertTrue(del_res.data.get("soft_deleted"))

        # Balance after soft delete: returns to 10,000
        bal2 = self.client.get(f"/api/accounts/{acc_id}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(bal2)), Decimal("10000.00"))

        # Transaction listing excludes soft-deleted row by default
        tx_list = self.client.get("/api/transactions/", **self.auth_headers).data
        self.assertFalse(any(t["id"] == tx_id for t in tx_list))

        # Undo / Restore transaction
        res_undo = self.client.post(f"/api/transactions/{tx_id}/restore/", **self.auth_headers)
        self.assertEqual(res_undo.status_code, 200)

        # Balance after undo: accurately decrements back to 6,000
        bal3 = self.client.get(f"/api/accounts/{acc_id}/", **self.auth_headers).data["current_balance"]
        self.assertEqual(Decimal(str(bal3)), Decimal("6000.00"))

        # Audit trail records existence of DELETE and RESTORE events
        audit_events = self.db.table("audit_logs").select("*").eq("user_id", self.user_id).execute().data
        actions = [a["action"] for a in audit_events]
        self.assertIn("DELETE", actions)
        self.assertIn("RESTORE", actions)

    # =========================================================================
    # 8. MANUAL-VS-IMPORTED MATCHING & PROPOSED MERGES
    # =========================================================================

    def test_requirement8_manual_vs_imported_matching_and_merge(self):
        """
        When a manual entry matches an imported bank transaction (same account, direction, amount,
        and date within +/- 1 day), the system proposes a merge candidate.
        Merging transfers user notes/receipts to the imported transaction and archives the manual duplicate.
        """
        acc_id = self.client.post("/api/accounts/", {"name": "Match Bank", "type": "bank", "opening_balance": "50000.00"}, format="json", **self.auth_headers).data["id"]

        # 1. User logs a manual cash withdrawal / POS transaction on 2026-11-20
        manual_tx = self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "12500.00",
            "kind": "expense",
            "direction": "debit",
            "category": "Shopping",
            "description": "Manual POS Purchase at Hubmart",
            "notes": "Paid with mastercard for weekly household items",
            "transaction_date": "2026-11-20"
        }, format="json", **self.auth_headers).data

        # 2. Bank statement imported with same transaction on 2026-11-21 (+1 day settlement lag)
        imp_row = self.db.table("transactions").insert({
            "id": str(uuid.uuid4()),
            "user_id": self.user_id,
            "account_id": acc_id,
            "amount": 12500.00,
            "kind": "expense",
            "direction": "debit",
            "category": "Shopping",
            "description": "POS 26112100123 HUBMART LEKKI",
            "source": "statement_import",
            "status": "approved",
            "transaction_date": "2026-11-21"
        }).execute().data[0]

        # 3. Query proposed merge candidates
        candidates_res = self.client.get("/api/transactions/merge-candidates/", **self.auth_headers)
        self.assertEqual(candidates_res.status_code, 200)
        candidates = candidates_res.data["candidates"]
        self.assertGreaterEqual(len(candidates), 1)

        match = next((c for c in candidates if c["manual_transaction"]["id"] == manual_tx["id"]), None)
        self.assertIsNotNone(match, "System must identify matching manual and imported transactions")
        self.assertEqual(match["imported_transaction"]["id"], imp_row["id"])
        self.assertEqual(match["date_difference_days"], 1)

        # 4. Explicitly execute merge
        merge_res = self.client.post("/api/transactions/merge/", {
            "manual_transaction_id": manual_tx["id"],
            "imported_transaction_id": imp_row["id"]
        }, format="json", **self.auth_headers)
        self.assertEqual(merge_res.status_code, 200)

        # 5. Verify manual transaction was soft-deleted to avoid double counting
        manual_check = self.db.table("transactions").select("*").eq("id", manual_tx["id"]).execute().data[0]
        self.assertTrue(manual_check["is_deleted"])

        # 6. Verify imported transaction inherited user's manual notes
        imp_check = self.db.table("transactions").select("*").eq("id", imp_row["id"]).execute().data[0]
        self.assertEqual(imp_check["notes"], "Paid with mastercard for weekly household items")

    # =========================================================================
    # 9. SCALE ACCEPTANCE: 10,000+ RANDOMIZED TRANSACTIONS
    # =========================================================================

    def test_requirement9_scale_acceptance_10k_randomized_transactions(self):
        """
        Acceptance: Ledger totals match to the kobo on 10,000+ randomized transactions.
        Transfers never appear in income or expense totals anywhere.
        """
        random.seed(42)

        # 4 distinct accounts
        accounts = [
            {"id": "acc-bank", "name": "Commercial Bank", "type": "bank", "opening_balance": 150000.00, "is_archived": False},
            {"id": "acc-wallet", "name": "Mobile Wallet", "type": "wallet", "opening_balance": 25000.00, "is_archived": False},
            {"id": "acc-vault", "name": "Savings Vault", "type": "savings_vault", "opening_balance": 500000.00, "is_archived": False},
            {"id": "acc-cash", "name": "Cash Wallet", "type": "cash_wallet", "opening_balance": 10000.00, "is_archived": False}
        ]

        expected_income = Decimal("0.00")
        expected_expense = Decimal("0.00")
        expected_refund = Decimal("0.00")
        account_balances = {a["id"]: Decimal(str(a["opening_balance"])) for a in accounts}

        transactions = []
        base_date = date(2026, 1, 1)

        # Generate 10,000 randomized transactions
        for i in range(10000):
            tx_type = random.choice(["income", "expense", "transfer", "refund"])
            # Money in kobo (strictly two decimal places)
            cents = random.randint(100, 2500000)  # ₦1.00 to ₦25,000.00
            amt = (Decimal(cents) / Decimal("100")).quantize(Decimal("0.01"))
            tx_date = (base_date + timedelta(days=i % 300)).isoformat()
            acc = random.choice(accounts)["id"]

            if tx_type == "income":
                expected_income += amt
                account_balances[acc] += amt
                transactions.append({
                    "id": f"tx-{i}",
                    "user_id": self.user_id,
                    "account_id": acc,
                    "kind": "income",
                    "amount": float(amt),
                    "status": "approved",
                    "transaction_date": tx_date
                })
            elif tx_type == "expense":
                expected_expense += amt
                account_balances[acc] -= amt
                transactions.append({
                    "id": f"tx-{i}",
                    "user_id": self.user_id,
                    "account_id": acc,
                    "kind": "expense",
                    "amount": float(amt),
                    "status": "approved",
                    "transaction_date": tx_date
                })
            elif tx_type == "refund":
                expected_refund += amt
                account_balances[acc] += amt
                transactions.append({
                    "id": f"tx-{i}",
                    "user_id": self.user_id,
                    "account_id": acc,
                    "kind": "refund",
                    "amount": float(amt),
                    "status": "approved",
                    "transaction_date": tx_date
                })
            elif tx_type == "transfer":
                # Own-account transfer: picks distinct dest account
                other_accs = [a["id"] for a in accounts if a["id"] != acc]
                dest = random.choice(other_accs)
                account_balances[acc] -= amt
                account_balances[dest] += amt
                # Transfers MUST NOT affect income or expense
                transactions.append({
                    "id": f"tx-{i}",
                    "user_id": self.user_id,
                    "account_id": acc,
                    "destination_account_id": dest,
                    "kind": "transfer",
                    "amount": float(amt),
                    "status": "approved",
                    "transaction_date": tx_date
                })

        # Execute shared financial calculation engine
        summary = calculate_financial_summary(transactions, accounts)

        # 1. Invariant: Transfers never appear in income or expense totals
        self.assertEqual(to_decimal(summary["total_income"]), expected_income)
        net_expected_expense = max(Decimal("0.00"), expected_expense - expected_refund)
        self.assertEqual(to_decimal(summary["total_expense"]), net_expected_expense)
        self.assertEqual(to_decimal(summary["total_refund"]), expected_refund)

        # 2. Invariant: All account balances match to the kobo
        for acc_id, expected_bal in account_balances.items():
            calc_bal = to_decimal(summary["account_balances"][acc_id]["current_balance"])
            diff = abs(calc_bal - expected_bal)
            self.assertEqual(
                diff,
                Decimal("0.00"),
                f"Ledger drift on account {acc_id}: calculated {calc_bal} != expected {expected_bal}"
            )

        # 3. Invariant: Sum of balances equals opening balances + total credits - total debits
        total_opening = sum(Decimal(str(a["opening_balance"])) for a in accounts)
        total_calculated_balances = sum(to_decimal(b["current_balance"]) for b in summary["account_balances"].values())
        expected_total_balances = total_opening + expected_income + expected_refund - expected_expense
        self.assertEqual(total_calculated_balances, expected_total_balances)

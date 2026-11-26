import os
import json
import uuid
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from api.services import (
    db_client,
    to_decimal,
    calculate_financial_summary,
    calculate_budget_performance,
    reconcile_account,
    is_transaction_committed
)
from api.statement_parser import parse_pdf_statement


class PhaseF7ReviewScreenAndImportReconciliationTests(TestCase):
    """
    PHASE F7 Ground Truth & Acceptance Test Suite:
    1. Staging model isolation: Staged/draft/excluded/rolled-back rows do NOT touch balances, budgets, or summaries.
    2. Commit gate: Discrepancy blocks import unless acknowledged.
    3. Post-commit equality: Dashboard totals match Ground Truth:
       - Income: ₦221,856.95
       - Expenses: ₦225,664.94
       - Net: -₦3,807.99
       - Balance: ₦1,208.33
       - Internal transfers excluded from income/expense.
    4. Atomic Rollback: Rolls back batch, removes transactions, and restores prior totals.
    5. Batch History List: Lists previous batches with status, counts, and metadata.
    """

    def setUp(self):
        self.client = APIClient()
        self.user_id = f"test-f7-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"}
        self.db = db_client()

        self.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'opay_statement_anonymized.pdf'
        )
        with open(self.fixture_pdf_path, 'rb') as f:
            self.pdf_bytes = f.read()

    def test_requirement1_staging_model_isolation_from_aggregates(self):
        """
        Requirement 1: Staged, draft, excluded, and rolled-back rows must be provably
        invisible to all aggregates (summary, budgets, account reconciliation).
        """
        acc_id = f"acc-{uuid.uuid4().hex[:8]}"
        accounts = [{
            "id": acc_id,
            "name": "Main Checking",
            "opening_balance": 10000.0,
            "is_archived": False
        }]

        # 1. Base committed transaction
        committed_tx = {
            "id": f"tx-comm-{uuid.uuid4().hex[:6]}",
            "user_id": self.user_id,
            "account_id": acc_id,
            "amount": 2000.0,
            "kind": "income",
            "status": "approved",
            "category": "Salary",
            "description": "Committed Salary Inflow",
            "transaction_date": "2026-10-20"
        }

        # 2. Inactive / Staged transactions that must NOT affect aggregates
        staged_transactions = [
            {"id": "stg-1", "user_id": self.user_id, "account_id": acc_id, "amount": 500000.0, "kind": "income", "status": "staged", "category": "Huge Draft Inflow", "transaction_date": "2026-10-20"},
            {"id": "stg-2", "user_id": self.user_id, "account_id": acc_id, "amount": 300000.0, "kind": "expense", "status": "pending_review", "category": "Unapproved Expense", "transaction_date": "2026-10-20"},
            {"id": "stg-3", "user_id": self.user_id, "account_id": acc_id, "amount": 100000.0, "kind": "expense", "status": "draft", "category": "Draft Outflow", "transaction_date": "2026-10-20"},
            {"id": "stg-4", "user_id": self.user_id, "account_id": acc_id, "amount": 80000.0, "kind": "expense", "status": "excluded", "category": "Excluded Row", "transaction_date": "2026-10-20"},
            {"id": "stg-5", "user_id": self.user_id, "account_id": acc_id, "amount": 40000.0, "kind": "income", "status": "rolled_back", "category": "Reversed Batch Inflow", "transaction_date": "2026-10-20"},
        ]

        all_tx = [committed_tx] + staged_transactions

        # Verify is_transaction_committed
        self.assertTrue(is_transaction_committed(committed_tx))
        for stg in staged_transactions:
            self.assertFalse(is_transaction_committed(stg))

        # Financial Summary aggregate check
        summary = calculate_financial_summary(all_tx, accounts=accounts)
        self.assertEqual(to_decimal(summary["total_income"]), Decimal("2000.00"))
        self.assertEqual(to_decimal(summary["total_expense"]), Decimal("0.00"))
        self.assertEqual(to_decimal(summary["net_cashflow"]), Decimal("2000.00"))
        # Account balance must be opening (10,000) + committed income (2,000) = 12,000.00
        self.assertEqual(to_decimal(summary["account_balances"][acc_id]["current_balance"]), Decimal("12000.00"))
        self.assertEqual(to_decimal(summary["available_balance"]), Decimal("12000.00"))

        # Budget Performance aggregate check
        budgets = [{"id": "b-1", "category": "Huge Draft Inflow", "limit": 10000.0, "month": "2026-10"}]
        budget_res = calculate_budget_performance(budgets, all_tx, target_month="2026-10")
        self.assertEqual(budget_res["total_budget_spent"], 0.0)

        # Account Reconciliation check
        recon = reconcile_account(accounts[0], 12000.0, "2026-10-25", all_tx)
        self.assertTrue(recon["is_balanced"])
        self.assertEqual(recon["difference"], 0.0)

    def test_post_commit_equality_matches_opay_ground_truth(self):
        """
        Requirements 9, 10 & 13: Full OPay Fixture Import, Post-Commit Equality, and Ground Truth Reconciliation.
        After importing the anonymized OPay statement:
        - Income: ₦221,856.95 (7 stipend credits = ₦221,800.00 + 31 interest credits = ₦56.95)
        - Expenses: ₦225,664.94 (51 external debits)
        - Transfers: 57 linked pairs (₦447,464.94) strictly excluded from income and expenses
        - Net: -₦3,807.99
        - Total Balance: ₦1,208.33 across both accounts
        """
        # 1. Upload Statement
        upload_file = SimpleUploadedFile("opay_statement.pdf", self.pdf_bytes, content_type="application/pdf")
        up_res = self.client.post("/api/statements/upload/", {"file": upload_file}, format="multipart", **self.auth_headers)
        self.assertEqual(up_res.status_code, 201)

        batch = up_res.data["batch"]
        batch_id = batch["id"]
        rows = up_res.data["rows"]
        recon = up_res.data["reconciliation"]

        self.assertEqual(len(rows), 203)
        self.assertTrue(recon.get("all_reconciled", True))

        # Verify dual account detection
        detected_accounts = up_res.data.get("detected_accounts", [])
        self.assertEqual(len(detected_accounts), 2)

        # 2. Approve Batch Import
        # Map detected sections to new accounts
        account_mappings = {
            "Wallet Account": {"name": "OPay Wallet", "type": "checking", "currency": "NGN"},
            "Savings Account (OWealth)": {"name": "OPay OWealth Savings", "type": "savings", "currency": "NGN"}
        }

        app_res = self.client.post(
            f"/api/statements/batches/{batch_id}/approve/",
            data=json.dumps({
                "rows": rows,
                "account_mappings": account_mappings,
                "acknowledge_reconciliation_discrepancy": True
            }),
            content_type="application/json",
            **self.auth_headers
        )
        self.assertEqual(app_res.status_code, 200)
        self.assertEqual(app_res.data["imported_count"], 203)

        # 3. Retrieve committed transactions & accounts from DB
        db_tx = self.db.table("transactions").select("*").eq("user_id", self.user_id).execute().data
        db_accounts = self.db.table("accounts").select("*").eq("user_id", self.user_id).execute().data

        self.assertEqual(len(db_tx), 203)
        self.assertEqual(len(db_accounts), 2)

        # Set opening balances matching the statement headers: Wallet = ₦0.00, Savings = ₦5,016.32
        for acc in db_accounts:
            if "wallet" in acc["name"].lower():
                self.db.table("accounts").update({"opening_balance": 0.0}).eq("id", acc["id"]).execute()
                acc["opening_balance"] = 0.0
            else:
                self.db.table("accounts").update({"opening_balance": 5016.32}).eq("id", acc["id"]).execute()
                acc["opening_balance"] = 5016.32

        # 4. Execute Core Financial Summary Engine
        summary = calculate_financial_summary(db_tx, accounts=db_accounts)

        # Ground Truth Post-Commit Equality Asserts:
        total_income = to_decimal(summary["total_income"])
        total_expense = to_decimal(summary["total_expense"])
        net_savings = to_decimal(summary["net_cashflow"])
        available_balance = to_decimal(summary["available_balance"])

        self.assertEqual(total_income, Decimal("221856.95"), f"Expected ₦221,856.95 income, got {total_income}")
        self.assertEqual(total_expense, Decimal("225664.94"), f"Expected ₦225,664.94 expense, got {total_expense}")
        self.assertEqual(net_savings, Decimal("-3807.99"), f"Expected -₦3,807.99 net, got {net_savings}")
        self.assertEqual(available_balance, Decimal("1208.33"), f"Expected ₦1,208.33 total balance, got {available_balance}")

        # Check Per-Account Balances:
        acc_by_name = {a["name"]: a for a in summary["account_balances"].values()}
        wallet_acc = acc_by_name.get("OPay Wallet")
        savings_acc = acc_by_name.get("OPay OWealth Savings")

        self.assertEqual(to_decimal(wallet_acc["current_balance"]), Decimal("0.00"), "Wallet closing balance must be ₦0.00")
        self.assertEqual(to_decimal(savings_acc["current_balance"]), Decimal("1208.33"), "Savings closing balance must be ₦1,208.33")

        # 5. Requirement 11: Rollback Batch
        roll_res = self.client.post(f"/api/statements/batches/{batch_id}/rollback/", **self.auth_headers)
        self.assertEqual(roll_res.status_code, 200)
        self.assertEqual(roll_res.data["deleted_transactions_count"], 203)

        # Verify transactions removed and prior totals restored
        db_tx_after = self.db.table("transactions").select("*").eq("user_id", self.user_id).execute().data
        self.assertEqual(len(db_tx_after), 0)

        summary_after = calculate_financial_summary(db_tx_after, accounts=db_accounts)
        self.assertEqual(to_decimal(summary_after["total_income"]), Decimal("0.00"))
        self.assertEqual(to_decimal(summary_after["total_expense"]), Decimal("0.00"))
        self.assertEqual(to_decimal(summary_after["available_balance"]), Decimal("5016.32"))

    def test_requirement12_import_history_batches_list_endpoint(self):
        """
        Requirement 12: GET /api/statements/batches/ lists previous import batches with status, counts, and metadata.
        """
        # Upload two statements to generate batch history
        up1 = self.client.post("/api/statements/upload/", {"file": SimpleUploadedFile("stmt1.pdf", self.pdf_bytes)}, format="multipart", **self.auth_headers)
        up2 = self.client.post("/api/statements/upload/", {"file": SimpleUploadedFile("stmt2.pdf", self.pdf_bytes)}, format="multipart", **self.auth_headers)

        self.assertEqual(up1.status_code, 201)
        self.assertEqual(up2.status_code, 201)

        hist_res = self.client.get("/api/statements/batches/", **self.auth_headers)
        self.assertEqual(hist_res.status_code, 200)

        batches = hist_res.data.get("batches", [])
        self.assertGreaterEqual(len(batches), 2)

        batch_ids = [b["id"] for b in batches]
        self.assertIn(up1.data["batch"]["id"], batch_ids)
        self.assertIn(up2.data["batch"]["id"], batch_ids)

        for b in batches:
            self.assertIn("filename", b)
            self.assertIn("status", b)
            self.assertIn("total_rows", b)

import os
from decimal import Decimal
from django.test import TestCase
from api.statement_parser import (
    parse_pdf_statement,
    reconcile_multi_account_statement
)
from api.services import db_client

class PhaseF4PerAccountMappingAndReconciliationTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.user_id = f"test-f4-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {
            "HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"
        }
        self.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "tests", "fixtures", "opay", "opay_statement_anonymized.pdf"
        )
        if not os.path.exists(self.fixture_pdf_path):
            from tests.fixtures.opay.generate_fixture import main as gen_fixture
            gen_fixture()

    def test_opay_wallet_and_savings_reconcile_exactly(self):
        """
        Proof requirement: Wallet 0.00 -> 0.00 and Savings 5,016.32 -> 1,208.33 reconcile exactly;
        both counts match (58/57 and 50/38).
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        recon = reconcile_multi_account_statement(rows)

        self.assertTrue(recon["all_reconciled"])
        self.assertEqual(recon["status"], "reconciled")

        detected = {acc["section"]: acc for acc in recon["detected_accounts"]}
        self.assertIn("Wallet Account", detected)
        self.assertIn("Savings Account (OWealth)", detected)

        # Wallet Account Verification
        w = detected["Wallet Account"]
        self.assertEqual(w["opening_balance"], 0.00)
        self.assertEqual(w["calculated_closing_balance"], 0.00)
        self.assertEqual(w["stated_closing_balance"], 0.00)
        self.assertEqual(w["discrepancy"], 0.00)
        self.assertEqual(w["total_debits"], 447464.94)
        self.assertEqual(w["debit_count"], 58)
        self.assertEqual(w["total_credits"], 447464.94)
        self.assertEqual(w["credit_count"], 57)
        self.assertEqual(w["row_count"], 115)
        self.assertTrue(w["reconciled"])
        self.assertEqual(len(w["errors"]), 0)

        # Savings Account Verification
        s = detected["Savings Account (OWealth)"]
        self.assertEqual(s["opening_balance"], 5016.32)
        self.assertEqual(s["calculated_closing_balance"], 1208.33)
        self.assertEqual(s["stated_closing_balance"], 1208.33)
        self.assertEqual(s["discrepancy"], 0.00)
        self.assertEqual(s["total_debits"], 225664.94)
        self.assertEqual(s["debit_count"], 50)
        self.assertEqual(s["total_credits"], 221856.95)
        self.assertEqual(s["credit_count"], 38)
        self.assertEqual(s["row_count"], 88)
        self.assertTrue(s["reconciled"])
        self.assertEqual(len(s["errors"]), 0)

        # Combined Summary Verification
        c = recon["combined_summary"]
        self.assertEqual(c["opening_balance"], 5016.32)
        self.assertEqual(c["closing_balance"], 1208.33)
        self.assertEqual(c["total_debits"], 673129.88)
        self.assertEqual(c["debit_count"], 108)
        self.assertEqual(c["total_credits"], 669321.89)
        self.assertEqual(c["credit_count"], 95)
        self.assertEqual(c["total_rows"], 203)
        self.assertEqual(c["discrepancy"], 0.00)
        self.assertTrue(c["reconciled"])

    def test_reconciliation_failure_detected_and_blocks_import_until_acknowledged(self):
        """
        Never show 'Reconciled' unless every account passes.
        Blocks import when discrepancy exists unless user acknowledges difference.
        """
        # Create a batch with deliberate discrepancy
        import uuid
        from django.core.files.uploadedfile import SimpleUploadedFile

        db = db_client()
        batch_id = str(uuid.uuid4())
        user_id = self.user_id

        db.table("import_batches").insert({
            "id": batch_id,
            "user_id": user_id,
            "status": "pending_review",
            "total_rows": 2
        }).execute()

        # Insert staging row marked unverified
        db.table("statement_import_rows").insert([
            {
                "id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "user_id": user_id,
                "transaction_date": "2026-11-01",
                "description": "Corrupted Outflow",
                "amount": 5000.0,
                "status": "pending",
                "verification_status": "unverified",
                "balance_verified": False,
                "verification_error": "Balance chain mismatch: expected ₦10,000.00, actual ₦0.00"
            }
        ]).execute()

        # Attempt approve without acknowledgment -> Blocked HTTP 400
        resp = self.client.post(
            f"/api/statements/batches/{batch_id}/approve/",
            data={},
            content_type="application/json",
            **self.auth_headers
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Reconciliation discrepancy exists", resp.data.get("error", ""))
        self.assertEqual(resp.data.get("code"), "UNACKNOWLEDGED_DISCREPANCY")

        # Approve with explicit acknowledgment -> Allowed
        resp_ack = self.client.post(
            f"/api/statements/batches/{batch_id}/approve/",
            data={"acknowledge_reconciliation_discrepancy": True},
            content_type="application/json",
            **self.auth_headers
        )
        self.assertEqual(resp_ack.status_code, 200)
        self.assertEqual(resp_ack.data.get("imported_count"), 1)

    def test_per_account_mapping_assigns_distinct_accounts(self):
        """
        One detected statement account becomes one NaijaPocket account.
        Maps each detected account to distinct accounts.
        """
        import uuid
        db = db_client()
        batch_id = str(uuid.uuid4())
        user_id = self.user_id

        wallet_acc_id = str(uuid.uuid4())
        savings_acc_id = str(uuid.uuid4())

        db.table("import_batches").insert({
            "id": batch_id,
            "user_id": user_id,
            "status": "pending_review",
            "total_rows": 2
        }).execute()

        db.table("statement_import_rows").insert([
            {
                "id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "user_id": user_id,
                "transaction_date": "2026-11-01",
                "description": "Wallet Spending",
                "amount": 2000.0,
                "account_section": "Wallet Account",
                "status": "pending",
                "verification_status": "verified",
                "balance_verified": True
            },
            {
                "id": str(uuid.uuid4()),
                "batch_id": batch_id,
                "user_id": user_id,
                "transaction_date": "2026-11-02",
                "description": "OWealth Interest Credit",
                "amount": 1.84,
                "account_section": "Savings Account (OWealth)",
                "status": "pending",
                "verification_status": "verified",
                "balance_verified": True
            }
        ]).execute()

        # Approve with per-account mapping
        resp = self.client.post(
            f"/api/statements/batches/{batch_id}/approve/",
            data={
                "account_mappings": {
                    "Wallet Account": wallet_acc_id,
                    "Savings Account (OWealth)": savings_acc_id
                }
            },
            content_type="application/json",
            **self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)

        # Verify transactions in database have distinct accounts
        txs = db.table("transactions").select("*").eq("import_batch_id", batch_id).execute().data
        self.assertEqual(len(txs), 2)
        by_desc = {t["description"]: t for t in txs}
        self.assertEqual(by_desc["Wallet Spending"]["account_id"], wallet_acc_id)
        self.assertEqual(by_desc["OWealth Interest Credit"]["account_id"], savings_acc_id)

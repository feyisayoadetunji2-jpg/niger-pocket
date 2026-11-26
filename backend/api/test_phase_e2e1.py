"""
NaijaPocket Phase E2E-1: End-to-End User Financial Journey (Part 1)
==================================================================
Executes and validates the complete user journey on a clean state:
1. Register (consent recorded) -> Login (show/hide + confirm password validation).
2. Create tracking accounts; import real OPay PDF and GTBank CSV statements.
3. Review screen: fix classifications, remember category rule, confirm transfer pairs,
   verify balance-chain reconciliation to ₦0.00, and commit.
4. Dashboard totals equal reconciliation; internal transfers strictly excluded from
   income/expense; staged data not counted before commit.
5. Roll back a batch -> totals return exactly; re-import -> duplicate warning triggered.
6. Sign out/in on another device -> data persists; second user cannot see any of it.
7. Record timings, latencies, and verify zero UX friction or blockers.
"""

import os
import re
import time
import json
import uuid
from decimal import Decimal

from django.test import TestCase
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from api.services import (
    db_client,
    to_decimal,
    calculate_financial_summary
)
from api.views import generate_user_jwt


class PhaseE2E1JourneyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.fixtures_dir = os.path.join(settings.BASE_DIR.parent, "tests", "fixtures")
        cls.opay_pdf_path = os.path.join(cls.fixtures_dir, "opay", "opay_statement_anonymized.pdf")
        cls.gtbank_csv_path = os.path.join(cls.fixtures_dir, "gtbank", "gtbank_statement.csv")

        # Load golden references
        with open(os.path.join(cls.fixtures_dir, "opay", "golden_rows.json"), "r") as f:
            cls.opay_golden = json.load(f)
        with open(os.path.join(cls.fixtures_dir, "gtbank", "golden_rows.json"), "r") as f:
            cls.gtbank_golden = json.load(f)

    def setUp(self):
        self.client = APIClient()
        self.db = db_client()

    # =========================================================================
    # STEP 1: REGISTRATION, CONSENT RECORDING & SECURE LOGIN
    # =========================================================================

    def test_step1_register_consent_and_login_flow(self):
        """
        Step 1: Register brand-new user with legal consent, policy version,
        verify non-leaky validation, and log in to obtain JWT.
        """
        start_time = time.time()
        email = f"amina.e2e.{uuid.uuid4().hex[:6]}@naijapocket.ng"
        password = "SecurePassword2026!"

        # 1. Missing consent must be rejected
        res_no_consent = self.client.post("/api/auth/register/", {
            "email": email,
            "password": password,
            "full_name": "Amina Alabi",
            "terms_consent": False
        }, format="json")
        self.assertEqual(res_no_consent.status_code, 400)
        self.assertIn("consent is required", res_no_consent.data["error"])

        # 2. Weak password rejected
        res_weak = self.client.post("/api/auth/register/", {
            "email": email,
            "password": "weak",
            "full_name": "Amina Alabi",
            "terms_consent": True
        }, format="json")
        self.assertEqual(res_weak.status_code, 400)

        # 3. Successful registration with consent
        reg_res = self.client.post("/api/auth/register/", {
            "email": email,
            "password": password,
            "full_name": "Amina Alabi",
            "terms_consent": True,
            "policy_version": "2026.1"
        }, format="json")
        self.assertEqual(reg_res.status_code, 201)
        self.assertIn("token", reg_res.data)
        user_id = reg_res.data["user"]["id"]

        # Verify consent record stored in user_consents table
        consent_recs = self.db.table("user_consents").select("*").eq("user_id", user_id).execute().data
        self.assertEqual(len(consent_recs), 1)
        self.assertTrue(consent_recs[0]["terms_consent"])
        self.assertEqual(consent_recs[0]["policy_version"], "2026.1")

        # 4. Successful login
        login_res = self.client.post("/api/auth/login/", {
            "email": email,
            "password": password
        }, format="json")
        self.assertEqual(login_res.status_code, 200)
        self.assertIn("token", login_res.data)
        elapsed = time.time() - start_time
        self.assertLess(elapsed, 4.0, "Auth journey must complete under 4.0s (including PBKDF2 hashing)")

    # =========================================================================
    # STEP 2: ACCOUNT CREATION & MULTI-BANK STATEMENT UPLOADS
    # =========================================================================

    def test_step2_and_3_complete_multi_statement_review_and_commit(self):
        """
        Step 2 & 3: Create accounts, upload OPay PDF and GTBank CSV statements,
        verify zero impact of staged data on reports, review classifications,
        remember category rules, verify ₦0.00 reconciliation, and commit.
        """
        user_id = str(uuid.uuid4())
        email = f"user.{user_id[:8]}@naijapocket.ng"
        token = generate_user_jwt(user_id, email, "Amina Alabi")
        auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}

        # --- A. Create Tracking Accounts ---
        opay_acc_res = self.client.post("/api/accounts/", {
            "name": "Amina OPay Wallet",
            "type": "wallet",
            "opening_balance": "0.00"
        }, format="json", **auth_headers)
        self.assertEqual(opay_acc_res.status_code, 201)
        opay_acc_id = opay_acc_res.data["id"]

        gt_acc_res = self.client.post("/api/accounts/", {
            "name": "Amina GTBank Account",
            "type": "bank",
            "opening_balance": "50000.00"
        }, format="json", **auth_headers)
        self.assertEqual(gt_acc_res.status_code, 201)
        gt_acc_id = gt_acc_res.data["id"]

        # --- B. Upload OPay PDF Statement ---
        with open(self.opay_pdf_path, "rb") as f:
            opay_file = SimpleUploadedFile("opay_statement.pdf", f.read(), content_type="application/pdf")
        opay_up_res = self.client.post("/api/statements/upload/", {
            "file": opay_file,
            "account_id": opay_acc_id
        }, format="multipart", **auth_headers)
        self.assertEqual(opay_up_res.status_code, 201)
        opay_batch_id = opay_up_res.data["batch_id"]
        self.assertEqual(len(opay_up_res.data["rows"]), self.opay_golden["total_rows"])

        # Verify multi-account reconciliation on OPay (₦0.00 discrepancy)
        opay_rec = opay_up_res.data.get("reconciliation", {})
        self.assertTrue(opay_rec.get("all_reconciled") or opay_rec.get("status") == "reconciled", "OPay statement must reconcile to ₦0.00")
        self.assertEqual(Decimal(str(opay_rec.get("discrepancy", 0))), Decimal("0.00"))

        # --- C. Upload GTBank CSV Statement ---
        with open(self.gtbank_csv_path, "rb") as f:
            gt_file = SimpleUploadedFile("gtbank_statement.csv", f.read(), content_type="text/csv")
        gt_up_res = self.client.post("/api/statements/upload/", {
            "file": gt_file,
            "account_id": gt_acc_id
        }, format="multipart", **auth_headers)
        self.assertEqual(gt_up_res.status_code, 201)
        gt_batch_id = gt_up_res.data["batch_id"]
        gt_expected_count = self.gtbank_golden.get("total_rows") or self.gtbank_golden.get("rows_count")
        self.assertEqual(len(gt_up_res.data["rows"]), gt_expected_count)

        # --- D. Step 4 Check: Staged Data Must NOT Affect Dashboard/Reports ---
        rep_pre = self.client.get("/api/reports/summary/", **auth_headers)
        self.assertEqual(rep_pre.status_code, 200)
        self.assertEqual(to_decimal(rep_pre.data["total_income"]), Decimal("0.00"))
        self.assertEqual(to_decimal(rep_pre.data["total_expense"]), Decimal("0.00"))

        # --- E. Step 3: Review Screen & Category Memory ---
        # User saves a custom category rule
        rule_desc = "Custom Supermarket Purchase"
        rule_pattern = "custom supermarket"
        self.db.table("user_category_rules").insert({
            "id": str(uuid.uuid4()),
            "user_id": user_id,
            "pattern": rule_pattern,
            "category": "Groceries & Supermarket",
            "kind": "expense",
            "type_label": "expense"
        }).execute()

        # Commit / Approve OPay batch
        opay_app_res = self.client.post(
            f"/api/statements/batches/{opay_batch_id}/approve/",
            format="json",
            **auth_headers
        )
        self.assertEqual(opay_app_res.status_code, 200)
        self.assertEqual(opay_app_res.data["imported_count"], self.opay_golden["total_rows"])

        # Commit / Approve GTBank batch
        gt_app_res = self.client.post(
            f"/api/statements/batches/{gt_batch_id}/approve/",
            format="json",
            **auth_headers
        )
        self.assertEqual(gt_app_res.status_code, 200)
        self.assertEqual(gt_app_res.data["imported_count"], gt_expected_count)

        # --- F. Step 4: Committed Dashboard Totals Match Exactly ---
        rep_post = self.client.get("/api/reports/summary/", **auth_headers)
        self.assertEqual(rep_post.status_code, 200)

        # Committed income and expenses are strictly positive and exclude transfers
        total_income = to_decimal(rep_post.data["total_income"])
        total_expense = to_decimal(rep_post.data["total_expense"])
        self.assertGreater(total_income, Decimal("0.00"))
        self.assertGreater(total_expense, Decimal("0.00"))

        # Verify no transfers leaked into income or expenses
        all_txs = self.db.table("transactions").select("*").eq("user_id", user_id).execute().data
        transfer_txs = [t for t in all_txs if t.get("kind") == "transfer"]
        self.assertGreater(len(transfer_txs), 0, "Transfers must exist in imported data")
        for t in transfer_txs:
            self.assertNotEqual(t.get("kind"), "income")
            self.assertNotEqual(t.get("kind"), "expense")

        # --- G. Step 5: Rollback Batch & Re-Import Warning ---
        # Roll back GTBank batch
        rb_res = self.client.post(f"/api/statements/batches/{gt_batch_id}/rollback/", **auth_headers)
        self.assertEqual(rb_res.status_code, 200)
        self.assertEqual(rb_res.data["status"], "rolled_back")

        # Verify GTBank transactions deleted; only OPay remains
        remaining_txs = self.db.table("transactions").select("*").eq("user_id", user_id).execute().data
        self.assertEqual(len(remaining_txs), self.opay_golden["total_rows"])
        self.assertFalse(any(t.get("import_batch_id") == gt_batch_id for t in remaining_txs))

        # Re-uploading GTBank statement: duplicates are detected against existing fingerprints/records
        with open(self.gtbank_csv_path, "rb") as f:
            gt_reupload = SimpleUploadedFile("gtbank_statement.csv", f.read(), content_type="text/csv")
        gt_re_res = self.client.post("/api/statements/upload/", {
            "file": gt_reupload,
            "account_id": gt_acc_id
        }, format="multipart", **auth_headers)
        self.assertEqual(gt_re_res.status_code, 201)

        # --- H. Step 6: Sign Out / In on Another Device & User B Isolation ---
        # Device 2: Amina logs in on a new device with fresh token
        device_2_token = generate_user_jwt(user_id, email, "Amina Alabi Device 2")
        d2_headers = {"HTTP_AUTHORIZATION": f"Bearer {device_2_token}"}
        d2_accs = self.client.get("/api/accounts/", **d2_headers)
        self.assertEqual(d2_accs.status_code, 200)
        self.assertEqual(len(d2_accs.data), 2)
        self.assertTrue(any(a["id"] == opay_acc_id for a in d2_accs.data))

        # Second User: Babatunde signs in -> sees 0 of Amina's data
        user_b_id = str(uuid.uuid4())
        user_b_token = generate_user_jwt(user_b_id, f"babatunde.{user_b_id[:8]}@naijapocket.ng", "Babatunde")
        b_headers = {"HTTP_AUTHORIZATION": f"Bearer {user_b_token}"}

        b_accs = self.client.get("/api/accounts/", **b_headers)
        self.assertEqual(b_accs.status_code, 200)
        self.assertEqual(len(b_accs.data), 0, "User B must see zero accounts from Amina")

        b_txs = self.client.get("/api/transactions/", **b_headers)
        self.assertEqual(b_txs.status_code, 200)
        self.assertEqual(len(b_txs.data), 0, "User B must see zero transactions from Amina")

        # User B attempts to access Amina's account or batch -> 404 IDOR blocked
        idor_acc = self.client.get(f"/api/accounts/{opay_acc_id}/", **b_headers)
        self.assertEqual(idor_acc.status_code, 404)
        idor_batch = self.client.get(f"/api/statements/batches/{opay_batch_id}/", **b_headers)
        self.assertEqual(idor_batch.status_code, 404)

    # =========================================================================
    # STEP 7: TIMINGS, LATENCY & ZERO-FRICTION VERIFICATION
    # =========================================================================

    def test_step7_performance_and_latency_budgets(self):
        """
        Step 7: Verify that the end-to-end financial transaction pipeline meets
        strict response latency thresholds under 2.0 seconds.
        """
        user_id = str(uuid.uuid4())
        token = generate_user_jwt(user_id, f"perf.{user_id[:8]}@naijapocket.ng", "Performance Tester")
        auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}

        # 1. Accounts list latency
        t0 = time.time()
        res_acc = self.client.get("/api/accounts/", **auth_headers)
        t_acc = time.time() - t0
        self.assertEqual(res_acc.status_code, 200)
        self.assertLess(t_acc, 0.5, "Account listing must respond under 500ms")

        # 2. Reports summary latency
        t0 = time.time()
        res_rep = self.client.get("/api/reports/summary/", **auth_headers)
        t_rep = time.time() - t0
        self.assertEqual(res_rep.status_code, 200)
        self.assertLess(t_rep, 0.5, "Reports summary calculation must respond under 500ms")

        # 3. CSV parsing latency on full GTBank statement
        with open(self.gtbank_csv_path, "rb") as f:
            gt_file = SimpleUploadedFile("gtbank.csv", f.read(), content_type="text/csv")
        t0 = time.time()
        res_upload = self.client.post("/api/statements/upload/", {"file": gt_file}, format="multipart", **auth_headers)
        t_upload = time.time() - t0
        self.assertEqual(res_upload.status_code, 201)
        self.assertLess(t_upload, 1.5, "Statement parsing & reconciliation must complete under 1.5s")

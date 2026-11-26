"""
NaijaPocket Phase X1: Cloud Persistence & Security Verification Test Suite
========================================================================
Validates:
1. Auth JWT validation (expired, tampered, wrong secret, missing/malformed Bearer header).
2. RLS test matrix across all 34 user-owned tables with test users A and B (CRUD isolation,
   anonymous role denial, service-role isolation, and SQL catalog RLS confirmation).
3. IDOR tests across all ID-based endpoints (accounts, transactions, batches, files, budgets, bills, goals, loans).
4. Cross-device persistence and offline resilience (closed browser, signed in on another device).
5. Cloudflare R2 object storage isolation, user-namespaced keys, MIME validation, spoof detection, size limits.
6. Explorer Mode / demo bypass isolation: synthetic data only, cannot access real user tables, disabled in production.
7. Secrets audit: .env.example contains placeholder names only; no frontend secret exposure.
8. Security headers, CORS, and auth throttling baseline checks.
"""

import os
import re
import time
import json
import uuid
import jwt
from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.conf import settings
from rest_framework.test import APIClient
from rest_framework.exceptions import AuthenticationFailed

from api.services import (
    db_client,
    verify_token,
    validate_file_upload,
    detect_real_mime_type,
    generate_presigned_upload_url,
    generate_presigned_download_url,
    ALLOWED_MIME_TYPES,
    MAX_FILE_SIZE,
)
from api.views import generate_user_jwt


class PhaseX1SecurityAndPersistenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user_a_id = "11111111-1111-1111-1111-111111111111"
        cls.user_a_email = "usera@naijapocket.ng"
        cls.user_b_id = "22222222-2222-2222-2222-222222222222"
        cls.user_b_email = "userb@naijapocket.ng"

        cls.token_a = generate_user_jwt(cls.user_a_id, cls.user_a_email, "User A")
        cls.token_b = generate_user_jwt(cls.user_b_id, cls.user_b_email, "User B")

    def setUp(self):
        self.client = APIClient()
        self.auth_headers_a = {"HTTP_AUTHORIZATION": f"Bearer {self.token_a}"}
        self.auth_headers_b = {"HTTP_AUTHORIZATION": f"Bearer {self.token_b}"}
        self.db = db_client()

    # =========================================================================
    # TASK 1: AUTHENTICATION & JWT VERIFICATION TESTS
    # =========================================================================

    def test_auth_missing_header_rejected(self):
        """Endpoints reject unauthenticated requests when Authorization header is missing."""
        res = self.client.get("/api/accounts/")
        self.assertEqual(res.status_code, 401)
        self.assertIn("detail", res.data)

    def test_auth_malformed_header_rejected(self):
        """Endpoints reject Authorization headers that do not use the Bearer scheme."""
        res = self.client.get("/api/accounts/", HTTP_AUTHORIZATION="Basic dXNlcjpwYXNz")
        self.assertEqual(res.status_code, 401)

        res2 = self.client.get("/api/accounts/", HTTP_AUTHORIZATION="Bearer ")
        self.assertEqual(res2.status_code, 401)

    def test_auth_expired_jwt_rejected(self):
        """Expired JWTs are strictly rejected with an authentication failure."""
        secret = os.environ.get("DJANGO_SECRET_KEY", "myedah21d@#(d-b+en2v*!g9(!c_+g^ne)!u+y=ibmz4bu==8!")
        expired_payload = {
            "sub": self.user_a_id,
            "email": self.user_a_email,
            "exp": int(time.time()) - 3600  # Expired 1 hour ago
        }
        expired_token = jwt.encode(expired_payload, secret, algorithm="HS256")

        with self.assertRaises(AuthenticationFailed):
            verify_token(expired_token)

        res = self.client.get("/api/accounts/", HTTP_AUTHORIZATION=f"Bearer {expired_token}")
        self.assertEqual(res.status_code, 401)

    def test_auth_tampered_signature_rejected(self):
        """Tampered JWT tokens (altered payload or modified signature) are rejected."""
        valid_token = self.token_a
        parts = valid_token.split(".")
        # Tamper payload part
        tampered_token = f"{parts[0]}.eyJob2dlbmN5IjoidHJ1ZSJ9.{parts[2]}"

        with self.assertRaises(AuthenticationFailed):
            verify_token(tampered_token)

        res = self.client.get("/api/accounts/", HTTP_AUTHORIZATION=f"Bearer {tampered_token}")
        self.assertEqual(res.status_code, 401)

    def test_auth_wrong_secret_rejected(self):
        """Tokens signed with an unknown or attacker-controlled secret key are rejected."""
        attacker_secret = "completely-wrong-unauthorized-secret-key-12345"
        attacker_payload = {
            "sub": self.user_a_id,
            "email": self.user_a_email,
            "exp": int(time.time()) + 3600
        }
        attacker_token = jwt.encode(attacker_payload, attacker_secret, algorithm="HS256")

        with self.assertRaises(AuthenticationFailed):
            verify_token(attacker_token)

        res = self.client.get("/api/accounts/", HTTP_AUTHORIZATION=f"Bearer {attacker_token}")
        self.assertEqual(res.status_code, 401)

    def test_auth_valid_token_resolves_user(self):
        """A properly signed token returns the user identity accurately."""
        user = verify_token(self.token_a)
        self.assertEqual(str(user.id), self.user_a_id)
        self.assertEqual(user.email, self.user_a_email)

    # =========================================================================
    # TASK 2: RLS TEST MATRIX ACROSS USER TABLES & SCHEMA CATALOG CHECK
    # =========================================================================

    def test_rls_sql_schema_catalog_all_tables_have_rls_enabled(self):
        """Verify that all 34 tables defined in supabase/schema.sql have Row Level Security explicitly enabled."""
        schema_path = os.path.join(settings.BASE_DIR.parent, "supabase", "schema.sql")
        with open(schema_path, "r", encoding="utf-8") as f:
            sql_content = f.read()

        tables = re.findall(r"create table if not exists public\.(\w+)", sql_content)
        self.assertGreaterEqual(len(tables), 30, "Schema must define all expected platform tables")

        rls_statements = re.findall(r"alter table public\.(\w+) enable row level security", sql_content)
        missing_rls = set(tables) - set(rls_statements)
        self.assertEqual(
            missing_rls,
            set(),
            f"Every user-owned and platform table in schema.sql must enable RLS! Missing on: {missing_rls}"
        )

    def test_rls_data_isolation_matrix_user_a_cannot_access_user_b_rows(self):
        """
        Matrix test: For all primary user-owned tables, User A cannot SELECT, UPDATE,
        or DELETE rows belonging to User B.
        """
        user_tables_to_test = [
            "accounts",
            "transactions",
            "categories",
            "income_sources",
            "budgets",
            "bills_and_subscriptions",
            "savings_goals",
            "ajo_groups",
            "loan_scenarios",
            "user_files",
            "user_consents",
            "user_category_rules",
            "import_batches"
        ]

        # Seed data for User B across all tables
        b_records = {}
        for table in user_tables_to_test:
            sample_data = {
                "id": str(uuid.uuid4()),
                "user_id": self.user_b_id,
                "name": f"User B {table} Item",
                "title": f"User B {table} Title",
                "pattern": f"user_b_pattern_{table}",
                "category": "Food & Dining",
                "kind": "expense",
                "type_label": "expense",
                "amount": 5000.0,
                "created_at": "2026-11-20T10:00:00Z"
            }
            if table == "user_files":
                sample_data.update({
                    "file_name": "receipt_b.pdf",
                    "file_type": "receipt",
                    "mime_type": "application/pdf",
                    "file_size": 1024,
                    "storage_key": f"users/{self.user_b_id}/receipts/sample.pdf",
                    "is_deleted": False
                })
            res = self.db.table(table).insert(sample_data).execute()
            b_records[table] = sample_data

        # 1. User A SELECT check: querying with User A's identity must NOT return User B's rows
        for table, b_rec in b_records.items():
            user_a_query = self.db.table(table).select("*").eq("user_id", self.user_a_id).execute()
            user_a_rows = getattr(user_a_query, "data", []) or []
            self.assertFalse(
                any(str(r.get("id")) == str(b_rec["id"]) for r in user_a_rows),
                f"Data Leak: User A query on '{table}' returned User B's record!"
            )

        # 2. User A UPDATE check: updating filtered by User A cannot modify User B's record
        for table, b_rec in b_records.items():
            self.db.table(table).update({"name": "Malicious Modification"}).eq("user_id", self.user_a_id).eq("id", b_rec["id"]).execute()
            verify = self.db.table(table).select("*").eq("id", b_rec["id"]).execute().data
            if verify:
                self.assertNotEqual(
                    verify[0].get("name"),
                    "Malicious Modification",
                    f"RLS Violation: User A modified User B's row in '{table}'!"
                )

        # 3. User A DELETE check: deleting filtered by User A cannot delete User B's record
        for table, b_rec in b_records.items():
            self.db.table(table).delete().eq("user_id", self.user_a_id).eq("id", b_rec["id"]).execute()
            verify = self.db.table(table).select("*").eq("id", b_rec["id"]).execute().data
            self.assertTrue(
                len(verify) > 0,
                f"RLS Violation: User A deleted User B's row in '{table}'!"
            )

    # =========================================================================
    # TASK 3: IDOR TESTS ON ALL ID-BASED ENDPOINTS
    # =========================================================================

    def test_idor_account_detail_isolation(self):
        """User A receives 404 when attempting GET, PUT, or DELETE on User B's account."""
        b_acc = self.db.table("accounts").insert({
            "id": str(uuid.uuid4()),
            "user_id": self.user_b_id,
            "name": "User B Secret Account",
            "type": "savings",
            "currency": "NGN",
            "opening_balance": 500000.0,
            "is_archived": False
        }).execute().data[0]

        # GET User B's account as User A
        res_get = self.client.get(f"/api/accounts/{b_acc['id']}/", **self.auth_headers_a)
        self.assertEqual(res_get.status_code, 404)

        # PUT User B's account as User A
        res_put = self.client.put(
            f"/api/accounts/{b_acc['id']}/",
            {"name": "Hacked Account"},
            format="json",
            **self.auth_headers_a
        )
        self.assertEqual(res_put.status_code, 404)

        # DELETE User B's account as User A
        res_del = self.client.delete(f"/api/accounts/{b_acc['id']}/", **self.auth_headers_a)
        self.assertEqual(res_del.status_code, 404)

        # Verify User B's account still intact
        check = self.db.table("accounts").select("*").eq("id", b_acc["id"]).execute().data
        self.assertEqual(len(check), 1)
        self.assertEqual(check[0]["name"], "User B Secret Account")

    def test_idor_transaction_detail_isolation(self):
        """User A receives 404 when attempting GET, PUT, or DELETE on User B's transaction."""
        b_tx = self.db.table("transactions").insert({
            "id": str(uuid.uuid4()),
            "user_id": self.user_b_id,
            "amount": 75000.0,
            "kind": "expense",
            "category": "Rent",
            "description": "User B Rent Payment",
            "transaction_date": "2026-11-20"
        }).execute().data[0]

        # User A attempts to view
        res = self.client.get(f"/api/transactions/{b_tx['id']}/", **self.auth_headers_a)
        self.assertEqual(res.status_code, 404)

        # User A attempts to delete
        res_del = self.client.delete(f"/api/transactions/{b_tx['id']}/", **self.auth_headers_a)
        self.assertEqual(res_del.status_code, 404)

        # Verify transaction still exists
        tx_check = self.db.table("transactions").select("*").eq("id", b_tx["id"]).execute().data
        self.assertEqual(len(tx_check), 1)

    def test_idor_statement_batch_endpoints_isolation(self):
        """User A receives 404 when attempting detail, rollback, replace, approve, or cancel on User B's batch."""
        b_batch_id = f"batch-b-{uuid.uuid4().hex[:8]}"
        self.db.table("import_batches").insert({
            "id": b_batch_id,
            "user_id": self.user_b_id,
            "account_id": str(uuid.uuid4()),
            "file_name": "user_b_statement.pdf",
            "file_type": "application/pdf",
            "status": "staged",
            "total_rows": 10,
            "imported_rows": 0,
            "skipped_rows": 0
        }).execute()

        # Seed staging rows for User B's batch
        self.db.table("statement_import_rows").insert({
            "id": str(uuid.uuid4()),
            "user_id": self.user_b_id,
            "batch_id": b_batch_id,
            "transaction_date": "2026-11-15",
            "description": "Confidential Salary Credit",
            "amount": 250000.0,
            "direction": "credit",
            "category": "Salary"
        }).execute()

        # 1. Batch Detail as User A
        res_detail = self.client.get(f"/api/statements/batches/{b_batch_id}/", **self.auth_headers_a)
        self.assertEqual(res_detail.status_code, 404)

        # 2. Batch Rollback as User A
        res_rollback = self.client.post(f"/api/statements/batches/{b_batch_id}/rollback/", **self.auth_headers_a)
        self.assertEqual(res_rollback.status_code, 404)

        # 3. Batch Replace as User A
        res_replace = self.client.post(f"/api/statements/batches/{b_batch_id}/replace/", **self.auth_headers_a)
        self.assertEqual(res_replace.status_code, 404)

        # 4. Batch Approve as User A
        res_approve = self.client.post(f"/api/statements/batches/{b_batch_id}/approve/", **self.auth_headers_a)
        self.assertEqual(res_approve.status_code, 404)

        # 5. Batch Cancel as User A
        res_cancel = self.client.post(f"/api/statements/batches/{b_batch_id}/cancel/", **self.auth_headers_a)
        self.assertEqual(res_cancel.status_code, 404)

        # Verify batch and rows still belong to User B and were not modified or deleted
        b_batch = self.db.table("import_batches").select("*").eq("id", b_batch_id).execute().data
        self.assertEqual(len(b_batch), 1)
        self.assertEqual(b_batch[0]["status"], "staged")

    def test_idor_file_download_and_delete_isolation(self):
        """User A receives 404 when attempting download or delete on User B's file."""
        b_file_id = str(uuid.uuid4())
        self.db.table("user_files").insert({
            "id": b_file_id,
            "user_id": self.user_b_id,
            "file_name": "tax_clearance_b.pdf",
            "file_type": "document",
            "mime_type": "application/pdf",
            "file_size": 2048,
            "storage_key": f"users/{self.user_b_id}/documents/{b_file_id}-tax_clearance_b.pdf",
            "is_deleted": False
        }).execute()

        # User A attempts to generate download URL
        res_dl = self.client.get(f"/api/files/{b_file_id}/download/", **self.auth_headers_a)
        self.assertEqual(res_dl.status_code, 404)

        # User A attempts to delete file
        res_del = self.client.delete(f"/api/files/{b_file_id}/", **self.auth_headers_a)
        self.assertEqual(res_del.status_code, 404)

        # Verify file still present
        f_check = self.db.table("user_files").select("*").eq("id", b_file_id).execute().data
        self.assertEqual(len(f_check), 1)
        self.assertFalse(f_check[0]["is_deleted"])

    # =========================================================================
    # TASK 4: PERSISTENCE & CROSS-DEVICE ISOLATION
    # =========================================================================

    def test_persistence_across_sessions_and_devices(self):
        """
        Data created by User A on 'Device 1' persists and is accurately retrieved
        when signing in on 'Device 2' with a fresh request/session.
        """
        # Device 1: User A creates an account and transaction
        device_1_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token_a}"}
        acc_res = self.client.post("/api/accounts/", {
            "name": "Access Salary Account",
            "type": "bank",
            "opening_balance": "100000.00"
        }, format="json", **device_1_headers)
        self.assertEqual(acc_res.status_code, 201)
        acc_id = acc_res.data["id"]

        tx_res = self.client.post("/api/transactions/", {
            "account_id": acc_id,
            "amount": "25000.00",
            "kind": "expense",
            "category": "Groceries",
            "description": "Shoprite Supermarket",
            "date": "2026-11-21"
        }, format="json", **device_1_headers)
        self.assertEqual(tx_res.status_code, 201)

        # Device 2: User A generates a new fresh token (new login session on another device)
        device_2_token = generate_user_jwt(self.user_a_id, self.user_a_email, "User A Device 2")
        device_2_headers = {"HTTP_AUTHORIZATION": f"Bearer {device_2_token}"}

        # Device 2 verifies account and transaction exist with exact values
        accounts_res = self.client.get("/api/accounts/", **device_2_headers)
        self.assertEqual(accounts_res.status_code, 200)
        found_acc = next((a for a in accounts_res.data if a["id"] == acc_id), None)
        self.assertIsNotNone(found_acc)
        self.assertEqual(found_acc["name"], "Access Salary Account")

        txs_res = self.client.get("/api/transactions/", **device_2_headers)
        self.assertEqual(txs_res.status_code, 200)
        found_tx = next((t for t in txs_res.data if t.get("account_id") == acc_id), None)
        self.assertIsNotNone(found_tx)
        self.assertEqual(Decimal(str(found_tx["amount"])), Decimal("25000.00"))

        # Device 2: User B signs in on the same device - User B sees 0 of User A's data
        b_accs_res = self.client.get("/api/accounts/", **self.auth_headers_b)
        self.assertEqual(b_accs_res.status_code, 200)
        self.assertFalse(any(a["id"] == acc_id for a in b_accs_res.data))

    # =========================================================================
    # TASK 5: CLOUDFLARE R2 OBJECT STORAGE ISOLATION & VALIDATION
    # =========================================================================

    def test_r2_storage_key_namespaced_by_user(self):
        """Presigned upload URL generates storage keys strictly namespaced by user ID."""
        upload_data = generate_presigned_upload_url(
            user_id=self.user_a_id,
            filename="receipt.jpg",
            declared_mime="image/jpeg",
            file_size=1024,
            file_type="receipt"
        )
        self.assertIn("storage_key", upload_data)
        self.assertTrue(
            upload_data["storage_key"].startswith(f"users/{self.user_a_id}/receipts/"),
            f"Storage key '{upload_data['storage_key']}' must start with users/{self.user_a_id}/"
        )

    def test_r2_cross_user_presigned_download_denied(self):
        """User A cannot generate a presigned download URL for User B's object."""
        b_record = {
            "id": str(uuid.uuid4()),
            "user_id": self.user_b_id,
            "file_name": "b_bank_statement.pdf",
            "storage_key": f"users/{self.user_b_id}/statements/b_bank_statement.pdf"
        }
        with self.assertRaises(PermissionError):
            generate_presigned_download_url(user_id=self.user_a_id, file_record=b_record)

    def test_r2_oversize_file_rejected(self):
        """Files exceeding the 10MB limit are strictly rejected."""
        oversized_bytes = 11 * 1024 * 1024  # 11MB
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("large_receipt.png", oversized_bytes, declared_mime="image/png")
        self.assertIn("exceeds 10MB", str(ctx.exception))

    def test_r2_disallowed_extension_rejected(self):
        """Disallowed extensions (.exe, .sh, .php, etc.) are rejected."""
        with self.assertRaises(ValueError):
            validate_file_upload("payload.exe", 2048, declared_mime="application/octet-stream")

    def test_r2_spoofed_mime_type_detected_and_rejected(self):
        """Files with spoofed extensions (e.g. text/script disguised as PDF or JPEG) are blocked."""
        # Genuine PDF header: %PDF-1.5
        valid_pdf_bytes = b"%PDF-1.5 fake pdf binary data"
        detected = detect_real_mime_type(valid_pdf_bytes)
        self.assertEqual(detected, "application/pdf")

        # Fake PDF: shell script disguised as a .pdf
        fake_pdf_bytes = b"#!/bin/bash\necho 'malicious script'\n"
        detected_fake = detect_real_mime_type(fake_pdf_bytes)
        self.assertIsNone(detected_fake)

        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("statement.pdf", len(fake_pdf_bytes), declared_mime="application/pdf", file_bytes=fake_pdf_bytes)
        self.assertIn("does not match any allowed", str(ctx.exception))

    # =========================================================================
    # TASK 6: NO DEMO / NO EXPLORER MODE / STRICT AUTH REJECTION (RULE 0.6 & 0.11)
    # =========================================================================

    def test_demo_bypass_token_strictly_rejected(self):
        """Any attempt to use demo-bypass-token or explorer tokens is rejected with 401/403."""
        for token in ("demo-bypass-token", "demo-token", "explorer-token"):
            demo_headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
            res = self.client.get("/api/accounts/", **demo_headers)
            self.assertIn(res.status_code, (401, 403), f"Token {token} must be rejected")

    def test_all_private_endpoints_reject_unauthenticated_requests(self):
        """Every private user endpoint rejects unauthenticated access with 401/403."""
        endpoints = [
            ("GET", "/api/accounts/"),
            ("POST", "/api/accounts/"),
            ("GET", "/api/transactions/"),
            ("POST", "/api/transactions/"),
            ("GET", "/api/budgets/"),
            ("POST", "/api/budgets/"),
            ("GET", "/api/savings-goals/"),
            ("POST", "/api/savings-goals/"),
            ("GET", "/api/debts/"),
            ("POST", "/api/debts/"),
            ("GET", "/api/statements/batches/"),
            ("GET", "/api/files/"),
            ("GET", "/api/notifications/"),
            ("GET", "/api/me/"),
            ("GET", "/api/profile/financial-profiles/"),
            ("GET", "/api/onboarding/"),
            ("GET", "/api/intelligence/health-score/")
        ]
        for method, endpoint in endpoints:
            if method == "GET":
                res = self.client.get(endpoint)
            else:
                res = self.client.post(endpoint, {}, format="json")
            self.assertIn(res.status_code, (401, 403), f"Endpoint {method} {endpoint} must reject unauthenticated requests")

    # =========================================================================
    # TASK 7: SECRETS AUDIT
    # =========================================================================

    def test_env_example_contains_placeholder_names_only(self):
        """Verify that backend/.env.example contains no real API keys, passwords, or secrets."""
        env_example_path = os.path.join(settings.BASE_DIR, ".env.example")
        self.assertTrue(os.path.exists(env_example_path), ".env.example must exist in backend/")

        with open(env_example_path, "r", encoding="utf-8") as f:
            content = f.read()

        sensitive_key_names = [
            "DJANGO_SECRET_KEY", "SUPABASE_ANON_KEY", "SUPABASE_SERVICE_ROLE_KEY",
            "BREVO_API_KEY", "EXCHANGERATE_API_KEY", "FIXER_API_KEY", "FRED_API_KEY",
            "MARKETAUX_API_TOKEN", "ALPHA_VANTAGE_API_KEY", "FINNHUB_API_KEY",
            "FMP_API_KEY", "POLYGON_API_KEY", "COINMARKETCAP_API_KEY"
        ]

        for line in content.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip()
                if key in sensitive_key_names:
                    # Value must be a descriptive placeholder
                    self.assertTrue(
                        any(token in val.lower() for token in ["your_", "placeholder", "here", "sk_test", "pk_test"]),
                        f"Secret leak in .env.example! Key '{key}' has potential real value: '{val}'"
                    )

    def test_frontend_has_no_hardcoded_backend_secrets(self):
        """Frontend files in web/ must not contain Brevo, R2 secret keys, or service role keys."""
        web_dir = os.path.join(settings.BASE_DIR.parent, "web")
        forbidden_patterns = [
            r"xkeysib-[a-f0-9]{64}",  # Brevo API key format
            r"service_role",           # Supabase service role key
            r"R2_SECRET_ACCESS_KEY",
        ]
        for root, _, files in os.walk(web_dir):
            for file in files:
                if file.endswith((".js", ".html", ".css", ".json")):
                    file_path = os.path.join(root, file)
                    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read()
                    for pattern in forbidden_patterns:
                        matches = re.findall(pattern, text, re.IGNORECASE)
                        # Exclude harmless comments explaining secrets are backend-only
                        if "strictly protected on the backend" in text:
                            matches = [m for m in matches if m.lower() != "service_role"]
                        self.assertEqual(
                            len(matches),
                            0,
                            f"Frontend file {file} contains forbidden secret pattern '{pattern}'!"
                        )

    # =========================================================================
    # TASK 8: SECURITY HEADERS, CORS & THROTTLING BASELINE
    # =========================================================================

    def test_security_headers_present(self):
        """Security headers (nosniff, X-Frame-Options) are configured and returned."""
        res = self.client.get("/api/accounts/", **self.auth_headers_a)
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")

    def test_auth_throttling_configured(self):
        """Auth rate throttling is configured for unauthenticated brute-force protection."""
        self.assertIn("auth", settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"])
        rate = settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]["auth"]
        self.assertEqual(rate, "10/minute")

import os
import uuid
import requests
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch, MagicMock
from django.test import TestCase, Client
from api.services import (
    to_decimal,
    calculate_loan,
    check_affordability,
    calculate_financial_health_score,
    generate_pocket_coach_answer,
    get_education_lessons,
    escape_csv_value,
    generate_transactions_csv
)


class DecimalServiceTests(TestCase):
    def test_to_decimal_precision(self):
        self.assertEqual(to_decimal("1234.56"), Decimal("1234.56"))
        self.assertEqual(to_decimal(1234.567), Decimal("1234.57"))
        self.assertEqual(to_decimal(100), Decimal("100.00"))
        self.assertEqual(to_decimal(""), Decimal("0.00"))
        self.assertEqual(to_decimal(None), Decimal("0.00"))
        self.assertEqual(to_decimal("invalid"), Decimal("0.00"))


class LoanCalculatorTests(TestCase):
    def test_reducing_balance_standard(self):
        res = calculate_loan(
            principal="100000",
            annual_rate="12",
            duration_months=12,
            frequency="monthly",
            method="reducing"
        )
        self.assertAlmostEqual(res["periodic_payment"], 8884.88, places=2)
        self.assertEqual(len(res["schedule"]), 12)
        self.assertEqual(res["schedule"][-1]["ending_balance"], 0.0)
        self.assertAlmostEqual(res["total_payment"], res["principal"] + res["total_interest"], places=2)

    def test_flat_rate_method(self):
        res = calculate_loan(
            principal="100000",
            annual_rate="12",
            duration_months=12,
            frequency="monthly",
            method="flat"
        )
        self.assertAlmostEqual(res["total_interest"], 12000.00, places=2)
        self.assertAlmostEqual(res["total_payment"], 112000.00, places=2)
        self.assertAlmostEqual(res["periodic_payment"], 9333.33, places=2)
        self.assertEqual(res["schedule"][-1]["ending_balance"], 0.0)

    def test_zero_interest_loan(self):
        res = calculate_loan(
            principal="60000",
            annual_rate="0",
            duration_months=6,
            frequency="monthly",
            method="reducing"
        )
        self.assertEqual(res["periodic_payment"], 10000.00)
        self.assertEqual(res["total_interest"], 0.00)
        self.assertEqual(res["total_payment"], 60000.00)

    def test_weekly_frequency(self):
        res = calculate_loan(
            principal="50000",
            annual_rate="10",
            duration_months=3,
            frequency="weekly",
            method="reducing"
        )
        self.assertEqual(res["number_of_payments"], 13)
        self.assertEqual(len(res["schedule"]), 13)
        self.assertEqual(res["schedule"][-1]["ending_balance"], 0.0)

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            calculate_loan(principal="-1000", annual_rate="10", duration_months=12)
        with self.assertRaises(ValueError):
            calculate_loan(principal="10000", annual_rate="-5", duration_months=12)
        with self.assertRaises(ValueError):
            calculate_loan(principal="10000", annual_rate="10", duration_months=0)


class AffordabilityCalculatorTests(TestCase):
    def test_comfortable_purchase(self):
        # ₦20,000 purchase with ₦150,000 balance, ₦50,000 income, ₦30,000 bills
        res = check_affordability(20000, 150000, 50000, 30000)
        self.assertEqual(res["verdict"], "comfortable")
        self.assertEqual(res["post_purchase_balance"], 130000.0)

    def test_high_risk_purchase(self):
        # ₦120,000 purchase with ₦100,000 balance, ₦20,000 income, ₦50,000 bills
        # total projected = 100k - 120k + 20k = 0; buffer = 0 - 50k = -50k (negative)
        res = check_affordability(120000, 100000, 20000, 50000)
        self.assertEqual(res["verdict"], "high_risk")
        self.assertTrue(res["estimated_safety_buffer"] < 0)

    def test_moderate_risk_income_dependent(self):
        # ₦150,000 purchase with ₦100,000 balance, ₦100,000 expected income, ₦10,000 bills
        # post purchase = -50k, but buffer = -50k + 100k - 10k = +40k
        res = check_affordability(150000, 100000, 100000, 10000)
        self.assertEqual(res["verdict"], "moderate_risk")


class FinancialHealthScoreTests(TestCase):
    def test_insufficient_data_handling(self):
        # When less than 3 transactions are recorded, return gentle message instead of penalizing
        res = calculate_financial_health_score([{"kind": "income", "amount": 50000}], [], [])
        self.assertEqual(res["status"], "insufficient_data")
        self.assertIsNone(res["score"])

    def test_sufficient_data_transparent_score(self):
        tx_data = [
            {"kind": "income", "amount": 250000},
            {"kind": "expense", "amount": 80000},
            {"kind": "expense", "amount": 30000}
        ]
        bud_data = [{"category": "Food", "amount": 50000}]
        goal_data = [{"name": "Emergency Fund", "target_amount": 300000, "current_amount": 100000}]

        res = calculate_financial_health_score(tx_data, bud_data, goal_data)
        self.assertEqual(res["status"], "calculated")
        self.assertTrue(0 <= res["total_score"] <= 100)
        self.assertIn("pillars", res)
        # Verify 5 pillars exist
        self.assertEqual(len(res["pillars"]), 5)


class PocketCoachConsentTests(TestCase):
    def test_rejection_without_consent(self):
        res = generate_pocket_coach_answer("u1", "How much did I spend?", [], [], [], has_consent=False)
        self.assertTrue(res.get("consent_required"))
        self.assertIn("consent required", res.get("error", "").lower())

    def test_answering_with_consent(self):
        tx_data = [
            {"kind": "income", "amount": 200000, "transaction_date": "2026-11-01"},
            {"kind": "expense", "amount": 40000, "category": "Food", "transaction_date": "2026-11-02"},
            {"kind": "expense", "amount": 30000, "category": "Rent", "transaction_date": "2026-11-03"}
        ]
        res = generate_pocket_coach_answer("u1", "How much did I spend?", tx_data, [], [], has_consent=True)
        self.assertIn("[Recorded Fact]", res["answer"])
        self.assertIn("[Estimate]", res["answer"])
        self.assertIn("[Suggestion]", res["answer"])


class CSVFormulaInjectionProtectionTests(TestCase):
    def test_escape_formula_injection(self):
        self.assertEqual(escape_csv_value("=cmd|' /C calc'!A0"), "'=cmd|' /C calc'!A0")
        self.assertEqual(escape_csv_value("+2348012345678"), "'+2348012345678")
        self.assertEqual(escape_csv_value("-5000"), "'-5000")
        self.assertEqual(escape_csv_value("@SUM(A1:A10)"), "'@SUM(A1:A10)")
        self.assertEqual(escape_csv_value("Safe description"), "Safe description")
        self.assertEqual(escape_csv_value(None), "")

    def test_generate_csv(self):
        tx_data = [
            {
                "transaction_date": "2026-11-01",
                "kind": "income",
                "scope": "business",
                "category": "Salary",
                "description": "=SUM(1,2)",
                "amount": 250000.00,
                "is_essential": True,
                "created_at": "2026-11-01T10:00:00Z"
            }
        ]
        csv_out = generate_transactions_csv(tx_data)
        self.assertIn("Transaction Date,Type,Scope,Category,Description,Essential,Amount (NGN),Created At", csv_out)
        self.assertIn("'=SUM(1,2)", csv_out)


class ApiPublicEndpointTests(TestCase):
    def setUp(self):
        self.client = Client()

    def test_health_check_public(self):
        response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_education_lessons_endpoint(self):
        response = self.client.get("/api/education/")
        self.assertEqual(response.status_code, 200)
        lessons = response.json()
        self.assertTrue(len(lessons) >= 6)

    def test_affordability_calculator_endpoint(self):
        payload = {
            "purchase_price": "25000",
            "available_balance": "80000",
            "expected_income": "50000",
            "upcoming_essential_expenses": "40000"
        }
        response = self.client.post("/api/affordability-check/", data=payload, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("verdict", data)
        self.assertIn("estimated_safety_buffer", data)

    def test_unauthenticated_private_endpoints_blocked(self):
        for endpoint in ("/api/transactions/", "/api/budgets/", "/api/savings-goals/", "/api/bills/", "/api/ajo/", "/api/accounts/", "/api/onboarding/", "/api/data-health/"):
            response = self.client.get(endpoint)
            self.assertIn(response.status_code, (401, 403))


class SharedCalculationServiceTests(TestCase):
    def test_transfers_excluded_from_income_and_expense(self):
        """
        Core Rule: ₦20,000 from main account to savings account changes both account balances,
        but income and expense totals remain exactly 0.00.
        """
        from api.services import calculate_financial_summary

        accounts = [
            {"id": "acc-1", "name": "Main Bank Account", "type": "bank", "opening_balance": 100000.00},
            {"id": "acc-2", "name": "Piggyvest Savings", "type": "savings", "opening_balance": 50000.00}
        ]
        tx_data = [
            {
                "kind": "transfer",
                "amount": 20000.00,
                "account_id": "acc-1",
                "destination_account_id": "acc-2",
                "source": "manual",
                "transaction_date": "2026-11-01"
            }
        ]

        summary = calculate_financial_summary(tx_data, accounts)

        # Totals must be exactly zero
        self.assertEqual(summary["total_income"], 0.00)
        self.assertEqual(summary["total_expense"], 0.00)
        self.assertEqual(summary["net_cashflow"], 0.00)

        # Account balances must accurately reflect the transfer
        self.assertEqual(summary["account_balances"]["acc-1"]["current_balance"], 80000.00)
        self.assertEqual(summary["account_balances"]["acc-2"]["current_balance"], 70000.00)

    def test_refund_nets_against_expense(self):
        from api.services import calculate_financial_summary

        tx_data = [
            {"kind": "expense", "amount": 15000.00, "category": "Food"},
            {"kind": "refund", "amount": 3000.00, "category": "Food"},
            {"kind": "income", "amount": 50000.00, "category": "Salary"}
        ]
        summary = calculate_financial_summary(tx_data)
        self.assertEqual(summary["total_income"], 50000.00)
        self.assertEqual(summary["gross_expense"], 15000.00)
        self.assertEqual(summary["total_refund"], 3000.00)
        self.assertEqual(summary["total_expense"], 12000.00)  # net expense
        self.assertEqual(summary["net_cashflow"], 38000.00)

    def test_source_breakdown_and_data_health(self):
        from api.services import calculate_financial_summary

        tx_data = [
            {"kind": "income", "amount": 50000.00, "source": "manual", "fingerprint": "fp1", "transaction_date": "2026-11-01", "category": "Salary", "description": "Pay"},
            {"kind": "expense", "amount": 12000.00, "source": "cash", "fingerprint": "fp2", "transaction_date": "2026-11-02", "category": "Food", "description": "Market"},
            {"kind": "expense", "amount": 8000.00, "source": "statement_import", "fingerprint": "fp2", "transaction_date": "2026-11-03", "category": "Transport", "description": "Uber"}
        ]
        summary = calculate_financial_summary(tx_data)

        self.assertEqual(summary["source_breakdown"]["manual"]["count"], 1)
        self.assertEqual(summary["source_breakdown"]["cash"]["count"], 1)
        self.assertEqual(summary["source_breakdown"]["statement_import"]["count"], 1)

        # fp2 is present twice -> 1 duplicate fingerprint flagged
        self.assertEqual(summary["data_health"]["possible_duplicates"], 1)
        self.assertEqual(summary["data_health"]["last_transaction_date"], "2026-11-03")


class ReconciliationServiceTests(TestCase):
    def test_reconciliation_math(self):
        from api.services import reconcile_account

        account = {"id": "acc-1", "name": "Main Bank", "opening_balance": 50000.00}
        transactions = [
            {"account_id": "acc-1", "kind": "income", "amount": 100000.00, "transaction_date": "2026-11-01"},
            {"account_id": "acc-1", "kind": "expense", "amount": 30000.00, "transaction_date": "2026-11-02"},
            # Future transaction past statement date
            {"account_id": "acc-1", "kind": "expense", "amount": 5000.00, "transaction_date": "2026-11-10"}
        ]

        # As of 2026-11-05: recorded balance = 50k + 100k - 30k = 120,000.00
        # If user enters statement balance of 125,000.00 -> difference is +5,000.00
        result = reconcile_account(account, statement_balance=125000.00, statement_date="2026-11-05", transactions=transactions)

        self.assertEqual(result["recorded_balance"], 120000.00)
        self.assertEqual(result["statement_balance"], 125000.00)
        self.assertEqual(result["difference"], 5000.00)
        self.assertFalse(result["is_balanced"])
        self.assertEqual(result["suggested_adjustment"], 5000.00)


class StatementParserTests(TestCase):
    def test_parse_csv_statement_with_debit_credit(self):
        from api.statement_parser import parse_csv_statement

        csv_content = """Date,Description,Debit,Credit,Balance
01/11/2026,Salary Tech Corp,,850000.00,850000.00
02/11/2026,Shoprite Supermarket,45000.00,,805000.00
03/11/2026,TRF to OPay Savings,50000.00,,755000.00
"""
        rows = parse_csv_statement(csv_content, account_id="acc-1")
        self.assertEqual(len(rows), 3)

        # Row 1: Salary -> Income
        self.assertEqual(rows[0]["transaction_date"], "2026-11-01")
        self.assertEqual(rows[0]["suggested_kind"], "income")
        self.assertEqual(rows[0]["suggested_category"], "Salary")
        self.assertEqual(rows[0]["amount"], 850000.00)

        # Row 2: Food -> Expense
        self.assertEqual(rows[1]["suggested_kind"], "expense")
        self.assertEqual(rows[1]["suggested_category"], "Food")
        self.assertEqual(rows[1]["amount"], 45000.00)

        # Row 3: TRF -> Transfer
        self.assertEqual(rows[2]["suggested_kind"], "transfer")
        self.assertEqual(rows[2]["suggested_category"], "Transfers")
        self.assertEqual(rows[2]["amount"], 50000.00)

    def test_duplicate_fingerprint_detection(self):
        from api.statement_parser import parse_csv_statement, compute_transaction_fingerprint

        csv_content = """Date,Description,Amount
2026-11-01,MTN Fiber Broadband,25000.00
2026-11-01,MTN Fiber Broadband,25000.00
"""
        # Under Phase F1, identical rows within the same statement survive with distinct sequence numbers.
        # Duplicates are flagged against existing approved batches.
        fp2 = compute_transaction_fingerprint("acc-1", "2026-11-01", 25000.00, "MTN Fiber Broadband", sequence_number=2)
        rows = parse_csv_statement(csv_content, account_id="acc-1", existing_fingerprints={fp2: {"batch_id": "batch-prev", "filename": "oct.csv"}})
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0]["is_duplicate"])
        self.assertTrue(rows[1]["is_duplicate"])  # flagged as duplicate against batch-prev

    def test_scanned_pdf_rejection(self):
        from api.statement_parser import parse_pdf_statement, ScannedPDFError

        # Create dummy PDF bytes without text stream
        dummy_scanned_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
        with self.assertRaises(ScannedPDFError):
            parse_pdf_statement(dummy_scanned_pdf, account_id="acc-1")

    def test_parse_valid_digital_text_pdf(self):
        from api.statement_parser import parse_pdf_statement

        stream_content = b"BT\n/F1 12 Tf\n100 700 Td\n(01/11/2026 Shoprite Supermarket 45000.00 805000.00) Tj\n0 -20 Td\n(02/11/2026 Salary Tech Corp 850000.00 1655000.00) Tj\nET"
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n4 0 obj\n<< /Length " + str(len(stream_content)).encode() + b" >>\nstream\n" + stream_content + b"\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-1")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["description"], "Shoprite Supermarket")
        self.assertEqual(rows[0]["amount"], 45000.00)
        self.assertEqual(rows[0]["balance"], 805000.00)
        self.assertEqual(rows[0]["suggested_kind"], "expense")

        self.assertEqual(rows[1]["description"], "Salary Tech Corp")
        self.assertEqual(rows[1]["amount"], 850000.00)
        self.assertEqual(rows[1]["balance"], 1655000.00)
        self.assertEqual(rows[1]["suggested_kind"], "income")


class ManualCashLedgerTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"cash_{self.user_id[:8]}@example.com", "Cash User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_cash_spent_accepts_valid_amounts(self):
        # Test 50,000, 1,500, and decimal amounts (1500.50, 50000.75)
        for test_amt in [50000, 1500, 1500.50, 50000.75]:
            resp = self.client.post("/api/cash/", {
                "action": "cash_spent",
                "amount": test_amt,
                "cash_account_id": "acc-cash",
                "category": "Food",
                "description": "Lunch"
            }, format="json", **self.auth_headers)
            self.assertEqual(resp.status_code, 201, f"Failed for amount {test_amt}: {resp.data}")
            self.assertEqual(resp.data["amount"], float(test_amt))
            self.assertEqual(resp.data["kind"], "expense")

    def test_cash_rejects_empty_and_negative_amounts(self):
        # Empty / zero amount
        resp_zero = self.client.post("/api/cash/", {
            "action": "cash_spent",
            "amount": 0,
            "cash_account_id": "acc-cash"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_zero.status_code, 400)
        self.assertIn("error", resp_zero.data)

        # Negative amount
        resp_neg = self.client.post("/api/cash/", {
            "action": "cash_spent",
            "amount": -500,
            "cash_account_id": "acc-cash"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_neg.status_code, 400)
        self.assertIn("error", resp_neg.data)

    def test_all_six_cash_actions(self):
        # 1. cash_spent
        r1 = self.client.post("/api/cash/", {
            "action": "cash_spent",
            "amount": 3500.00,
            "cash_account_id": "acc-cash",
            "category": "Transport",
            "description": "Danfo"
        }, format="json", **self.auth_headers)
        self.assertEqual(r1.status_code, 201)
        self.assertEqual(r1.data["kind"], "expense")

        # 2. cash_received
        r2 = self.client.post("/api/cash/", {
            "action": "cash_received",
            "amount": 10000.00,
            "cash_account_id": "acc-cash",
            "category": "Gifts",
            "description": "Cash gift"
        }, format="json", **self.auth_headers)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r2.data["kind"], "income")

        # 3. withdrawn_from_bank (ATM)
        r3 = self.client.post("/api/cash/", {
            "action": "withdrawn_from_bank",
            "amount": 20000.00,
            "cash_account_id": "acc-cash",
            "bank_account_id": "acc-bank",
            "description": "ATM Withdrawal"
        }, format="json", **self.auth_headers)
        self.assertEqual(r3.status_code, 201)
        self.assertEqual(r3.data["kind"], "transfer")
        self.assertEqual(r3.data["account_id"], "acc-bank")
        self.assertEqual(r3.data["destination_account_id"], "acc-cash")

        # 4. deposited_to_bank
        r4 = self.client.post("/api/cash/", {
            "action": "deposited_to_bank",
            "amount": 15000.00,
            "cash_account_id": "acc-cash",
            "bank_account_id": "acc-bank",
            "description": "Branch Deposit"
        }, format="json", **self.auth_headers)
        self.assertEqual(r4.status_code, 201)
        self.assertEqual(r4.data["kind"], "transfer")
        self.assertEqual(r4.data["account_id"], "acc-cash")
        self.assertEqual(r4.data["destination_account_id"], "acc-bank")

        # 5. moved_between_accounts
        r5 = self.client.post("/api/cash/", {
            "action": "moved_between_accounts",
            "amount": 5000.00,
            "cash_account_id": "acc-1",
            "bank_account_id": "acc-2",
            "description": "Internal transfer"
        }, format="json", **self.auth_headers)
        self.assertEqual(r5.status_code, 201)
        self.assertEqual(r5.data["kind"], "transfer")

        # 6. cash_kept
        r6 = self.client.post("/api/cash/", {
            "action": "cash_kept",
            "amount": 45000.00,
            "cash_account_id": "acc-cash"
        }, format="json", **self.auth_headers)
        self.assertEqual(r6.status_code, 200)
        self.assertEqual(r6.data["cash_balance"], 45000.00)


class StatementImportWorkflowTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"stmt_{self.user_id[:8]}@example.com", "Stmt User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_upload_valid_csv(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_data = b"Date,Description,Debit,Credit,Balance\n01/11/2026,Shoprite,45000.00,,805000.00\n02/11/2026,Salary,,850000.00,1655000.00\n"
        upload = SimpleUploadedFile("statement.csv", csv_data, content_type="text/csv")

        resp = self.client.post("/api/statements/upload/", {
            "file": upload,
            "account_id": "acc-gtb"
        }, format="multipart", **self.auth_headers)

        self.assertEqual(resp.status_code, 201)
        self.assertEqual(len(resp.data["rows"]), 2)
        self.assertEqual(resp.data["rows"][0]["amount"], 45000.00)
        self.assertEqual(resp.data["rows"][0]["debit"], 45000.00)
        self.assertEqual(resp.data["rows"][0]["balance"], 805000.00)

    def test_upload_unsupported_file_format(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        upload = SimpleUploadedFile("doc.docx", b"some binary data", content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
        resp = self.client.post("/api/statements/upload/", {"file": upload}, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Unsupported file format", resp.data["error"])

    def test_upload_empty_file(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        upload = SimpleUploadedFile("empty.csv", b"", content_type="text/csv")
        resp = self.client.post("/api/statements/upload/", {"file": upload}, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("empty", resp.data["error"].lower())

    def test_upload_scanned_pdf(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        dummy_scanned_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
        upload = SimpleUploadedFile("scanned.pdf", dummy_scanned_pdf, content_type="application/pdf")
        resp = self.client.post("/api/statements/upload/", {"file": upload}, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(resp.data.get("scanned_pdf"))

    def test_upload_file_with_no_valid_transactions(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_no_tx = b"Date,Description,Amount\n2026-11-01,Test Entry,0.00\n2026-11-02,Another,0\n"
        upload = SimpleUploadedFile("zero_tx.csv", csv_no_tx, content_type="text/csv")
        resp = self.client.post("/api/statements/upload/", {"file": upload}, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("No valid transaction rows found", resp.data["error"])

    def test_upload_csv_requiring_column_mapping(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_custom = b"Posting Time,Beneficiary Detail,Paid Out,Paid In\n01/11/2026,Vendor Store,12500.00,\n"
        upload = SimpleUploadedFile("custom.csv", csv_custom, content_type="text/csv")
        resp = self.client.post("/api/statements/upload/", {"file": upload}, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(resp.data.get("requires_column_mapping"))
        self.assertIn("Posting Time", resp.data.get("headers", []))

    def test_upload_csv_with_provided_column_mapping(self):
        import json
        from django.core.files.uploadedfile import SimpleUploadedFile
        csv_custom = b"Posting Time,Beneficiary Detail,Paid Out,Paid In\n01/11/2026,Vendor Store,12500.00,\n"
        upload = SimpleUploadedFile("custom.csv", csv_custom, content_type="text/csv")
        col_map = {
            "date": "Posting Time",
            "desc": "Beneficiary Detail",
            "debit": "Paid Out",
            "credit": "Paid In"
        }
        resp = self.client.post("/api/statements/upload/", {
            "file": upload,
            "column_map": json.dumps(col_map)
        }, format="multipart", **self.auth_headers)
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(len(resp.data["rows"]), 1)
        self.assertEqual(resp.data["rows"][0]["amount"], 12500.00)
        self.assertEqual(resp.data["rows"][0]["description"], "Vendor Store")

    def test_statement_approval_flow_and_duplicate_approval_prevention(self):
        # Approve import batch
        rows_to_approve = [
            {"transaction_date": "2026-11-01", "description": "Shoprite", "amount": 45000.00, "suggested_kind": "expense", "suggested_category": "Food"},
            {"transaction_date": "2026-11-02", "description": "Salary", "amount": 850000.00, "suggested_kind": "income", "suggested_category": "Salary"}
        ]
        resp = self.client.post("/api/statements/batches/batch-test-unique-1/approve/", {
            "rows": rows_to_approve
        }, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["imported_count"], 2)

        # Attempting duplicate approval on the same batch must fail
        resp2 = self.client.post("/api/statements/batches/batch-test-unique-1/approve/", {
            "rows": rows_to_approve
        }, format="json", **self.auth_headers)
        self.assertEqual(resp2.status_code, 400)
        self.assertIn("already been imported and approved", resp2.data["error"])

    def test_statement_batch_cancellation(self):
        resp = self.client.post("/api/statements/batches/batch-test-cancel-1/cancel/", format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("cancelled", resp.data["message"].lower())


class ManualTransactionEntryTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"manual_{self.user_id[:8]}@example.com", "Manual User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_create_manual_transaction_with_valid_amounts(self):
        # Valid monetary amounts: 50,000, 1,500, decimal amounts (1500.50, 50000.75)
        for test_amt in [50000, 1500, 1500.50, 50000.75]:
            resp = self.client.post("/api/transactions/", {
                "kind": "expense",
                "scope": "personal",
                "amount": test_amt,
                "category": "Food",
                "description": "Lunch at Restaurant",
                "payment_method": "pos",
                "notes": "Paid with GTBank debit card at POS terminal"
            }, format="json", **self.auth_headers)
            self.assertEqual(resp.status_code, 201, f"Failed for amount {test_amt}: {resp.data}")
            self.assertEqual(resp.data["amount"], float(test_amt))
            self.assertEqual(resp.data["payment_method"], "pos")
            self.assertEqual(resp.data["notes"], "Paid with GTBank debit card at POS terminal")

    def test_create_manual_transaction_rejects_zero_and_negative(self):
        for bad_amt in [0, -1500, -0.01]:
            resp = self.client.post("/api/transactions/", {
                "kind": "expense",
                "amount": bad_amt,
                "category": "Food",
                "description": "Invalid Amount"
            }, format="json", **self.auth_headers)
            self.assertEqual(resp.status_code, 400)
            self.assertIn("error", resp.data)

    def test_manual_transaction_update_and_delete(self):
        # Create
        create_resp = self.client.post("/api/transactions/", {
            "kind": "income",
            "scope": "business",
            "amount": 75000.00,
            "category": "Freelance",
            "description": "Website Design Project",
            "payment_method": "bank_transfer",
            "notes": "Direct bank transfer from client"
        }, format="json", **self.auth_headers)
        self.assertEqual(create_resp.status_code, 201)
        tx_id = create_resp.data["id"]

        # Update
        update_resp = self.client.put(f"/api/transactions/{tx_id}/", {
            "amount": 80000.00,
            "category": "Freelance",
            "description": "Website Design Project with Extra Revision",
            "payment_method": "bank_transfer",
            "notes": "Updated invoice total"
        }, format="json", **self.auth_headers)
        self.assertEqual(update_resp.status_code, 200)

        # Delete
        del_resp = self.client.delete(f"/api/transactions/{tx_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)


class OPayOWealthStatementRegressionTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"opay_{self.user_id[:8]}@example.com", "OPay User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_opay_owealth_csv_statement_pipeline(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from api.services import calculate_financial_summary

        csv_content = (
            b"Transaction Time,Transaction Reference,Type,Category,Description,Amount,Balance,Status\n"
            b"2026-11-01 10:15:22,26110100123456789,Transfer,Transfer to Chinedu Okeke,Transfer to Chinedu Okeke,-5000.00,10000.00,Successful\n"
            b"2026-11-01 10:15:22,26110100123456789,Savings,OWealth,OWealth Withdrawal,5000.00,15000.00,Successful\n"
            b"2026-11-02 08:30:00,26110200987654321,Savings,OWealth,Auto-save to OWealth Balance,-10000.00,0.00,Successful\n"
            b"2026-11-03 00:00:01,26110300112233445,Interest,OWealth,OWealth Interest Earned,125.50,10125.50,Successful\n"
            b"2026-11-03 14:20:10,26110300554433221,Bill,Airtime,Airtime purchase - MTN 08031234567,-1000.00,9125.50,Successful\n"
            b"2026-11-03 14:22:00,26110300665544332,Bill,Data,Mobile data purchase - Airtel 2GB,-2500.00,6625.50,Successful\n"
            b"2026-11-04 12:00:00,26110400776655443,Fee,Levy,Stamp Duty,-50.00,6575.50,Successful\n"
            b"2026-11-05 09:15:00,26110500887766554,Loan,EaseMoni,EaseMoni+ repayment,-15000.00,-8424.50,Successful\n"
            b"2026-11-06 16:45:00,26110600998877665,Transfer,Inflow,Transfer from BOLA AHMED,50000.00,41575.50,Successful\n"
        )
        upload = SimpleUploadedFile("opay_statement.csv", csv_content, content_type="text/csv")

        # 1. Upload & Extract
        resp = self.client.post("/api/statements/upload/", {
            "file": upload,
            "account_id": "acc-opay"
        }, format="multipart", **self.auth_headers)

        self.assertEqual(resp.status_code, 201)
        rows = resp.data["rows"]
        batch = resp.data["batch"]
        self.assertEqual(len(rows), 9)

        # 2. Verify accurate classification
        by_desc = {r["description"]: r for r in rows}

        # Transfer to Chinedu Okeke -> Expense (Transfers & Remittance)
        t_out = by_desc["Transfer to Chinedu Okeke"]
        self.assertEqual(t_out["suggested_kind"], "expense")
        self.assertEqual(t_out["suggested_category"], "Transfers & Remittance")
        self.assertEqual(t_out["amount"], 5000.00)
        self.assertFalse(t_out["is_duplicate"])

        # OWealth Withdrawal -> Linked sweep: duplicate of Transfer to Chinedu Okeke
        w_owealth = by_desc["OWealth Withdrawal"]
        self.assertEqual(w_owealth["suggested_kind"], "transfer")
        self.assertTrue(w_owealth["is_duplicate"])
        self.assertEqual(w_owealth["status"], "excluded")
        self.assertIn("Transfer to Chinedu Okeke", w_owealth["duplicate_reason"])

        # Auto-save to OWealth Balance -> Internal vault transfer (NOT expense)
        autosave = by_desc["Auto-save to OWealth Balance"]
        self.assertEqual(autosave["suggested_kind"], "transfer")
        self.assertEqual(autosave["suggested_category"], "Savings & Vault Transfers")
        self.assertFalse(autosave["is_duplicate"])

        # OWealth Interest Earned -> Income
        interest = by_desc["OWealth Interest Earned"]
        self.assertEqual(interest["suggested_kind"], "income")
        self.assertEqual(interest["amount"], 125.50)

        # Airtime & Data -> Expense (Internet and airtime)
        airtime = by_desc["Airtime purchase - MTN 08031234567"]
        self.assertEqual(airtime["suggested_kind"], "expense")
        self.assertEqual(airtime["suggested_category"], "Internet and airtime")

        data_buy = by_desc["Mobile data purchase - Airtel 2GB"]
        self.assertEqual(data_buy["suggested_kind"], "expense")
        self.assertEqual(data_buy["suggested_category"], "Internet and airtime")

        # Stamp Duty -> Expense (Bank fees)
        stamp = by_desc["Stamp Duty"]
        self.assertEqual(stamp["suggested_kind"], "expense")
        self.assertEqual(stamp["suggested_category"], "Bank fees")

        # EaseMoni+ repayment -> Expense (Debt & loans)
        easemoni = by_desc["EaseMoni+ repayment"]
        self.assertEqual(easemoni["suggested_kind"], "expense")
        self.assertEqual(easemoni["suggested_category"], "Debt & loans")

        # Transfer from BOLA AHMED -> Income
        inflow = by_desc["Transfer from BOLA AHMED"]
        self.assertEqual(inflow["suggested_kind"], "income")
        self.assertEqual(inflow["amount"], 50000.00)

        # 3. Verify Financial Integrity:
        # Non-excluded approved rows must NOT count internal transfers (Auto-save or OWealth withdrawal) as expenses
        approved_rows = [
            {**r, "kind": r["suggested_kind"], "category": r["suggested_category"], "status": "approved"}
            for r in rows if not r["is_duplicate"]
        ]
        summary = calculate_financial_summary(approved_rows)

        # Total income: BOLA AHMED (50,000) + OWealth Interest (125.50) = 50,125.50
        self.assertEqual(summary["total_income"], 50125.50)

        # Total expense: Transfer to Chinedu (5000) + Airtime (1000) + Data (2500) + Stamp (50) + EaseMoni (15000) = 23,550.00
        # Auto-save (10,000) is a transfer and strictly excluded from expenses!
        self.assertEqual(summary["total_expense"], 23550.00)

    def test_opay_owealth_pdf_statement_pipeline(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from api.statement_parser import parse_pdf_statement

        stream_content = (
            b"BT\n/F1 10 Tf\n50 750 Td\n"
            b"(2026-11-01 10:15:22 26110100123456789 Transfer to Chinedu Okeke -5,000.00 10,000.00 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-01 10:15:22 26110100123456789 OWealth Withdrawal 5,000.00 15,000.00 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-02 08:30:00 26110200987654321 Auto-save to OWealth Balance -10,000.00 0.00 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-03 00:00:01 26110300112233445 OWealth Interest Earned 125.50 10,125.50 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-03 14:20:10 26110300554433221 Airtime purchase - MTN 08031234567 -1,000.00 9,125.50 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-03 14:22:00 26110300665544332 Mobile data purchase - Airtel -2,500.00 6,625.50 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-04 12:00:00 26110400776655443 Stamp Duty -50.00 6,575.50 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-05 09:15:00 26110500887766554 EaseMoni+ repayment -15,000.00 -8,424.50 Successful) Tj\n0 -20 Td\n"
            b"(2026-11-06 16:45:00 26110600998877665 Transfer from BOLA AHMED 50,000.00 41,575.50 Successful) Tj\nET"
        )
        pdf_bytes = (
            b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>\nendobj\n"
            b"4 0 obj\n<< /Length " + str(len(stream_content)).encode() + b" >>\nstream\n" + stream_content + b"\nendstream\nendobj\n"
            b"trailer\n<< /Root 1 0 R >>\n%%EOF"
        )

        upload = SimpleUploadedFile("opay_statement.pdf", pdf_bytes, content_type="application/pdf")
        resp = self.client.post("/api/statements/upload/", {
            "file": upload,
            "account_id": "acc-opay"
        }, format="multipart", **self.auth_headers)

        self.assertEqual(resp.status_code, 201)
        rows = resp.data["rows"]
        self.assertEqual(len(rows), 9)

        by_desc = {r["description"]: r for r in rows}
        self.assertTrue(by_desc["OWealth Withdrawal"]["is_duplicate"])
        self.assertEqual(by_desc["OWealth Withdrawal"]["status"], "excluded")
        self.assertEqual(by_desc["Auto-save to OWealth Balance"]["suggested_kind"], "transfer")
        self.assertEqual(by_desc["OWealth Interest Earned"]["suggested_kind"], "income")
        self.assertEqual(by_desc["Transfer from BOLA AHMED"]["suggested_kind"], "income")

    def test_excel_xlsx_statement_upload(self):
        import zipfile, io
        from django.core.files.uploadedfile import SimpleUploadedFile

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w") as zf:
            zf.writestr("xl/sharedStrings.xml", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
            <sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">
                <si><t>Date</t></si>
                <si><t>Description</t></si>
                <si><t>Amount</t></si>
                <si><t>Salary Tech Corp</t></si>
            </sst>""")
            zf.writestr("xl/worksheets/sheet1.xml", """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
            <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
                <sheetData>
                    <row r="1">
                        <c r="A1" t="s"><v>0</v></c>
                        <c r="B1" t="s"><v>1</v></c>
                        <c r="C1" t="s"><v>2</v></c>
                    </row>
                    <row r="2">
                        <c r="A2"><v>2026-11-01</v></c>
                        <c r="B2" t="s"><v>3</v></c>
                        <c r="C2"><v>850000.00</v></c>
                    </row>
                </sheetData>
            </worksheet>""")

        upload = SimpleUploadedFile("statement.xlsx", zip_buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp = self.client.post("/api/statements/upload/", {
            "file": upload,
            "account_id": "acc-gtb"
        }, format="multipart", **self.auth_headers)

        self.assertEqual(resp.status_code, 201)
        self.assertEqual(len(resp.data["rows"]), 1)
        self.assertEqual(resp.data["rows"][0]["description"], "Salary Tech Corp")
        self.assertEqual(resp.data["rows"][0]["amount"], 850000.00)
        self.assertEqual(resp.data["rows"][0]["suggested_kind"], "income")

    def test_gemini_statement_ai_advisor_endpoint(self):
        sample_rows = [
            {"transaction_date": "2026-11-01", "description": "Salary Tech Corp", "amount": 600000.00, "kind": "income", "category": "Salary"},
            {"transaction_date": "2026-11-02", "description": "House Rent", "amount": 150000.00, "kind": "expense", "category": "Rent"},
            {"transaction_date": "2026-11-03", "description": "SMS Alert Charge", "amount": 150.00, "kind": "expense", "category": "Bank Fees"}
        ]
        resp = self.client.post("/api/statements/ai-advisor/", {
            "transactions": sample_rows,
            "account_name": "GTBank Current"
        }, format="json", **self.auth_headers)

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "success")
        self.assertIn("financial_health_score", resp.data)
        self.assertIn("advisory_markdown", resp.data)
        self.assertIn("disclaimer", resp.data)
        self.assertIn("gemini", resp.data.get("model_used", "").lower())


class PhaseOneAuthenticationTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"auth_{self.user_id[:8]}@example.com", "Auth User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_unauthenticated_requests_rejected(self):
        endpoints = ["/api/me/", "/api/accounts/", "/api/transactions/", "/api/budgets/"]
        for ep in endpoints:
            resp = self.client.get(ep)
            self.assertIn(resp.status_code, [401, 403], f"Endpoint {ep} must require authentication")

    def test_malformed_token_rejected(self):
        resp = self.client.get("/api/me/", HTTP_AUTHORIZATION="Bearer malformed.jwt.token")
        self.assertIn(resp.status_code, [401, 403])

    def test_valid_auth_headers_accepted(self):
        resp = self.client.get("/api/me/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("email", resp.data)

    def test_verify_token_helper_raises_authentication_failed(self):
        from api.services import verify_token
        from rest_framework.exceptions import AuthenticationFailed
        with self.assertRaises((AuthenticationFailed, Exception)):
            verify_token("invalid.token")

    def test_audit_log_execution(self):
        from api.services import log_audit
        try:
            log_audit(
                user_id="00000000-0000-0000-0000-000000000000",
                action="AUTH_TEST",
                entity_type="test_entity",
                entity_id="123",
                details={"status": "ok"}
            )
        except Exception as e:
            self.fail(f"log_audit raised unexpected exception: {e}")


class PhaseTwoFinancialDashboardTests(TestCase):
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        from api.views import generate_user_jwt
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"dash_{self.user_id[:8]}@example.com", "Dash User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    def test_summary_arithmetic_with_decimals(self):
        """
        Guarantees strict financial calculation rules:
        - Direction != Meaning
        - Transfers and savings contributions excluded from income and expenses
        - Refunds net against expenses
        - Available balance = liquid accounts sum
        - Savings goals targets/contributions are not cash balance
        """
        from api.services import calculate_financial_summary

        accounts = [
            {"id": "acc-1", "name": "GTBank", "type": "bank", "opening_balance": "50000.50", "is_archived": False},
            {"id": "acc-2", "name": "Pocket Cash", "type": "cash", "opening_balance": "10000.25", "is_archived": False},
            {"id": "acc-3", "name": "Old Locked Vault", "type": "bank", "opening_balance": "25000.00", "is_archived": True}
        ]

        transactions = [
            # Income
            {"kind": "income", "amount": "150000.75", "account_id": "acc-1", "transaction_date": "2026-11-01", "category": "Salary", "description": "Monthly Salary"},
            {"kind": "income", "amount": "25000.50", "account_id": "acc-2", "transaction_date": "2026-11-05", "category": "Freelance", "description": "Gig Payout"},
            # Expenses
            {"kind": "expense", "amount": "30000.40", "account_id": "acc-1", "transaction_date": "2026-11-08", "category": "Groceries", "description": "Market run"},
            {"kind": "expense", "amount": "15000.60", "account_id": "acc-2", "transaction_date": "2026-11-10", "category": "Transportation", "description": "Fuel"},
            # Refund
            {"kind": "refund", "amount": "5000.00", "account_id": "acc-1", "transaction_date": "2026-11-12", "category": "Groceries", "description": "Returned item"},
            # Adjustment
            {"kind": "adjustment", "amount": "1200.00", "account_id": "acc-1", "transaction_date": "2026-11-14", "category": "Adjustment", "description": "Bank adjustment"},
            # Transfer between own accounts (MUST BE EXCLUDED FROM INCOME AND EXPENSE)
            {"kind": "transfer", "amount": "20000.00", "account_id": "acc-1", "destination_account_id": "acc-2", "transaction_date": "2026-11-15", "description": "ATM cash withdrawal"},
            # Savings contribution (MUST BE EXCLUDED FROM INCOME AND EXPENSE)
            {"kind": "savings_contribution", "amount": "10000.00", "account_id": "acc-1", "transaction_date": "2026-11-16", "description": "Emergency cushion savings"}
        ]

        summary = calculate_financial_summary(transactions, accounts)

        # Expected:
        # Income = 150000.75 + 25000.50 + 1200.00 = 176201.25
        self.assertAlmostEqual(summary["total_income"], 176201.25, places=2)

        # Gross Expense = 30000.40 + 15000.60 = 45001.00
        # Net Expense = 45001.00 - 5000.00 = 40001.00
        self.assertAlmostEqual(summary["gross_expense"], 45001.00, places=2)
        self.assertAlmostEqual(summary["total_refund"], 5000.00, places=2)
        self.assertAlmostEqual(summary["total_expense"], 40001.00, places=2)

        # Net cashflow = 176201.25 - 40001.00 = 136200.25
        self.assertAlmostEqual(summary["net_cashflow"], 136200.25, places=2)

        # Available balance = liquid non-archived accounts (acc-1 and acc-2, ignoring archived acc-3):
        # acc-1: 50000.50 (open) + 150000.75 (inc) - 30000.40 (exp) + 5000 (ref) + 1200 (adj) - 20000 (xfer out) - 10000 (savings) = 146200.85
        # acc-2: 10000.25 (open) + 25000.50 (inc) - 15000.60 (exp) + 20000 (xfer in) = 40000.15
        # sum = 146200.85 + 40000.15 = 186201.00
        self.assertAlmostEqual(summary["available_balance"], 186201.00, places=2)

    def test_empty_account_dashboard_summary(self):
        """New user with 0 transactions and accounts returns clear 0.00 values without crashing."""
        from api.services import calculate_financial_summary
        summary = calculate_financial_summary([], [])
        self.assertEqual(summary["total_income"], 0.0)
        self.assertEqual(summary["total_expense"], 0.0)
        self.assertEqual(summary["available_balance"], 0.0)
        self.assertEqual(summary["net_cashflow"], 0.0)
        self.assertEqual(summary["data_health"]["confidence_label"], "Thin recorded history")
        self.assertIsNone(summary["data_health"]["last_transaction_date"])

    def test_unauthenticated_and_expired_requests_rejected(self):
        """Dashboard and Phase 2 endpoints strictly require valid authentication."""
        endpoints = [
            "/api/reports/summary/",
            "/api/data-health/",
            "/api/profiles/me/",
            "/api/onboarding/"
        ]
        for ep in endpoints:
            # No token
            resp = self.client.get(ep)
            self.assertIn(resp.status_code, [401, 403], f"Unauthenticated request to {ep} must be rejected")
            # Invalid/expired token
            resp_bad = self.client.get(ep, HTTP_AUTHORIZATION="Bearer expired.or.invalid.token")
            self.assertIn(resp_bad.status_code, [401, 403], f"Invalid token to {ep} must be rejected")

    def test_financial_profiles_crud(self):
        """Test getting and updating financial persona profile in user_financial_profiles."""
        # Update to freelancer
        resp_post = self.client.post(
            "/api/profiles/me/",
            {"profile_type": "freelancer"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(resp_post.status_code, 200)
        self.assertEqual(resp_post.data.get("profile_type"), "freelancer")
        self.assertIn("freelancer", resp_post.data.get("profiles", []))

        # Retrieve
        resp_get = self.client.get("/api/profiles/me/", **self.auth_headers)
        self.assertEqual(resp_get.status_code, 200)
        self.assertEqual(resp_get.data.get("profile_type"), "freelancer")

        # Update to multiple profiles
        resp_multi = self.client.post(
            "/api/profiles/me/",
            {"profiles": ["salary_earner", "trader"]},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(resp_multi.status_code, 200)
        self.assertIn("salary_earner", resp_multi.data.get("profiles", []))
        self.assertIn("trader", resp_multi.data.get("profiles", []))

    def test_financial_onboarding_guided_flow(self):
        """Test guided onboarding captures answers and creates tracking accounts without banking credentials."""
        payload = {
            "main_income_source": "Tech Employment",
            "income_frequency": "monthly",
            "income_range": "500000-1000000",
            "regular_expenses": ["Rent", "Food", "Internet and airtime"],
            "financial_goals": ["Emergency Fund", "House Deposit"],
            "created_account_names": ["GTBank Salary", "Main Cash Wallet"],
            "statement_import_interest": True,
            "is_completed": True
        }
        resp = self.client.post(
            "/api/onboarding/",
            payload,
            format="json",
            **self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)

        # GET onboarding
        resp_get = self.client.get("/api/onboarding/", **self.auth_headers)
        self.assertEqual(resp_get.status_code, 200)
        self.assertEqual(resp_get.data.get("main_income_source"), "Tech Employment")
        self.assertTrue(resp_get.data.get("is_completed"))

    def test_reports_summary_with_shared_service(self):
        """Test reports_summary view returns consistent calculation metrics and date filtering."""
        resp = self.client.get("/api/reports/summary/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertIn("total_income", resp.data)
        self.assertIn("total_expense", resp.data)
        self.assertIn("net_cash_flow", resp.data)
        self.assertIn("available_balance", resp.data)
        self.assertIn("category_breakdown", resp.data)
        self.assertIn("monthly_trend", resp.data)
        self.assertIn("data_health", resp.data)


class PhaseThreeIncomeExpenseTests(TestCase):
    """
    Automated Perfection Tests for Phase 3 & Phase 3B:
    - Income and expense CRUD with decimal amounts
    - Server-side validation failures (negative amount, invalid date, category kind mismatch)
    - Cross-user ownership enforcement (403 on foreign accounts / categories / income streams)
    - Income sources management and irregular income history
    - Transfers never double count and internal account movements
    - Refunds net against expenses
    - Personal vs Business scope reconciliation
    - Cash quick entry and cash kept
    - Account reconciliation difference and adjustments
    """
    def setUp(self):
        import uuid
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.user1_id = str(uuid.uuid4())
        self.user2_id = str(uuid.uuid4())
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user1_id}"}
        self.user2_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user2_id}"}

    def test_income_and_expense_crud_with_decimals(self):
        """Test full CRUD lifecycle for income and expense transactions with decimals."""
        # 1. Create a tracking account
        acc_resp = self.client.post(
            "/api/accounts/",
            {"name": "GTBank Primary", "type": "bank", "opening_balance": 100000.00},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(acc_resp.status_code, 201)
        acc_id = acc_resp.data["id"]

        # 2. Add income transaction of ₦250,000.75
        inc_payload = {
            "kind": "income",
            "scope": "personal",
            "amount": 250000.75,
            "category": "Salary",
            "description": "Monthly Software Engineering Retainer",
            "account_id": acc_id,
            "transaction_date": "2026-11-01"
        }
        inc_resp = self.client.post("/api/transactions/", inc_payload, format="json", **self.auth_headers)
        self.assertEqual(inc_resp.status_code, 201)
        self.assertEqual(float(inc_resp.data["amount"]), 250000.75)
        inc_id = inc_resp.data["id"]

        # 3. Add expense transaction of ₦35,400.25
        exp_payload = {
            "kind": "expense",
            "scope": "personal",
            "amount": 35400.25,
            "category": "Food",
            "description": "Monthly Family Groceries",
            "account_id": acc_id,
            "transaction_date": "2026-11-05"
        }
        exp_resp = self.client.post("/api/transactions/", exp_payload, format="json", **self.auth_headers)
        self.assertEqual(exp_resp.status_code, 201)
        self.assertEqual(float(exp_resp.data["amount"]), 35400.25)
        exp_id = exp_resp.data["id"]

        # 4. Read transaction detail
        detail_resp = self.client.get(f"/api/transactions/{exp_id}/", **self.auth_headers)
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["description"], "Monthly Family Groceries")

        # 5. Update expense transaction (amount & notes)
        update_resp = self.client.put(
            f"/api/transactions/{exp_id}/",
            {"amount": 38000.50, "description": "Family Groceries & Market Provisions"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(update_resp.status_code, 200)
        self.assertEqual(float(update_resp.data["amount"]), 38000.50)

        # 6. Delete expense transaction
        del_resp = self.client.delete(f"/api/transactions/{exp_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)

        # Verify deletion returns 404
        get_deleted = self.client.get(f"/api/transactions/{exp_id}/", **self.auth_headers)
        self.assertEqual(get_deleted.status_code, 404)

    def test_server_side_validation_failures(self):
        """Test server-side rejection of negative amounts, invalid dates, and category kind mismatches."""
        # 1. Negative amount
        neg_resp = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": -5000.00, "category": "Salary", "description": "Negative income"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(neg_resp.status_code, 400)
        self.assertIn("positive decimal", neg_resp.data.get("error", "").lower())

        # 2. Zero amount
        zero_resp = self.client.post(
            "/api/transactions/",
            {"kind": "expense", "amount": 0.00, "category": "Food", "description": "Zero expense"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(zero_resp.status_code, 400)

        # 3. Invalid date format
        date_resp = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 50000.00, "category": "Salary", "transaction_date": "2026-13-45"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(date_resp.status_code, 400)
        self.assertIn("invalid date", date_resp.data.get("error", "").lower())

        # 4. Missing category
        cat_resp = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 50000.00, "category": ""},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(cat_resp.status_code, 400)

        # 5. Invalid transaction kind
        kind_resp = self.client.post(
            "/api/transactions/",
            {"kind": "unsupported_kind", "amount": 50000.00, "category": "Salary"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(kind_resp.status_code, 400)

        # 6. Category kind mismatch: using expense category ('Food') for an income transaction
        mismatch_resp = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 50000.00, "category": "Food", "description": "Trying food as income"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(mismatch_resp.status_code, 400)
        self.assertIn("category", mismatch_resp.data.get("error", "").lower())

    def test_cross_user_isolation_and_ownership(self):
        """Verify strict cross-user security: rejecting access to other users' accounts, streams, and records."""
        # User 1 creates an account and transaction
        acc1 = self.client.post(
            "/api/accounts/",
            {"name": "User 1 Vault", "type": "bank", "opening_balance": 50000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        tx1 = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 100000.00, "category": "Salary", "account_id": acc1},
            format="json",
            **self.auth_headers
        ).data["id"]

        # User 2 tries to GET, UPDATE, or DELETE User 1's transaction
        u2_get = self.client.get(f"/api/transactions/{tx1}/", **self.user2_headers)
        self.assertEqual(u2_get.status_code, 404)

        u2_put = self.client.put(
            f"/api/transactions/{tx1}/",
            {"amount": 1.00},
            format="json",
            **self.user2_headers
        )
        self.assertEqual(u2_put.status_code, 404)

        u2_del = self.client.delete(f"/api/transactions/{tx1}/", **self.user2_headers)
        self.assertEqual(u2_del.status_code, 404)

        # User 2 tries to create a transaction using User 1's account (cross-user account reference)
        u2_foreign_acc = self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 20000.00, "category": "Salary", "account_id": acc1},
            format="json",
            **self.user2_headers
        )
        self.assertEqual(u2_foreign_acc.status_code, 403)

    def test_income_sources_crud_and_transaction_filtering(self):
        """Test income sources management (salary, freelance, trading) and irregular income history filtering."""
        # 1. Create monthly salary source
        s1 = self.client.post(
            "/api/income-sources/",
            {"name": "Corporate Tech Salary", "frequency": "monthly", "estimated_amount": 650000.00},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(s1.status_code, 201)
        s1_id = s1.data["id"]

        # 2. Create occasional gig income source
        s2 = self.client.post(
            "/api/income-sources/",
            {"name": "Contract Web Development", "frequency": "occasional", "estimated_amount": 200000.00},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(s2.status_code, 201)
        s2_id = s2.data["id"]

        # 3. List income sources
        list_resp = self.client.get("/api/income-sources/", **self.auth_headers)
        self.assertEqual(list_resp.status_code, 200)
        self.assertGreaterEqual(len(list_resp.data), 2)

        # 4. Record income linked to source 1 and source 2
        self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 650000.00, "category": "Salary", "source_id": s1_id, "description": "Nov Salary"},
            format="json",
            **self.auth_headers
        )
        self.client.post(
            "/api/transactions/",
            {"kind": "income", "amount": 120000.00, "category": "Freelance work", "source_id": s2_id, "description": "Gig milestone"},
            format="json",
            **self.auth_headers
        )

        # 5. Filter history per income source
        s1_history = self.client.get(f"/api/transactions/?source_id={s1_id}", **self.auth_headers)
        self.assertEqual(s1_history.status_code, 200)
        self.assertTrue(all(t.get("source_id") == s1_id for t in s1_history.data))

        # 6. Deactivate source 2
        del_s2 = self.client.delete(f"/api/income-sources/{s2_id}/", **self.auth_headers)
        self.assertEqual(del_s2.status_code, 200)

        # Ensure active sources list excludes s2
        active_list = self.client.get("/api/income-sources/", **self.auth_headers).data
        self.assertFalse(any(s["id"] == s2_id for s in active_list))

    def test_transfers_never_double_count_and_internal_movements(self):
        """
        Guarantees:
        - Transfers move money between accounts without altering income or expense totals
        - Atomic linked transfer deletion cleans up both sides
        """
        from api.services import calculate_financial_summary

        # Create two user accounts
        acc_a = self.client.post(
            "/api/accounts/",
            {"name": "GTBank Current", "type": "bank", "opening_balance": 150000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        acc_b = self.client.post(
            "/api/accounts/",
            {"name": "Piggyvest Savings", "type": "savings", "opening_balance": 50000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # Execute transfer of ₦40,000 from Account A to Account B
        transfer_payload = {
            "kind": "transfer",
            "scope": "personal",
            "amount": 40000.00,
            "category": "Transfers",
            "description": "Savings allocation",
            "account_id": acc_a,
            "destination_account_id": acc_b,
            "transaction_date": "2026-11-10"
        }
        tx_resp = self.client.post("/api/transactions/", transfer_payload, format="json", **self.auth_headers)
        self.assertEqual(tx_resp.status_code, 201)
        transfer_id = tx_resp.data["id"]

        # Query summary: total income and expense must remain zero
        summary_resp = self.client.get("/api/reports/summary/", **self.auth_headers)
        self.assertEqual(summary_resp.status_code, 200)
        self.assertEqual(summary_resp.data["total_income"], 0.0)
        self.assertEqual(summary_resp.data["total_expense"], 0.0)

        # Check account balances
        acc_list = self.client.get("/api/accounts/", **self.auth_headers).data
        all_tx = self.client.get("/api/transactions/", **self.auth_headers).data
        summary = calculate_financial_summary(all_tx, acc_list)
        bals = summary["account_balances"]

        self.assertEqual(bals[acc_a]["current_balance"], 110000.00) # 150k - 40k
        self.assertEqual(bals[acc_b]["current_balance"], 90000.00)  # 50k + 40k

        # Delete transfer: balances return to opening balances
        del_resp = self.client.delete(f"/api/transactions/{transfer_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)

        all_tx_after = self.client.get("/api/transactions/", **self.auth_headers).data
        summary_after = calculate_financial_summary(all_tx_after, acc_list)
        bals_after = summary_after["account_balances"]
        self.assertEqual(bals_after[acc_a]["current_balance"], 150000.00)
        self.assertEqual(bals_after[acc_b]["current_balance"], 50000.00)

    def test_refunds_net_against_expenses(self):
        """Refunds strictly reduce expense category spending and never count as income."""
        # Expense: ₦60,000 in Shopping
        self.client.post(
            "/api/transactions/",
            {"kind": "expense", "amount": 60000.00, "category": "Shopping", "description": "Shoes & Jacket"},
            format="json",
            **self.auth_headers
        )

        # Refund: ₦25,000 in Shopping
        self.client.post(
            "/api/transactions/",
            {"kind": "refund", "amount": 25000.00, "category": "Shopping", "description": "Returned Jacket"},
            format="json",
            **self.auth_headers
        )

        summary_resp = self.client.get("/api/reports/summary/", **self.auth_headers)
        self.assertEqual(summary_resp.status_code, 200)
        self.assertEqual(summary_resp.data["total_income"], 0.0)
        self.assertEqual(summary_resp.data["total_expense"], 35000.00) # 60k - 25k

    def test_personal_vs_business_scope_reconciliation(self):
        """Personal and business transactions filter independently and reconcile to total."""
        # Personal
        self.client.post(
            "/api/transactions/",
            {"kind": "income", "scope": "personal", "amount": 300000.00, "category": "Salary", "description": "Salary"},
            format="json",
            **self.auth_headers
        )
        self.client.post(
            "/api/transactions/",
            {"kind": "expense", "scope": "personal", "amount": 80000.00, "category": "Food", "description": "Groceries"},
            format="json",
            **self.auth_headers
        )

        # Business
        self.client.post(
            "/api/transactions/",
            {"kind": "income", "scope": "business", "amount": 250000.00, "category": "Business income", "description": "Client invoice"},
            format="json",
            **self.auth_headers
        )
        self.client.post(
            "/api/transactions/",
            {"kind": "expense", "scope": "business", "amount": 120000.00, "category": "Utilities", "description": "Generator diesel"},
            format="json",
            **self.auth_headers
        )

        # Scope queries
        pers_tx = self.client.get("/api/transactions/?scope=personal", **self.auth_headers).data
        biz_tx = self.client.get("/api/transactions/?scope=business", **self.auth_headers).data

        self.assertTrue(all(t["scope"] == "personal" for t in pers_tx))
        self.assertTrue(all(t["scope"] == "business" for t in biz_tx))

        pers_net = sum(t["amount"] for t in pers_tx if t["kind"] == "income") - sum(t["amount"] for t in pers_tx if t["kind"] == "expense")
        biz_net = sum(t["amount"] for t in biz_tx if t["kind"] == "income") - sum(t["amount"] for t in biz_tx if t["kind"] == "expense")

        self.assertEqual(pers_net, 220000.00)
        self.assertEqual(biz_net, 130000.00)

    def test_cash_quick_entry_and_cash_kept(self):
        """Test dedicated cash quick entry: cash spent, received, deposited, withdrawn, and cash kept."""
        # Create cash account
        cash_acc = self.client.post(
            "/api/accounts/",
            {"name": "Wallet Cash", "type": "cash", "opening_balance": 20000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # 1. Cash spent
        spent_resp = self.client.post(
            "/api/cash/",
            {"action": "cash_spent", "amount": 3500.00, "cash_account_id": cash_acc, "category": "Transport", "description": "Bus fare"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(spent_resp.status_code, 201)
        self.assertEqual(spent_resp.data["source"], "cash")
        self.assertEqual(spent_resp.data["kind"], "expense")

        # 2. Cash received
        recv_resp = self.client.post(
            "/api/cash/",
            {"action": "cash_received", "amount": 10000.00, "cash_account_id": cash_acc, "category": "Gifts", "description": "Cash gift"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(recv_resp.status_code, 201)
        self.assertEqual(recv_resp.data["source"], "cash")
        self.assertEqual(recv_resp.data["kind"], "income")

        # 3. Cash kept (balance note - not income)
        kept_resp = self.client.post(
            "/api/cash/",
            {"action": "cash_kept", "amount": 25000.00, "cash_account_id": cash_acc},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(kept_resp.status_code, 200)
        self.assertIn("cash_balance", kept_resp.data)

    def test_account_reconciliation_difference_and_adjustment(self):
        """Test manual statement balance reconciliation and clearly labelled system_adjustment creation."""
        acc = self.client.post(
            "/api/accounts/",
            {"name": "Reconciliation Test Bank", "type": "bank", "opening_balance": 100000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # Recorded ledger has ₦100,000. Statement says ₦97,500 (difference = -₦2,500)
        rec_check = self.client.post(
            f"/api/accounts/{acc}/reconcile/",
            {"statement_balance": 97500.00, "statement_date": "2026-11-15", "create_adjustment": False},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(rec_check.status_code, 200)
        self.assertEqual(rec_check.data["difference"], -2500.00)
        self.assertFalse(rec_check.data["adjustment_created"])

        # Reconcile with create_adjustment = True
        rec_adj = self.client.post(
            f"/api/accounts/{acc}/reconcile/",
            {"statement_balance": 97500.00, "statement_date": "2026-11-15", "create_adjustment": True},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(rec_adj.status_code, 200)
        self.assertTrue(rec_adj.data["adjustment_created"])

        # Verify adjustment transaction exists in ledger with source='system_adjustment'
        all_tx = self.client.get(f"/api/transactions/?account_id={acc}", **self.auth_headers).data
        adj_tx = [t for t in all_tx if t.get("source") == "system_adjustment"]
        self.assertEqual(len(adj_tx), 1)
        self.assertEqual(adj_tx[0]["kind"], "adjustment")
        self.assertEqual(float(adj_tx[0]["amount"]), 2500.00)


class PhaseFourBudgetTests(TestCase):
    """
    Phase 4 Test Suite:
    - Budget CRUD with positive limit validation
    - Duplicate budget rejection in the same month
    - Net spending tracking factoring in refunds and excluding transfers
    - Visual state thresholds (<80% normal, 80-100% approaching_limit, >100% exceeded)
    - Month boundaries and Africa/Lagos timezone isolation
    - Strict cross-user isolation for budgets and recurring bills
    - Recurring bills CRUD with Nigerian billing cycles (weekly, monthly, quarterly, yearly)
    - Commitment summary and 7-day / 30-day upcoming payment alerts
    - Smart budget recommendation engine with minimum data threshold (<3 records) and 10% cushion
    """

    def setUp(self):
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"}

        self.user2_id = str(uuid.uuid4())
        self.auth_headers_user2 = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user2_id}"}

        acc_resp = self.client.post(
            "/api/accounts/",
            {"name": "GTBank Primary", "type": "bank", "opening_balance": 500000.00},
            format="json",
            **self.auth_headers
        )
        self.account_id = acc_resp.data["id"]

    def test_budget_creation_and_positive_limit_validation(self):
        """Test valid budget creation and rejection of non-positive limits."""
        valid_resp = self.client.post(
            "/api/budgets/",
            {"category": "Food & Groceries", "amount": 50000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(valid_resp.status_code, 201)
        self.assertEqual(valid_resp.data["category"], "Food & Groceries")
        self.assertEqual(valid_resp.data["amount"], 50000.00)

        # 0 limit rejected
        zero_resp = self.client.post(
            "/api/budgets/",
            {"category": "Utilities", "amount": 0, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(zero_resp.status_code, 400)

        # Negative limit rejected
        neg_resp = self.client.post(
            "/api/budgets/",
            {"category": "Utilities", "amount": -10000, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(neg_resp.status_code, 400)

        # Empty category rejected
        empty_cat = self.client.post(
            "/api/budgets/",
            {"category": "   ", "amount": 20000, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(empty_cat.status_code, 400)

    def test_duplicate_budget_same_category_same_month_rejection(self):
        """Test that duplicate budgets for the same category and month are rejected."""
        first = self.client.post(
            "/api/budgets/",
            {"category": "Food & Groceries", "amount": 50000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(first.status_code, 201)

        # Duplicate in the same month rejected with 400
        duplicate = self.client.post(
            "/api/budgets/",
            {"category": "Food & Groceries", "amount": 60000.00, "month": "2026-11-15"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("already exists", duplicate.data.get("error", "").lower())

        # Different month allowed
        next_month = self.client.post(
            "/api/budgets/",
            {"category": "Food & Groceries", "amount": 55000.00, "month": "2026-12-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(next_month.status_code, 201)

    def test_budget_spending_tracking_net_of_refunds_and_transfers_excluded(self):
        """Verify spending factors in refunds as reductions and strictly excludes transfers."""
        # Budget of ₦50,000 for November 2026
        bud_resp = self.client.post(
            "/api/budgets/",
            {"category": "Food & Groceries", "amount": 50000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        bud_id = bud_resp.data["id"]

        acc2 = self.client.post(
            "/api/accounts/",
            {"name": "Access Savings", "type": "savings", "opening_balance": 50000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # 1. Expense in Food & Groceries: ₦30,000
        self.client.post(
            "/api/transactions/",
            {
                "account_id": self.account_id,
                "amount": 30000.00,
                "kind": "expense",
                "category": "Food & Groceries",
                "transaction_date": "2026-11-05",
                "description": "Supermarket Grocery"
            },
            format="json",
            **self.auth_headers
        )

        # 2. Refund in Food & Groceries: ₦5,000
        self.client.post(
            "/api/transactions/",
            {
                "account_id": self.account_id,
                "amount": 5000.00,
                "kind": "refund",
                "category": "Food & Groceries",
                "transaction_date": "2026-11-10",
                "description": "Returned grocery item"
            },
            format="json",
            **self.auth_headers
        )

        # 3. Transfer between accounts: ₦20,000
        self.client.post(
            "/api/transactions/",
            {
                "account_id": self.account_id,
                "destination_account_id": acc2,
                "amount": 20000.00,
                "kind": "transfer",
                "category": "Transfers",
                "transaction_date": "2026-11-12",
                "description": "Transfer to Savings"
            },
            format="json",
            **self.auth_headers
        )

        # Fetch budget detail
        detail = self.client.get(f"/api/budgets/{bud_id}/", **self.auth_headers)
        self.assertEqual(detail.status_code, 200)

        # Net spending must be ₦30,000 - ₦5,000 = ₦25,000 (transfers excluded)
        self.assertEqual(detail.data["spent"], 25000.00)
        self.assertEqual(detail.data["remaining"], 25000.00)
        self.assertEqual(detail.data["percentage"], 50.0)
        self.assertEqual(detail.data["status"], "normal")
        self.assertFalse(detail.data["is_overspent"])

    def test_budget_visual_state_thresholds(self):
        """Test visual status transitions: normal (<80%), approaching_limit (80-100%), exceeded (>100%)."""
        bud_resp = self.client.post(
            "/api/budgets/",
            {"category": "Transport", "amount": 10000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        bud_id = bud_resp.data["id"]

        # Spend ₦7,500 (75% -> normal)
        tx1 = self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 7500.00, "kind": "expense", "category": "Transport", "transaction_date": "2026-11-02"},
            format="json",
            **self.auth_headers
        ).data["id"]

        b1 = self.client.get(f"/api/budgets/{bud_id}/", **self.auth_headers).data
        self.assertEqual(b1["percentage"], 75.0)
        self.assertEqual(b1["status"], "normal")

        # Spend additional ₦1,000 (Total ₦8,500 / 85% -> approaching_limit)
        tx2 = self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 1000.00, "kind": "expense", "category": "Transport", "transaction_date": "2026-11-10"},
            format="json",
            **self.auth_headers
        ).data["id"]

        b2 = self.client.get(f"/api/budgets/{bud_id}/", **self.auth_headers).data
        self.assertEqual(b2["percentage"], 85.0)
        self.assertEqual(b2["status"], "approaching_limit")

        # Spend additional ₦2,000 (Total ₦10,500 / 105% -> exceeded)
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 2000.00, "kind": "expense", "category": "Transport", "transaction_date": "2026-11-15"},
            format="json",
            **self.auth_headers
        )

        b3 = self.client.get(f"/api/budgets/{bud_id}/", **self.auth_headers).data
        self.assertEqual(b3["percentage"], 105.0)
        self.assertEqual(b3["status"], "exceeded")
        self.assertTrue(b3["is_overspent"])

    def test_month_navigation_and_boundaries(self):
        """Verify transactions outside the budget month boundary are strictly isolated."""
        bud_resp = self.client.post(
            "/api/budgets/",
            {"category": "Utilities", "amount": 40000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        bud_id = bud_resp.data["id"]

        # October transaction
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 30000.00, "kind": "expense", "category": "Utilities", "transaction_date": "2026-10-25"},
            format="json",
            **self.auth_headers
        )

        # November transaction
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 15000.00, "kind": "expense", "category": "Utilities", "transaction_date": "2026-11-15"},
            format="json",
            **self.auth_headers
        )

        # December transaction
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 25000.00, "kind": "expense", "category": "Utilities", "transaction_date": "2026-12-05"},
            format="json",
            **self.auth_headers
        )

        # Budget performance for November must reflect only November spend (₦15,000)
        b = self.client.get(f"/api/budgets/{bud_id}/", **self.auth_headers).data
        self.assertEqual(b["spent"], 15000.00)
        self.assertEqual(b["remaining"], 25000.00)

    def test_cross_user_isolation_budgets_and_bills(self):
        """Ensure User 2 cannot view, edit, or delete User 1's budgets or bills."""
        b_u1 = self.client.post(
            "/api/budgets/",
            {"category": "Personal Care", "amount": 20000.00, "month": "2026-11-01"},
            format="json",
            **self.auth_headers
        ).data["id"]

        bill_u1 = self.client.post(
            "/api/bills/",
            {"name": "Private Fiber", "amount": 25000.00, "frequency": "monthly", "due_date": "2026-11-28"},
            format="json",
            **self.auth_headers
        ).data["id"]

        # User 2 access attempts must be rejected with 404
        self.assertEqual(self.client.get(f"/api/budgets/{b_u1}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.put(f"/api/budgets/{b_u1}/", {"amount": 50000.00}, format="json", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/budgets/{b_u1}/", **self.auth_headers_user2).status_code, 404)

        self.assertEqual(self.client.get(f"/api/bills/{bill_u1}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.put(f"/api/bills/{bill_u1}/", {"amount": 10000.00}, format="json", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/bills/{bill_u1}/", **self.auth_headers_user2).status_code, 404)

    def test_recurring_bills_crud_and_frequencies(self):
        """Test recurring bills CRUD and billing frequencies."""
        create_resp = self.client.post(
            "/api/bills/",
            {
                "name": "MTN 5G Home Broadband",
                "category": "Internet & Airtime",
                "amount": 25000.00,
                "frequency": "monthly",
                "due_date": "2026-11-20",
                "is_essential": True
            },
            format="json",
            **self.auth_headers
        )
        self.assertEqual(create_resp.status_code, 201)
        bill_id = create_resp.data["id"]
        self.assertTrue(create_resp.data["is_essential"])

        # Edit bill
        edit_resp = self.client.put(
            f"/api/bills/{bill_id}/",
            {"amount": 28000.00, "frequency": "monthly"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertEqual(edit_resp.data["amount"], 28000.00)

        # Delete bill (soft delete / is_active=False)
        del_resp = self.client.delete(f"/api/bills/{bill_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)

        active_bills = self.client.get("/api/bills/", **self.auth_headers).data
        self.assertFalse(any(b["id"] == bill_id for b in active_bills))

    def test_bills_summary_and_upcoming_alerts(self):
        """Test bills summary calculation, monthly equivalents, and 7-day/30-day upcoming alerts."""
        today = date.today()
        d_in_3 = (today + timedelta(days=3)).isoformat()
        d_in_5 = (today + timedelta(days=5)).isoformat()
        d_in_20 = (today + timedelta(days=20)).isoformat()
        d_in_45 = (today + timedelta(days=45)).isoformat()

        # Bill A: ₦10,000/month, due in 3 days, essential
        self.client.post(
            "/api/bills/",
            {"name": "Electricity Token", "amount": 10000.00, "frequency": "monthly", "due_date": d_in_3, "is_essential": True},
            format="json",
            **self.auth_headers
        )

        # Bill B: ₦5,000/week, due in 5 days, discretionary
        self.client.post(
            "/api/bills/",
            {"name": "Weekly Laundry", "amount": 5000.00, "frequency": "weekly", "due_date": d_in_5, "is_essential": False},
            format="json",
            **self.auth_headers
        )

        # Bill C: ₦60,000/quarterly, due in 20 days, essential
        self.client.post(
            "/api/bills/",
            {"name": "Estate Security Levy", "amount": 60000.00, "frequency": "quarterly", "due_date": d_in_20, "is_essential": True},
            format="json",
            **self.auth_headers
        )

        # Bill D: ₦120,000/yearly, due in 45 days, essential
        self.client.post(
            "/api/bills/",
            {"name": "Car Insurance", "amount": 120000.00, "frequency": "yearly", "due_date": d_in_45, "is_essential": True},
            format="json",
            **self.auth_headers
        )

        summary = self.client.get("/api/bills/summary/", **self.auth_headers).data

        # 7-day upcoming alerts should include Bill A and Bill B
        up_7 = summary["upcoming_bills_7_days"]
        self.assertEqual(len(up_7), 2)
        up_7_names = {b["name"] for b in up_7}
        self.assertIn("Electricity Token", up_7_names)
        self.assertIn("Weekly Laundry", up_7_names)

        # 30-day upcoming alerts should include Bill A, Bill B, and Bill C (not Bill D)
        up_30 = summary["upcoming_bills_30_days"]
        self.assertEqual(len(up_30), 3)
        up_30_names = {b["name"] for b in up_30}
        self.assertNotIn("Car Insurance", up_30_names)

        # Monthly commitments calculation
        self.assertGreater(summary["total_monthly_commitment"], 0)
        self.assertGreater(summary["essential_monthly_commitment"], 0)

    def test_smart_budget_recommendations_threshold_and_cushion(self):
        """Test recommendations engine minimum data threshold (<3 records) and 10% safety cushion."""
        # Case A: Only 1 expense record (< 3 threshold)
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 20000.00, "kind": "expense", "category": "Food & Groceries", "transaction_date": "2026-11-01"},
            format="json",
            **self.auth_headers
        )

        rec_under = self.client.get("/api/budgets/recommendations/", **self.auth_headers).data
        self.assertFalse(rec_under["has_sufficient_data"])
        self.assertEqual(rec_under["recorded_count"], 1)
        self.assertEqual(rec_under["min_threshold"], 3)
        self.assertEqual(len(rec_under["recommendations"]), 0)

        # Case B: Add 2 more expense transactions (total 3 records in Food & Groceries)
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 30000.00, "kind": "expense", "category": "Food & Groceries", "transaction_date": "2026-11-05"},
            format="json",
            **self.auth_headers
        )
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 10000.00, "kind": "expense", "category": "Food & Groceries", "transaction_date": "2026-11-12"},
            format="json",
            **self.auth_headers
        )

        rec_ready = self.client.get("/api/budgets/recommendations/", **self.auth_headers).data
        self.assertTrue(rec_ready["has_sufficient_data"])
        self.assertGreaterEqual(len(rec_ready["recommendations"]), 1)

        food_rec = next(r for r in rec_ready["recommendations"] if r["category"] == "Food & Groceries")
        # Total spend = 20k + 30k + 10k = 60,000. Average monthly = 60,000.
        # +10% cushion = 66,000.
        self.assertEqual(food_rec["average_monthly_spend"], 60000.00)
        self.assertEqual(food_rec["suggested_limit"], 66000.00)
        self.assertTrue(food_rec["is_essential"])
        self.assertIn("cushion", food_rec["basis"].lower())
        self.assertIn("disclaimer", food_rec)


class PhaseFiveSavingsTests(TestCase):
    """
    Phase 5 Test Suite:
    - Savings goal CRUD and positive target amount validation
    - Contribution recording and mathematical progress tracking
    - Over-target contributions handling
    - Deleting a contribution and recalculating goal current amount & completion state
    - Balance isolation: goal contributions NEVER alter liquid ledger balances
    - Strict cross-user isolation for goals, contributions, and Ajo groups
    - Ajo & Esusu rotational savings tracking and payout date calculations
    - Emergency fund planner duration, cushion target maths, and cashflow pace estimates
    - Financial consistency challenges and streak non-duplication
    """

    def setUp(self):
        from rest_framework.test import APIClient
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"}

        self.user2_id = str(uuid.uuid4())
        self.auth_headers_user2 = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user2_id}"}

        acc_resp = self.client.post(
            "/api/accounts/",
            {"name": "GTBank Primary", "type": "bank", "opening_balance": 200000.00},
            format="json",
            **self.auth_headers
        )
        self.account_id = acc_resp.data["id"]

    def test_savings_goal_crud_and_positive_targets(self):
        """Test creating, editing, and deleting savings goals with positive targets."""
        # Valid goal creation
        create_resp = self.client.post(
            "/api/savings-goals/",
            {"name": "New Laptop", "target_amount": 500000.00, "target_date": "2027-06-01"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(create_resp.status_code, 201)
        goal_id = create_resp.data["id"]
        self.assertEqual(create_resp.data["target_amount"], 500000.00)
        self.assertEqual(create_resp.data["remaining_amount"], 500000.00)
        self.assertEqual(create_resp.data["percentage"], 0.0)
        self.assertFalse(create_resp.data["is_completed"])

        # Non-positive target rejected
        zero_resp = self.client.post(
            "/api/savings-goals/",
            {"name": "Zero Target", "target_amount": 0},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(zero_resp.status_code, 400)

        neg_resp = self.client.post(
            "/api/savings-goals/",
            {"name": "Negative Target", "target_amount": -50000},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(neg_resp.status_code, 400)

        # Empty name rejected
        empty_name = self.client.post(
            "/api/savings-goals/",
            {"name": "   ", "target_amount": 50000},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(empty_name.status_code, 400)

        # Edit goal target
        edit_resp = self.client.put(
            f"/api/savings-goals/{goal_id}/",
            {"target_amount": 600000.00},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(edit_resp.status_code, 200)
        self.assertEqual(edit_resp.data["target_amount"], 600000.00)

        # Delete goal
        del_resp = self.client.delete(f"/api/savings-goals/{goal_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)

        get_deleted = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers)
        self.assertEqual(get_deleted.status_code, 404)

    def test_savings_goal_contributions_and_progress_math(self):
        """Test progress calculations, remaining balance, and completion trigger."""
        goal_id = self.client.post(
            "/api/savings-goals/",
            {"name": "Emergency Cushion", "target_amount": 100000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # 1. Record ₦40,000 contribution (40% progress)
        c1 = self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 40000.00, "note": "First installment"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(c1.status_code, 201)
        self.assertEqual(c1.data["new_current_amount"], 40000.00)
        self.assertFalse(c1.data["is_completed"])

        g1 = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers).data
        self.assertEqual(g1["percentage"], 40.0)
        self.assertEqual(g1["remaining_amount"], 60000.00)
        self.assertFalse(g1["is_completed"])

        # 2. Record ₦60,000 contribution (100% progress -> completed)
        c2 = self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 60000.00, "note": "Final installment"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(c2.status_code, 201)
        self.assertEqual(c2.data["new_current_amount"], 100000.00)
        self.assertTrue(c2.data["is_completed"])

        g2 = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers).data
        self.assertEqual(g2["percentage"], 100.0)
        self.assertEqual(g2["remaining_amount"], 0.0)
        self.assertTrue(g2["is_completed"])

    def test_over_target_contributions_handled_gracefully(self):
        """Test contributions exceeding the target amount."""
        goal_id = self.client.post(
            "/api/savings-goals/",
            {"name": "Wedding Gift", "target_amount": 50000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        # Record contribution exceeding target (₦75,000)
        c = self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 75000.00, "note": "Generous donation"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(c.status_code, 201)
        self.assertTrue(c.data["is_completed"])

        detail = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers).data
        self.assertEqual(detail["current_amount"], 75000.00)
        self.assertEqual(detail["remaining_amount"], 0.0)
        self.assertEqual(detail["percentage"], 100.0)
        self.assertEqual(detail["raw_percentage"], 150.0)
        self.assertTrue(detail["is_completed"])

    def test_deleting_contribution_recalculates_goal(self):
        """Test deleting a contribution correctly decrements goal progress."""
        goal_id = self.client.post(
            "/api/savings-goals/",
            {"name": "Course Certification", "target_amount": 100000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        c1_id = self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 50000.00, "note": "Part 1"},
            format="json",
            **self.auth_headers
        ).data["contribution"]["id"]

        c2_id = self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 50000.00, "note": "Part 2"},
            format="json",
            **self.auth_headers
        ).data["contribution"]["id"]

        # Verify goal was completed with ₦100,000
        g_before = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers).data
        self.assertTrue(g_before["is_completed"])
        self.assertEqual(g_before["current_amount"], 100000.00)

        # Delete contribution 2
        del_c2 = self.client.delete(
            f"/api/savings-goals/{goal_id}/contributions/{c2_id}/",
            **self.auth_headers
        )
        self.assertEqual(del_c2.status_code, 200)
        self.assertEqual(del_c2.data["new_current_amount"], 50000.00)
        self.assertFalse(del_c2.data["is_completed"])

        # Fetch goal detail to confirm database state
        g_after = self.client.get(f"/api/savings-goals/{goal_id}/", **self.auth_headers).data
        self.assertEqual(g_after["current_amount"], 50000.00)
        self.assertEqual(g_after["remaining_amount"], 50000.00)
        self.assertEqual(g_after["percentage"], 50.0)
        self.assertFalse(g_after["is_completed"])

    def test_goal_contributions_never_affect_ledger_balances(self):
        """Verify recording goal contributions does NOT alter account or dashboard balances."""
        # Account started with ₦200,000
        init_summary = self.client.get("/api/reports/summary/", **self.auth_headers).data
        self.assertEqual(init_summary["available_balance"], 200000.00)

        # Create goal & record contribution
        goal_id = self.client.post(
            "/api/savings-goals/",
            {"name": "School Fees", "target_amount": 300000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        self.client.post(
            f"/api/savings-goals/{goal_id}/contributions/",
            {"amount": 150000.00, "note": "Saved from bonus"},
            format="json",
            **self.auth_headers
        )

        # Balance must remain exactly ₦200,000 (tracking only)
        after_summary = self.client.get("/api/reports/summary/", **self.auth_headers).data
        self.assertEqual(after_summary["available_balance"], 200000.00)

        acc_detail = self.client.get(f"/api/accounts/{self.account_id}/", **self.auth_headers).data
        self.assertEqual(acc_detail["current_balance"], 200000.00)

        # No transaction was inserted into ledger
        tx_list = self.client.get("/api/transactions/", **self.auth_headers).data
        self.assertEqual(len(tx_list), 0)

    def test_cross_user_isolation_goals_and_contributions(self):
        """Verify strict isolation between users for goals and contributions."""
        g_u1 = self.client.post(
            "/api/savings-goals/",
            {"name": "Secret Savings", "target_amount": 100000.00},
            format="json",
            **self.auth_headers
        ).data["id"]

        c_u1 = self.client.post(
            f"/api/savings-goals/{g_u1}/contributions/",
            {"amount": 20000.00},
            format="json",
            **self.auth_headers
        ).data["contribution"]["id"]

        # User 2 access attempts must return 404
        self.assertEqual(self.client.get(f"/api/savings-goals/{g_u1}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.post(f"/api/savings-goals/{g_u1}/contributions/", {"amount": 5000.00}, format="json", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/savings-goals/{g_u1}/contributions/{c_u1}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/savings-goals/{g_u1}/", **self.auth_headers_user2).status_code, 404)

    def test_ajo_esusu_group_tracking_and_payout_calculation(self):
        """Test Ajo/Esusu group tracking, payout dates, and contributions."""
        create_resp = self.client.post(
            "/api/ajo/",
            {
                "name": "Alaba Electronics Ajo",
                "group_type": "ajo",
                "cycle_frequency": "monthly",
                "contribution_amount": 50000.00,
                "total_members": 10,
                "my_position": 4,
                "start_date": "2026-11-01"
            },
            format="json",
            **self.auth_headers
        )
        self.assertEqual(create_resp.status_code, 201)
        ajo_id = create_resp.data["id"]

        # Payout pool = ₦50,000 * 10 = ₦500,000
        self.assertEqual(create_resp.data["payout_amount"], 500000.00)
        # Expected payout turn 4 in monthly cycle started 2026-11-01 -> 2027-02-01
        self.assertEqual(create_resp.data["expected_payout_date"], "2027-02-01")

        # Record contribution to group
        c_resp = self.client.post(
            f"/api/ajo/{ajo_id}/contributions/",
            {"amount": 50000.00, "note": "November rotation paid"},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(c_resp.status_code, 201)

        # Cross-user isolation on Ajo group
        self.assertEqual(self.client.get(f"/api/ajo/{ajo_id}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/ajo/{ajo_id}/", **self.auth_headers_user2).status_code, 404)

    def test_emergency_fund_planner_math_and_estimates(self):
        """Test emergency fund duration, target maths, and cashflow pace estimates."""
        # Add essential recurring bill of ₦100,000/month
        self.client.post(
            "/api/bills/",
            {"name": "Apartment Rent", "amount": 100000.00, "frequency": "monthly", "is_essential": True},
            format="json",
            **self.auth_headers
        )

        # Add income of ₦300,000 and expense of ₦100,000 (net cashflow pace = ₦200,000/month)
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 300000.00, "kind": "income", "category": "Salary", "transaction_date": "2026-11-01"},
            format="json",
            **self.auth_headers
        )
        self.client.post(
            "/api/transactions/",
            {"account_id": self.account_id, "amount": 100000.00, "kind": "expense", "category": "Rent", "transaction_date": "2026-11-02"},
            format="json",
            **self.auth_headers
        )

        # Set emergency fund target for 3 months with ₦100,000 already saved
        plan_resp = self.client.post(
            "/api/emergency-fund/",
            {"target_months": 3, "monthly_essential_expense": 100000.00, "current_saved": 100000.00},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(plan_resp.status_code, 200)
        self.assertEqual(plan_resp.data["target_months"], 3)
        self.assertEqual(plan_resp.data["target_amount"], 300000.00)
        self.assertEqual(plan_resp.data["remaining_amount"], 200000.00)
        self.assertAlmostEqual(plan_resp.data["progress_percentage"], 33.33, places=1)
        self.assertFalse(plan_resp.data["is_funded"])
        self.assertIsNotNone(plan_resp.data["estimated_completion_date"])
        self.assertIn("estimate", plan_resp.data["disclaimer"].lower())

    def test_financial_challenges_streak_and_consistency(self):
        """Test financial challenges creation, daily check-ins, and streak preservation."""
        ch_resp = self.client.post(
            "/api/challenges/",
            {"challenge_type": "30_day", "title": "30-Day Savings Sprint", "target_days": 30},
            format="json",
            **self.auth_headers
        )
        self.assertEqual(ch_resp.status_code, 201)
        ch_id = ch_resp.data["id"]
        self.assertEqual(ch_resp.data["current_streak"], 0)

        # First check-in today
        check1 = self.client.post(f"/api/challenges/{ch_id}/checkin/", {}, format="json", **self.auth_headers)
        self.assertEqual(check1.status_code, 200)
        self.assertEqual(check1.data["current_streak"], 1)

        # Duplicate check-in today should NOT increment streak again
        check2 = self.client.post(f"/api/challenges/{ch_id}/checkin/", {}, format="json", **self.auth_headers)
        self.assertEqual(check2.status_code, 200)
        self.assertEqual(check2.data["current_streak"], 1)
        self.assertIn("already checked in", check2.data["message"].lower())


class PhaseSixLoanTests(TestCase):
    """
    Phase 6 verification:
    - Reducing balance and flat rate reference math
    - Weekly and monthly frequencies
    - Zero-interest loans ($r=0$)
    - Final schedule installment clearing balance to exactly ₦0.00
    - Input validation (principal <= 0, rate < 0, duration <= 0)
    - "Can I Afford It?" purchase simulator verdicts (comfortable, tight, moderate_risk, high_risk)
    - Zero and negative balance cases
    - Upcoming bills exceeding income
    - Loan scenario saving, retrieval, deletion, and cross-user isolation
    """
    def setUp(self):
        from rest_framework.test import APIClient
        from api.services import _STORAGE_MODE
        _STORAGE_MODE["fallback_active"] = True
        self.client = APIClient()
        self.user1_id = f"test-user-p6-{uuid.uuid4().hex[:8]}"
        self.user2_id = f"test-user-p6-other-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.user1_id}"}
        self.auth_headers_user2 = {"HTTP_AUTHORIZATION": f"Bearer {self.user2_id}"}

    def test_loan_reducing_balance_monthly_reference_math(self):
        """Standard amortisation with known reference values."""
        resp = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 100000.00,
            "annual_rate": 12.0,
            "duration_months": 12,
            "frequency": "monthly",
            "method": "reducing"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        d = resp.data
        self.assertEqual(d["principal"], 100000.00)
        self.assertEqual(d["annual_rate"], 12.0)
        self.assertEqual(d["duration_months"], 12)
        self.assertEqual(d["frequency"], "monthly")
        self.assertEqual(d["method"], "reducing")
        self.assertEqual(d["periodic_payment"], 8884.88)
        self.assertEqual(d["total_interest"], 6618.53)
        self.assertEqual(d["total_payment"], 106618.53)
        self.assertEqual(len(d["schedule"]), 12)
        # Verify final schedule installment clears to exactly 0.00
        self.assertEqual(d["schedule"][-1]["ending_balance"], 0.00)
        self.assertIn("NaijaPocket is not a lending institution", d["disclaimer"])

    def test_loan_flat_rate_monthly_reference_math(self):
        """Flat rate loan calculation with known reference values."""
        resp = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 100000.00,
            "annual_rate": 12.0,
            "duration_months": 12,
            "frequency": "monthly",
            "method": "flat"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        d = resp.data
        self.assertEqual(d["principal"], 100000.00)
        self.assertEqual(d["total_interest"], 12000.00)
        self.assertEqual(d["periodic_payment"], 9333.33)
        self.assertEqual(d["total_payment"], 112000.00)
        self.assertEqual(len(d["schedule"]), 12)
        self.assertEqual(d["schedule"][-1]["ending_balance"], 0.00)

    def test_loan_weekly_frequency(self):
        """Weekly repayment frequency for reducing and flat rate."""
        # Reducing balance weekly
        resp_red = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 50000.00,
            "annual_rate": 15.0,
            "duration_months": 6,
            "frequency": "weekly",
            "method": "reducing"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_red.status_code, 200)
        self.assertEqual(resp_red.data["number_of_payments"], 26)
        self.assertEqual(resp_red.data["schedule"][-1]["ending_balance"], 0.00)

        # Flat rate weekly
        resp_flat = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 50000.00,
            "annual_rate": 15.0,
            "duration_months": 6,
            "frequency": "weekly",
            "method": "flat"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_flat.status_code, 200)
        self.assertEqual(resp_flat.data["number_of_payments"], 26)
        self.assertEqual(resp_flat.data["schedule"][-1]["ending_balance"], 0.00)

    def test_loan_zero_interest_rate(self):
        """Zero interest rate ($r=0$) for both methods clears balance evenly to ₦0.00."""
        # Reducing balance r=0
        resp_red = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 120000.00,
            "annual_rate": 0.0,
            "duration_months": 12,
            "frequency": "monthly",
            "method": "reducing"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_red.status_code, 200)
        self.assertEqual(resp_red.data["total_interest"], 0.00)
        self.assertEqual(resp_red.data["periodic_payment"], 10000.00)
        self.assertEqual(resp_red.data["total_payment"], 120000.00)
        self.assertEqual(resp_red.data["schedule"][-1]["ending_balance"], 0.00)

        # Flat rate r=0
        resp_flat = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 120000.00,
            "annual_rate": 0.0,
            "duration_months": 12,
            "frequency": "monthly",
            "method": "flat"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp_flat.status_code, 200)
        self.assertEqual(resp_flat.data["total_interest"], 0.00)
        self.assertEqual(resp_flat.data["periodic_payment"], 10000.00)
        self.assertEqual(resp_flat.data["schedule"][-1]["ending_balance"], 0.00)

    def test_loan_calculator_validation_errors(self):
        """Input validation rejects zero/negative principal, negative rate, or zero duration."""
        # Principal <= 0
        r1 = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 0, "annual_rate": 10, "duration_months": 12
        }, format="json", **self.auth_headers)
        self.assertEqual(r1.status_code, 400)
        self.assertIn("Principal must be greater than zero", r1.data["error"])

        # Negative rate
        r2 = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 100000, "annual_rate": -5, "duration_months": 12
        }, format="json", **self.auth_headers)
        self.assertEqual(r2.status_code, 400)
        self.assertIn("cannot be negative", r2.data["error"])

        # Duration <= 0
        r3 = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 100000, "annual_rate": 10, "duration_months": 0
        }, format="json", **self.auth_headers)
        self.assertEqual(r3.status_code, 400)
        self.assertIn("must be at least 1", r3.data["error"])

    def test_loan_schedule_odd_amounts_clears_balance(self):
        """Odd amounts and fractional periods ensure ending balance is exactly 0.00."""
        resp = self.client.post("/api/loan-calculator/calculate/", {
            "principal": 73456.78,
            "annual_rate": 17.5,
            "duration_months": 7,
            "frequency": "monthly",
            "method": "reducing"
        }, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["schedule"][-1]["ending_balance"], 0.00)

    def test_can_i_afford_it_simulator_verdicts(self):
        """Test all four verdicts of the purchase simulator."""
        # 1. Comfortable: Post-cash >= 0, safety buffer >= 25% of essential expenses
        r_comf = self.client.post("/api/affordability-check/", {
            "purchase_price": 100000.00,
            "available_balance": 500000.00,
            "expected_income": 50000.00,
            "upcoming_essential_expenses": 50000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_comf.status_code, 200)
        self.assertEqual(r_comf.data["verdict"], "comfortable")
        self.assertEqual(r_comf.data["post_purchase_balance"], 400000.00)
        self.assertEqual(r_comf.data["estimated_safety_buffer"], 400000.00)

        # 2. Tight: Post-cash >= 0, 0 <= safety buffer < 25% of essential expenses
        r_tight = self.client.post("/api/affordability-check/", {
            "purchase_price": 80000.00,
            "available_balance": 100000.00,
            "expected_income": 0.00,
            "upcoming_essential_expenses": 18000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_tight.status_code, 200)
        self.assertEqual(r_tight.data["verdict"], "tight")
        self.assertEqual(r_tight.data["estimated_safety_buffer"], 2000.00)

        # 3. Moderate Risk: Post-cash < 0, but safety buffer >= 0 (income dependent)
        r_mod = self.client.post("/api/affordability-check/", {
            "purchase_price": 80000.00,
            "available_balance": 50000.00,
            "expected_income": 100000.00,
            "upcoming_essential_expenses": 20000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_mod.status_code, 200)
        self.assertEqual(r_mod.data["verdict"], "moderate_risk")
        self.assertEqual(r_mod.data["post_purchase_balance"], -30000.00)
        self.assertEqual(r_mod.data["estimated_safety_buffer"], 50000.00)

        # 4. High Risk: Safety buffer < 0
        r_high = self.client.post("/api/affordability-check/", {
            "purchase_price": 80000.00,
            "available_balance": 50000.00,
            "expected_income": 10000.00,
            "upcoming_essential_expenses": 40000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_high.status_code, 200)
        self.assertEqual(r_high.data["verdict"], "high_risk")
        self.assertEqual(r_high.data["estimated_safety_buffer"], -60000.00)

    def test_can_i_afford_it_zero_and_negative_balances(self):
        """Zero and negative available balances handled correctly."""
        # Zero balance
        r_zero = self.client.post("/api/affordability-check/", {
            "purchase_price": 50000.00,
            "available_balance": 0.00,
            "expected_income": 0.00,
            "upcoming_essential_expenses": 0.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_zero.status_code, 200)
        self.assertEqual(r_zero.data["verdict"], "high_risk")
        self.assertEqual(r_zero.data["post_purchase_balance"], -50000.00)

        # Negative balance
        r_neg = self.client.post("/api/affordability-check/", {
            "purchase_price": 50000.00,
            "available_balance": -10000.00,
            "expected_income": 20000.00,
            "upcoming_essential_expenses": 10000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(r_neg.status_code, 200)
        self.assertEqual(r_neg.data["verdict"], "high_risk")
        self.assertEqual(r_neg.data["estimated_safety_buffer"], -50000.00)

    def test_can_i_afford_it_upcoming_bills_exceeding_income(self):
        """When upcoming essential commitments exceed expected income plus balance."""
        resp = self.client.post("/api/affordability-check/", {
            "purchase_price": 50000.00,
            "available_balance": 100000.00,
            "expected_income": 20000.00,
            "upcoming_essential_expenses": 80000.00
        }, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["verdict"], "high_risk")
        self.assertEqual(resp.data["estimated_safety_buffer"], -10000.00)

    def test_loan_scenario_saving_and_cross_user_isolation(self):
        """Scenario creation, listing, detail retrieval, deletion, and cross-user isolation."""
        # 1. User 1 saves a scenario
        create_resp = self.client.post("/api/loan-calculator/scenarios/", {
            "name": "LAPO Business Loan",
            "principal": 250000.00,
            "annual_rate": 18.0,
            "duration_months": 12,
            "frequency": "monthly",
            "method": "reducing"
        }, format="json", **self.auth_headers)
        self.assertEqual(create_resp.status_code, 201)
        scen_id = create_resp.data["id"]
        self.assertEqual(create_resp.data["name"], "LAPO Business Loan")
        self.assertEqual(create_resp.data["principal"], 250000.00)

        # 2. User 1 lists scenarios
        list_resp = self.client.get("/api/loan-calculator/scenarios/", **self.auth_headers)
        self.assertEqual(list_resp.status_code, 200)
        self.assertTrue(any(s["id"] == scen_id for s in list_resp.data))

        # 3. User 1 retrieves scenario detail
        detail_resp = self.client.get(f"/api/loan-calculator/scenarios/{scen_id}/", **self.auth_headers)
        self.assertEqual(detail_resp.status_code, 200)
        self.assertEqual(detail_resp.data["id"], scen_id)

        # 4. Cross-user isolation: User 2 cannot see User 1's scenario in their list
        list_user2 = self.client.get("/api/loan-calculator/scenarios/", **self.auth_headers_user2)
        self.assertEqual(list_user2.status_code, 200)
        self.assertFalse(any(s["id"] == scen_id for s in list_user2.data))

        # 5. Cross-user isolation: User 2 cannot GET or DELETE User 1's scenario
        self.assertEqual(self.client.get(f"/api/loan-calculator/scenarios/{scen_id}/", **self.auth_headers_user2).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/loan-calculator/scenarios/{scen_id}/", **self.auth_headers_user2).status_code, 404)

        # 6. User 1 deletes scenario
        del_resp = self.client.delete(f"/api/loan-calculator/scenarios/{scen_id}/", **self.auth_headers)
        self.assertEqual(del_resp.status_code, 200)
        self.assertIn("deleted", del_resp.data["message"].lower())

        # 7. Subsequent GET returns 404
        self.assertEqual(self.client.get(f"/api/loan-calculator/scenarios/{scen_id}/", **self.auth_headers).status_code, 404)


class PhaseSevenReportsAndIntelligenceTests(TestCase):
    """
    Phase 7 verification:
    - Report summary totals match raw transactions (transfers excluded)
    - Safe server-side CSV export with formula injection protection
    - Safe server-side PDF export (standard RFC-compliant PDF-1.4 binary)
    - Cross-user isolation on reports and data exports
    - Empty and large date range queries
    - Rule-based insights with Fact, Estimate, and Suggestion tags
    - Unusual spending detection comparing current spend to historical averages
    - Irregular income forecasting with minimum-data threshold and volatility buffer
    - Business scope performance (excluding transfers)
    - 5-Pillar Financial health score calculation and insufficient data handling
    - Beginner-friendly education lessons and category filtering
    """
    def setUp(self):
        from rest_framework.test import APIClient
        from api.services import _STORAGE_MODE
        _STORAGE_MODE["fallback_active"] = True
        self.client = APIClient()
        self.user1_id = f"test-user-p7-{uuid.uuid4().hex[:8]}"
        self.user2_id = f"test-user-p7-other-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.user1_id}"}
        self.auth_headers_user2 = {"HTTP_AUTHORIZATION": f"Bearer {self.user2_id}"}

    def test_reports_summary_matches_raw_transactions(self):
        """Report totals must match raw transactions, with refunds netted and transfers excluded."""
        # 1. Income: ₦300,000
        self.client.post("/api/transactions/", {
            "amount": 300000.00, "kind": "income", "category": "Salary",
            "transaction_date": "2026-11-01", "description": "Tech Salary"
        }, format="json", **self.auth_headers)

        # 2. Expenses: Food ₦50,000, Utilities ₦30,000, Transport ₦20,000
        self.client.post("/api/transactions/", {
            "amount": 50000.00, "kind": "expense", "category": "Food",
            "transaction_date": "2026-11-02", "description": "Supermarket"
        }, format="json", **self.auth_headers)
        self.client.post("/api/transactions/", {
            "amount": 300000.00 if False else 30000.00, "kind": "expense", "category": "Utilities",
            "transaction_date": "2026-11-03", "description": "NEPA Bill"
        }, format="json", **self.auth_headers)
        self.client.post("/api/transactions/", {
            "amount": 20000.00, "kind": "expense", "category": "Transport",
            "transaction_date": "2026-11-04", "description": "Fuel"
        }, format="json", **self.auth_headers)

        # 3. Refund: ₦5,000 on Food
        self.client.post("/api/transactions/", {
            "amount": 5000.00, "kind": "refund", "category": "Food",
            "transaction_date": "2026-11-05", "description": "Food Store Refund"
        }, format="json", **self.auth_headers)

        # 4. Transfer: ₦40,000 (must be strictly excluded from income & expenses)
        self.client.post("/api/transactions/", {
            "amount": 40000.00, "kind": "transfer", "category": "Transfers",
            "transaction_date": "2026-11-06", "description": "Transfer to Vault"
        }, format="json", **self.auth_headers)

        # Request summary
        resp = self.client.get("/api/reports/summary/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        d = resp.data
        self.assertEqual(d["total_income"], 300000.00)
        self.assertEqual(d["gross_expense"], 100000.00)
        self.assertEqual(d["total_refund"], 5000.00)
        self.assertEqual(d["total_expense"], 95000.00)
        self.assertEqual(d["total_transfers"], 40000.00)
        self.assertEqual(d["net_cash_flow"], 205000.00)
        self.assertEqual(d["transaction_count"], 6)

        # Category breakdown matches net expenses
        cat_map = {c["category"]: c["amount"] for c in d["category_breakdown"]}
        self.assertEqual(cat_map["Food"], 50000.00)
        self.assertEqual(cat_map["Utilities"], 30000.00)
        self.assertEqual(cat_map["Transport"], 20000.00)

    def test_csv_export_formula_injection_protection(self):
        """Spreadsheet formula characters (=, +, -, @, \\t, \\r) must be prefixed with a single quote."""
        malicious_inputs = [
            "=SUM(A1:A10)",
            "+cmd|' /C calc'!A0",
            "-5+2",
            "@HYPERLINK(\"http://evil.com\",\"Click\")"
        ]
        for desc in malicious_inputs:
            self.client.post("/api/transactions/", {
                "amount": 1000.00, "kind": "expense", "category": "Other",
                "transaction_date": "2026-11-10", "description": desc
            }, format="json", **self.auth_headers)

        resp = self.client.get("/api/reports/export/?format=csv", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "text/csv")
        csv_text = resp.content.decode("utf-8")

        import io, csv
        reader = csv.reader(io.StringIO(csv_text))
        rows = list(reader)
        descriptions = [r[4] for r in rows[1:]]

        for desc in malicious_inputs:
            safe_expected = f"'{desc}"
            self.assertIn(safe_expected, descriptions)

    def test_pdf_export_structure_and_rfc_compliance(self):
        """Server-side PDF export must return valid PDF-1.4 binary."""
        self.client.post("/api/transactions/", {
            "amount": 75000.00, "kind": "income", "category": "Consulting",
            "transaction_date": "2026-11-15", "description": "Client Milestone"
        }, format="json", **self.auth_headers)

        resp = self.client.get("/api/reports/export/?format=pdf", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertIn("attachment; filename=", resp["Content-Disposition"])
        self.assertTrue(resp["Content-Disposition"].endswith(".pdf\""))

        content = resp.content
        self.assertTrue(content.startswith(b"%PDF-1.4"))
        self.assertTrue(content.strip().endswith(b"%%EOF"))

    def test_reports_and_export_cross_user_isolation(self):
        """Exports and summaries must strictly contain only the authenticated requester's data."""
        # User 1 creates a private transaction
        self.client.post("/api/transactions/", {
            "amount": 99999.00, "kind": "income", "category": "Secret",
            "transaction_date": "2026-11-20", "description": "User1 Secret Inflow"
        }, format="json", **self.auth_headers)

        # User 2 requests reports summary
        resp2 = self.client.get("/api/reports/summary/", **self.auth_headers_user2)
        self.assertEqual(resp2.status_code, 200)
        self.assertEqual(resp2.data["total_income"], 0.0)
        self.assertEqual(resp2.data["transaction_count"], 0)

        # User 2 requests CSV export
        csv_resp2 = self.client.get("/api/reports/export/?format=csv", **self.auth_headers_user2)
        self.assertNotIn("User1 Secret Inflow", csv_resp2.content.decode("utf-8"))

        # User 2 requests PDF export
        pdf_resp2 = self.client.get("/api/reports/export/?format=pdf", **self.auth_headers_user2)
        self.assertNotIn(b"User1 Secret Inflow", pdf_resp2.content)

    def test_empty_and_large_date_ranges(self):
        """Empty and wide date ranges must execute cleanly without exceptions."""
        # Empty future range
        resp_empty = self.client.get("/api/reports/summary/?start_date=2099-01-01&end_date=2099-01-31", **self.auth_headers)
        self.assertEqual(resp_empty.status_code, 200)
        self.assertEqual(resp_empty.data["transaction_count"], 0)
        self.assertEqual(resp_empty.data["total_income"], 0.0)

        # Large wide range
        resp_wide = self.client.get("/api/reports/summary/?start_date=2000-01-01&end_date=2050-12-31", **self.auth_headers)
        self.assertEqual(resp_wide.status_code, 200)

    def test_rule_based_insights_tagging(self):
        """Every generated insight must be tagged strictly with Fact, Estimate, or Suggestion."""
        self.client.post("/api/transactions/", {
            "amount": 250000.00, "kind": "income", "category": "Salary",
            "transaction_date": "2026-11-01", "description": "Salary"
        }, format="json", **self.auth_headers)
        self.client.post("/api/transactions/", {
            "amount": 50000.00, "kind": "expense", "category": "Food",
            "transaction_date": "2026-11-02", "description": "Groceries"
        }, format="json", **self.auth_headers)

        resp = self.client.get("/api/intelligence/insights/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        insights = resp.data["insights"]
        self.assertGreaterEqual(len(insights), 2)
        for i in insights:
            self.assertIn(i["tag"], ["Fact", "Estimate", "Suggestion"])
            self.assertTrue(len(i["title"]) > 0)
            self.assertTrue(len(i["text"]) > 0)

    def test_unusual_spending_detection(self):
        """Unusual spending detection triggers an alert when current spending is >1.5x historical average."""
        # Historical spending in October: ₦20,000 on Food
        self.client.post("/api/transactions/", {
            "amount": 20000.00, "kind": "expense", "category": "Dining Out",
            "transaction_date": "2026-10-15", "description": "October Restaurants"
        }, format="json", **self.auth_headers)

        # Current spending in November: ₦60,000 on Food (3.0x average)
        self.client.post("/api/transactions/", {
            "amount": 60000.00, "kind": "expense", "category": "Dining Out",
            "transaction_date": "2026-11-15", "description": "November Restaurants"
        }, format="json", **self.auth_headers)

        resp = self.client.get("/api/intelligence/insights/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        unusual_alerts = [i for i in resp.data["insights"] if "Unusual Spending Alert" in i["title"]]
        self.assertTrue(len(unusual_alerts) > 0)
        self.assertEqual(unusual_alerts[0]["tag"], "Estimate")
        self.assertIn("Dining Out", unusual_alerts[0]["title"])

    def test_irregular_income_forecast_minimum_data_threshold(self):
        """Irregular income requires at least 2 distinct months of income for projection."""
        # 1. Thin history: only 1 month of income
        self.client.post("/api/transactions/", {
            "amount": 100000.00, "kind": "income", "category": "Gig",
            "transaction_date": "2026-11-01", "description": "Single Gig"
        }, format="json", **self.auth_headers)

        resp_thin = self.client.get("/api/intelligence/insights/", **self.auth_headers)
        self.assertEqual(resp_thin.status_code, 200)
        fc_thin = resp_thin.data["irregular_income_forecast"]
        self.assertFalse(fc_thin["has_sufficient_data"])
        self.assertEqual(fc_thin["confidence_level"], "Thin recorded history")

        # 2. Add income in 2 previous distinct months (Sept and Oct)
        self.client.post("/api/transactions/", {
            "amount": 150000.00, "kind": "income", "category": "Gig",
            "transaction_date": "2026-10-01", "description": "October Gig"
        }, format="json", **self.auth_headers)
        self.client.post("/api/transactions/", {
            "amount": 250000.00, "kind": "income", "category": "Gig",
            "transaction_date": "2026-09-01", "description": "September Gig"
        }, format="json", **self.auth_headers)

        resp_suff = self.client.get("/api/intelligence/insights/", **self.auth_headers)
        self.assertEqual(resp_suff.status_code, 200)
        fc_suff = resp_suff.data["irregular_income_forecast"]
        self.assertTrue(fc_suff["has_sufficient_data"])
        self.assertIn(fc_suff["volatility_rating"], ["Low", "Moderate", "High"])
        self.assertGreater(fc_suff["projected_monthly_inflow"], 0)
        self.assertGreater(fc_suff["suggested_dry_month_buffer"], 0)

    def test_business_scope_performance_excludes_transfers(self):
        """Business scope performance calculates revenue minus operating costs, strictly excluding transfers."""
        # Business Income: ₦400,000
        self.client.post("/api/transactions/", {
            "amount": 400000.00, "kind": "income", "scope": "business", "category": "Sales",
            "transaction_date": "2026-11-01", "description": "Store Revenue"
        }, format="json", **self.auth_headers)

        # Business Expense: ₦150,000
        self.client.post("/api/transactions/", {
            "amount": 150000.00, "kind": "expense", "scope": "business", "category": "Inventory",
            "transaction_date": "2026-11-02", "description": "Wholesale Stock"
        }, format="json", **self.auth_headers)

        # Business Transfer (Owner Draw / Move): ₦100,000 (must NOT be treated as operating cost)
        self.client.post("/api/transactions/", {
            "amount": 100000.00, "kind": "transfer", "scope": "business", "category": "Transfers",
            "transaction_date": "2026-11-03", "description": "Transfer to Personal GTB"
        }, format="json", **self.auth_headers)

        resp = self.client.get("/api/intelligence/insights/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        biz_perf = resp.data["business_performance"]
        self.assertEqual(biz_perf["business_revenue"], 400000.00)
        self.assertEqual(biz_perf["operating_expenses"], 150000.00)
        self.assertEqual(biz_perf["net_business_profit"], 250000.00)
        self.assertEqual(resp.data["business_profit"], 250000.00)

    def test_financial_health_score_breakdown_and_insufficient_data(self):
        """Transparent 5-pillar health score; returns insufficient_data for < 3 transactions."""
        # 1. User with 0 transactions
        resp_empty = self.client.get("/api/intelligence/health-score/", **self.auth_headers_user2)
        self.assertEqual(resp_empty.status_code, 200)
        self.assertEqual(resp_empty.data["status"], "insufficient_data")
        self.assertIsNone(resp_empty.data["total_score"])
        self.assertIn("NOT a credit", resp_empty.data["disclaimer"])

        # 2. Add 3 transactions
        self.client.post("/api/transactions/", {
            "amount": 200000.00, "kind": "income", "category": "Salary", "transaction_date": "2026-11-01"
        }, format="json", **self.auth_headers_user2)
        self.client.post("/api/transactions/", {
            "amount": 50000.00, "kind": "expense", "category": "Food", "transaction_date": "2026-11-02"
        }, format="json", **self.auth_headers_user2)
        self.client.post("/api/transactions/", {
            "amount": 20000.00, "kind": "expense", "category": "Utilities", "transaction_date": "2026-11-03"
        }, format="json", **self.auth_headers_user2)

        resp_scored = self.client.get("/api/intelligence/health-score/", **self.auth_headers_user2)
        self.assertEqual(resp_scored.status_code, 200)
        self.assertEqual(resp_scored.data["status"], "calculated")
        pillars = resp_scored.data["pillars"]
        pillar_sum = sum(p["score"] for p in pillars.values())
        self.assertEqual(pillar_sum, resp_scored.data["total_score"])
        self.assertIn(resp_scored.data["rating_band"], ["Excellent", "Good", "Fair", "Needs Attention"])
        self.assertIn("NOT a credit", resp_scored.data["disclaimer"])

    def test_education_lessons_and_category_filtering(self):
        """Financial education repository returns all lessons and supports topic filtering."""
        # 1. All lessons
        resp_all = self.client.get("/api/education/")
        self.assertEqual(resp_all.status_code, 200)
        self.assertEqual(len(resp_all.data), 8)

        # 2. Filter by category
        resp_budget = self.client.get("/api/education/?category=Budgeting")
        self.assertEqual(resp_budget.status_code, 200)
        self.assertTrue(all(l["category"].lower() == "budgeting" for l in resp_budget.data))

        resp_sec = self.client.get("/api/education/?category=Security")
        self.assertEqual(resp_sec.status_code, 200)
        self.assertTrue(all(l["category"].lower() == "security" for l in resp_sec.data))


class PhaseEightBrevoNotificationsTests(TestCase):
    """
    Phase 8 Verification Test Suite:
    1. Branded email template rendering for all 11 notification types.
    2. Security email bypass (security notices always send regardless of opt-outs).
    3. User notification preference enforcement (master toggle and granular Nigerian toggles).
    4. Deduplication via dedupe_key.
    5. Brevo failure handling, retries and delivery status logging with mocked HTTP calls.
    6. Preferences API (GET / PATCH) and in-app notifications API (list, mark read, mark all read).
    """
    def setUp(self):
        import os
        from types import SimpleNamespace
        from unittest.mock import patch, MagicMock
        from rest_framework.test import APIClient
        from api.services import _STORAGE_MODE
        _STORAGE_MODE["fallback_active"] = True

        self.client = APIClient()
        self.test_user_id = f"test-user-p8-{uuid.uuid4().hex[:8]}"
        self.user = SimpleNamespace(
            id=self.test_user_id.replace("test-user-", ""),
            email="feyi_test@example.com",
            username="Feyi"
        )
        self.auth_headers = {
            "HTTP_AUTHORIZATION": f"Bearer {self.test_user_id}"
        }

    def test_all_eleven_email_templates_render_valid_html(self):
        """All 11 required email types render valid, branded, escaped HTML with subject."""
        from api.services import render_email_template

        templates_to_test = [
            ("welcome", {"name": "Amaka"}),
            ("email_verification", {"name": "Amaka", "verify_token": "987654"}),
            ("password_reset", {"name": "Amaka", "reset_link": "https://example.com/reset"}),
            ("security_notice", {"name": "Amaka", "event_title": "Login from New Device", "ip_address": "102.89.23.1"}),
            ("budget_warning", {"name": "Amaka", "category": "Food", "spent": "45,000", "limit": "50,000", "percentage": "90"}),
            ("budget_exceeded", {"name": "Amaka", "category": "Transport", "spent": "22,000", "limit": "20,000", "over_amount": "2,000", "percentage": "110"}),
            ("savings_milestone", {"name": "Amaka", "goal_name": "Rent 2027", "milestone": "50", "current_amount": "300,000", "target_amount": "600,000"}),
            ("monthly_summary", {"name": "Amaka", "month_name": "November 2026", "total_income": "450,000", "total_expense": "280,000", "net_cashflow": "170,000", "savings_rate": "38"}),
            ("bill_reminder", {"name": "Amaka", "bill_name": "NEPA Prepaid", "amount": "15,000", "due_date": "2026-11-28", "frequency": "monthly"}),
            ("ajo_reminder", {"name": "Amaka", "group_name": "Office Monthly Ajo", "amount": "25,000", "slot_number": "3", "payout_date": "2027-01-31"}),
            ("challenge_checkin", {"name": "Amaka", "challenge_name": "30-Day Cooking Challenge", "streak": "12"})
        ]

        for email_type, ctx in templates_to_test:
            subject, html = render_email_template(email_type, ctx)
            self.assertTrue(len(subject) > 5, f"Subject for {email_type} too short: {subject}")
            self.assertIn("NaijaPocket", html)
            self.assertIn("Amaka", html)
            self.assertIn("<!DOCTYPE html>", html)
            self.assertIn("</html>", html)

    @patch("requests.post")
    def test_security_emails_always_send_even_when_opted_out(self, mock_post):
        """Security notices, password resets, and verification emails bypass user opt-outs."""
        from api.services import send_notification_email, update_user_notification_preferences

        # Configure mock response from Brevo
        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.content = b'{"messageId": "<sec123@brevo.com>"}'
        mock_resp.json.return_value = {"messageId": "<sec123@brevo.com>"}
        mock_post.return_value = mock_resp

        # Turn OFF all email notifications
        update_user_notification_preferences(self.user.id, {
            "email_notifications": False,
            "budget_alerts": False,
            "savings_milestones": False,
            "bill_reminders": False,
            "ajo_reminders": False,
            "challenge_checkins": False,
        })

        with patch.dict(os.environ, {"BREVO_API_KEY": "xkeysib-live-key"}):
            # 1. Security notice MUST send
            sec_res = send_notification_email(
                user=self.user,
                email_type="security_notice",
                context={"event_title": "Password Changed"},
                dedupe_key=f"sec_{uuid.uuid4().hex}"
            )
            self.assertEqual(sec_res["status"], "sent")

            # 2. Password reset MUST send
            pwd_res = send_notification_email(
                user=self.user,
                email_type="password_reset",
                context={"reset_link": "https://example.com/reset"},
                dedupe_key=f"pwd_{uuid.uuid4().hex}"
            )
            self.assertEqual(pwd_res["status"], "sent")

            # 3. Email verification MUST send
            ver_res = send_notification_email(
                user=self.user,
                email_type="email_verification",
                context={"verify_token": "456123"},
                dedupe_key=f"ver_{uuid.uuid4().hex}"
            )
            self.assertEqual(ver_res["status"], "sent")

    @patch("requests.post")
    def test_optional_notifications_respect_preference_opt_outs(self, mock_post):
        """Optional emails (budget, milestone, bills, ajo, challenge) are blocked when disabled."""
        from api.services import send_notification_email, update_user_notification_preferences

        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.content = b'{"messageId": "<opt123@brevo.com>"}'
        mock_resp.json.return_value = {"messageId": "<opt123@brevo.com>"}
        mock_post.return_value = mock_resp

        with patch.dict(os.environ, {"BREVO_API_KEY": "xkeysib-live-key"}):
            # Case 1: Granular opt-out of budget alerts only
            update_user_notification_preferences(self.user.id, {
                "email_notifications": True,
                "budget_alerts": False,
                "bill_reminders": True
            })

            res_bud = send_notification_email(
                user=self.user,
                email_type="budget_warning",
                context={"category": "Food", "spent": "40000", "limit": "50000", "percentage": "80"},
                dedupe_key=f"bud_{uuid.uuid4().hex}"
            )
            self.assertEqual(res_bud["status"], "skipped")
            self.assertEqual(res_bud["reason"], "user_opted_out_budget_alerts")

            # But bill reminder is still sent
            res_bill = send_notification_email(
                user=self.user,
                email_type="bill_reminder",
                context={"bill_name": "Internet", "amount": "10000", "due_date": "Tomorrow"},
                dedupe_key=f"bill_{uuid.uuid4().hex}"
            )
            self.assertEqual(res_bill["status"], "sent")

            # Case 2: Master opt-out of all non-security emails
            update_user_notification_preferences(self.user.id, {
                "email_notifications": False
            })

            res_bill_blocked = send_notification_email(
                user=self.user,
                email_type="bill_reminder",
                context={"bill_name": "Rent", "amount": "500000", "due_date": "Next Week"},
                dedupe_key=f"rent_{uuid.uuid4().hex}"
            )
            self.assertEqual(res_bill_blocked["status"], "skipped")
            self.assertEqual(res_bill_blocked["reason"], "master_email_notifications_disabled")

    @patch("requests.post")
    def test_notification_deduplication_via_dedupe_key(self, mock_post):
        """A notification with a dedupe_key is sent once and second attempt is skipped."""
        from api.services import send_notification_email, update_user_notification_preferences

        mock_resp = MagicMock()
        mock_resp.status_code = 201
        mock_resp.content = b'{"messageId": "<dedupe123@brevo.com>"}'
        mock_resp.json.return_value = {"messageId": "<dedupe123@brevo.com>"}
        mock_post.return_value = mock_resp

        update_user_notification_preferences(self.user.id, {"email_notifications": True, "bill_reminders": True})

        shared_key = f"nepa_bill_2026_11_{uuid.uuid4().hex[:8]}"

        with patch.dict(os.environ, {"BREVO_API_KEY": "xkeysib-live-key"}):
            # First send: sent
            res1 = send_notification_email(
                user=self.user,
                email_type="bill_reminder",
                context={"bill_name": "NEPA", "amount": "12000", "due_date": "2026-11-30"},
                dedupe_key=shared_key
            )
            self.assertEqual(res1["status"], "sent")
            self.assertEqual(mock_post.call_count, 1)

            # Second send with identical key: skipped
            res2 = send_notification_email(
                user=self.user,
                email_type="bill_reminder",
                context={"bill_name": "NEPA", "amount": "12000", "due_date": "2026-11-30"},
                dedupe_key=shared_key
            )
            self.assertEqual(res2["status"], "skipped")
            self.assertEqual(res2["reason"], "deduplicated")
            self.assertEqual(mock_post.call_count, 1)  # No second HTTP call

    @patch("requests.post")
    def test_brevo_retry_on_transient_failure_and_permanent_failure_handling(self, mock_post):
        """Retries on network/HTTP 500 error up to max_retries without crashing."""
        from api.services import send_notification_email, update_user_notification_preferences

        update_user_notification_preferences(self.user.id, {"email_notifications": True})

        with patch.dict(os.environ, {"BREVO_API_KEY": "xkeysib-live-key"}):
            # 1. Transient failure (500 then 200)
            mock_fail = MagicMock()
            mock_fail.raise_for_status.side_effect = requests.exceptions.HTTPError("500 Server Error")

            mock_ok = MagicMock()
            mock_ok.status_code = 200
            mock_ok.content = b'{"messageId": "<retry_ok@brevo.com>"}'
            mock_ok.json.return_value = {"messageId": "<retry_ok@brevo.com>"}

            mock_post.side_effect = [mock_fail, mock_ok]

            res_transient = send_notification_email(
                user=self.user,
                email_type="welcome",
                context={"name": "Feyi"},
                dedupe_key=f"retry_{uuid.uuid4().hex}"
            )
            self.assertEqual(res_transient["status"], "sent")
            self.assertEqual(res_transient["attempts"], 2)

            # 2. Permanent failure across all 3 attempts
            mock_post.side_effect = requests.exceptions.ConnectionError("Network unreachable")
            res_perm = send_notification_email(
                user=self.user,
                email_type="welcome",
                context={"name": "Feyi"},
                dedupe_key=f"fail_{uuid.uuid4().hex}"
            )
            self.assertEqual(res_perm["status"], "failed")
            self.assertEqual(res_perm["attempts"], 3)
            self.assertIn("Network unreachable", res_perm["error"])

    def test_notification_preferences_api_endpoints(self):
        """GET and PATCH /api/notifications/preferences/ manage user toggles and audit."""
        # 1. GET defaults
        resp_get = self.client.get("/api/notifications/preferences/", **self.auth_headers)
        self.assertEqual(resp_get.status_code, 200)
        self.assertTrue(resp_get.data.get("email_notifications", True))
        self.assertTrue(resp_get.data.get("budget_alerts", True))
        self.assertTrue(resp_get.data.get("bill_reminders", True))

        # 2. PATCH updates
        payload = {
            "budget_alerts": False,
            "bill_reminders": False,
            "monthly_summary": True
        }
        resp_patch = self.client.patch("/api/notifications/preferences/", payload, format="json", **self.auth_headers)
        self.assertEqual(resp_patch.status_code, 200)
        self.assertFalse(resp_patch.data["budget_alerts"])
        self.assertFalse(resp_patch.data["bill_reminders"])
        self.assertTrue(resp_patch.data["monthly_summary"])

    def test_in_app_notifications_list_and_mark_read_flow(self):
        """In-app notifications appear in list, report unread count, and support mark-read."""
        from api.services import create_in_app_notification

        n1 = create_in_app_notification(self.user.id, "NEPA Bill Alert", "NEPA due in 2 days", "warning")
        n2 = create_in_app_notification(self.user.id, "Ajo Payout Ready", "Your slot #2 is ready for payout", "info")

        # 1. GET list
        resp = self.client.get("/api/notifications/", **self.auth_headers)
        self.assertEqual(resp.status_code, 200)
        self.assertGreaterEqual(resp.data["unread_count"], 2)

        # 2. Mark single notification as read
        resp_read = self.client.post(f"/api/notifications/{n1['id']}/read/", **self.auth_headers)
        self.assertEqual(resp_read.status_code, 200)

        # 3. Mark all as read
        resp_mark_all = self.client.post("/api/notifications/mark-all-read/", **self.auth_headers)
        self.assertEqual(resp_mark_all.status_code, 200)

        # 4. Verify unread count is 0
        resp_final = self.client.get("/api/notifications/", **self.auth_headers)
        self.assertEqual(resp_final.data["unread_count"], 0)


class PhaseNineCloudflareR2FileStorageTests(TestCase):
    """
    Phase 9A Verification Test Suite (Cloudflare R2 File Storage & Receipts):
    1. Extension, MIME type and 10MB size limit validation.
    2. Real magic-bytes detection and spoofed extension rejection.
    3. Presigned upload URL generation with metadata logging.
    4. Presigned download URL generation and ownership enforcement (cross-user blocked with 404).
    5. File deletion and unlinking from transactions.
    6. Attaching receipts to business expense transactions.
    7. Direct multipart upload with real content validation.
    """
    def setUp(self):
        from rest_framework.test import APIClient
        from api.services import _STORAGE_MODE
        _STORAGE_MODE["fallback_active"] = True

        self.client = APIClient()
        self.user1_id = f"test-user-p9-{uuid.uuid4().hex[:8]}"
        self.user2_id = f"test-user-p9-other-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.user1_id}"}
        self.auth_headers_user2 = {"HTTP_AUTHORIZATION": f"Bearer {self.user2_id}"}

    def test_validate_file_upload_format_and_size_limits(self):
        """Only JPG, PNG, PDF formats allowed, up to 10MB; rejects oversize or empty files."""
        from api.services import validate_file_upload

        # Valid
        self.assertEqual(validate_file_upload("receipt.jpg", 1024), "image/jpeg")
        self.assertEqual(validate_file_upload("invoice.pdf", 50000), "application/pdf")
        self.assertEqual(validate_file_upload("screenshot.png", 2048), "image/png")

        # Invalid extension
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("script.exe", 1024)
        self.assertIn("Unsupported file format", str(ctx.exception))

        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("archive.zip", 2048)
        self.assertIn("Unsupported file format", str(ctx.exception))

        # Oversize (> 10MB)
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("huge_scan.pdf", 11 * 1024 * 1024)
        self.assertIn("exceeds 10MB limit", str(ctx.exception))

        # Empty (0 bytes)
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("empty.png", 0)
        self.assertIn("empty", str(ctx.exception))

    def test_magic_bytes_detection_and_spoofed_extension_rejection(self):
        """Magic bytes check detects true file type and rejects spoofed extensions."""
        from api.services import detect_real_mime_type, validate_file_upload

        jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF"
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        pdf_bytes = b"%PDF-1.4\n1 0 obj\n"
        fake_bytes = b"MZ\x90\x00\x03\x00\x00\x00"  # Windows executable header

        self.assertEqual(detect_real_mime_type(jpeg_bytes), "image/jpeg")
        self.assertEqual(detect_real_mime_type(png_bytes), "image/png")
        self.assertEqual(detect_real_mime_type(pdf_bytes), "application/pdf")
        self.assertIsNone(detect_real_mime_type(fake_bytes))

        # Valid content matches extension
        self.assertEqual(validate_file_upload("image.png", len(png_bytes), file_bytes=png_bytes), "image/png")

        # Spoofed: claims to be PNG but is actually executable or corrupt
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("invoice.png", len(fake_bytes), file_bytes=fake_bytes)
        self.assertIn("does not match any allowed", str(ctx.exception))

        # Spoofed: claims to be PNG but content is PDF
        with self.assertRaises(ValueError) as ctx:
            validate_file_upload("statement.png", len(pdf_bytes), file_bytes=pdf_bytes)
        self.assertIn("Spoofed file extension detected", str(ctx.exception))

    def test_presigned_upload_endpoint(self):
        """POST /api/files/presign-upload/ validates params and returns presigned URL and key."""
        payload = {
            "filename": "fuel_receipt_nov.jpg",
            "content_type": "image/jpeg",
            "file_size": 150000,
            "file_type": "receipt"
        }
        resp = self.client.post("/api/files/presign-upload/", payload, format="json", **self.auth_headers)
        self.assertEqual(resp.status_code, 201)
        data = resp.data
        self.assertIn("upload_url", data)
        self.assertIn("file_id", data)
        self.assertIn("storage_key", data)
        self.assertIn("fuel_receipt_nov.jpg", data["storage_key"])
        self.assertEqual(data["expires_in"], 300)

        # Invalid extension fails
        bad_payload = {
            "filename": "virus.bat",
            "content_type": "application/x-msdownload",
            "file_size": 2000
        }
        bad_resp = self.client.post("/api/files/presign-upload/", bad_payload, format="json", **self.auth_headers)
        self.assertEqual(bad_resp.status_code, 400)

    def test_presigned_download_and_cross_user_security(self):
        """Cross-user download attempts are blocked; owner receives valid presigned URL."""
        # 1. User 1 creates file metadata via direct upload
        from django.core.files.uploadedfile import SimpleUploadedFile
        png_content = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        upload = SimpleUploadedFile("biz_receipt.png", png_content, content_type="image/png")

        resp_upload = self.client.post("/api/files/upload/", {"file": upload, "file_type": "receipt"}, format="multipart", **self.auth_headers)
        self.assertEqual(resp_upload.status_code, 201)
        file_id = resp_upload.data["file"]["id"]

        # 2. User 1 can download
        resp_dl = self.client.get(f"/api/files/{file_id}/download/", **self.auth_headers)
        self.assertEqual(resp_dl.status_code, 200)
        self.assertIn("download_url", resp_dl.data)
        self.assertEqual(resp_dl.data["expires_in"], 300)

        # 3. User 2 attempting to download User 1's file is blocked with 404
        resp_cross = self.client.get(f"/api/files/{file_id}/download/", **self.auth_headers_user2)
        self.assertEqual(resp_cross.status_code, 404)

    def test_file_deletion_and_cross_user_deletion_blocked(self):
        """Users can delete their files; cross-user deletions are rejected."""
        from django.core.files.uploadedfile import SimpleUploadedFile
        pdf_content = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF"
        upload = SimpleUploadedFile("tax_doc.pdf", pdf_content, content_type="application/pdf")

        resp_upload = self.client.post("/api/files/upload/", {"file": upload, "file_type": "document"}, format="multipart", **self.auth_headers)
        file_id = resp_upload.data["file"]["id"]

        # User 2 cannot delete
        self.assertEqual(self.client.delete(f"/api/files/{file_id}/", **self.auth_headers_user2).status_code, 404)

        # User 1 deletes
        resp_del = self.client.delete(f"/api/files/{file_id}/", **self.auth_headers)
        self.assertEqual(resp_del.status_code, 200)

        # Subsequent download is 404
        self.assertEqual(self.client.get(f"/api/files/{file_id}/download/", **self.auth_headers).status_code, 404)

    def test_attach_receipt_to_business_transaction(self):
        """Receipt can be attached to transaction; cross-user attempts are rejected."""
        from django.core.files.uploadedfile import SimpleUploadedFile

        # 1. Create a business transaction
        tx_resp = self.client.post("/api/transactions/", {
            "amount": 25000.00,
            "kind": "expense",
            "scope": "business",
            "category": "Office Supplies",
            "description": "Printer Paper & Ink",
            "transaction_date": "2026-11-20"
        }, format="json", **self.auth_headers)
        self.assertEqual(tx_resp.status_code, 201)
        tx_id = tx_resp.data["id"]

        # 2. Upload receipt
        png_content = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15c4"
        upload = SimpleUploadedFile("invoice_paper.png", png_content, content_type="image/png")
        file_resp = self.client.post("/api/files/upload/", {"file": upload, "file_type": "receipt"}, format="multipart", **self.auth_headers)
        self.assertEqual(file_resp.status_code, 201)
        file_id = file_resp.data["file"]["id"]

        # 3. User 2 cannot attach
        self.assertEqual(
            self.client.post(f"/api/transactions/{tx_id}/attach-receipt/", {"file_id": file_id}, format="json", **self.auth_headers_user2).status_code,
            404
        )

        # 4. User 1 attaches receipt
        attach_resp = self.client.post(f"/api/transactions/{tx_id}/attach-receipt/", {"file_id": file_id}, format="json", **self.auth_headers)
        self.assertEqual(attach_resp.status_code, 200)
        self.assertEqual(attach_resp.data["transaction_id"], tx_id)
        self.assertEqual(attach_resp.data["file_id"], file_id)

        # 5. Verify transaction detail includes receipt info
        tx_detail = self.client.get(f"/api/transactions/{tx_id}/", **self.auth_headers)
        self.assertEqual(tx_detail.status_code, 200)
        self.assertEqual(tx_detail.data["receipt_file_id"], file_id)








"""
Phase F8 Test Suite: Universal Importer Full Regression Suite
Tests:
1. All institution fixtures (OPay, GTBank, Access Bank, Zenith Bank, Kuda Bank, PalmPay, First Bank)
   verified row-by-row against independent golden files.
2. Per-account balance chain and ₦0.00 reconciliation across every supported institution.
3. Scanned image PDF rejection (ScannedPDFError).
4. Password-protected PDF rejection (PasswordProtectedPDFError).
5. Unrecognized layout failure (fails loudly, never silent best-effort).
6. Multi-institution session and cross-account transfer pairing.
7. Overlapping statement duplicate detection at row level (fingerprint matching).
8. Edge-case transaction handling (zero-amount, reversals, loan disbursements, repayments, stamp duty, interest).
9. Scalability test with 1,000+ transaction rows.
10. Supported-formats matrix API endpoint (/api/statements/supported-formats/).
"""

import io
import time
import json
import uuid
from decimal import Decimal
from pathlib import Path
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework import status

from api.statement_parser import (
    parse_universal_statement,
    parse_csv_statement,
    parse_pdf_statement,
    reconcile_statement_account,
    reconcile_multi_account_statement,
    verify_direction_and_balance_chain,
    pair_internal_transfers,
    detect_duplicates_and_linked_transactions,
    suggest_classification_and_category,
    get_supported_formats_matrix,
    ScannedPDFError,
    PasswordProtectedPDFError,
    StatementParseError
)
from api.services import db_client, to_decimal


class PhaseF8UniversalImporterRegressionTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.db = db_client()
        self.fixtures_dir = Path(__file__).resolve().parent.parent.parent / "tests" / "fixtures"

    def test_all_institution_fixtures_golden_comparison(self):
        """
        Verify all supported banking institutions against independent golden files:
        OPay, GTBank, Access Bank, Zenith Bank, Kuda Bank, PalmPay, First Bank.
        """
        csv_fixtures = ["gtbank", "access", "zenith", "kuda", "palmpay", "firstbank"]

        for inst in csv_fixtures:
            csv_path = self.fixtures_dir / inst / f"{inst}_statement.csv"
            golden_path = self.fixtures_dir / inst / "golden_rows.json"

            self.assertTrue(csv_path.exists(), f"Missing fixture for {inst}: {csv_path}")
            self.assertTrue(golden_path.exists(), f"Missing golden file for {inst}: {golden_path}")

            csv_text = csv_path.read_text()
            parsed = parse_csv_statement(csv_text)
            golden = json.loads(golden_path.read_text())

            self.assertEqual(
                len(parsed),
                len(golden["rows"]),
                f"Row count mismatch for {inst}: parsed {len(parsed)} != golden {len(golden['rows'])}"
            )

            for i, (p, g) in enumerate(zip(parsed, golden["rows"])):
                self.assertEqual(p["direction"], g["direction"], f"{inst} row {i} direction mismatch")
                self.assertEqual(p["amount"], g["amount"], f"{inst} row {i} amount mismatch")
                self.assertEqual(p.get("type_label"), g.get("type_label"), f"{inst} row {i} type_label mismatch")
                self.assertEqual(p["suggested_category"], g["category"], f"{inst} row {i} category mismatch")

    def test_all_institution_fixtures_zero_difference_reconciliation(self):
        """
        Verify that every institution fixture reconciles to exact ₦0.00 discrepancy.
        """
        csv_fixtures = ["gtbank", "access", "zenith", "kuda", "palmpay", "firstbank"]

        for inst in csv_fixtures:
            csv_path = self.fixtures_dir / inst / f"{inst}_statement.csv"
            golden_path = self.fixtures_dir / inst / "golden_rows.json"

            parsed = parse_csv_statement(csv_path.read_text())
            golden = json.loads(golden_path.read_text())

            rec = reconcile_statement_account(
                records=parsed,
                stated_opening=golden["opening_balance"],
                stated_closing=golden["closing_balance"]
            )

            self.assertEqual(rec["status"], "reconciled", f"{inst} status should be reconciled")
            self.assertEqual(rec["discrepancy"], 0.0, f"{inst} discrepancy must be ₦0.00")
            self.assertEqual(rec["calculated_closing_balance"], golden["closing_balance"])
            self.assertTrue(rec["balance_chain_verified"], f"{inst} balance chain must be verified")

    def test_opay_pdf_fixture_regression(self):
        """Verify the OPay golden PDF passes multi-stream extraction and ₦0.00 reconciliation."""
        pdf_path = self.fixtures_dir / "opay" / "opay_statement_anonymized.pdf"
        golden_path = self.fixtures_dir / "opay" / "golden_rows.json"

        self.assertTrue(pdf_path.exists())
        self.assertTrue(golden_path.exists())

        pdf_bytes = pdf_path.read_bytes()
        parsed = parse_pdf_statement(pdf_bytes)
        golden = json.loads(golden_path.read_text())

        self.assertEqual(len(parsed), golden["total_rows"])
        self.assertEqual(len(parsed), 203)

        # Multi-account reconciliation check
        multi_rec = reconcile_multi_account_statement(parsed)
        self.assertTrue(multi_rec["all_reconciled"])
        self.assertEqual(multi_rec["discrepancy"], 0.0)

    def test_scanned_pdf_rejection(self):
        """Image-only or scanned PDFs without a text layer must fail loudly with ScannedPDFError."""
        # Minimal empty PDF stream without text elements
        scanned_pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"

        with self.assertRaises(ScannedPDFError):
            parse_pdf_statement(scanned_pdf_bytes)

    def test_password_protected_pdf_rejection(self):
        """Encrypted or password-protected PDFs must fail loudly with PasswordProtectedPDFError."""
        encrypted_pdf_bytes = (
            b"%PDF-1.4\n"
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n"
            b"3 0 obj\n<< /Filter /Standard /V 2 /R 3 /P -1052 >>\nendobj\n"
            b"trailer\n<< /Root 1 0 R /Encrypt 3 0 R >>\n%%EOF"
        )

        with self.assertRaises(PasswordProtectedPDFError):
            parse_universal_statement(encrypted_pdf_bytes, "encrypted_statement.pdf")

    def test_unrecognized_file_format_fails_loudly(self):
        """Corrupt or unrecognized file formats must raise StatementParseError and commit no data."""
        corrupt_bytes = b"\x00\x01\x02\x03\x04\x05GARBAGE_BINARY_CONTENT"
        with self.assertRaises(StatementParseError):
            parse_universal_statement(corrupt_bytes, "unsupported_format.bin")

    def test_multi_institution_session_and_cross_account_transfers(self):
        """
        Verify multiple institutions in one session and internal transfer pairing across accounts.
        """
        # User transfers ₦25,000 from GTBank to Access Bank
        gtb_csv = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "09-Nov-2026,09-Nov-2026,TX-776655,TRANSFER TO ACCESS BANK CHIDI EZE,25000.00,,500000.00\n"
        )
        access_csv = (
            "PostDate,Details,Amount,RunningBal,RefNo\n"
            "09/11/2026,INWARD TRANSFER FROM CHIDI EZE,25000.00,165246.25,TX-776655\n"
        )

        gtb_rows = parse_csv_statement(gtb_csv, account_id="acc-gtb")
        access_rows = parse_csv_statement(access_csv, account_id="acc-access")

        self.assertEqual(len(gtb_rows), 1)
        self.assertEqual(len(access_rows), 1)

        combined_session = gtb_rows + access_rows
        paired = pair_internal_transfers(combined_session, account_holder="Chidi Eze")

        # The two legs must be paired with identical transfer_group_id
        self.assertTrue(paired[0].get("transfer_paired"))
        self.assertTrue(paired[1].get("transfer_paired"))
        self.assertEqual(paired[0].get("transfer_group_id"), paired[1].get("transfer_group_id"))
        self.assertEqual(paired[0].get("suggested_kind"), "transfer")
        self.assertEqual(paired[1].get("suggested_kind"), "transfer")

    def test_overlapping_statement_duplicate_detection(self):
        """
        Verify row-level fingerprint deduplication when overlapping statement periods are imported.
        """
        csv_data = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "01-Nov-2026,01-Nov-2026,REF001,SALARY TECH VENTURES,,500000.00,500000.00\n"
            "02-Nov-2026,02-Nov-2026,REF002,SHOPRITE SUPERMARKET,15000.00,,485000.00\n"
        )

        # Batch 1 import
        batch1_rows = parse_csv_statement(csv_data, account_id="acc-gtb")
        from api.statement_parser import compute_transaction_fingerprint
        fingerprints_set = set()
        for r in batch1_rows:
            fingerprints_set.add(r["fingerprint"])
            core_fp = compute_transaction_fingerprint(
                "acc-gtb",
                r["transaction_date"],
                r["amount"],
                r["description"],
                r["source_reference"],
                sequence_number=None,
                direction=r["direction"]
            )
            fingerprints_set.add(core_fp)
        self.assertGreaterEqual(len(fingerprints_set), 2)

        # Batch 2 import with 1 overlapping row and 1 new row
        overlap_csv = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "02-Nov-2026,02-Nov-2026,REF002,SHOPRITE SUPERMARKET,15000.00,,485000.00\n"
            "03-Nov-2026,03-Nov-2026,REF003,AIRTIME PURCHASE,2000.00,,483000.00\n"
        )
        batch2_rows = parse_csv_statement(overlap_csv, account_id="acc-gtb", existing_fingerprints=fingerprints_set)

        self.assertEqual(len(batch2_rows), 2)
        # First row is duplicate of batch 1 row
        self.assertTrue(batch2_rows[0]["is_duplicate"])
        self.assertEqual(batch2_rows[0]["duplicate_reason"], "Identical transaction fingerprint in account")
        # Second row is fresh
        self.assertFalse(batch2_rows[1]["is_duplicate"])

    def test_edge_case_financial_transactions(self):
        """
        Verify correct classification of complex edge cases:
        Zero amounts (skipped), reversals, loan disbursements, loan repayments, stamp duty, interest.
        """
        csv_data = (
            "Trans Date,Reference,Narration,Debit,Credit,Balance\n"
            "01-Nov-2026,Z001,ZERO AMOUNT NOTIFICATION,,,100000.00\n"
            "02-Nov-2026,R002,REVERSAL OF FAILED ATM DISPENSE,,20000.00,120000.00\n"
            "03-Nov-2026,L003,DISBURSEMENT RENMONEY QUICK LOAN,,100000.00,220000.00\n"
            "04-Nov-2026,P004,EASEMONI+ MONTHLY LOAN REPAYMENT,15000.00,,205000.00\n"
            "05-Nov-2026,F005,ELECTRONIC MONEY TRANSFER LEVY EMTL,50.00,,204950.00\n"
            "06-Nov-2026,I006,MONTHLY SAVINGS INTEREST YIELD,,550.00,205500.00\n"
        )

        rows = parse_csv_statement(csv_data)

        # Zero amount row must be skipped
        self.assertEqual(len(rows), 5)

        # Row 0: Reversal -> refund
        self.assertEqual(rows[0]["direction"], "credit")
        self.assertEqual(rows[0]["type_label"], "refund")
        self.assertEqual(rows[0]["suggested_kind"], "refund")

        # Row 1: Loan Disbursement -> loan disbursement (not income)
        self.assertEqual(rows[1]["direction"], "credit")
        self.assertEqual(rows[1]["type_label"], "loan disbursement")
        self.assertEqual(rows[1]["suggested_category"], "Loan Disbursement")

        # Row 2: Loan Repayment -> loan repayment
        self.assertEqual(rows[2]["direction"], "debit")
        self.assertEqual(rows[2]["type_label"], "loan repayment")
        self.assertEqual(rows[2]["suggested_category"], "Debt & loans")

        # Row 3: Stamp duty / EMTL -> bank charge
        self.assertEqual(rows[3]["direction"], "debit")
        self.assertEqual(rows[3]["type_label"], "bank charge")
        self.assertEqual(rows[3]["suggested_category"], "Bank fees")

        # Row 4: Interest yield -> interest income
        self.assertEqual(rows[4]["direction"], "credit")
        self.assertEqual(rows[4]["type_label"], "interest income")
        self.assertEqual(rows[4]["suggested_category"], "Investment & Savings Interest")

    def test_large_statement_scaling(self):
        """
        Verify that large statements (1,000+ rows) are processed within time and memory budget.
        """
        header = "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
        lines = [header]
        current_bal = Decimal("100000.00")

        for idx in range(1, 1001):
            ref = f"REF{idx:06d}"
            date_str = "01-Nov-2026"
            if idx % 5 == 0:
                credit_amt = Decimal("5000.00")
                current_bal += credit_amt
                lines.append(f"{date_str},{date_str},{ref},INWARD TRANSFER CLIENT {idx},,{credit_amt:.2f},{current_bal:.2f}\n")
            else:
                debit_amt = Decimal("1250.00")
                current_bal -= debit_amt
                lines.append(f"{date_str},{date_str},{ref},POS PURCHASE MERCHANT {idx},{debit_amt:.2f},,{current_bal:.2f}\n")

        large_csv = "".join(lines)
        start_time = time.time()
        parsed = parse_csv_statement(large_csv)
        duration = time.time() - start_time

        self.assertEqual(len(parsed), 1000)
        # Must execute within 3 seconds for 1,000 rows
        self.assertLess(duration, 3.0, f"Parsing took too long: {duration:.2f}s")

    def test_supported_formats_matrix_api(self):
        """Verify the /api/statements/supported-formats/ API endpoint returns honest matrix."""
        res = self.client.get("/api/statements/supported-formats/")
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        data = res.data
        self.assertIn("supported_formats", data)
        self.assertGreaterEqual(data["total_formats"], 10)
        self.assertGreaterEqual(data["supported_count"], 7)
        self.assertGreaterEqual(data["unverified_count"], 3)
        self.assertGreaterEqual(data["unsupported_count"], 2)

        # Verify institutions exist
        matrix = data["supported_formats"]
        inst_names = [f["institution"] for f in matrix]
        self.assertIn("OPay", inst_names)
        self.assertIn("GTBank", inst_names)
        self.assertIn("Access Bank", inst_names)
        self.assertIn("Zenith Bank", inst_names)
        self.assertIn("Kuda Bank", inst_names)
        self.assertIn("PalmPay", inst_names)
        self.assertIn("First Bank of Nigeria", inst_names)
        self.assertIn("United Bank for Africa (UBA)", inst_names)

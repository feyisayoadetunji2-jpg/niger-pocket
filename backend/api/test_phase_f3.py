import os
from decimal import Decimal
from django.test import TestCase
from api.statement_parser import (
    parse_pdf_statement,
    verify_direction_and_balance_chain,
    reconcile_statement_account
)

class PhaseF3DirectionAndBalanceChainTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "tests", "fixtures", "opay", "opay_statement_anonymized.pdf"
        )
        if not os.path.exists(cls.fixture_pdf_path):
            from tests.fixtures.opay.generate_fixture import main as gen_fixture
            gen_fixture()

    def test_golden_fixture_passes_with_zero_unverified_rows(self):
        """
        Proof requirement: The fixture passes with zero unverified rows.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        self.assertEqual(len(rows), 203)

        verified_rows, summary = verify_direction_and_balance_chain(rows)
        self.assertTrue(summary["verified"], f"Verification errors: {summary.get('unverified_rows')}")
        self.assertEqual(summary["unverified_count"], 0)

        for idx, r in enumerate(verified_rows):
            self.assertTrue(r.get("balance_verified"), f"Row #{r.get('sequence_number', idx+1)} was unverified: {r}")
            self.assertEqual(r.get("verification_status"), "verified")
            self.assertIsNotNone(r.get("expected_balance"))
            self.assertIsNotNone(r.get("actual_balance"))

    def test_corrupted_swapped_direction_detected(self):
        """
        Proof requirement: A deliberately corrupted fixture (one swapped direction)
        is detected with a clear message naming the row, without mutating amount or direction.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        import copy
        corrupted_rows = copy.deepcopy(rows)

        # Corrupt row #12: swap debit into credit
        target_row = corrupted_rows[11]  # 0-based index 11 is row #12
        orig_deb = target_row["debit"]
        self.assertIsNotNone(orig_deb, "Row 12 was expected to have a debit")
        target_row["credit"] = orig_deb
        target_row["debit"] = None

        _, summary = verify_direction_and_balance_chain(corrupted_rows)

        self.assertFalse(summary["verified"])
        self.assertFalse(target_row["balance_verified"])
        self.assertEqual(target_row["verification_status"], "unverified")

        # Clear message naming the row
        err = target_row.get("verification_error", "")
        self.assertIn("row #12", err)
        self.assertIn(target_row["description"][:20], err)
        self.assertIn("expected balance", err)
        self.assertIn("actual balance", err)

        # Verify values were NOT mutated
        self.assertEqual(target_row["credit"], orig_deb)
        self.assertIsNone(target_row["debit"])

    def test_corrupted_missing_row_detected(self):
        """
        Proof requirement: A deliberately corrupted fixture (one missing row)
        is detected with a clear message naming the row.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        import copy
        corrupted_rows = copy.deepcopy(rows)

        # Remove row #25
        removed_row = corrupted_rows.pop(24)
        next_row = corrupted_rows[24]  # was row #26

        _, summary = verify_direction_and_balance_chain(corrupted_rows)

        self.assertFalse(summary["verified"])
        self.assertFalse(next_row["balance_verified"])
        self.assertEqual(next_row["verification_status"], "unverified")

        err = next_row.get("verification_error", "")
        self.assertIn(f"row #{next_row['sequence_number']}", err)
        self.assertIn("Balance chain mismatch", err)

    def test_signed_amount_or_balance_only_statement_derives_direction_and_verifies(self):
        """
        If statement has only signed amount or only balance progression,
        derive direction and verify balance progression.
        """
        test_rows = [
            {"sequence_number": 1, "description": "Opening Deposit", "amount": 10000.0, "debit": None, "credit": None, "balance": 10000.0, "control_totals": {"opening_balance": Decimal("0.00"), "closing_balance": Decimal("6500.00")}},
            {"sequence_number": 2, "description": "Groceries Outflow", "amount": 2500.0, "debit": None, "credit": None, "balance": 7500.0, "control_totals": {"opening_balance": Decimal("0.00"), "closing_balance": Decimal("6500.00")}},
            {"sequence_number": 3, "description": "Transport Ride", "amount": 1000.0, "debit": None, "credit": None, "balance": 6500.0, "control_totals": {"opening_balance": Decimal("0.00"), "closing_balance": Decimal("6500.00")}},
        ]

        verified, summary = verify_direction_and_balance_chain(test_rows)
        self.assertTrue(summary["verified"])
        self.assertEqual(summary["unverified_count"], 0)

        # Row 1 derived as credit
        self.assertEqual(verified[0]["direction"], "credit")
        self.assertEqual(verified[0]["credit"], 10000.0)
        self.assertIsNone(verified[0]["debit"])

        # Row 2 derived as debit
        self.assertEqual(verified[1]["direction"], "debit")
        self.assertEqual(verified[1]["debit"], 2500.0)
        self.assertIsNone(verified[1]["credit"])

        # Row 3 derived as debit
        self.assertEqual(verified[2]["direction"], "debit")
        self.assertEqual(verified[2]["debit"], 1000.0)
        self.assertIsNone(verified[2]["credit"])

    def test_reconcile_statement_account_integrates_balance_chain(self):
        """
        reconcile_statement_account flags unreconciled if balance chain breaks.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            rows = parse_pdf_statement(f.read())

        recon = reconcile_statement_account(rows)
        self.assertTrue(recon["balance_chain_verified"])
        self.assertEqual(recon["unverified_count"], 0)

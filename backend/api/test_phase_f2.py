import os
from decimal import Decimal
from django.test import TestCase
from api.statement_parser import (
    parse_pdf_statement,
    parse_layout_aware_pdf,
    ScannedPDFError,
    StatementParseError
)

class PhaseF2LayoutAwarePDFExtractionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "tests", "fixtures", "opay", "opay_statement_anonymized.pdf"
        )
        if not os.path.exists(cls.fixture_pdf_path):
            from tests.fixtures.opay.generate_fixture import main as gen_fixture
            gen_fixture()

    def test_opay_fixture_extraction_counts(self):
        """
        Proof requirement: extracts 115 rows for Wallet and 88 for Savings (203 total),
        with 0 rows missing description/reference, and every amount in exactly one of Debit or Credit.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        self.assertEqual(len(rows), 203)

        wallet_rows = [r for r in rows if "Wallet" in r.get("account_section", "")]
        savings_rows = [r for r in rows if "Savings" in r.get("account_section", "")]

        self.assertEqual(len(wallet_rows), 115)
        self.assertEqual(len(savings_rows), 88)

        # 0 rows missing description or reference where the PDF has one
        for idx, r in enumerate(rows):
            self.assertTrue(bool(r.get("description")), f"Row {idx} missing description: {r}")
            self.assertTrue(bool(r.get("source_reference")), f"Row {idx} missing reference: {r}")
            # References must have no whitespace
            self.assertNotIn(" ", r["source_reference"], f"Row {idx} reference contains spaces: {r['source_reference']}")

            # Every amount in exactly one of Debit or Credit
            has_deb = r.get("debit") is not None
            has_cred = r.get("credit") is not None
            self.assertTrue(
                (has_deb and not has_cred) or (has_cred and not has_deb),
                f"Row {idx} must have amount in exactly one of Debit or Credit: deb={r.get('debit')}, cred={r.get('credit')}"
            )
            # Empty cell was not parsed as 0.00
            if has_deb:
                self.assertIsNone(r.get("credit"))
                self.assertIn(r["suggested_kind"], ("expense", "transfer"))
            else:
                self.assertIsNone(r.get("debit"))
                self.assertIn(r["suggested_kind"], ("income", "transfer"))

    def test_wallet_and_savings_header_control_totals(self):
        """
        Detect each account section from header block and store control totals.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")

        wallet_rows = [r for r in rows if "Wallet" in r.get("account_section", "")]
        w_ctrl = wallet_rows[0].get("control_totals")
        self.assertIsNotNone(w_ctrl)
        self.assertEqual(w_ctrl.get("opening_balance"), Decimal("0.00"))
        self.assertEqual(w_ctrl.get("total_debit"), Decimal("447464.94"))
        self.assertEqual(w_ctrl.get("debit_count"), 58)
        self.assertEqual(w_ctrl.get("total_credit"), Decimal("447464.94"))
        self.assertEqual(w_ctrl.get("credit_count"), 57)
        self.assertEqual(w_ctrl.get("closing_balance"), Decimal("0.00"))

        savings_rows = [r for r in rows if "Savings" in r.get("account_section", "")]
        s_ctrl = savings_rows[0].get("control_totals")
        self.assertIsNotNone(s_ctrl)
        self.assertEqual(s_ctrl.get("opening_balance"), Decimal("5016.32"))
        self.assertEqual(s_ctrl.get("total_debit"), Decimal("225664.94"))
        self.assertEqual(s_ctrl.get("debit_count"), 50)
        self.assertEqual(s_ctrl.get("total_credit"), Decimal("221856.95"))
        self.assertEqual(s_ctrl.get("credit_count"), 38)
        self.assertEqual(s_ctrl.get("closing_balance"), Decimal("1208.33"))

    def test_rejoined_wrapped_descriptions_and_references(self):
        """
        Verify multi-line wrapped descriptions are rejoined and references are concatenated without gaps.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")

        # Find Airtime or Betting rows that wrapped across lines
        airtime_rows = [r for r in rows if "Airtime purchase" in r["description"]]
        self.assertTrue(len(airtime_rows) > 0)
        for r in airtime_rows:
            self.assertIn("TELCO", r["description"])
            # Reference concatenated without spaces
            self.assertTrue(len(r["source_reference"]) >= 12)
            self.assertNotIn(" ", r["source_reference"])

    def test_scanned_or_image_only_pdf_rejection(self):
        """
        Scanned or image-only PDFs are rejected with a clear message. No guessing.
        """
        dummy_scanned_pdf = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
        with self.assertRaises(ScannedPDFError) as cm:
            parse_pdf_statement(dummy_scanned_pdf, account_id="acc-1")
        self.assertIn("scanned document or image without a digital text layer", str(cm.exception))

    def test_sequence_numbers_preserved_in_statement_order(self):
        """
        Preserve sequence number 1..N in exact statement order.
        """
        with open(self.fixture_pdf_path, "rb") as f:
            pdf_bytes = f.read()

        rows = parse_pdf_statement(pdf_bytes, account_id="acc-test-opay")
        seqs = [r["sequence_number"] for r in rows]
        expected_seqs = list(range(1, 204))
        self.assertEqual(seqs, expected_seqs)

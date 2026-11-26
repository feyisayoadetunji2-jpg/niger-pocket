import os
import sys
import unittest

# Resolve absolute paths to project root and backend directory
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
BACKEND_DIR = os.path.join(PROJECT_ROOT, "backend")

for path in (BACKEND_DIR, PROJECT_ROOT):
    if path not in sys.path:
        sys.path.insert(0, path)

try:
    from backend.api.statement_parser import (
        parse_csv_statement,
        parse_pdf_statement,
        ScannedPDFError,
        StatementParseError
    )
except ModuleNotFoundError:
    from api.statement_parser import (
        parse_csv_statement,
        parse_pdf_statement,
        ScannedPDFError,
        StatementParseError
    )

class TestStatementWorkflows(unittest.TestCase):
    def test_valid_csv_with_debit_credit_balance(self):
        csv_data = """Date,Description,Debit,Credit,Balance
15/11/2026,Shoprite Supermarket,50000.00,,450000.00
16/11/2026,Client Inflow Freelance,,150000.00,600000.00
17/11/2026,Transfer to OPay,20000.00,,580000.00
"""
        rows = parse_csv_statement(csv_data, account_id="acc-1")
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]['amount'], 50000.00)
        self.assertEqual(rows[0]['suggested_kind'], 'expense')
        self.assertEqual(rows[1]['amount'], 150000.00)
        self.assertEqual(rows[1]['suggested_kind'], 'income')
        self.assertEqual(rows[2]['suggested_kind'], 'transfer')

    def test_empty_csv(self):
        with self.assertRaises(StatementParseError):
            parse_csv_statement("", account_id="acc-1")

    def test_scanned_pdf(self):
        scanned_pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n%%EOF"
        with self.assertRaises(ScannedPDFError):
            parse_pdf_statement(scanned_pdf_bytes, account_id="acc-1")

    def test_duplicate_detection(self):
        csv_data = """Date,Description,Amount
2026-11-01,Netflix Subscription,4500.00
2026-11-01,Netflix Subscription,4500.00
"""
        rows = parse_csv_statement(csv_data, account_id="acc-1")
        self.assertEqual(len(rows), 2)
        self.assertFalse(rows[0]['is_duplicate'])
        self.assertTrue(rows[1]['is_duplicate'])

if __name__ == '__main__':
    unittest.main()

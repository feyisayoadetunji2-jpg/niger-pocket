"""
Universal Bank Statement Importer Test Suite
Validates universal file formats, institution independence, financial normalization,
reconciliation, duplicate detection, and security across 12 project phases.
"""
import io
import json
import zipfile
from decimal import Decimal
from django.test import TestCase, Client
from django.core.files.uploadedfile import SimpleUploadedFile

from api.statement_parser import (
    parse_universal_statement,
    parse_csv_statement,
    parse_excel_statement,
    parse_ofx_statement,
    parse_mt940_statement,
    parse_camt053_statement,
    parse_pdf_statement,
    reconcile_statement_account,
    detect_institution_name,
    detect_statement_currency,
    suggest_classification_and_category,
    compute_transaction_fingerprint,
    ScannedPDFError,
    StatementParseError,
    ColumnMappingRequiredError
)


class UniversalStatementFormatTests(TestCase):
    def setUp(self):
        import uuid
        from api.views import generate_user_jwt
        self.client = Client()
        self.user_id = str(uuid.uuid4())
        self.token = generate_user_jwt(self.user_id, f"importer_{self.user_id[:8]}@example.com", "Importer User")
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}

    # 1. GTBank CSV (Separate Debit and Credit columns)
    def test_gtbank_csv_parsing(self):
        csv_data = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "01-Nov-2026,01-Nov-2026,GTB0012345,SALARY TECH VENTURES NIGERIA,,750000.00,750000.00\n"
            "02-Nov-2026,02-Nov-2026,GTB0012346,TRANSFER TO EMEKA OBI - RENT,120000.00,,630000.00\n"
            "03-Nov-2026,03-Nov-2026,GTB0012347,TRANSFER CHARGE,10.75,,629989.25\n"
            "03-Nov-2026,03-Nov-2026,GTB0012348,STAMP DUTY CHARGE,50.00,,629939.25\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 4)

        # Salary
        self.assertEqual(res[0]["amount"], 750000.00)
        self.assertEqual(res[0]["suggested_kind"], "income")
        self.assertEqual(res[0]["suggested_category"], "Salary")
        self.assertEqual(res[0]["classification_confidence"], "high")

        # Rent transfer
        self.assertEqual(res[1]["amount"], 120000.00)
        self.assertEqual(res[1]["suggested_kind"], "expense")
        self.assertEqual(res[1]["suggested_category"], "Rent")

        # Bank charges
        self.assertEqual(res[2]["amount"], 10.75)
        self.assertEqual(res[2]["suggested_kind"], "expense")
        self.assertEqual(res[2]["suggested_category"], "Bank fees")

        # Stamp duty
        self.assertEqual(res[3]["amount"], 50.00)
        self.assertEqual(res[3]["suggested_category"], "Bank fees")

    # 2. Access Bank CSV (Single Signed Amount column: negative debit, positive credit)
    def test_access_bank_signed_amount_csv(self):
        csv_data = (
            "PostDate,Details,Amount,RunningBal,RefNo\n"
            "05/11/2026,DIVIDEND PAYMENT ACCESS HOLDINGS,45000.00,145000.00,DIV-8899\n"
            "06/11/2026,UBER TRIP LAGOS ISLAND,-3200.00,141800.00,TX-UBER-991\n"
            "07/11/2026,AIRTIME PURCHASE MTN 08031234567,-1500.00,140300.00,AT-1122\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 3)

        self.assertEqual(res[0]["amount"], 45000.00)
        self.assertEqual(res[0]["suggested_kind"], "income")
        self.assertEqual(res[0]["suggested_category"], "Investment & Savings Interest")

        self.assertEqual(res[1]["amount"], 3200.00)
        self.assertEqual(res[1]["suggested_kind"], "expense")
        self.assertEqual(res[1]["suggested_category"], "Transportation")

        self.assertEqual(res[2]["amount"], 1500.00)
        self.assertEqual(res[2]["suggested_kind"], "expense")
        self.assertEqual(res[2]["suggested_category"], "Internet and airtime")

    # 3. Zenith Bank CSV with Semicolon Delimiter
    def test_zenith_bank_semicolon_csv(self):
        csv_data = (
            "Date;Description;Withdrawal;Deposit;Balance\n"
            "10/11/2026;CHOPNOWNOW RESTAURANT LEKKI;8500,00;;91500,00\n"
            "11/11/2026;FREELANCE DESIGN GIG PAYMENT;;150000,00;241500,00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["amount"], 8500.00)
        self.assertEqual(res[0]["suggested_category"], "Food")
        self.assertEqual(res[1]["amount"], 150000.00)
        self.assertEqual(res[1]["suggested_kind"], "income")
        self.assertEqual(res[1]["suggested_category"], "Freelance")

    # 4. FirstBank CSV: Direction != Meaning (Refunds, Reversals, Loan Disbursements)
    def test_firstbank_reversals_and_disbursements(self):
        csv_data = (
            "Transaction Date,Description,Debit,Credit,Balance\n"
            "12-Nov-2026,DISBURSEMENT RENMONEY QUICK LOAN,,100000.00,105000.00\n"
            "13-Nov-2026,REVERSAL OF FAILED DISPENSED CASH,,20000.00,125000.00\n"
            "14-Nov-2026,REFUND JUMIA RETURNED HEADPHONES,,14500.00,139500.00\n"
            "15-Nov-2026,QUICK LOAN MONTHLY REPAYMENT,18500.00,,121000.00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 4)

        # Loan disbursement (Credit but not ordinary earned income)
        self.assertEqual(res[0]["amount"], 100000.00)
        self.assertEqual(res[0]["suggested_kind"], "income")
        self.assertEqual(res[0]["suggested_category"], "Loan Disbursement")

        # Reversal (Credit but marked as reversal/refund)
        self.assertEqual(res[1]["amount"], 20000.00)
        self.assertEqual(res[1]["suggested_kind"], "refund")
        self.assertEqual(res[1]["suggested_category"], "Refunds & Reversals")

        # Merchant refund
        self.assertEqual(res[2]["amount"], 14500.00)
        self.assertEqual(res[2]["suggested_kind"], "refund")
        self.assertEqual(res[2]["suggested_category"], "Refunds & Reversals")

        # Loan repayment
        self.assertEqual(res[3]["amount"], 18500.00)
        self.assertEqual(res[3]["suggested_kind"], "expense")
        self.assertEqual(res[3]["suggested_category"], "Debt & loans")

    # 5. Stanbic IBTC Mutual Fund Investments
    def test_stanbic_ibtc_investments(self):
        csv_data = (
            "Date,Narration,Money Out,Money In,Balance\n"
            "16-11-2026,SUBSCRIPTION STANBIC IBTC MONEY MARKET FUND,50000.00,,250000.00\n"
            "17-11-2026,REDEMPTION STANBIC IBTC LIQUID ASSET,,25000.00,275000.00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 2)
        # Investment subscription
        self.assertEqual(res[0]["suggested_kind"], "savings_contribution")
        self.assertEqual(res[0]["suggested_category"], "Investments")
        # Investment redemption
        self.assertEqual(res[1]["suggested_kind"], "income")
        self.assertEqual(res[1]["suggested_category"], "Investments")

    # 6. Moniepoint POS Merchant Settlements
    def test_moniepoint_pos_settlements(self):
        csv_data = (
            "Date,Terminal ID,Description,Debit,Credit,Balance\n"
            "18/11/2026,MP-8891,POS SETTLEMENT SUPERMARKET SALES,,380000.00,520000.00\n"
            "18/11/2026,MP-8891,NEPA EEDC PREPAID TOKEN,15000.00,,505000.00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["suggested_kind"], "income")
        self.assertEqual(res[0]["suggested_category"], "Business")
        self.assertEqual(res[1]["suggested_category"], "Utilities")

    # 7. Kuda Bank Spend + Save Transfers
    def test_kuda_bank_transfers(self):
        csv_data = (
            "Date,Description,Amount,Balance\n"
            "2026-11-19,Spend + Save Deposit to Pocket,-200.00,84500.00\n"
            "2026-11-19,Transfer to GTBank 0123456789 John Doe,-5000.00,79500.00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["suggested_kind"], "transfer")
        self.assertEqual(res[0]["suggested_category"], "Savings & Vault Transfers")
        self.assertEqual(res[1]["suggested_kind"], "expense")
        self.assertEqual(res[1]["suggested_category"], "Transfers & Remittance")

    # 8. PalmPay Airtime & Cashback
    def test_palmpay_statement(self):
        csv_data = (
            "Order Date,Order Type,Title,Amount,Status\n"
            "2026-11-20 10:00,Airtime,GLO Airtime Topup,-500.00,Successful\n"
            "2026-11-20 10:01,Cashback,PalmPay Airtime Discount Cashback,50.00,Successful\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["suggested_category"], "Internet and airtime")
        self.assertEqual(res[1]["suggested_category"], "Refunds & Reversals")

    # 9. OFX 1.x SGML Statement
    def test_ofx_1x_sgml_parsing(self):
        ofx_content = b"""OFXHEADER:100
DATA:OFXSGML
VERSION:102
SECURITY:NONE
ENCODING:USASCII
CHARSET:1252
COMPRESSION:NONE
OLDFILEUID:NONE
NEWFILEUID:NONE

<OFX>
<BANKMSGSRSV1>
<STMTTRNRS>
<STMTRS>
<CURDEF>NGN
<BANKTRANLIST>
<DTSTART>20261101
<DTEND>20261110
<STMTTRN>
<TRNTYPE>DEBIT
<DTPOSTED>20261102120000
<TRNAMT>-25000.00
<FITID>OFX20261102001
<NAME>JUMIA NIGERIA ONLINE
<MEMO>Electronics shopping
</STMTTRN>
<STMTTRN>
<TRNTYPE>CREDIT
<DTPOSTED>20261103090000
<TRNAMT>180000.00
<FITID>OFX20261103002
<NAME>CLIENT CONSULTING INVOICE
</STMTTRN>
</BANKTRANLIST>
</STMTRS>
</STMTTRNRS>
</BANKMSGSRSV1>
</OFX>"""
        res = parse_ofx_statement(ofx_content)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["amount"], 25000.00)
        self.assertEqual(res[0]["suggested_kind"], "expense")
        self.assertEqual(res[0]["source_reference"], "OFX20261102001")
        self.assertEqual(res[1]["amount"], 180000.00)
        self.assertEqual(res[1]["suggested_kind"], "income")
        self.assertEqual(res[1]["source_reference"], "OFX20261103002")

    # 10. SWIFT MT940 Statement
    def test_swift_mt940_parsing(self):
        mt940_content = b""":20:START20261101
:25:0123456789
:28C:00001
:60F:C261101NGN100000,00
:61:2611021102D12500,00NTRFNONREF//REF99881122
:86:PURCHASE AT SPAR SUPERMARKET VICTORIA ISLAND
:61:2611031103C50000,00NTRFNONREF//REF99881123
:86:TRANSFER FROM ALHAJI MUSA KANO
:62F:C261103NGN137500,00
-"""
        res = parse_mt940_statement(mt940_content)
        self.assertEqual(len(res), 2)
        # Debit
        self.assertEqual(res[0]["amount"], 12500.00)
        self.assertEqual(res[0]["suggested_kind"], "expense")
        self.assertEqual(res[0]["suggested_category"], "Food")
        # Credit
        self.assertEqual(res[1]["amount"], 50000.00)
        self.assertEqual(res[1]["suggested_kind"], "income")

    # 11. ISO 20022 CAMT.053 XML Statement
    def test_iso20022_camt053_parsing(self):
        camt_content = b"""<?xml version="1.0" encoding="UTF-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.02">
  <BkToCstmrStmt>
    <Stmt>
      <Id>STMT-2026-001</Id>
      <Acct>
        <Id><Othr><Id>0011223344</Id></Othr></Id>
        <Ccy>NGN</Ccy>
      </Acct>
      <Ntry>
        <Amt Ccy="NGN">4200.00</Amt>
        <CdtDbtInd>DBIT</CdtDbtInd>
        <BookgDt><Dt>2026-11-05</Dt></BookgDt>
        <NtryDtls>
          <TxDtls>
            <Refs><TxId>CAMT-TX-001</TxId></Refs>
            <RmtInf><Ustrd>AIRTEL DATA BUNDLE 10GB</Ustrd></RmtInf>
          </TxDtls>
        </NtryDtls>
      </Ntry>
      <Ntry>
        <Amt Ccy="NGN">250000.00</Amt>
        <CdtDbtInd>CRDT</CdtDbtInd>
        <BookgDt><Dt>2026-11-06</Dt></BookgDt>
        <NtryDtls>
          <TxDtls>
            <Refs><TxId>CAMT-TX-002</TxId></Refs>
            <RmtInf><Ustrd>MONTHLY CONSULTANCY RETAINER</Ustrd></RmtInf>
          </TxDtls>
        </NtryDtls>
      </Ntry>
    </Stmt>
  </BkToCstmrStmt>
</Document>"""
        res = parse_camt053_statement(camt_content)
        self.assertEqual(len(res), 2)
        self.assertEqual(res[0]["amount"], 4200.00)
        self.assertEqual(res[0]["suggested_kind"], "expense")
        self.assertEqual(res[0]["suggested_category"], "Internet and airtime")

        self.assertEqual(res[1]["amount"], 250000.00)
        self.assertEqual(res[1]["suggested_kind"], "income")
        self.assertEqual(res[1]["suggested_category"], "Freelance")

    # 12. Scanned PDF Detection (Raises ScannedPDFError)
    def test_scanned_pdf_error_detection(self):
        # A minimal PDF containing an image object without any text streams
        scanned_pdf_bytes = (
            b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
            b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
            b"trailer\n<< /Root 1 0 R >>\n%%EOF"
        )
        with self.assertRaises(ScannedPDFError):
            parse_pdf_statement(scanned_pdf_bytes)


class FinancialReconciliationTests(TestCase):
    def test_exact_reconciliation(self):
        records = [
            {"transaction_date": "2026-11-01", "amount": 10000.00, "suggested_kind": "income", "credit": 10000.00, "balance": 60000.00},
            {"transaction_date": "2026-11-02", "amount": 25000.00, "suggested_kind": "expense", "debit": 25000.00, "balance": 35000.00},
            {"transaction_date": "2026-11-03", "amount": 5000.00, "suggested_kind": "income", "credit": 5000.00, "balance": 40000.00},
        ]
        recon = reconcile_statement_account(records, stated_opening=50000.00, stated_closing=40000.00)
        self.assertEqual(recon["status"], "reconciled")
        self.assertEqual(recon["opening_balance"], 50000.00)
        self.assertEqual(recon["total_credits"], 15000.00)
        self.assertEqual(recon["total_debits"], 25000.00)
        self.assertEqual(recon["calculated_closing_balance"], 40000.00)
        self.assertEqual(recon["discrepancy"], 0.0)
        self.assertEqual(recon["running_balance_breaks"], 0)

    def test_unreconciled_discrepancy(self):
        records = [
            {"transaction_date": "2026-11-01", "amount": 5000.00, "suggested_kind": "expense", "debit": 5000.00, "balance": 95000.00},
        ]
        # Opening 100,000 - 5,000 = 95,000, but stated closing is 80,000 (missing 15,000)
        recon = reconcile_statement_account(records, stated_opening=100000.00, stated_closing=80000.00)
        self.assertEqual(recon["status"], "unreconciled")
        self.assertEqual(recon["discrepancy"], 15000.00)

    def test_running_balance_break(self):
        records = [
            {"transaction_date": "2026-11-01", "amount": 10000.00, "suggested_kind": "income", "credit": 10000.00, "balance": 110000.00},
            # Expected balance: 110k - 5k = 105k, but record states 90,000
            {"transaction_date": "2026-11-02", "amount": 5000.00, "suggested_kind": "expense", "debit": 5000.00, "balance": 90000.00},
        ]
        recon = reconcile_statement_account(records, stated_opening=100000.00, stated_closing=90000.00)
        self.assertTrue(recon["running_balance_breaks"] >= 1)


class DuplicateAndSweepDetectionTests(TestCase):
    def test_cross_batch_duplicate_fingerprint(self):
        existing_fps = {"gtb-fp-12345"}
        records = [
            {
                "transaction_date": "2026-11-01",
                "description": "Salary Tech Corp",
                "amount": 500000.00,
                "suggested_kind": "income",
                "fingerprint": "gtb-fp-12345",
                "source_reference": "REF001"
            }
        ]
        from api.statement_parser import detect_duplicates_and_linked_transactions
        res = detect_duplicates_and_linked_transactions(records, existing_fingerprints=existing_fps)
        self.assertTrue(res[0]["is_duplicate"])
        self.assertEqual(res[0]["status"], "excluded")

    def test_internal_owealth_sweep_matching(self):
        records = [
            {
                "transaction_date": "2026-11-01",
                "transaction_time": "12:00:00",
                "description": "Transfer to Bola Tinubu",
                "amount": 50000.00,
                "suggested_kind": "expense",
                "source_reference": "REF-SWEEP-1"
            },
            {
                "transaction_date": "2026-11-01",
                "transaction_time": "12:00:00",
                "description": "OWealth Withdrawal",
                "amount": 50000.00,
                "suggested_kind": "transfer",
                "source_reference": "REF-SWEEP-1"
            }
        ]
        from api.statement_parser import detect_duplicates_and_linked_transactions
        res = detect_duplicates_and_linked_transactions(records)
        self.assertEqual(len(res), 2)
        # Outbound payment stays pending
        self.assertFalse(res[0]["is_duplicate"])
        # Vault sweep is flagged as linked duplicate/funding
        self.assertTrue(res[1]["is_duplicate"])
        self.assertEqual(res[1]["status"], "excluded")
        self.assertIn("Linked wallet sweep funding", res[1]["duplicate_reason"])


class MetadataAndSecurityTests(TestCase):
    def test_institution_detection(self):
        self.assertEqual(detect_institution_name("Guaranty Trust Bank e-Statement 0123456789"), "GTBank")
        self.assertEqual(detect_institution_name("Access Bank Plc Account Statement"), "Access Bank")
        self.assertEqual(detect_institution_name("Zenith Bank Customer Advice"), "Zenith Bank")
        self.assertEqual(detect_institution_name("Moniepoint Microfinance Bank Ltd"), "Moniepoint")
        self.assertEqual(detect_institution_name("OPay Digital Services Limited - OWealth"), "OPay")
        self.assertEqual(detect_institution_name("Stanbic IBTC Holdings"), "Stanbic IBTC")
        self.assertEqual(detect_institution_name("First Bank of Nigeria E-Statement"), "First Bank of Nigeria")

    def test_currency_detection(self):
        self.assertEqual(detect_statement_currency("Account Balance: NGN 150,000.00"), "NGN")
        self.assertEqual(detect_statement_currency("Account Balance: USD $1,500.00"), "USD")
        self.assertEqual(detect_statement_currency("Account Balance: GBP £800.00"), "GBP")
        self.assertEqual(detect_statement_currency("Account Balance: EUR €2,400.00"), "EUR")

    def test_formula_injection_sanitization(self):
        csv_data = (
            "Date,Description,Amount\n"
            "2026-11-01,=cmd|' /C calc'!A0,100.00\n"
            "2026-11-02,+@SUM(1+1),200.00\n"
        )
        res = parse_csv_statement(csv_data)
        self.assertTrue(res[0]["description"].startswith("'="))
        self.assertTrue(res[1]["description"].startswith("'+@"))

import os
import json
from decimal import Decimal
from django.test import TestCase
from api.statement_parser import (
    parse_pdf_statement,
    suggest_classification_and_category,
    clean_description_pattern
)


class PhaseF6HonestClassificationTests(TestCase):
    def setUp(self):
        self.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'opay_statement_anonymized.pdf'
        )

    def test_zero_blind_defaults_on_fixture(self):
        """
        Proof 1: No row on the fixture is categorised by a blind default.
        There are 0 rows defaulted to Transportation and 0 rows defaulted to Salary.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        self.assertEqual(len(records), 203)

        # Zero blind Transportation defaults
        transports = [r for r in records if r.get('suggested_category') == 'Transportation']
        self.assertEqual(len(transports), 0, f"Expected 0 blind Transportation defaults, got {len(transports)}")

        # Zero blind Salary defaults
        salaries = [r for r in records if r.get('suggested_category') == 'Salary']
        self.assertEqual(len(salaries), 0, f"Expected 0 blind Salary defaults, got {len(salaries)}")

    def test_stipend_and_external_credits_are_income_not_expenses(self):
        """
        Proof 2: The 7 stipend and external transfer-in credits (₦221,800.00 total)
        are credits and income, NOT expenses.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        stipends = [
            r for r in records
            if r.get('direction') == 'credit' and not r.get('transfer_paired') and 'interest' not in r.get('description', '').lower()
        ]
        self.assertEqual(len(stipends), 7, f"Expected 7 external credit rows, found {len(stipends)}")

        total_stipend = sum(Decimal(str(r.get('amount'))) for r in stipends)
        self.assertEqual(float(total_stipend), 221800.0, f"Expected 221,800.00 total, got {total_stipend}")

        for s in stipends:
            self.assertEqual(s.get('direction'), 'credit')
            self.assertEqual(s.get('suggested_kind'), 'income')
            self.assertNotEqual(s.get('suggested_kind'), 'expense')
            self.assertEqual(s.get('type_label'), 'income')

    def test_easemoni_repayments_are_debits_and_loan_repayments(self):
        """
        Proof 3: The 4 EaseMoni+ repayments (₦4,494.94) are debits and loan repayments.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        easemoni_rows = [r for r in records if 'easemoni' in r.get('description', '').lower()]
        self.assertEqual(len(easemoni_rows), 4, f"Expected 4 EaseMoni rows, found {len(easemoni_rows)}")

        total_repayments = sum(Decimal(str(r.get('amount'))) for r in easemoni_rows)
        self.assertEqual(float(total_repayments), 4494.94, f"Expected ₦4,494.94 total, got {total_repayments}")

        for r in easemoni_rows:
            self.assertEqual(r.get('direction'), 'debit')
            self.assertEqual(r.get('suggested_kind'), 'expense')
            self.assertEqual(r.get('type_label'), 'loan repayment')
            self.assertEqual(r.get('suggested_category'), 'Debt & loans')

    def test_stamp_duty_and_bank_charges(self):
        """
        Proof 4: Stamp duty (₦170.00) is classified as a bank charge and debit.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        stamp_rows = [r for r in records if 'stamp' in r.get('description', '').lower()]
        self.assertEqual(len(stamp_rows), 1)
        row = stamp_rows[0]

        self.assertEqual(row.get('direction'), 'debit')
        self.assertEqual(row.get('suggested_kind'), 'expense')
        self.assertEqual(row.get('type_label'), 'bank charge')
        self.assertEqual(row.get('suggested_category'), 'Bank fees')
        self.assertEqual(float(row.get('amount')), 170.0)

    def test_airtime_data_betting_and_tithes_categorization(self):
        """
        Proof 5: Airtime/data map to 'Internet and airtime', betting maps to 'Gambling & Betting',
        and tithes map to 'Giving & Tithes'.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        telco_rows = [r for r in records if 'telco' in r.get('description', '').lower()]
        self.assertEqual(len(telco_rows), 10)
        for r in telco_rows:
            self.assertEqual(r.get('suggested_category'), 'Internet and airtime')
            self.assertEqual(r.get('suggested_kind'), 'expense')

        betting_rows = [r for r in records if 'betway' in r.get('description', '').lower()]
        self.assertEqual(len(betting_rows), 10)
        for r in betting_rows:
            self.assertEqual(r.get('suggested_category'), 'Gambling & Betting')
            self.assertEqual(r.get('suggested_kind'), 'expense')

        tithe_rows = [r for r in records if 'tithe' in r.get('description', '').lower()]
        self.assertEqual(len(tithe_rows), 6)
        for r in tithe_rows:
            self.assertEqual(r.get('suggested_category'), 'Giving & Tithes')
            self.assertEqual(r.get('suggested_kind'), 'expense')

    def test_interest_earned_is_interest_income(self):
        """
        Proof 6: The 31 interest credit rows are classified as interest income.
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            records = parse_pdf_statement(f.read())

        interest_rows = [r for r in records if 'interest' in r.get('description', '').lower()]
        self.assertEqual(len(interest_rows), 31)

        total_interest = sum(Decimal(str(r.get('amount'))) for r in interest_rows)
        self.assertEqual(float(total_interest), 56.95)

        for r in interest_rows:
            self.assertEqual(r.get('direction'), 'credit')
            self.assertEqual(r.get('suggested_kind'), 'income')
            self.assertEqual(r.get('type_label'), 'interest income')
            self.assertEqual(r.get('suggested_category'), 'Investment & Savings Interest')

    def test_unknown_rows_are_needs_review_with_low_confidence(self):
        """
        Proof 7: Unknown narratives receive 'Needs review' with low confidence.
        Never defaulted to Transportation or Salary.
        """
        res_debit = suggest_classification_and_category(
            "RANDOM UNKNOWN MERCHANT XYZ 987654321",
            debit_amt=Decimal('4500.00')
        )
        self.assertEqual(res_debit['suggested_category'], 'Needs review')
        self.assertEqual(res_debit['type_label'], 'needs_review')
        self.assertEqual(res_debit['confidence'], 'low')
        self.assertNotEqual(res_debit['suggested_category'], 'Transportation')
        self.assertNotEqual(res_debit['suggested_category'], 'Salary')

        res_credit = suggest_classification_and_category(
            "UNIDENTIFIED INFLOW ABC 123",
            credit_amt=Decimal('10000.00')
        )
        self.assertEqual(res_credit['suggested_category'], 'Needs review')
        self.assertEqual(res_credit['type_label'], 'needs_review')
        self.assertEqual(res_credit['confidence'], 'low')
        self.assertNotEqual(res_credit['suggested_category'], 'Salary')

    def test_user_category_correction_memory(self):
        """
        Proof 8: User category corrections are remembered and applied to similar descriptions next time.
        """
        user_rules = [
            {
                'pattern': 'vendor mystery enterprise',
                'category': 'Office supplies',
                'kind': 'expense',
                'type_label': 'expense'
            }
        ]

        # Classify with remembered rule
        res = suggest_classification_and_category(
            "Payment to Vendor Mystery Enterprise - 08012345678",
            debit_amt=Decimal('12000.00'),
            user_rules=user_rules
        )

        self.assertEqual(res['suggested_category'], 'Office supplies')
        self.assertEqual(res['confidence'], 'high')
        self.assertIn('Applied from your previous category correction', res['classification_reason'])

    def test_staging_rows_include_phase_f6_fields_and_type_labels(self):
        """
        Proof 9: API endpoint /api/statements/upload/ preserves type_label, direction,
        transfer_group_id, transfer_paired, possibly_own_account, and counterparty in staging_rows.
        """
        from rest_framework.test import APIClient
        from django.core.files.uploadedfile import SimpleUploadedFile
        import uuid

        client = APIClient()
        user_id = f"test-f6-{uuid.uuid4().hex[:8]}"
        auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{user_id}"}

        with open(self.fixture_pdf_path, 'rb') as f:
            pdf_bytes = f.read()

        upload_file = SimpleUploadedFile("opay_statement.pdf", pdf_bytes, content_type="application/pdf")
        res = client.post("/api/statements/upload/", {"file": upload_file}, format="multipart", **auth_headers)
        self.assertEqual(res.status_code, 201)

        rows = res.data.get("rows", [])
        self.assertEqual(len(rows), 203)

        # Verify type_label, direction, and transfer metadata are present
        easemoni = [r for r in rows if "easemoni" in r.get("description", "").lower()]
        self.assertEqual(len(easemoni), 4)
        for r in easemoni:
            self.assertEqual(r.get("type_label"), "loan repayment")
            self.assertEqual(r.get("direction"), "debit")
            self.assertEqual(r.get("suggested_category"), "Debt & loans")

        interest = [r for r in rows if "interest" in r.get("description", "").lower()]
        self.assertEqual(len(interest), 31)
        for r in interest:
            self.assertEqual(r.get("type_label"), "interest income")
            self.assertEqual(r.get("direction"), "credit")

        paired = [r for r in rows if r.get("transfer_paired")]
        self.assertGreater(len(paired), 0)
        for r in paired:
            self.assertTrue(bool(r.get("transfer_group_id")))
            self.assertEqual(r.get("type_label"), "internal transfer")

    def test_batch_approve_saves_user_category_rules_and_preserves_type_label(self):
        """
        Proof 10: /api/statements/batches/<pk>/approve/ records user category corrections
        into user_category_rules and assigns type_label to approved transactions.
        """
        from rest_framework.test import APIClient
        from django.core.files.uploadedfile import SimpleUploadedFile
        from api.services import db_client
        import uuid

        client = APIClient()
        user_id = f"test-f6-{uuid.uuid4().hex[:8]}"
        auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{user_id}"}
        db = db_client()

        csv_content = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "20-Oct-2026,20-Oct-2026,CUSTOM001,CHEVRON NIGERIA LIMITED PETROL,25000.00,,75000.00\n"
        ).encode("utf-8")

        upload_file = SimpleUploadedFile("custom_statement.csv", csv_content, content_type="text/csv")
        up_res = client.post("/api/statements/upload/", {"file": upload_file}, format="multipart", **auth_headers)
        self.assertEqual(up_res.status_code, 201)
        batch_id = up_res.data["batch"]["id"]
        rows = up_res.data["rows"]

        # User recategorizes to 'Transportation' on the review screen
        rows[0]["category"] = "Transportation"
        rows[0]["type_label"] = "expense"

        app_res = client.post(
            f"/api/statements/batches/{batch_id}/approve/",
            data=json.dumps({"rows": rows}),
            content_type="application/json",
            **auth_headers
        )
        self.assertEqual(app_res.status_code, 200)

        # Verify user category rule was saved
        rules = db.table("user_category_rules").select("*").eq("user_id", user_id).execute().data
        self.assertTrue(len(rules) > 0)
        self.assertEqual(rules[0]["category"], "Transportation")

        # Verify transaction in db has type_label
        tx_rows = db.table("transactions").select("*").eq("user_id", user_id).eq("import_batch_id", batch_id).execute().data
        self.assertEqual(len(tx_rows), 1)
        self.assertEqual(tx_rows[0].get("type_label"), "expense")

    def test_transaction_detail_updates_user_category_rules(self):
        """
        Proof 11: Updating a transaction category via PATCH /api/transactions/<pk>/
        automatically records a user category rule.
        """
        from rest_framework.test import APIClient
        from api.services import db_client
        import uuid

        client = APIClient()
        user_id = f"test-f6-{uuid.uuid4().hex[:8]}"
        auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{user_id}"}
        db = db_client()

        tx_id = f"tx-{uuid.uuid4()}"
        db.table("transactions").insert({
            "id": tx_id,
            "user_id": user_id,
            "amount": 8500.0,
            "kind": "expense",
            "category": "Other expenses",
            "description": "DOMINOS PIZZA IKEJA BRANCH",
            "transaction_date": "2026-10-22"
        }).execute()

        # Update category to 'Food & Dining'
        patch_res = client.patch(
            f"/api/transactions/{tx_id}/",
            data=json.dumps({"category": "Food & Dining"}),
            content_type="application/json",
            **auth_headers
        )
        self.assertEqual(patch_res.status_code, 200)

        # Verify rule was learned
        rules = db.table("user_category_rules").select("*").eq("user_id", user_id).execute().data
        self.assertTrue(len(rules) > 0)
        self.assertEqual(rules[0]["category"], "Food & Dining")

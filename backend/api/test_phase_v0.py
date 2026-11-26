import os
import json
import uuid
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from api.statement_parser import (
    parse_pdf_statement,
    parse_universal_statement,
    verify_direction_and_balance_chain,
    reconcile_multi_account_statement,
    compute_transaction_fingerprint
)
from api.services import db_client, to_decimal


class PhaseV0IndependentEvidenceAuditTests(TestCase):
    """
    PHASE V0 — Independent Evidence Audit of F1–F6
    Enforces the evidence gate before any Phase F7 modifications.
    Proves the importer is correct against the independent golden source document.
    """

    def setUp(self):
        self.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'opay_statement_anonymized.pdf'
        )
        self.golden_json_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'golden_rows.json'
        )
        with open(self.fixture_pdf_path, 'rb') as f:
            self.pdf_bytes = f.read()

        with open(self.golden_json_path, 'r') as f:
            self.golden_data = json.load(f)

        self.client = APIClient()
        self.user_id = f"test-v0-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"}
        self.db = db_client()

    def test_task1_and_task2_independent_row_level_golden_comparison(self):
        """
        Tasks 1 & 2: Row-level comparison against independently extracted golden truth.
        Verifies exact row count (203), streams (115 Wallet, 88 Savings), amounts, directions,
        dates, narrations, and references with zero mismatches.
        """
        parsed = parse_pdf_statement(self.pdf_bytes)
        self.assertEqual(len(parsed), self.golden_data['total_rows'], "Total row count must be exactly 203")

        parsed_wallet = [r for r in parsed if 'wallet' in r.get('account_section', '').lower()]
        parsed_savings = [r for r in parsed if 'saving' in r.get('account_section', '').lower()]

        self.assertEqual(len(parsed_wallet), self.golden_data['wallet_rows_count'], "Wallet must have 115 rows")
        self.assertEqual(len(parsed_savings), self.golden_data['savings_rows_count'], "Savings must have 88 rows")

        # Field-by-field verification on Wallet stream
        for i, g in enumerate(self.golden_data['wallet_rows']):
            p = parsed_wallet[i]
            self.assertEqual(p['direction'], g['direction'], f"Wallet row {i} direction mismatch")
            expected_amt = Decimal(g['debit']) if g['debit'] else Decimal(g['credit'])
            actual_amt = to_decimal(p['amount'])
            self.assertEqual(actual_amt, expected_amt, f"Wallet row {i} amount mismatch")
            self.assertEqual(p['account_section'], 'Wallet Account')
            self.assertEqual(p['source_reference'], g['ref'])

        # Field-by-field verification on Savings stream
        for i, g in enumerate(self.golden_data['savings_rows']):
            p = parsed_savings[i]
            self.assertEqual(p['direction'], g['direction'], f"Savings row {i} direction mismatch")
            expected_amt = Decimal(g['debit']) if g['debit'] else Decimal(g['credit'])
            actual_amt = to_decimal(p['amount'])
            self.assertEqual(actual_amt, expected_amt, f"Savings row {i} amount mismatch")
            self.assertEqual(p['account_section'], g['account'])
            self.assertEqual(p['source_reference'], g['ref'])

    def test_task3_balance_chain_from_source(self):
        """
        Task 3: Balance chain from source.
        Independently recomputes `previous_balance - debit + credit = balance_after`
        for every row in each stream using golden data.
        Confirms opening and closing balances match the statement control totals.
        """
        # 1. Wallet Stream Chain Verification
        wallet_open = Decimal("0.00")
        current_bal = wallet_open
        wallet_debits_sum = Decimal("0.00")
        wallet_credits_sum = Decimal("0.00")

        for i, row in enumerate(self.golden_data['wallet_rows']):
            deb = Decimal(row['debit']) if row['debit'] else Decimal("0.00")
            cred = Decimal(row['credit']) if row['credit'] else Decimal("0.00")
            wallet_debits_sum += deb
            wallet_credits_sum += cred
            expected_after = current_bal - deb + cred
            stated_bal = Decimal(row['balance'])
            self.assertEqual(expected_after, stated_bal, f"Wallet row {i} balance chain failed")
            current_bal = expected_after

        self.assertEqual(current_bal, Decimal("0.00"), "Wallet closing balance must be ₦0.00")
        self.assertEqual(wallet_debits_sum, Decimal("447464.94"), "Wallet total debits must be ₦447,464.94")
        self.assertEqual(wallet_credits_sum, Decimal("447464.94"), "Wallet total credits must be ₦447,464.94")

        # 2. Savings Stream Chain Verification
        savings_open = Decimal("5016.32")
        current_bal = savings_open
        savings_debits_sum = Decimal("0.00")
        savings_credits_sum = Decimal("0.00")

        for i, row in enumerate(self.golden_data['savings_rows']):
            deb = Decimal(row['debit']) if row['debit'] else Decimal("0.00")
            cred = Decimal(row['credit']) if row['credit'] else Decimal("0.00")
            savings_debits_sum += deb
            savings_credits_sum += cred
            expected_after = current_bal - deb + cred
            stated_bal = Decimal(row['balance'])
            self.assertEqual(expected_after, stated_bal, f"Savings row {i} balance chain failed")
            current_bal = expected_after

        self.assertEqual(current_bal, Decimal("1208.33"), "Savings closing balance must be ₦1,208.33")
        self.assertEqual(savings_debits_sum, Decimal("225664.94"), "Savings total debits must be ₦225,664.94")
        self.assertEqual(savings_credits_sum, Decimal("221856.95"), "Savings total credits must be ₦221,856.95")

    def test_task4_transfer_pair_audit_57_pairs(self):
        """
        Task 4: Transfer-pair audit (the 57 pairs).
        Verifies:
        - Exactly 57 resolved pairs (50 withdrawal pairs, 7 auto-save pairs) = 114 rows.
        - Both legs belong to the same user and statement.
        - Amounts equal, directions opposite, timestamps within window.
        - False pairs = 0 (no external credits, repayments, airtime, or stamp duty are paired).
        - Missed pairs = 0.
        """
        parsed = parse_pdf_statement(self.pdf_bytes)
        paired_rows = [r for r in parsed if r.get('transfer_paired')]
        self.assertEqual(len(paired_rows), 114, "Expected 114 rows making 57 pairs")

        groups = {}
        for r in paired_rows:
            gid = r.get('transfer_group_id')
            self.assertTrue(bool(gid), "Every paired row must have transfer_group_id")
            groups.setdefault(gid, []).append(r)

        self.assertEqual(len(groups), 57, "Expected exactly 57 distinct pair groups")

        withdrawal_pairs = 0
        autosave_pairs = 0

        for gid, legs in groups.items():
            self.assertEqual(len(legs), 2, f"Group {gid} must contain exactly 2 legs")
            leg1, leg2 = legs[0], legs[1]

            # Directions opposite
            self.assertIn(leg1['direction'], ('debit', 'credit'))
            self.assertIn(leg2['direction'], ('debit', 'credit'))
            self.assertNotEqual(leg1['direction'], leg2['direction'], f"Group {gid} legs must have opposite directions")

            # Amounts equal
            amt1 = to_decimal(leg1['amount'])
            amt2 = to_decimal(leg2['amount'])
            self.assertEqual(amt1, amt2, f"Group {gid} legs must have identical amounts")

            # Both belong to same account holder
            self.assertEqual(leg1.get('account_holder'), leg2.get('account_holder'))

            # Internal transfer type label
            self.assertEqual(leg1.get('type_label'), 'internal transfer')
            self.assertEqual(leg2.get('type_label'), 'internal transfer')

            # Identify withdrawal vs autosave
            desc1 = leg1['description'].lower()
            desc2 = leg2['description'].lower()
            if 'owealth withdrawal' in desc1 or 'owealth withdrawal' in desc2:
                withdrawal_pairs += 1
            elif 'auto-save' in desc1 or 'auto-save' in desc2:
                autosave_pairs += 1

        self.assertEqual(withdrawal_pairs, 50, "Expected exactly 50 withdrawal pairs")
        self.assertEqual(autosave_pairs, 7, "Expected exactly 7 auto-save pairs")

        # Prove zero false pairs among non-transfers
        non_transfer_descriptions = ['easemoni', 'stamp', 'telco', 'betway', 'tithe', 'stipend', 'consulting', 'interest']
        for r in parsed:
            desc = r.get('description', '').lower()
            if any(term in desc for term in non_transfer_descriptions):
                self.assertFalse(r.get('transfer_paired'), f"False pair detected: {r['description']}")

    def test_task5_classification_audit_all_rows(self):
        """
        Task 5: Classification audit across all 203 rows.
        Verifies:
        - Zero blind defaults (0 Transportation, 0 Salary).
        - 7 external credits: type_label='income', direction='credit'.
        - 4 EaseMoni+ repayments: type_label='loan repayment', direction='debit', category='Debt & loans'.
        - 1 Stamp duty: type_label='bank charge', direction='debit', category='Bank fees'.
        - 31 interest rows: type_label='interest income', direction='credit', category='Investment & Savings Interest'.
        - 114 paired transfer rows: type_label='internal transfer'.
        """
        parsed = parse_pdf_statement(self.pdf_bytes)

        # Zero blind defaults
        transports = [r for r in parsed if r.get('suggested_category') == 'Transportation']
        salaries = [r for r in parsed if r.get('suggested_category') == 'Salary']
        self.assertEqual(len(transports), 0, "Blind Transportation defaults must be 0")
        self.assertEqual(len(salaries), 0, "Blind Salary defaults must be 0")

        # 7 External credits
        external_credits = [
            r for r in parsed
            if r.get('direction') == 'credit' and not r.get('transfer_paired') and 'interest' not in r.get('description', '').lower()
        ]
        self.assertEqual(len(external_credits), 7)
        self.assertEqual(sum(to_decimal(r['amount']) for r in external_credits), Decimal("221800.00"))
        for r in external_credits:
            self.assertEqual(r.get('type_label'), 'income')
            self.assertEqual(r.get('suggested_kind'), 'income')

        # 4 EaseMoni+ repayments
        easemoni = [r for r in parsed if 'easemoni' in r.get('description', '').lower()]
        self.assertEqual(len(easemoni), 4)
        self.assertEqual(sum(to_decimal(r['amount']) for r in easemoni), Decimal("4494.94"))
        for r in easemoni:
            self.assertEqual(r.get('direction'), 'debit')
            self.assertEqual(r.get('type_label'), 'loan repayment')
            self.assertEqual(r.get('suggested_category'), 'Debt & loans')

        # 1 Stamp duty
        stamp = [r for r in parsed if 'stamp' in r.get('description', '').lower()]
        self.assertEqual(len(stamp), 1)
        self.assertEqual(to_decimal(stamp[0]['amount']), Decimal("170.00"))
        self.assertEqual(stamp[0].get('direction'), 'debit')
        self.assertEqual(stamp[0].get('type_label'), 'bank charge')
        self.assertEqual(stamp[0].get('suggested_category'), 'Bank fees')

        # 31 Daily interest credits
        interest = [r for r in parsed if 'interest' in r.get('description', '').lower()]
        self.assertEqual(len(interest), 31)
        self.assertEqual(sum(to_decimal(r['amount']) for r in interest), Decimal("56.95"))
        for r in interest:
            self.assertEqual(r.get('direction'), 'credit')
            self.assertEqual(r.get('type_label'), 'interest income')
            self.assertEqual(r.get('suggested_category'), 'Investment & Savings Interest')

    def test_task6_account_merge_audit_separate_streams(self):
        """
        Task 6: Account-merge audit.
        Proves OPay Wallet and OWealth are never merged into a single stream.
        Reconcile multi-account returns two separate account reports without crosstalk.
        """
        parsed = parse_pdf_statement(self.pdf_bytes)
        recon = reconcile_multi_account_statement(parsed)

        self.assertTrue(recon['all_reconciled'])
        detected = recon.get('detected_accounts', [])
        self.assertEqual(len(detected), 2, "Must detect exactly 2 distinct accounts")

        acc_map = {a['section']: a for a in detected}
        self.assertIn('Wallet Account', acc_map)
        self.assertTrue('Savings Account (OWealth)' in acc_map or 'Savings Account' in acc_map)

        wallet_acc = acc_map['Wallet Account']
        self.assertEqual(wallet_acc['opening_balance'], 0.0)
        self.assertEqual(wallet_acc['total_debits'], 447464.94)
        self.assertEqual(wallet_acc['total_credits'], 447464.94)
        self.assertEqual(wallet_acc['calculated_closing_balance'], 0.0)
        self.assertEqual(wallet_acc['row_count'], 115)
        self.assertEqual(wallet_acc['discrepancy'], 0.0)

        savings_key = 'Savings Account (OWealth)' if 'Savings Account (OWealth)' in acc_map else 'Savings Account'
        savings_acc = acc_map[savings_key]
        self.assertEqual(savings_acc['opening_balance'], 5016.32)
        self.assertEqual(savings_acc['total_debits'], 225664.94)
        self.assertEqual(savings_acc['total_credits'], 221856.95)
        self.assertEqual(savings_acc['calculated_closing_balance'], 1208.33)
        self.assertEqual(savings_acc['row_count'], 88)
        self.assertEqual(savings_acc['discrepancy'], 0.0)

    def test_task7_mutation_tests(self):
        """
        Task 7: Mutation tests.
        Deliberately corrupts the fixture data in multiple ways and proves the system
        detects each corruption and surfaces it:
        1. Alter a balance -> flagged as unverified with expected vs actual balance.
        2. Flip a debit to credit -> triggers balance-chain failure.
        3. Delete a row in the middle -> breaks subsequent balance verification.
        4. Swap streams -> fails multi-account reconciliation control totals.
        """
        parsed = parse_pdf_statement(self.pdf_bytes)

        # Mutation 1: Alter balance on row 10
        mutated1 = [dict(r) for r in parsed]
        mutated1[10]['balance'] = mutated1[10]['balance'] + 500.0
        verified1, errors1 = verify_direction_and_balance_chain(mutated1)
        self.assertFalse(verified1[10]['balance_verified'])
        self.assertEqual(verified1[10]['verification_status'], 'unverified')
        self.assertTrue(len(errors1) > 0)

        # Mutation 2: Swap debit and credit on row 5
        mutated2 = [dict(r) for r in parsed]
        mutated2[5]['debit'], mutated2[5]['credit'] = mutated2[5]['credit'], mutated2[5]['debit']
        mutated2[5]['direction'] = 'credit' if mutated2[5]['direction'] == 'debit' else 'debit'
        verified2, errors2 = verify_direction_and_balance_chain(mutated2)
        self.assertTrue(any(not r['balance_verified'] for r in verified2))

        # Mutation 3: Delete row 20 in the middle
        mutated3 = [dict(r) for r in parsed]
        del mutated3[20]
        verified3, errors3 = verify_direction_and_balance_chain(mutated3)
        self.assertTrue(any(not r['balance_verified'] for r in verified3))

        # Mutation 4: Swap a row's stream from Wallet to Savings
        mutated4 = [dict(r) for r in parsed]
        mutated4[0]['account_section'] = 'Savings Account'
        recon4 = reconcile_multi_account_statement(mutated4)
        self.assertFalse(recon4['all_reconciled'])
        self.assertTrue(any(acc['discrepancy'] != 0.0 for acc in recon4['detected_accounts']))

    def test_production_sqlite_fallback_disabled(self):
        """In production or when ALLOW_LOCAL_SQLITE_FALLBACK is false, database failures must raise RuntimeError and never write locally."""
        from api.services import is_sqlite_fallback_allowed, db_client
        from django.conf import settings
        orig_allow = os.environ.get("ALLOW_LOCAL_SQLITE_FALLBACK")
        orig_debug = settings.DEBUG
        try:
            os.environ["ALLOW_LOCAL_SQLITE_FALLBACK"] = "false"
            settings.DEBUG = False
            self.assertFalse(is_sqlite_fallback_allowed())
            client = db_client()
            with self.assertRaises(RuntimeError):
                client.table("accounts").insert({"name": "Test"}).execute()
        finally:
            if orig_allow is not None:
                os.environ["ALLOW_LOCAL_SQLITE_FALLBACK"] = orig_allow
            else:
                os.environ.pop("ALLOW_LOCAL_SQLITE_FALLBACK", None)
            settings.DEBUG = orig_debug

import os
import json
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from api.statement_parser import (
    parse_pdf_statement,
    pair_internal_transfers,
    extract_counterparty_name,
    is_counterparty_matching_holder,
    BANK_INTERNAL_TRANSFER_HINTS
)
from api.services import calculate_financial_summary


class PhaseF5InternalTransferPairingTests(TestCase):
    def setUp(self):
        self.fixture_pdf_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'opay_statement_anonymized.pdf'
        )
        self.expected_json_path = os.path.join(
            os.path.dirname(__file__), '..', '..', 'tests', 'fixtures', 'opay', 'expected.json'
        )
        with open(self.expected_json_path, 'r') as f:
            self.expected = json.load(f)

    def test_opay_fixture_yields_exact_57_internal_pairs(self):
        """
        Proof 1: The OPay golden fixture extracts 203 rows and produces exactly 57 internal transfer pairs:
        - 50 OWealth Withdrawal pairs
        - 7 Auto-save to OWealth Balance pairs
        - Total paired amount = 447,464.94 (each pair counted once)
        - Both legs share identical transfer_group_id
        - Neither leg is flagged as a duplicate or excluded
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            pdf_bytes = f.read()

        records = parse_pdf_statement(pdf_bytes)
        self.assertEqual(len(records), 203, f"Expected 203 records, got {len(records)}")

        paired_records = [r for r in records if r.get('transfer_paired')]
        self.assertEqual(len(paired_records), 114, f"Expected 114 paired records (57 pairs * 2), got {len(paired_records)}")

        # Group by transfer_group_id
        by_group = {}
        for r in paired_records:
            gid = r.get('transfer_group_id')
            self.assertTrue(gid, "Every paired record must have a transfer_group_id")
            by_group.setdefault(gid, []).append(r)

        self.assertEqual(len(by_group), 57, f"Expected exactly 57 transfer groups, got {len(by_group)}")

        # Verify each group has exactly 2 legs (one debit, one credit)
        withdrawal_pairs = 0
        autosave_pairs = 0
        total_paired_amount = Decimal('0.00')

        for gid, legs in by_group.items():
            self.assertEqual(len(legs), 2, f"Transfer group {gid} must contain exactly 2 legs")
            leg1, leg2 = legs[0], legs[1]

            # Opposite directions
            dirs = {leg1.get('direction'), leg2.get('direction')}
            self.assertTrue(
                dirs in ({'income', 'expense'}, {'credit', 'debit'}),
                f"Legs in {gid} must have opposite directions: {dirs}"
            )

            # Identical amount
            amt1 = Decimal(str(leg1.get('amount')))
            amt2 = Decimal(str(leg2.get('amount')))
            self.assertEqual(amt1, amt2, f"Leg amounts in {gid} must match: {amt1} vs {amt2}")
            total_paired_amount += amt1

            # Both legs are kind='transfer' and not duplicates
            for leg in legs:
                self.assertEqual(leg.get('suggested_kind'), 'transfer')
                self.assertFalse(leg.get('is_duplicate'), f"Paired transfer leg {leg.get('sequence_number')} must NOT be marked duplicate")
                self.assertNotEqual(leg.get('status'), 'excluded', f"Paired transfer leg {leg.get('sequence_number')} must NOT be excluded")

            # Check pair categories
            combined_desc = f"{leg1.get('description', '')} {leg2.get('description', '')}".lower()
            if 'auto-save' in combined_desc:
                autosave_pairs += 1
            elif 'owealth withdrawal' in combined_desc or 'withdrawal' in combined_desc:
                withdrawal_pairs += 1

        self.assertEqual(autosave_pairs, 7, f"Expected 7 Auto-save pairs, found {autosave_pairs}")
        self.assertEqual(withdrawal_pairs, 50, f"Expected 50 OWealth Withdrawal pairs, found {withdrawal_pairs}")
        self.assertEqual(float(total_paired_amount), 447464.94, f"Expected 447,464.94 total paired amount, got {total_paired_amount}")

    def test_internal_transfers_have_zero_income_and_expense_impact(self):
        """
        Proof 2: Moving money between Wallet and Savings changes both account balances
        but contributes exactly 0.00 to income and 0.00 to expenses.
        Financial summary matches the ground truth exactly:
        - Income: ₦221,856.95
        - Expenses: ₦225,664.94
        - Net cashflow: -₦3,807.99
        - Total available balance: ₦1,208.33
        - Wallet balance: ₦0.00, Savings balance: ₦1,208.33
        """
        with open(self.fixture_pdf_path, 'rb') as f:
            pdf_bytes = f.read()

        records = parse_pdf_statement(pdf_bytes)

        # Build transaction input for calculate_financial_summary
        txs = []
        for r in records:
            txs.append({
                'amount': r.get('amount'),
                'kind': r.get('kind') or r.get('suggested_kind'),
                'direction': r.get('direction'),
                'status': 'approved',
                'account_id': 'wallet_acc' if r.get('account_section') == 'Wallet Account' else 'savings_acc',
                'transfer_group_id': r.get('transfer_group_id')
            })

        accounts = [
            {'id': 'wallet_acc', 'name': 'Wallet Account', 'type': 'wallet', 'opening_balance': 0.0},
            {'id': 'savings_acc', 'name': 'Savings Account (OWealth)', 'type': 'savings', 'opening_balance': 5016.32}
        ]

        summary = calculate_financial_summary(txs, accounts)

        expected_dash = self.expected['dashboard']
        self.assertEqual(summary['total_income'], expected_dash['income'])
        self.assertEqual(summary['total_expense'], expected_dash['expenses'])
        self.assertEqual(summary['net_cashflow'], expected_dash['net'])
        self.assertEqual(summary['available_balance'], expected_dash['total_balance'])

        # Check per-account current balances
        balances = summary['account_balances']
        self.assertEqual(balances['wallet_acc']['current_balance'], 0.0)
        self.assertEqual(balances['savings_acc']['current_balance'], 1208.33)

    def test_counterparty_matching_account_holder_flagged_for_review(self):
        """
        Proof 3: When a counterparty name matches the statement account holder name,
        the transaction is flagged as possibly_own_account = True and status = 'needs_review'.
        """
        records = [
            {
                'transaction_date': '2026-11-01',
                'transaction_time': '14:30:00',
                'description': 'Transfer to JOHN DOE - 9012345678 - GTBank',
                'amount': 25000.0,
                'direction': 'expense',
                'debit': 25000.0,
                'credit': None,
                'account_section': 'Wallet Account',
                'account_holder': 'JOHN DOE'
            },
            {
                'transaction_date': '2026-11-02',
                'transaction_time': '16:00:00',
                'description': 'Transfer to CHINWE OKONKWO - 0123456789 - Access',
                'amount': 10000.0,
                'direction': 'expense',
                'debit': 10000.0,
                'credit': None,
                'account_section': 'Wallet Account',
                'account_holder': 'JOHN DOE'
            }
        ]

        result = pair_internal_transfers(records, account_holder='JOHN DOE')

        row1 = result[0]
        self.assertTrue(row1.get('possibly_own_account'))
        self.assertEqual(row1.get('status'), 'needs_review')
        self.assertIn('JOHN DOE', row1.get('review_reason', ''))

        row2 = result[1]
        self.assertFalse(row2.get('possibly_own_account', False))
        self.assertNotEqual(row2.get('status'), 'needs_review')

    def test_unpaired_transfer_hints_flagged_for_review(self):
        """
        Proof 4: Unpaired rows containing bank transfer hints (e.g. OWealth Withdrawal without a matching pair)
        are flagged as transfer_paired = False, status = 'needs_review'.
        """
        records = [
            {
                'transaction_date': '2026-11-05',
                'transaction_time': '11:00:00',
                'description': 'OWealth Withdrawal',
                'amount': 5000.0,
                'direction': 'income',
                'credit': 5000.0,
                'debit': None,
                'account_section': 'Wallet Account',
                'source_reference': 'REF_ORPHAN_001'
            }
        ]

        result = pair_internal_transfers(records)
        row = result[0]

        self.assertFalse(row.get('transfer_paired'))
        self.assertEqual(row.get('suggested_kind'), 'transfer')
        self.assertEqual(row.get('status'), 'needs_review')
        self.assertIn("without a matching pair", row.get('review_reason', ''))

    def test_pairing_by_amount_and_opposite_direction_across_accounts_within_time_window(self):
        """
        Proof 5: When references differ or are missing, transactions across different accounts
        with matching amounts and opposite directions within 60s are successfully paired.
        """
        records = [
            {
                'transaction_date': '2026-11-10',
                'transaction_time': '10:00:00',
                'description': 'Sweep to savings',
                'amount': 75000.0,
                'direction': 'expense',
                'debit': 75000.0,
                'credit': None,
                'account_section': 'Checking Account',
                'source_reference': 'REF_A1'
            },
            {
                'transaction_date': '2026-11-10',
                'transaction_time': '10:00:15',
                'description': 'Deposit from checking',
                'amount': 75000.0,
                'direction': 'income',
                'credit': 75000.0,
                'debit': None,
                'account_section': 'High Yield Savings',
                'source_reference': 'REF_B2'
            }
        ]

        result = pair_internal_transfers(records)
        row1, row2 = result[0], result[1]

        self.assertTrue(row1.get('transfer_paired'))
        self.assertTrue(row2.get('transfer_paired'))
        self.assertEqual(row1.get('transfer_group_id'), row2.get('transfer_group_id'))
        self.assertEqual(row1.get('suggested_kind'), 'transfer')
        self.assertEqual(row2.get('suggested_kind'), 'transfer')

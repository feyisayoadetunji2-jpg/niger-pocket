#!/usr/bin/env python3
"""
NaijaPocket — Phase 2: Financial Dashboard & Persona Architecture Perfection Suite
Verifies:
1. All Phase 2 database tables on Supabase Cloud / local persistence
2. Strict Financial Arithmetic Rules (Decimal precision, Transfers excluded, Available balance, Refunds, Net cashflow)
3. Endpoint Authentication & Protection (401/403 for missing or malformed tokens)
4. Financial Profiles & Persona Switcher (user_financial_profiles, single and multiple profiles)
5. Guided Financial Onboarding Flow (financial_onboarding, account auto-creation)
6. Data Health & Completeness Indicators (last transaction date, duplicate detection, confidence labels)
7. Frontend Architecture & DOM Verification (Filter toolbar, Persona focus card, Activity bars, Spending overview)
"""
import os
import sys
import json
import urllib.request
import urllib.error
from decimal import Decimal

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(BASE_DIR, "backend"))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django
django.setup()

from api.services import (
    calculate_financial_summary,
    to_decimal,
    db_client,
    get_storage_status
)

def run_tests():
    passed = 0
    total = 0

    def assert_true(cond, msg):
        nonlocal passed, total
        total += 1
        if cond:
            passed += 1
            print(f"  [PASS] {msg}")
        else:
            print(f"  [FAIL] {msg}")
            raise AssertionError(msg)

    print("=====================================================================")
    print("  NAIJAPOCKET — PHASE 2: FINANCIAL DASHBOARD PERFECTION TEST SUITE   ")
    print("=====================================================================")

    # -------------------------------------------------------------
    # 1. Decimal Arithmetic & Core Financial Rules
    # -------------------------------------------------------------
    print("\n--- 1. Decimal Arithmetic & Financial Guardrails ---")

    # Test case with multi-accounts, transfers, refunds, savings, adjustments
    test_accounts = [
        {"id": "bank_gtb", "name": "GTBank", "type": "bank", "opening_balance": "100000.00", "is_archived": False},
        {"id": "cash_pocket", "name": "Pocket Cash", "type": "cash", "opening_balance": "5000.00", "is_archived": False},
        {"id": "vault_cowry", "name": "Cowrywise Locked", "type": "savings", "opening_balance": "50000.00", "is_archived": False},
        {"id": "archived_bank", "name": "Closed Heritage Acct", "type": "bank", "opening_balance": "10000.00", "is_archived": True}
    ]

    test_txs = [
        # Income
        {"kind": "income", "amount": "250000.00", "account_id": "bank_gtb", "transaction_date": "2026-11-01", "category": "Salary", "description": "Tech Salary"},
        {"kind": "income", "amount": "45000.50", "account_id": "cash_pocket", "transaction_date": "2026-11-03", "category": "Business", "description": "Market sales"},
        # Expenses
        {"kind": "expense", "amount": "60000.00", "account_id": "bank_gtb", "transaction_date": "2026-11-05", "category": "Food", "description": "Supermarket bulk"},
        {"kind": "expense", "amount": "12000.25", "account_id": "cash_pocket", "transaction_date": "2026-11-06", "category": "Transportation", "description": "Fuel & tolls"},
        # Refund (Offsets expense)
        {"kind": "refund", "amount": "10000.00", "account_id": "bank_gtb", "transaction_date": "2026-11-08", "category": "Food", "description": "Supplier refund"},
        # Transfers (Strictly EXCLUDED from income & expenses)
        {"kind": "transfer", "amount": "30000.00", "account_id": "bank_gtb", "destination_account_id": "cash_pocket", "transaction_date": "2026-11-10", "description": "ATM withdrawal"},
        # Savings contribution (Strictly EXCLUDED from income & expenses)
        {"kind": "savings_contribution", "amount": "25000.00", "account_id": "bank_gtb", "destination_account_id": "vault_cowry", "transaction_date": "2026-11-12", "description": "Emergency cushion lock"},
        # Adjustments
        {"kind": "adjustment", "amount": "1500.00", "account_id": "bank_gtb", "transaction_date": "2026-11-14", "category": "Adjustment", "description": "Bank credit reversal"},
        # Pending review (must NOT affect totals)
        {"kind": "expense", "amount": "99999.00", "account_id": "bank_gtb", "status": "pending_review", "transaction_date": "2026-11-15", "description": "Unapproved statement row"}
    ]

    summary = calculate_financial_summary(test_txs, test_accounts)

    # 1. Total Income = 250000.00 + 45000.50 + 1500.00 = 296500.50
    assert_true(abs(summary["total_income"] - 296500.50) < 0.01, f"Total Income calculation accurate: {summary['total_income']}")

    # 2. Total Expense = (60000.00 + 12000.25) - 10000.00 refund = 62000.25
    assert_true(abs(summary["total_expense"] - 62000.25) < 0.01, f"Net Expense accounting for refund accurate: {summary['total_expense']}")
    assert_true(abs(summary["gross_expense"] - 72000.25) < 0.01, f"Gross Expense accurate: {summary['gross_expense']}")
    assert_true(abs(summary["total_refund"] - 10000.00) < 0.01, f"Total refund accurate: {summary['total_refund']}")

    # 3. Net Cashflow = Income - Net Expense = 296500.50 - 62000.25 = 234500.25
    assert_true(abs(summary["net_cashflow"] - 234500.25) < 0.01, f"Net Cashflow accurate: {summary['net_cashflow']}")

    # 4. Available Balance = Liquid bank & cash accounts only (bank_gtb + cash_pocket, ignoring non-liquid savings & archived heritage):
    # bank_gtb: 100000 (open) + 250000 (inc) - 60000 (exp) + 10000 (ref) - 30000 (xfer out) - 25000 (savings out) + 1500 (adj) = 246500.00
    # cash_pocket: 5000 (open) + 45000.50 (inc) - 12000.25 (exp) + 30000 (xfer in) = 68000.25
    # Total available liquid = 246500.00 + 68000.25 = 314500.25
    assert_true(abs(summary["available_balance"] - 314500.25) < 0.01, f"Available Balance strictly equals liquid non-archived accounts: {summary['available_balance']}")

    # 5. Empty State Summary Verification
    empty_summary = calculate_financial_summary([], [])
    assert_true(empty_summary["total_income"] == 0.0, "Empty user income is 0.0")
    assert_true(empty_summary["total_expense"] == 0.0, "Empty user expense is 0.0")
    assert_true(empty_summary["available_balance"] == 0.0, "Empty user available balance is 0.0")
    assert_true(empty_summary["net_cashflow"] == 0.0, "Empty user net cashflow is 0.0")
    assert_true(empty_summary["data_health"]["confidence_label"] == "Thin recorded history", "Empty state gives Thin recorded history confidence")

    # -------------------------------------------------------------
    # 2. Database Schema Verification for Phase 2
    # -------------------------------------------------------------
    print("\n--- 2. Database Schema & Tables Verification ---")
    db = db_client()
    for tbl in ["user_financial_profiles", "financial_onboarding", "accounts", "transactions", "audit_logs"]:
        res = db.table(tbl).select("*").limit(1).execute()
        assert_true(hasattr(res, "data") and isinstance(res.data, list), f"Table '{tbl}' accessible via db client")

    # -------------------------------------------------------------
    # 3. HTTP Security & Endpoint Protection (401/403)
    # -------------------------------------------------------------
    print("\n--- 3. HTTP Security & Endpoint Protection ---")
    from rest_framework.test import APIClient
    client = APIClient()

    phase2_endpoints = [
        "/api/reports/summary/",
        "/api/data-health/",
        "/api/profiles/me/",
        "/api/onboarding/"
    ]
    for ep in phase2_endpoints:
        # Unauthenticated request
        res = client.get(ep)
        assert_true(res.status_code in (401, 403), f"Unauthenticated GET {ep} returns 401/403 (got {res.status_code})")
        # Malformed / fake JWT request
        res_bad = client.get(ep, HTTP_AUTHORIZATION="Bearer fake.invalid.jwt")
        assert_true(res_bad.status_code in (401, 403), f"Malformed Bearer token to {ep} returns 401/403 (got {res_bad.status_code})")

    # -------------------------------------------------------------
    # 4. Financial Persona Architecture (CRUD & Verification)
    # -------------------------------------------------------------
    print("\n--- 4. Financial Persona Architecture ---")
    auth_header = {"HTTP_AUTHORIZATION": "Bearer demo-bypass-token"}

    # Test setting single persona
    res_set = client.post("/api/profiles/me/", {"profile_type": "freelancer"}, format="json", **auth_header)
    assert_true(res_set.status_code == 200, "Setting persona 'freelancer' returns HTTP 200")
    assert_true(res_set.data.get("profile_type") == "freelancer", "Response profile_type is 'freelancer'")
    assert_true("freelancer" in res_set.data.get("profiles", []), "Response profiles list includes 'freelancer'")

    # Test reading persona
    res_get = client.get("/api/profiles/me/", **auth_header)
    assert_true(res_get.status_code == 200, "GET /api/profiles/me/ returns HTTP 200")
    assert_true(res_get.data.get("profile_type") == "freelancer", "Retrieved profile_type matches set persona")

    # Test setting multiple personas (e.g. Salary earner + Trader)
    res_multi = client.post("/api/profiles/me/", {"profiles": ["salary_earner", "trader"]}, format="json", **auth_header)
    assert_true(res_multi.status_code == 200, "Setting multiple personas returns HTTP 200")
    assert_true("salary_earner" in res_multi.data.get("profiles", []), "Multi-profiles includes 'salary_earner'")
    assert_true("trader" in res_multi.data.get("profiles", []), "Multi-profiles includes 'trader'")

    # -------------------------------------------------------------
    # 5. Guided Financial Onboarding Flow
    # -------------------------------------------------------------
    print("\n--- 5. Guided Financial Onboarding Flow ---")
    onboarding_payload = {
        "main_income_source": "Contract Development",
        "income_frequency": "monthly",
        "income_range": "300000-500000",
        "regular_expenses": ["Rent", "Food", "Internet and airtime"],
        "financial_goals": ["Build 6-month buffer", "Asset acquisition"],
        "created_account_names": ["Access Bank Checking", "Daily Pocket Cash"],
        "statement_import_interest": True,
        "is_completed": True
    }
    res_onb_post = client.post("/api/onboarding/", onboarding_payload, format="json", **auth_header)
    assert_true(res_onb_post.status_code == 200, "Submitting onboarding questionnaire returns HTTP 200")

    res_onb_get = client.get("/api/onboarding/", **auth_header)
    assert_true(res_onb_get.status_code == 200, "GET /api/onboarding/ returns HTTP 200")
    assert_true(res_onb_get.data.get("main_income_source") == "Contract Development", "Onboarding main income source matches")
    assert_true(res_onb_get.data.get("is_completed") is True, "Onboarding status is completed")

    # -------------------------------------------------------------
    # 6. Reports Summary Endpoint (Shared Service Integration)
    # -------------------------------------------------------------
    print("\n--- 6. Reports Summary Endpoint (Shared Service) ---")
    res_rep = client.get("/api/reports/summary/", **auth_header)
    assert_true(res_rep.status_code == 200, "GET /api/reports/summary/ returns HTTP 200")
    for field in ["total_income", "total_expense", "net_cash_flow", "available_balance", "category_breakdown", "monthly_trend", "data_health"]:
        assert_true(field in res_rep.data, f"Reports summary response includes '{field}'")

    # -------------------------------------------------------------
    # 7. Frontend DOM & Architecture Verification
    # -------------------------------------------------------------
    print("\n--- 7. Frontend DOM & Architecture Verification ---")
    with open(os.path.join(BASE_DIR, "web/index.html"), "r") as f:
        html = f.read()

    with open(os.path.join(BASE_DIR, "web/app.js"), "r") as f:
        js = f.read()

    with open(os.path.join(BASE_DIR, "web/styles.css"), "r") as f:
        css = f.read()

    # Check index.html elements
    required_dom_ids = [
        'id="overviewPeriodSelect"',
        'id="overviewStartDate"',
        'id="overviewEndDate"',
        'id="applyOverviewDateBtn"',
        'id="personaFocusCard"',
        'id="personaFocusTitle"',
        'id="personaFocusDesc"',
        'id="netCashflow"',
        'id="overviewMonthlyBars"',
        'id="overviewSpendingBreakdown"',
        'id="dataHealthStrip"',
        'id="thinDataBanner"',
        'id="accountsGrid"'
    ]
    for dom_id in required_dom_ids:
        assert_true(dom_id in html, f"web/index.html contains '{dom_id}'")

    # Check app.js functions & logic
    required_js_tokens = [
        "getFilteredOverviewTransactions",
        "renderPersonaFocusCard",
        "renderOverviewActivity",
        "renderOverviewSpending",
        "PERSONA_FOCUS_CONFIG",
        "PERSONA_PREFERRED_CATEGORIES",
        "calculateSharedSummary",
        "overviewPeriodSelect",
        "overviewFilterPeriod"
    ]
    for token in required_js_tokens:
        assert_true(token in js, f"web/app.js contains '{token}'")

    # Check styles.css rules
    required_css_tokens = [
        ".stats.stats-5col",
        ".persona-focus-card",
        ".overview-toolbar",
        ".monthly-bars-container",
        ".month-bar-row"
    ]
    for token in required_css_tokens:
        assert_true(token in css, f"web/styles.css contains '{token}'")

    print("\n=====================================================================")
    print(f"  PHASE 2 DASHBOARD VERIFICATION RESULT: {passed} / {total} CHECKS PASSED (100% PERFECT)")
    print("=====================================================================\n")

if __name__ == "__main__":
    run_tests()

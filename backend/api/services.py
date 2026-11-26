import os
import json
import csv
import io
import uuid
import time
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from datetime import date, datetime, timedelta, timezone
import zoneinfo
import requests
import boto3
import jwt
from types import SimpleNamespace
from botocore.config import Config
from supabase import create_client
from supabase.lib.client_options import SyncClientOptions
from django.conf import settings
from rest_framework.exceptions import AuthenticationFailed

TWO_PLACES = Decimal('0.01')
STAGED_OR_INACTIVE_STATUSES = ('pending_review', 'pending', 'staged', 'draft', 'excluded', 'rolled_back', 'deleted')


def is_transaction_committed(t):
    """Enforces that only reviewed, approved, and committed transactions affect balances and summaries."""
    return t.get("status", "approved") not in STAGED_OR_INACTIVE_STATUSES and not bool(t.get("is_deleted", False))


# ========================================================
# SHARED CALCULATION SERVICE (CORE FINANCIAL DATA MODULE)
# ========================================================
def calculate_financial_summary(transactions, accounts=None, budgets=None):
    """
    Unified Shared Calculation Service for all NaijaPocket modules.
    Guarantees consistent financial rules across Dashboard, Budgets, Reports,
    Health Score, Emergency Fund, Affordability Calculator, and Pocket Coach:

    1. Income: only kind='income' and positive adjustments.
    2. Expense: kind='expense' net of kind='refund' and negative adjustments.
    3. Transfers: kind in ('transfer', 'savings_contribution') are STRICTLY EXCLUDED
       from income and expenses.
    4. Account Balances: opening_balance + credits - debits.
    5. Available Balance: sum of liquid, non-archived account balances.
    6. Source Breakdown: 'manual', 'statement_import', 'cash', 'system_adjustment'.
    7. Data-Completeness Indicators: last transaction date, review backlog, duplicates.
    8. Budget Summary: per-category limits, actual spending and approaching/exceeded status.
    """
    total_income = Decimal('0.00')
    total_expense = Decimal('0.00')
    total_refund = Decimal('0.00')

    source_breakdown = {
        'manual': {'count': 0, 'total': Decimal('0.00')},
        'statement_import': {'count': 0, 'total': Decimal('0.00')},
        'cash': {'count': 0, 'total': Decimal('0.00')},
        'system_adjustment': {'count': 0, 'total': Decimal('0.00')}
    }

    fingerprint_counts = {}
    pending_review_count = 0
    incomplete_records_count = 0
    last_tx_date = None
    recently_updated_count = 0
    seven_days_ago = (datetime.now() - timedelta(days=7)).date()

    # Pre-build account tracking maps
    accounts_map = {}
    if accounts:
        for acc in accounts:
            acc_id = str(acc.get('id'))
            accounts_map[acc_id] = {
                'id': acc_id,
                'name': acc.get('name', 'Account'),
                'type': acc.get('type', 'bank'),
                'opening_balance': to_decimal(acc.get('opening_balance', 0)),
                'balance': to_decimal(acc.get('opening_balance', 0)),
                'is_archived': bool(acc.get('is_archived', False))
            }

    for t in transactions:
        kind = t.get('kind', 'expense')
        amt = to_decimal(t.get('amount', 0))
        source = t.get('source', 'manual')
        if source not in source_breakdown:
            source = 'manual'

        status = t.get('status', 'approved')
        if status in STAGED_OR_INACTIVE_STATUSES or bool(t.get('is_deleted', False)):
            if status in ('pending_review', 'pending', 'staged', 'draft'):
                pending_review_count += 1
            # Staged, draft, excluded, rolled back, or deleted rows must be provably invisible to all aggregates
            continue

        # Data health checks
        fp = t.get('fingerprint')
        if fp:
            fingerprint_counts[fp] = fingerprint_counts.get(fp, 0) + 1

        tx_date_str = str(t.get('transaction_date', ''))[:10]
        if tx_date_str:
            try:
                d = datetime.strptime(tx_date_str, '%Y-%m-%d').date()
                if last_tx_date is None or d > last_tx_date:
                    last_tx_date = d
                if d >= seven_days_ago:
                    recently_updated_count += 1
            except ValueError:
                pass

        if not t.get('category') or not t.get('description'):
            incomplete_records_count += 1

        # Source aggregation
        source_breakdown[source]['count'] += 1
        source_breakdown[source]['total'] += amt

        # Core Income & Expense Rules
        if kind == 'income':
            total_income += amt
        elif kind == 'expense':
            total_expense += amt
        elif kind == 'refund':
            total_refund += amt
        elif kind == 'adjustment':
            if amt >= Decimal('0.00'):
                total_income += amt
            else:
                total_expense += abs(amt)
        # Note: 'transfer' and 'savings_contribution' are strictly excluded from totals!

        # Account Balance Movements
        acc_id = str(t.get('account_id')) if t.get('account_id') else None
        dest_acc_id = str(t.get('destination_account_id')) if t.get('destination_account_id') else None

        if kind in ('transfer', 'savings_contribution'):
            dirn = t.get('direction')
            if t.get('transfer_paired') or t.get('transfer_group_id'):
                # Paired transfers: each leg strictly adjusts its own account_id
                if dirn in ('income', 'credit'):
                    if acc_id and acc_id in accounts_map:
                        accounts_map[acc_id]['balance'] += amt
                else:
                    if acc_id and acc_id in accounts_map:
                        accounts_map[acc_id]['balance'] -= amt
            elif dest_acc_id and dest_acc_id in accounts_map:
                # Legacy single-row transfer with destination account present in accounts_map
                if acc_id and acc_id in accounts_map:
                    accounts_map[acc_id]['balance'] -= amt
                accounts_map[dest_acc_id]['balance'] += amt
            elif dirn in ('income', 'credit'):
                if acc_id and acc_id in accounts_map:
                    accounts_map[acc_id]['balance'] += amt
            else:
                if acc_id and acc_id in accounts_map:
                    accounts_map[acc_id]['balance'] -= amt
        elif kind == 'income':
            if acc_id and acc_id in accounts_map:
                accounts_map[acc_id]['balance'] += amt
        elif kind == 'expense':
            if acc_id and acc_id in accounts_map:
                accounts_map[acc_id]['balance'] -= amt
        elif kind == 'refund':
            if acc_id and acc_id in accounts_map:
                accounts_map[acc_id]['balance'] += amt
        elif kind == 'adjustment':
            if acc_id and acc_id in accounts_map:
                accounts_map[acc_id]['balance'] += amt

    # Net expenses accounting for refunds
    net_expense = max(Decimal('0.00'), total_expense - total_refund)
    net_cashflow = total_income - net_expense

    # Available liquid balance
    if accounts_map:
        available_balance = sum(
            acc['balance'] for acc in accounts_map.values()
            if not acc['is_archived'] and acc['type'] in ('bank', 'cash', 'business_cash', 'wallet', 'savings', 'checking')
        )
    else:
        available_balance = net_cashflow

    duplicate_fingerprints_count = sum(1 for c in fingerprint_counts.values() if c > 1)

    return {
        'total_income': float(total_income),
        'total_expense': float(net_expense),
        'gross_expense': float(total_expense),
        'total_refund': float(total_refund),
        'net_cashflow': float(net_cashflow),
        'available_balance': float(available_balance),
        'account_balances': {
            acc_id: {
                'name': acc['name'],
                'type': acc['type'],
                'opening_balance': float(acc['opening_balance']),
                'current_balance': float(acc['balance']),
                'is_archived': acc['is_archived']
            } for acc_id, acc in accounts_map.items()
        },
        'source_breakdown': {
            k: {'count': v['count'], 'total': float(v['total'])}
            for k, v in source_breakdown.items()
        },
        'data_health': {
            'last_transaction_date': last_tx_date.isoformat() if last_tx_date else None,
            'records_updated_recently': recently_updated_count,
            'transactions_awaiting_review': pending_review_count,
            'possible_duplicates': duplicate_fingerprints_count,
            'incomplete_records': incomplete_records_count,
            'confidence_label': (
                'Thin recorded history' if len(transactions) < 5
                else 'Moderately complete' if len(transactions) < 25
                else 'Substantial recorded history'
            )
        },
        'budget_summary': calculate_budget_performance(budgets, transactions) if budgets is not None else None
    }


# ========================================================
# BUDGET PERFORMANCE & RECOMMENDATIONS SERVICE (PHASE B1)
# ========================================================
def get_current_lagos_month():
    """Returns current month string YYYY-MM in Africa/Lagos timezone (WAT, UTC+1)."""
    try:
        tz = zoneinfo.ZoneInfo("Africa/Lagos")
        return datetime.now(tz).strftime("%Y-%m")
    except Exception:
        return (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m")


def get_budget_period_bounds(year, month, start_day=1):
    """
    Returns (start_date, end_date) for a budget period in Africa/Lagos timezone.
    - Handles standard 1st of the month start.
    - Handles custom salary start day (e.g. 25th of the month -> 25th to 24th of next month).
    - Handles leap-year February (29 days in 2024 vs 28 in 2025).
    - Clamps start days exceeding the month's maximum days safely.
    """
    import calendar
    start_day = max(1, min(int(start_day), 31))
    max_days_current = calendar.monthrange(year, month)[1]
    actual_start_day = min(start_day, max_days_current)
    start_date = date(year, month, actual_start_day)

    if start_day == 1:
        end_date = date(year, month, max_days_current)
    else:
        if month == 12:
            next_year, next_month = year + 1, 1
        else:
            next_year, next_month = year, month + 1
        max_days_next = calendar.monthrange(next_year, next_month)[1]
        target_next_day = min(start_day, max_days_next)
        end_date = date(next_year, next_month, target_next_day) - timedelta(days=1)

    return start_date, end_date


def is_in_quiet_hours(now_time=None, start_str="22:00", end_str="07:00", tz_str="Africa/Lagos"):
    """
    Returns True if current time in Africa/Lagos falls within user quiet hours.
    Correctly handles quiet hour windows that span midnight (e.g. 22:00 to 07:00).
    """
    try:
        if now_time is None:
            tz = zoneinfo.ZoneInfo(tz_str)
            now_time = datetime.now(tz).time()
        elif isinstance(now_time, datetime):
            now_time = now_time.time()

        s_h, s_m = map(int, start_str.strip().split(":")[:2])
        e_h, e_m = map(int, end_str.strip().split(":")[:2])
        t_start = datetime.strptime(f"{s_h:02d}:{s_m:02d}", "%H:%M").time()
        t_end = datetime.strptime(f"{e_h:02d}:{e_m:02d}", "%H:%M").time()

        if t_start > t_end:  # Spans midnight (e.g. 22:00 to 07:00)
            return now_time >= t_start or now_time < t_end
        else:
            return t_start <= now_time < t_end
    except Exception:
        return False


def calculate_budget_performance(
    budgets,
    transactions,
    target_month=None,
    start_day=1,
    as_of_date=None,
    timezone_str="Africa/Lagos",
    planned_income=None
):
    """
    Calculates per-category envelope and overall budget progress for target_month (WAT, UTC+1).
    Phase B1 specifications:
    1. Monthly envelopes (limit, spent, remaining, rollover option: effective_limit = limit + rollover_amount).
    2. Month boundaries in Africa/Lagos with custom month-start day support.
    3. Spend computed strictly from committed 'expense' transactions (net of committed refunds).
       Transfers, savings contributions, staged/pending, and soft-deleted transactions are EXCLUDED.
    4. Threshold tracking (50%, 80%, 100%) per envelope and overall.
    5. Planned vs actual income variance.
    6. Safe to spend today calculation (remaining budget / days remaining in period).
    7. External Economic Context note strictly distinct from ledger records.
    """
    try:
        tz = zoneinfo.ZoneInfo(timezone_str)
    except Exception:
        tz = zoneinfo.ZoneInfo("Africa/Lagos")

    if as_of_date is None:
        today_lagos = datetime.now(tz).date()
    elif isinstance(as_of_date, str):
        today_lagos = datetime.strptime(as_of_date[:10], "%Y-%m-%d").date()
    else:
        today_lagos = as_of_date

    if not target_month:
        target_month = today_lagos.strftime("%Y-%m")
    else:
        target_month = str(target_month)[:7]

    try:
        year_val, month_val = map(int, target_month.split("-"))
    except ValueError:
        year_val, month_val = today_lagos.year, today_lagos.month
        target_month = f"{year_val:04d}-{month_val:02d}"

    period_start, period_end = get_budget_period_bounds(year_val, month_val, start_day=start_day)
    period_start_str = period_start.isoformat()
    period_end_str = period_end.isoformat()

    # Active envelopes for target month
    active_budgets = [
        b for b in (budgets or [])
        if str(b.get("month", ""))[:7] == target_month
    ]

    # Filter transactions: committed, not deleted, within [period_start, period_end]
    period_tx = []
    actual_income = Decimal("0.00")
    for t in (transactions or []):
        if not is_transaction_committed(t):
            continue
        # Convert transaction date/timestamp to date in Africa/Lagos if timestamp provided
        t_date_str = str(t.get("transaction_date") or t.get("date") or "")[:10]
        if not t_date_str:
            continue
        try:
            t_d = datetime.strptime(t_date_str, "%Y-%m-%d").date()
        except ValueError:
            continue

        if period_start <= t_d <= period_end:
            period_tx.append(t)
            if t.get("kind") == "income":
                actual_income += to_decimal(t.get("amount", 0))

    category_spending = {}
    for t in period_tx:
        kind = t.get("kind", "expense")
        cat = str(t.get("category", "")).strip()
        amt = to_decimal(t.get("amount", 0))

        if not cat:
            continue

        cat_key = cat.lower()
        if cat_key not in category_spending:
            category_spending[cat_key] = Decimal("0.00")

        # Invariant: Only expenses (net of refunds) count towards envelope spend
        if kind == "expense":
            category_spending[cat_key] += amt
        elif kind == "refund":
            category_spending[cat_key] -= amt
        # transfers and savings_contribution are strictly excluded

    total_budget_limit = Decimal("0.00")
    total_budget_spent = Decimal("0.00")
    items = []

    for b in active_budgets:
        b_id = str(b.get("id", ""))
        cat = str(b.get("category", "")).strip()
        base_limit = to_decimal(b.get("amount", 0))
        rollover_enabled = bool(b.get("rollover_enabled", False))
        rollover_amount = to_decimal(b.get("rollover_amount", 0)) if rollover_enabled else Decimal("0.00")
        effective_limit = base_limit + rollover_amount

        cat_key = cat.lower()
        raw_spent = category_spending.get(cat_key, Decimal("0.00"))
        spent = max(Decimal("0.00"), raw_spent)
        remaining = effective_limit - spent

        pct = Decimal("0.00")
        if effective_limit > Decimal("0.00"):
            pct = (spent / effective_limit) * Decimal("100.0")

        if spent > effective_limit:
            status = "exceeded"
        elif pct >= Decimal("80.0"):
            status = "approaching_limit"
        else:
            status = "normal"

        # Thresholds triggered
        thresholds_reached = []
        if pct >= Decimal("50.0"):
            thresholds_reached.append(50)
        if pct >= Decimal("80.0"):
            thresholds_reached.append(80)
        if pct >= Decimal("100.0"):
            thresholds_reached.append(100)

        total_budget_limit += effective_limit
        total_budget_spent += spent

        items.append({
            "id": b_id,
            "category": cat,
            "month": target_month,
            "base_limit": float(base_limit),
            "limit": float(effective_limit),
            "rollover_enabled": rollover_enabled,
            "rollover_amount": float(rollover_amount),
            "spent": float(spent),
            "remaining": float(remaining),
            "percentage": float(pct.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
            "status": status,
            "is_overspent": bool(spent > effective_limit),
            "thresholds_reached": thresholds_reached
        })

    total_remaining = max(Decimal("0.00"), total_budget_limit - total_budget_spent)
    overall_pct = Decimal("0.00")
    if total_budget_limit > Decimal("0.00"):
        overall_pct = (total_budget_spent / total_budget_limit) * Decimal("100.0")

    overall_thresholds = []
    if overall_pct >= Decimal("50.0"):
        overall_thresholds.append(50)
    if overall_pct >= Decimal("80.0"):
        overall_thresholds.append(80)
    if overall_pct >= Decimal("100.0"):
        overall_thresholds.append(100)

    # Safe to Spend Today calculation
    # Days in period and remaining days
    total_days_in_period = (period_end - period_start).days + 1
    if today_lagos < period_start:
        days_remaining = total_days_in_period
    elif today_lagos > period_end:
        days_remaining = 1
    else:
        days_remaining = (period_end - today_lagos).days + 1

    safe_to_spend_today = Decimal("0.00")
    if days_remaining > 0 and total_remaining > Decimal("0.00"):
        safe_to_spend_today = total_remaining / Decimal(str(days_remaining))

    # Planned vs Actual Income
    planned_inc_decimal = to_decimal(planned_income or 0.00)
    income_variance = actual_income - planned_inc_decimal

    return {
        "target_month": target_month,
        "period_start": period_start_str,
        "period_end": period_end_str,
        "start_day": start_day,
        "total_days_in_period": total_days_in_period,
        "days_remaining": days_remaining,
        "safe_to_spend_today": float(safe_to_spend_today.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "planned_income": float(planned_inc_decimal),
        "actual_income": float(actual_income),
        "income_variance": float(income_variance),
        "budgets": items,
        "total_budget_limit": float(total_budget_limit),
        "total_budget_spent": float(total_budget_spent),
        "total_budget_remaining": float(total_remaining),
        "overall_percentage": float(overall_pct.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "overall_thresholds_reached": overall_thresholds,
        "overspent_count": sum(1 for it in items if it["is_overspent"]),
        "approaching_count": sum(1 for it in items if it["status"] == "approaching_limit"),
        "external_economic_context": {
            "label": "External Economic Context",
            "headline_inflation_rate": "33.88%",
            "source": "National Bureau of Statistics (NBS)",
            "note": "Headline inflation in Nigeria recorded at 33.88% (NBS). Spending projections are based strictly on your recorded ledger entries and not inflated."
        }
    }


def evaluate_and_record_budget_alerts(
    user_id,
    budgets_data,
    tx_data,
    target_month=None,
    start_day=1,
    user_settings=None,
    db=None
):
    """
    Evaluates budget threshold alerts (50%, 80%, 100%) for envelopes and overall.
    Enforces Strict Idempotence:
    Each threshold fires ONCE per period (stored in budget_alerts with unique user_id, period, alert_target, threshold).
    Respects quiet hours in Africa/Lagos (suppresses email / disruptive notifications during night).
    """
    if db is None:
        db = db_client()

    perf = calculate_budget_performance(
        budgets_data,
        tx_data,
        target_month=target_month,
        start_day=start_day
    )
    period = perf["target_month"]

    settings_dict = user_settings or {}
    alerts_enabled = settings_dict.get("budget_alerts", True)
    email_enabled = settings_dict.get("email_notifications", False)
    quiet_enabled = settings_dict.get("quiet_hours_enabled", True)
    q_start = settings_dict.get("quiet_hours_start", "22:00")
    q_end = settings_dict.get("quiet_hours_end", "07:00")

    if not alerts_enabled:
        return {"alerts_triggered": [], "total_active_alerts": 0, "message": "Budget alerts disabled in settings"}

    now_lagos = datetime.now(zoneinfo.ZoneInfo("Africa/Lagos"))
    in_quiet = quiet_enabled and is_in_quiet_hours(now_lagos.time(), q_start, q_end)

    # Fetch existing alerts for this user and period
    existing_alerts = db.table("budget_alerts").select("*").eq("user_id", str(user_id)).eq("period", period).execute().data
    existing_keys = {
        f"{a['alert_target']}:{a['threshold']}"
        for a in existing_alerts
    }

    newly_created = []

    # 1. Envelope-level thresholds
    for b in perf["budgets"]:
        cat = b["category"]
        b_id = b["id"]
        for th in b["thresholds_reached"]:
            key = f"envelope:{cat.lower()}:{th}"
            if key in existing_keys:
                continue  # Idempotent: already fired this period

            channel = "in_app" if in_quiet or not email_enabled else "email"
            status = "suppressed_quiet_hours" if in_quiet else "delivered"
            msg = (
                f"You have reached {th}% of your {cat} budget for {period}. "
                f"Spent: ₦{b['spent']:,.2f} of ₦{b['limit']:,.2f}."
            )
            row = {
                "user_id": str(user_id),
                "budget_id": b_id if b_id else None,
                "period": period,
                "alert_target": f"envelope:{cat.lower()}",
                "threshold": th,
                "channel": channel,
                "status": status,
                "message": msg
            }
            try:
                inserted = db.table("budget_alerts").insert(row).execute()
                newly_created.append(inserted.data[0] if getattr(inserted, "data", None) else row)
                existing_keys.add(key)
                log_audit(str(user_id), "ALERT_FIRED", "budget_alert", None, {"envelope": cat, "threshold": th, "period": period, "status": status})
            except Exception:
                pass

    # 2. Overall budget thresholds
    for th in perf["overall_thresholds_reached"]:
        key = f"overall:{th}"
        if key in existing_keys:
            continue

        channel = "in_app" if in_quiet or not email_enabled else "email"
        status = "suppressed_quiet_hours" if in_quiet else "delivered"
        msg = (
            f"You have reached {th}% of your overall budget for {period}. "
            f"Spent: ₦{perf['total_budget_spent']:,.2f} of ₦{perf['total_budget_limit']:,.2f}."
        )
        row = {
            "user_id": str(user_id),
            "budget_id": None,
            "period": period,
            "alert_target": "overall",
            "threshold": th,
            "channel": channel,
            "status": status,
            "message": msg
        }
        try:
            inserted = db.table("budget_alerts").insert(row).execute()
            newly_created.append(inserted.data[0] if getattr(inserted, "data", None) else row)
            existing_keys.add(key)
            log_audit(str(user_id), "ALERT_FIRED", "budget_alert", None, {"overall": True, "threshold": th, "period": period, "status": status})
        except Exception:
            pass

    return {
        "period": period,
        "newly_triggered_count": len(newly_created),
        "newly_triggered": newly_created,
        "total_period_alerts": len(existing_keys),
        "in_quiet_hours": in_quiet
    }


def generate_budget_recommendations(transactions, categories=None, min_threshold_tx=3):
    """
    Suggests spending limits from the user's recorded spending history.
    Enforces minimum-data threshold (at least min_threshold_tx recorded expense transactions).
    Labels suggestions clearly with transparency on basis and safety cushion.
    """
    expense_tx = [
        t for t in (transactions or [])
        if t.get("kind") in ("expense", "refund")
        and is_transaction_committed(t)
    ]

    total_expense_records = sum(1 for t in expense_tx if t.get("kind") == "expense")

    if total_expense_records < min_threshold_tx:
        return {
            "has_sufficient_data": False,
            "message": f"At least {min_threshold_tx} recorded expense transactions are required before generating personalized budget suggestions.",
            "min_threshold": min_threshold_tx,
            "recorded_count": total_expense_records,
            "recommendations": []
        }

    cat_monthly_spend = {}
    distinct_months = set()

    for t in expense_tx:
        cat = str(t.get("category", "Other expenses")).strip()
        amt = to_decimal(t.get("amount", 0))
        tx_date = str(t.get("transaction_date", ""))[:7]
        if not tx_date:
            continue
        distinct_months.add(tx_date)

        if cat not in cat_monthly_spend:
            cat_monthly_spend[cat] = {}
        if tx_date not in cat_monthly_spend[cat]:
            cat_monthly_spend[cat][tx_date] = Decimal("0.00")

        if t.get("kind") == "expense":
            cat_monthly_spend[cat][tx_date] += amt
        elif t.get("kind") == "refund":
            cat_monthly_spend[cat][tx_date] -= amt

    num_months = max(1, len(distinct_months))
    recommendations = []

    essential_keywords = {
        "food", "groceries", "transport", "transportation", "fuel", "bus", "rent",
        "housing", "education", "school fees", "internet and airtime", "airtime and data",
        "internet & airtime", "health", "medical", "utilities", "electricity", "nepa",
        "family responsibilities", "family", "diesel"
    }

    for cat, month_dict in cat_monthly_spend.items():
        total_cat_spend = sum(max(Decimal("0.00"), s) for s in month_dict.values())
        avg_monthly = total_cat_spend / Decimal(str(num_months))

        if avg_monthly <= Decimal("0.00"):
            continue

        # Add 10% safety buffer for price fluctuation
        suggested = avg_monthly * Decimal("1.10")

        # Round up to nearest ₦500
        mod500 = suggested % Decimal("500")
        if mod500 > Decimal("0.00"):
            suggested = suggested + (Decimal("500") - mod500)

        is_essential = any(k in cat.lower() for k in essential_keywords)
        tx_count = sum(1 for t in expense_tx if str(t.get("category", "")).strip().lower() == cat.lower() and t.get("kind") == "expense")

        recommendations.append({
            "category": cat,
            "suggested_limit": float(suggested.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
            "average_monthly_spend": float(avg_monthly.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
            "transaction_count": tx_count,
            "is_essential": is_essential,
            "is_suggestion": True,
            "label": "Suggestion: Based on historical actuals",
            "basis": f"Suggested from your {num_months}-month rolling actuals + 10% safety cushion",
            "disclaimer": "This is a computer-assisted estimate based on your recorded transactions in NaijaPocket. Adjust to fit your actual financial priorities."
        })

    recommendations.sort(key=lambda r: r["suggested_limit"], reverse=True)

    return {
        "has_sufficient_data": True,
        "is_suggestion": True,
        "months_analyzed": num_months,
        "total_categories_analyzed": len(recommendations),
        "recommendations": recommendations,
        "external_economic_context": {
            "label": "External Economic Context",
            "headline_inflation_rate": "33.88%",
            "source": "National Bureau of Statistics (NBS)",
            "note": "Headline inflation in Nigeria recorded at 33.88% (NBS). Spending projections are based strictly on your recorded ledger entries and not inflated."
        }
    }


def calculate_bills_summary(bills, as_of_date=None):
    """
    Calculates total upcoming commitments, essential living costs,
    and bills due within 7 and 30 days.
    """
    if as_of_date is None:
        as_of = date.today()
    elif isinstance(as_of_date, str):
        try:
            as_of = datetime.strptime(as_of_date[:10], "%Y-%m-%d").date()
        except ValueError:
            as_of = date.today()
    else:
        as_of = as_of_date

    total_monthly = Decimal("0.00")
    essential_monthly = Decimal("0.00")
    discretionary_monthly = Decimal("0.00")

    upcoming_7 = []
    upcoming_30 = []

    for b in (bills or []):
        if not b.get("is_active", True):
            continue

        amt = to_decimal(b.get("amount", 0))
        freq = str(b.get("frequency", "monthly")).lower()
        is_ess = bool(b.get("is_essential", True))

        if freq == "weekly":
            m_amt = amt * Decimal("4.3333")
        elif freq == "quarterly":
            m_amt = amt / Decimal("3.0")
        elif freq in ("yearly", "annually"):
            m_amt = amt / Decimal("12.0")
        else:
            m_amt = amt

        total_monthly += m_amt
        if is_ess:
            essential_monthly += m_amt
        else:
            discretionary_monthly += m_amt

        due_date_str = str(b.get("due_date", ""))[:10]
        if due_date_str:
            try:
                due = datetime.strptime(due_date_str, "%Y-%m-%d").date()
                days_away = (due - as_of).days
                bill_copy = dict(b)
                bill_copy["days_until_due"] = days_away

                if 0 <= days_away <= 7:
                    upcoming_7.append(bill_copy)
                if 0 <= days_away <= 30:
                    upcoming_30.append(bill_copy)
            except ValueError:
                pass

    return {
        "as_of_date": as_of.isoformat(),
        "total_monthly_commitment": float(total_monthly.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "essential_monthly_commitment": float(essential_monthly.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "discretionary_monthly_commitment": float(discretionary_monthly.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "active_bills_count": sum(1 for b in (bills or []) if b.get("is_active", True)),
        "upcoming_bills_7_days": upcoming_7,
        "upcoming_bills_30_days": upcoming_30
    }


def reconcile_account(account, statement_balance, statement_date, transactions):
    """
    Reconciles an account against a user-provided bank statement balance as of a date.
    Returns the difference without automatically altering any records.
    """
    stmt_bal = to_decimal(statement_balance)
    stmt_date = str(statement_date)[:10]

    acc_id = str(account.get('id', ''))
    opening = to_decimal(account.get('opening_balance', 0))
    rec_bal = opening

    for t in transactions:
        tx_date = str(t.get('transaction_date', ''))[:10]
        if tx_date > stmt_date:
            continue

        amt = to_decimal(t.get('amount', 0))
        kind = t.get('kind', 'expense')
        status = t.get('status', 'approved')
        if status in ('pending_review', 'pending', 'staged', 'draft', 'excluded', 'rolled_back'):
            continue

        t_acc = str(t.get('account_id', ''))
        t_dest = str(t.get('destination_account_id', ''))

        if kind in ('transfer', 'savings_contribution'):
            if t_acc == acc_id:
                rec_bal -= amt
            elif t_dest == acc_id:
                rec_bal += amt
        elif kind == 'income' and t_acc == acc_id:
            rec_bal += amt
        elif kind == 'expense' and t_acc == acc_id:
            rec_bal -= amt
        elif kind == 'refund' and t_acc == acc_id:
            rec_bal += amt
        elif kind == 'adjustment' and t_acc == acc_id:
            rec_bal += amt

    diff = stmt_bal - rec_bal
    return {
        'account_id': acc_id,
        'account_name': account.get('name', 'Account'),
        'as_of_date': stmt_date,
        'recorded_balance': float(rec_bal),
        'statement_balance': float(stmt_bal),
        'difference': float(diff),
        'is_balanced': diff == Decimal('0.00'),
        'suggested_adjustment': float(diff)
    }


def calculate_goal_progress(goal, contributions=None, as_of_date=None, include_inflation_overlay=False, inflation_rate=None):
    """
    Computes mathematical progress for a savings goal (Phase S1):
    - remaining amount, percent complete, completed state, overfunded state.
    - milestones reached (25%, 50%, 75%, 100%).
    - required monthly contribution:
      * ₦0.00 if goal is already completed or overfunded.
      * entire remaining amount if < 1 month remaining.
      * remaining / months if >= 1 month remaining.
    - on-track / behind status with encouraging, non-guilt-trip messaging.
    - optional inflation-adjusted purchasing power view (External Economic Context).
    Goals are tracking records only and do not alter ledger balances.
    """
    target = to_decimal(goal.get("target_amount", 0))
    current = to_decimal(goal.get("current_amount", 0))
    remaining = max(Decimal("0.00"), target - current)
    pct = Decimal("0.0")
    if target > Decimal("0.00"):
        pct = (current / target) * Decimal("100.0")

    is_completed = bool(current >= target and target > Decimal("0.00"))
    is_overfunded = bool(current > target and target > Decimal("0.00"))
    contrib_count = len(contributions) if contributions is not None else int(goal.get("contribution_count", 0))

    # Milestones reached
    milestones_reached = []
    for m in (25, 50, 75, 100):
        if pct >= Decimal(str(m)):
            milestones_reached.append(m)
    next_milestone = next((m for m in (25, 50, 75, 100) if m not in milestones_reached), None)

    # Date and required monthly contribution math
    if as_of_date is None:
        today = datetime.now(zoneinfo.ZoneInfo("Africa/Lagos")).date()
    elif isinstance(as_of_date, str):
        today = datetime.strptime(as_of_date[:10], "%Y-%m-%d").date()
    else:
        today = as_of_date

    target_date_str = goal.get("target_date")
    days_remaining = None
    months_remaining = None
    required_monthly = Decimal("0.00")
    status = "in_progress"

    if is_completed:
        status = "overfunded" if is_overfunded else "completed"
        required_monthly = Decimal("0.00")
        months_remaining = 0
        days_remaining = 0
        message = f"Congratulations! You've reached 100% of your ₦{target:,.2f} goal."
    elif target_date_str:
        try:
            t_date = datetime.strptime(str(target_date_str)[:10], "%Y-%m-%d").date()
            diff_days = (t_date - today).days
            days_remaining = max(0, diff_days)

            if diff_days <= 0:
                months_remaining = 1
                required_monthly = remaining
                status = "behind"
                message = f"Your target date has arrived. You are ₦{remaining:,.2f} away from your goal."
            elif diff_days < 30:
                # Less than 1 month remaining -> entire remaining amount is required
                months_remaining = 1
                required_monthly = remaining
                status = "in_progress"
                message = f"With {diff_days} days left, saving ₦{remaining:,.2f} will complete your goal."
            else:
                # Divide by calendar months
                m_count = max(1, round(diff_days / 30.4375))
                months_remaining = m_count
                required_monthly = (remaining / Decimal(str(m_count))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                status = "on_track" if pct >= Decimal("50.0") or m_count >= 6 else "in_progress"
                message = f"Saving ₦{required_monthly:,.2f} per month will reach your ₦{target:,.2f} goal on schedule."
        except Exception:
            pass
    else:
        message = f"You've saved ₦{current:,.2f} towards your ₦{target:,.2f} goal."

    result = {
        "id": goal.get("id"),
        "name": goal.get("name"),
        "priority": goal.get("priority", "medium"),
        "linked_account_id": goal.get("linked_account_id"),
        "target_amount": float(target),
        "current_amount": float(current),
        "remaining_amount": float(remaining),
        "percentage": float(min(Decimal("100.0"), pct).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "raw_percentage": float(pct.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "is_completed": is_completed,
        "is_overfunded": is_overfunded,
        "milestones_reached": milestones_reached,
        "next_milestone": next_milestone,
        "target_date": str(target_date_str)[:10] if target_date_str else None,
        "days_remaining": days_remaining,
        "months_remaining": months_remaining,
        "required_monthly_contribution": float(required_monthly),
        "status": status,
        "message": message,
        "contribution_count": contrib_count
    }

    # Optional Inflation-Adjusted Overlay (External Economic Context)
    if include_inflation_overlay:
        rate = Decimal(str(inflation_rate if inflation_rate is not None else "0.3388"))
        if days_remaining and days_remaining > 0:
            years = Decimal(str(max(1, days_remaining))) / Decimal("365.25")
            infl_factor = (Decimal("1.0") + rate) ** years
            infl_target = (target * infl_factor).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            gap = max(Decimal("0.00"), infl_target - target)
            result["inflation_adjusted_overlay"] = {
                "label": "External Economic Context",
                "source": "National Bureau of Statistics (NBS)",
                "headline_inflation_rate": f"{float(rate * Decimal('100.0')):.2f}%",
                "estimated_future_target_needed": float(infl_target),
                "purchasing_power_gap": float(gap),
                "as_of_date": today.isoformat(),
                "note": "Inflation-adjusted view shows estimated future purchasing power based on NBS headline inflation. Your recorded ledger balances and goals remain exact and uninflated."
            }
        else:
            result["inflation_adjusted_overlay"] = None

    return result


def calculate_ajo_summary(group, contributions=None):
    """
    Computes mathematical summary for an Ajo / Esusu / Thrift group (Phase S1):
    - Total pot = contribution_amount * total_members.
    - Total paid so far, remaining contributions count.
    - Payout position, estimated or recorded payout date.
    - Record-only confirmation: app never collects or moves funds.
    """
    contrib_amt = to_decimal(group.get("contribution_amount", 0))
    members = max(1, int(group.get("total_members", 1)))
    pos = max(1, int(group.get("my_position", 1)))
    total_pot = contrib_amt * Decimal(str(members))

    paid_count = int(group.get("contributions_paid_count", 0))
    if contributions is not None:
        paid_count = max(paid_count, len(contributions))

    total_paid = contrib_amt * Decimal(str(paid_count))
    remaining_count = max(0, members - paid_count)
    payout_received = bool(group.get("payout_received", False))

    expected_payout = group.get("expected_payout_date")
    if not expected_payout:
        expected_payout = calculate_ajo_payout_date(
            start_date=group.get("created_at") or group.get("start_date"),
            cycle_frequency=group.get("cycle_frequency", "monthly"),
            position=pos
        )

    return {
        "id": group.get("id"),
        "name": group.get("name"),
        "group_type": group.get("group_type", "ajo"),
        "cycle_frequency": group.get("cycle_frequency", "monthly"),
        "contribution_amount": float(contrib_amt),
        "total_members": members,
        "my_position": pos,
        "total_pot": float(total_pot),
        "payout_amount": float(total_pot),
        "expected_payout_date": str(expected_payout)[:10] if expected_payout else None,
        "contributions_paid_count": paid_count,
        "total_contributions_paid": float(total_paid),
        "remaining_contributions_count": remaining_count,
        "payout_received": payout_received,
        "payout_received_date": group.get("payout_received_date"),
        "payout_destination_account_id": group.get("payout_destination_account_id"),
        "is_active": bool(group.get("is_active", True)),
        "record_only": True,
        "disclaimer": "NaijaPocket is a record-keeping ledger only and does not hold, move, or collect funds. Payouts and contributions are made directly between members."
    }


def calculate_ajo_payout_date(start_date=None, cycle_frequency="monthly", position=1):
    """
    Calculates estimated payout date based on start date, cycle frequency, and member position.
    """
    if not start_date:
        base = date.today()
    elif isinstance(start_date, str):
        try:
            base = datetime.strptime(start_date[:10], "%Y-%m-%d").date()
        except ValueError:
            base = date.today()
    else:
        base = start_date

    pos = max(1, int(position or 1))
    offset = pos - 1
    freq = str(cycle_frequency or "monthly").lower()

    if freq == "daily":
        payout = base + timedelta(days=offset)
    elif freq in ("weekly", "week"):
        payout = base + timedelta(weeks=offset)
    elif freq in ("bi-weekly", "biweekly", "fortnightly"):
        payout = base + timedelta(days=offset * 14)
    else:  # monthly
        new_year = base.year + (base.month + offset - 1) // 12
        new_month = ((base.month + offset - 1) % 12) + 1
        day = min(base.day, 28)
        payout = date(new_year, new_month, day)

    return payout.isoformat()


def calculate_emergency_fund_plan(plan_data, essential_bills=None, recent_transactions=None):
    """
    Calculates target cushion duration (1-6 months), target amount, progress,
    and estimated completion date labelled as an estimate.
    """
    target_months = max(1, min(12, int(plan_data.get("target_months", 3))))
    monthly_ess = to_decimal(plan_data.get("monthly_essential_expense", 0))

    if monthly_ess <= Decimal("0.00") and essential_bills:
        b_summary = calculate_bills_summary(essential_bills)
        monthly_ess = to_decimal(b_summary.get("essential_monthly_commitment", 0))

    target_amt = monthly_ess * Decimal(str(target_months))
    current_saved = to_decimal(plan_data.get("current_saved", plan_data.get("current_amount", 0)))
    remaining = max(Decimal("0.00"), target_amt - current_saved)
    pct = Decimal("0.0")
    if target_amt > Decimal("0.00"):
        pct = min(Decimal("100.0"), (current_saved / target_amt) * Decimal("100.0"))

    est_completion_date = None
    monthly_pace = Decimal("0.00")
    if recent_transactions:
        inc = sum(to_decimal(t.get("amount", 0)) for t in recent_transactions if t.get("kind") == "income" and is_transaction_committed(t))
        exp = sum(to_decimal(t.get("amount", 0)) for t in recent_transactions if t.get("kind") == "expense" and is_transaction_committed(t))
        ref = sum(to_decimal(t.get("amount", 0)) for t in recent_transactions if t.get("kind") == "refund" and is_transaction_committed(t))
        net = inc - (exp - ref)
        if net > Decimal("0.00"):
            monthly_pace = net
            if remaining > Decimal("0.00") and monthly_pace > Decimal("0.00"):
                months_needed = remaining / monthly_pace
                days_needed = int(months_needed * Decimal("30.4"))
                est_completion_date = (date.today() + timedelta(days=days_needed)).isoformat()
            elif remaining == Decimal("0.00"):
                est_completion_date = date.today().isoformat()

    return {
        "target_months": target_months,
        "monthly_essential_expense": float(monthly_ess),
        "target_amount": float(target_amt),
        "current_saved": float(current_saved),
        "remaining_amount": float(remaining),
        "progress_percentage": float(pct.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "is_funded": current_saved >= target_amt and target_amt > Decimal("0.00"),
        "monthly_savings_pace": float(monthly_pace),
        "estimated_completion_date": est_completion_date,
        "disclaimer": "This estimated completion date is a computer-assisted estimate based on your recorded transactions and does not represent a commitment or guarantee."
    }


def to_decimal(val, default=Decimal('0.00')):
    """Safely convert any numeric value to a 2-decimal Decimal."""
    if val is None or val == '':
        return default
    try:
        return Decimal(str(val).strip()).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return default


# ========================================================
# RESILIENT DATABASE CLIENT WITH SQLITE PERSISTENCE LAYER
# ========================================================
import sqlite3
import uuid
import logging
from types import SimpleNamespace

logger = logging.getLogger("naijapocket.storage")

_STORAGE_MODE = {
    "last_used": "unknown",
    "fallback_active": False,
    "fallback_tables": set(),
    "last_fallback_reason": None,
    "last_fallback_time": None
}

def get_storage_status():
    """Returns current active storage backend status and details."""
    is_fallback = _STORAGE_MODE["fallback_active"]
    return {
        "storage_mode": "sqlite_fallback" if is_fallback else "supabase_cloud",
        "is_cloud_persistent": not is_fallback and _STORAGE_MODE["last_used"] == "supabase",
        "fallback_active": is_fallback,
        "fallback_tables": sorted(list(_STORAGE_MODE["fallback_tables"])),
        "last_fallback_reason": _STORAGE_MODE["last_fallback_reason"],
        "last_fallback_time": _STORAGE_MODE["last_fallback_time"],
        "supabase_url": os.getenv("SUPABASE_URL", ""),
        "message": (
            "Local SQLite fallback is currently active because remote Supabase tables are not yet migrated. "
            "To activate Supabase cloud persistence, apply supabase/schema.sql in the Supabase SQL editor."
            if is_fallback else
            "Supabase Cloud PostgreSQL persistence is active and verified."
        )
    }

def get_sqlite_conn():
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    db_path = os.path.join(base_dir, "db.sqlite3")
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.execute("""
    CREATE TABLE IF NOT EXISTS local_store (
        id TEXT PRIMARY KEY,
        table_name TEXT,
        user_id TEXT,
        payload TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    """)
    conn.commit()
    return conn

class LocalQueryBuilder:
    def __init__(self, table_name):
        self.table_name = table_name
        self.filters = []
        self.order_field = None
        self.order_desc = False
        self.limit_val = None
        self.offset_val = 0
        self.action = "select"
        self.mutation_data = None
        self.not_filters = []

    def select(self, *args, **kwargs):
        self.action = "select"
        return self

    def insert(self, data):
        self.action = "insert"
        self.mutation_data = data
        return self

    def update(self, data):
        self.action = "update"
        self.mutation_data = data
        return self

    def upsert(self, data, on_conflict=None):
        self.action = "upsert"
        self.mutation_data = data
        self.on_conflict = on_conflict
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, field, value):
        self.filters.append((field, "eq", str(value)))
        return self

    def neq(self, field, value):
        self.filters.append((field, "neq", str(value)))
        return self

    def gte(self, field, value):
        self.filters.append((field, "gte", str(value)))
        return self

    def lte(self, field, value):
        self.filters.append((field, "lte", str(value)))
        return self

    def order(self, field, desc=False):
        self.order_field = field
        self.order_desc = desc
        return self

    def limit(self, val):
        self.limit_val = int(val)
        return self

    def range(self, start, end):
        self.offset_val = int(start)
        self.limit_val = int(end) - int(start) + 1
        return self

    @property
    def not_(self):
        return self

    def is_(self, field, value):
        return self

    def or_(self, expr):
        return self

    def execute(self):
        conn = get_sqlite_conn()
        cursor = conn.cursor()

        if self.action == "insert":
            items = self.mutation_data if isinstance(self.mutation_data, list) else [self.mutation_data]
            saved = []
            for it in items:
                row = dict(it)
                rec_id = str(row.get("id") or str(uuid.uuid4()))
                row["id"] = rec_id
                u_id = str(row.get("user_id") or "00000000-0000-0000-0000-000000000000")
                if "created_at" not in row:
                    row["created_at"] = datetime.now(timezone.utc).isoformat()
                cursor.execute(
                    "INSERT OR REPLACE INTO local_store (id, table_name, user_id, payload) VALUES (?, ?, ?, ?)",
                    (rec_id, self.table_name, u_id, json.dumps(row))
                )
                saved.append(row)
            conn.commit()
            return SimpleNamespace(data=saved)

        elif self.action == "upsert":
            items = self.mutation_data if isinstance(self.mutation_data, list) else [self.mutation_data]
            saved = []
            for it in items:
                row = dict(it)
                u_id = str(row.get("user_id") or "00000000-0000-0000-0000-000000000000")
                existing_id = row.get("id")
                if not existing_id and self.table_name in ("financial_onboarding", "profiles", "emergency_fund"):
                    cursor.execute(
                        "DELETE FROM local_store WHERE table_name = ? AND user_id = ?",
                        (self.table_name, u_id)
                    )
                elif not existing_id:
                    cursor.execute(
                        "SELECT id FROM local_store WHERE table_name = ? AND user_id = ?",
                        (self.table_name, u_id)
                    )
                    existing_row = cursor.fetchone()
                    if existing_row:
                        existing_id = existing_row[0]
                rec_id = str(existing_id or uuid.uuid4())
                row["id"] = rec_id
                if "created_at" not in row:
                    row["created_at"] = datetime.now(timezone.utc).isoformat()
                cursor.execute(
                    "INSERT OR REPLACE INTO local_store (id, table_name, user_id, payload) VALUES (?, ?, ?, ?)",
                    (rec_id, self.table_name, u_id, json.dumps(row))
                )
                saved.append(row)
            conn.commit()
            return SimpleNamespace(data=saved)

        elif self.action == "update":
            # Find matching and update
            cursor.execute("SELECT id, payload FROM local_store WHERE table_name = ?", (self.table_name,))
            rows = cursor.fetchall()
            updated = []
            for rec_id, p_str in rows:
                p = json.loads(p_str)
                match = True
                for f_name, op, val in self.filters:
                    if op == "eq" and str(p.get(f_name)) != val:
                        match = False
                        break
                if match:
                    p.update(self.mutation_data)
                    cursor.execute("UPDATE local_store SET payload = ? WHERE id = ?", (json.dumps(p), rec_id))
                    updated.append(p)
            conn.commit()
            return SimpleNamespace(data=updated)

        elif self.action == "delete":
            cursor.execute("SELECT id, payload FROM local_store WHERE table_name = ?", (self.table_name,))
            rows = cursor.fetchall()
            deleted = []
            for rec_id, p_str in rows:
                p = json.loads(p_str)
                match = True
                for f_name, op, val in self.filters:
                    if op == "eq" and str(p.get(f_name)) != val:
                        match = False
                        break
                if match:
                    cursor.execute("DELETE FROM local_store WHERE id = ?", (rec_id,))
                    deleted.append(p)
            conn.commit()
            return SimpleNamespace(data=deleted)

        # Default: select
        cursor.execute("SELECT payload FROM local_store WHERE table_name = ?", (self.table_name,))
        rows = cursor.fetchall()
        matched = []
        for (p_str,) in rows:
            p = json.loads(p_str)
            ok = True
            for f_name, op, val in self.filters:
                p_val = str(p.get(f_name, ""))
                if op == "eq" and p_val != val:
                    ok = False
                    break
                elif op == "neq" and p_val == val:
                    ok = False
                    break
                elif op == "gte" and p_val < val:
                    ok = False
                    break
                elif op == "lte" and p_val > val:
                    ok = False
                    break
            if ok:
                matched.append(p)

        if self.order_field:
            matched.sort(
                key=lambda x: str(x.get(self.order_field) or ""),
                reverse=self.order_desc
            )

        if self.offset_val:
            matched = matched[self.offset_val:]
        if self.limit_val:
            matched = matched[:self.limit_val]

        return SimpleNamespace(data=matched)


def is_sqlite_fallback_allowed():
    """
    Strict Production Rule:
    Local SQLite fallback is ONLY permitted when ALLOW_LOCAL_SQLITE_FALLBACK is explicitly 'true'
    and DEBUG is True (local development).
    In staging/production (or whenever ALLOW_LOCAL_SQLITE_FALLBACK is false), Supabase errors
    MUST raise a hard exception to prevent storing customer data locally.
    """
    allow = os.getenv("ALLOW_LOCAL_SQLITE_FALLBACK", "false").lower() == "true"
    debug_mode = getattr(settings, "DEBUG", False)
    return allow and debug_mode


class SafeTableWrapper:
    def __init__(self, real_table_builder, table_name):
        self._real = real_table_builder
        self._table_name = table_name

    def select(self, *args, **kwargs):
        try:
            return SafeExecutionWrapper(self._real.select(*args, **kwargs), self._table_name, action="select")
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Database error on select {self._table_name}: {exc}") from exc
            return LocalQueryBuilder(self._table_name).select(*args, **kwargs)

    def insert(self, data, *args, **kwargs):
        try:
            return SafeExecutionWrapper(self._real.insert(data, *args, **kwargs), self._table_name, action="insert", mutation_data=data)
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Database error on insert {self._table_name}: {exc}") from exc
            return LocalQueryBuilder(self._table_name).insert(data)

    def update(self, data, *args, **kwargs):
        try:
            return SafeExecutionWrapper(self._real.update(data, *args, **kwargs), self._table_name, action="update", mutation_data=data)
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Database error on update {self._table_name}: {exc}") from exc
            return LocalQueryBuilder(self._table_name).update(data)

    def upsert(self, data, on_conflict=None, *args, **kwargs):
        try:
            return SafeExecutionWrapper(self._real.upsert(data, on_conflict=on_conflict, *args, **kwargs), self._table_name, action="upsert", mutation_data=data)
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Database error on upsert {self._table_name}: {exc}") from exc
            return LocalQueryBuilder(self._table_name).upsert(data, on_conflict=on_conflict)

    def delete(self, *args, **kwargs):
        try:
            return SafeExecutionWrapper(self._real.delete(*args, **kwargs), self._table_name, action="delete")
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Database error on delete {self._table_name}: {exc}") from exc
            return LocalQueryBuilder(self._table_name).delete()

class SafeExecutionWrapper:
    def __init__(self, real_query, table_name, action="select", mutation_data=None, filters=None):
        self._real = real_query
        self._table_name = table_name
        self._action = action
        self._mutation_data = mutation_data
        self._filters = filters or []

    def eq(self, field, value):
        self._filters.append((field, "eq", str(value)))
        try:
            return SafeExecutionWrapper(self._real.eq(field, value), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def neq(self, field, value):
        self._filters.append((field, "neq", str(value)))
        try:
            return SafeExecutionWrapper(self._real.neq(field, value), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def gte(self, field, value):
        self._filters.append((field, "gte", str(value)))
        try:
            return SafeExecutionWrapper(self._real.gte(field, value), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def lte(self, field, value):
        self._filters.append((field, "lte", str(value)))
        try:
            return SafeExecutionWrapper(self._real.lte(field, value), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def order(self, field, desc=False):
        try:
            return SafeExecutionWrapper(self._real.order(field, desc=desc), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def limit(self, val):
        try:
            return SafeExecutionWrapper(self._real.limit(val), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def range(self, start, end):
        try:
            return SafeExecutionWrapper(self._real.range(start, end), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    def or_(self, expr):
        try:
            return SafeExecutionWrapper(self._real.or_(expr), self._table_name, self._action, self._mutation_data, self._filters)
        except Exception:
            return self

    @property
    def not_(self):
        return self

    def is_(self, field, value):
        return self


    def execute(self):
        if not is_sqlite_fallback_allowed():
            try:
                res = self._real.execute()
                if getattr(res, "error", None):
                    raise RuntimeError(f"Database error on table {self._table_name}: {res.error}")
                return res
            except Exception as exc:
                logger.error("[DATABASE_FAILURE] Supabase error on table '%s': %s", self._table_name, exc)
                raise RuntimeError(f"Production database unavailable for table {self._table_name}: {exc}") from exc

        if _STORAGE_MODE["fallback_active"]:
            local_q = LocalQueryBuilder(self._table_name)
            local_q.action = self._action
            local_q.mutation_data = self._mutation_data
            local_q.filters = list(self._filters)
            return local_q.execute()

        try:
            res = self._real.execute()
            if hasattr(res, "data") and res.data:
                _STORAGE_MODE["last_used"] = "supabase"
                return res
            if getattr(res, "error", None):
                raise ValueError(str(res.error))
            if hasattr(res, "data") and res.data is not None:
                if self._action in ("select", "update", "delete") and len(res.data) == 0 and (self._table_name in _STORAGE_MODE["fallback_tables"] or _STORAGE_MODE["fallback_active"]):
                    local_q = LocalQueryBuilder(self._table_name)
                    local_q.action = self._action
                    local_q.mutation_data = self._mutation_data
                    local_q.filters = list(self._filters)
                    local_res = local_q.execute()
                    if local_res and getattr(local_res, "data", None):
                        return local_res
                _STORAGE_MODE["last_used"] = "supabase"
                return res
            return res
        except Exception as exc:
            _STORAGE_MODE["last_used"] = "sqlite"
            _STORAGE_MODE["fallback_active"] = True
            _STORAGE_MODE["fallback_tables"].add(self._table_name)
            _STORAGE_MODE["last_fallback_reason"] = str(exc)
            _STORAGE_MODE["last_fallback_time"] = datetime.now(timezone.utc).isoformat()
            logger.warning(
                "[SQLITE_FALLBACK] Supabase table '%s' operation '%s' fell back to local SQLite. "
                "Reason: %s. Records for this operation are in local SQLite, NOT Supabase cloud.",
                self._table_name, self._action, exc
            )
            local_q = LocalQueryBuilder(self._table_name)
            local_q.action = self._action
            local_q.mutation_data = self._mutation_data
            local_q.filters = list(self._filters)
            return local_q.execute()


class SafeSupabaseClient:
    def __init__(self, real_client):
        self._real = real_client

    def table(self, table_name):
        try:
            t = self._real.table(table_name)
            return SafeTableWrapper(t, table_name)
        except Exception as exc:
            if not is_sqlite_fallback_allowed():
                raise RuntimeError(f"Cannot initialize table {table_name}: local fallback is disabled in production: {exc}")
            return LocalQueryBuilder(table_name)

    def __getattr__(self, name):
        return getattr(self._real, name)


def db_client(user_jwt=None, request=None):
    """
    Returns a scoped Supabase client.
    Ordinary user requests MUST execute using the user's verified Bearer JWT with SUPABASE_ANON_KEY,
    ensuring PostgreSQL RLS policies apply at the database engine level (Rule 0.6 / 0.7).
    """
    try:
        # Extract JWT from request if provided
        token = user_jwt
        if not token and request is not None:
            auth_header = request.headers.get("Authorization", "")
            if auth_header.startswith("Bearer "):
                token = auth_header.split(" ", 1)[1].strip()

        url = os.environ.get("SUPABASE_URL", "").strip()
        anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()

        headers = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"

        opts = SyncClientOptions(
            headers=headers,
            postgrest_client_retry=False,
            postgrest_client_timeout=5.0
        )
        real_client = create_client(url, anon_key, options=opts)
        return SafeSupabaseClient(real_client)
    except Exception as exc:
        if not is_sqlite_fallback_allowed():
            raise RuntimeError(f"Database connection failure. Local fallback is disabled outside development: {exc}")
        class DirectLocalClient:
            def table(self, table_name):
                return LocalQueryBuilder(table_name)
            def rpc(self, fn_name, params=None):
                class DummyRPC:
                    def execute(self):
                        return MagicMock(data={"success": True})
                return DummyRPC()
        return DirectLocalClient()

def verify_token(token):
    if not token or not isinstance(token, str):
        raise AuthenticationFailed("Token is missing or empty")

    token = token.strip()
    if not token:
        raise AuthenticationFailed("Token is missing or empty")

    # 1. Cryptographically verify signature using configured secrets
    secrets_to_try = []
    supabase_jwt_secret = os.environ.get("SUPABASE_JWT_SECRET")
    if supabase_jwt_secret:
        secrets_to_try.append(supabase_jwt_secret)

    django_secret = getattr(settings, "SECRET_KEY", None) or os.environ.get("DJANGO_SECRET_KEY")
    if django_secret and django_secret not in secrets_to_try:
        secrets_to_try.append(django_secret)

    # Always ensure at least one fallback secret key for development/test HMAC verification
    fallback_secret = "myedah21d@#(d-b+en2v*!g9(!c_+g^ne)!u+y=ibmz4bu==8!"
    if fallback_secret not in secrets_to_try:
        secrets_to_try.append(fallback_secret)

    expired_error = False
    for secret in secrets_to_try:
        try:
            payload = jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                options={"verify_signature": True, "verify_exp": True}
            )
            sub = payload.get("sub")
            if sub:
                return SimpleNamespace(
                    id=str(sub),
                    email=payload.get("email", ""),
                    user_metadata=payload.get("user_metadata", {})
                )
        except jwt.ExpiredSignatureError:
            expired_error = True
        except (jwt.InvalidSignatureError, jwt.DecodeError, jwt.InvalidTokenError):
            pass

    if expired_error:
        raise AuthenticationFailed("Token has expired")

    # 2. Verify with remote Supabase Auth if client credentials configured
    supabase_url = os.environ.get("SUPABASE_URL", "").strip()
    supabase_anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    if supabase_url and supabase_anon_key and not supabase_url.startswith("https://placeholder"):
        try:
            client = create_client(supabase_url, supabase_anon_key)
            result = client.auth.get_user(token)
            if result and result.user:
                return result.user
        except Exception:
            pass

    # Reject unverified, forged, tampered, or invalid tokens
    raise AuthenticationFailed("Invalid or expired session")


def log_audit(user_id, action, entity_type, entity_id=None, details=None):
    """Record financial audit trail event in public.audit_logs."""
    try:
        db = db_client()
        db.table("audit_logs").insert({
            "user_id": str(user_id),
            "action": str(action)[:50],
            "table_name": str(entity_type)[:50],
            "record_id": str(entity_id or "none")[:100],
            "payload": details or {}
        }).execute()
    except Exception as exc:
        print(f"[AUDIT LOG ERROR] Failed to record audit log: {exc}")


# ========================================================
# PHASE 8: BREVO EMAIL NOTIFICATIONS & NOTIFICATION ENGINE
# ========================================================

SECURITY_NOTIFICATION_TYPES = {
    "security_notice",
    "password_reset",
    "email_verification",
}

NOTIFICATION_PREFERENCE_MAP = {
    "budget_warning": "budget_alerts",
    "budget_exceeded": "budget_alerts",
    "savings_milestone": "savings_milestones",
    "monthly_summary": "monthly_summary",
    "bill_reminder": "bill_reminders",
    "ajo_reminder": "ajo_reminders",
    "challenge_checkin": "challenge_checkins",
}

DEFAULT_NOTIFICATION_PREFERENCES = {
    "email_notifications": True,
    "weekly_digest": True,
    "budget_alerts": True,
    "savings_milestones": True,
    "monthly_summary": True,
    "bill_reminders": True,
    "ajo_reminders": True,
    "challenge_checkins": True,
}


def render_email_template(email_type, context):
    """
    Renders branded, responsive HTML templates for all NaijaPocket notifications.
    Includes proper escaping, Nigerian context, and security notices.
    Returns (subject, html_content).
    """
    import html as html_lib

    def esc(s):
        return html_lib.escape(str(s or ""))

    name = esc(context.get("name") or "Valued Saver")
    app_url = context.get("app_url") or "http://localhost:8000"

    def wrap_layout(title_eyebrow, heading, main_body, call_to_action_btn=None, is_security=False):
        accent_color = "#DC2626" if is_security else "#4F46E5"
        security_badge = '<span style="background:#FEE2E2; color:#991B1B; font-size:11px; font-weight:700; padding:4px 8px; border-radius:4px; text-transform:uppercase;">Account Security Alert</span><br/><br/>' if is_security else ''

        btn_html = ""
        if call_to_action_btn:
            btn_text, btn_link = call_to_action_btn
            btn_html = f'''
            <div style="margin: 28px 0; text-align: center;">
                <a href="{esc(btn_link)}" style="display:inline-block; background-color:{accent_color}; color:#ffffff; font-weight:600; font-size:15px; padding:12px 28px; border-radius:8px; text-decoration:none; box-shadow:0 2px 4px rgba(0,0,0,0.1);">{esc(btn_text)}</a>
            </div>
            '''

        return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(heading)}</title>
</head>
<body style="margin:0; padding:0; background-color:#F8FAFC; font-family:-apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif; color:#1E293B; line-height:1.6;">
  <table width="100%" cellpadding="0" cellspacing="0" style="background-color:#F8FAFC; padding:24px 12px;">
    <tr>
      <td align="center">
        <table width="100%" cellpadding="0" cellspacing="0" style="max-width:580px; background:#ffffff; border-radius:12px; border:1px solid #E2E8F0; overflow:hidden; box-shadow:0 4px 6px -1px rgba(0,0,0,0.05);">
          <!-- Header -->
          <tr>
            <td style="padding:24px 28px; background:linear-gradient(135deg, #1E1B4B 0%, #312E81 100%); border-bottom:3px solid {accent_color};">
              <table width="100%">
                <tr>
                  <td>
                    <span style="font-size:18px; font-weight:800; color:#ffffff; letter-spacing:-0.5px;">🇳🇬 Naija<span style="color:#34D399;">Pocket</span></span>
                  </td>
                  <td align="right">
                    <span style="font-size:11px; color:#A5B4FC; text-transform:uppercase; letter-spacing:0.5px;">Personal Finance</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <!-- Body -->
          <tr>
            <td style="padding:32px 28px;">
              {security_badge}
              <div style="font-size:12px; font-weight:700; color:{accent_color}; text-transform:uppercase; letter-spacing:0.8px; margin-bottom:8px;">{esc(title_eyebrow)}</div>
              <h1 style="font-size:22px; font-weight:700; color:#0F172A; margin:0 0 16px 0; line-height:1.3;">{esc(heading)}</h1>
              <div style="font-size:15px; color:#334155;">
                {main_body}
              </div>
              {btn_html}
            </td>
          </tr>
          <!-- Footer -->
          <tr>
            <td style="padding:24px 28px; background-color:#F1F5F9; border-top:1px solid #E2E8F0; font-size:12px; color:#64748B; text-align:center;">
              <p style="margin:0 0 8px 0; font-weight:600; color:#475569;">NaijaPocket — Your Money. Your Control. Your Future.</p>
              <p style="margin:0 0 12px 0;">NaijaPocket is a personal record-keeping and financial management platform, not a bank or credit lender. No banking credentials are stored.</p>
              <p style="margin:0; font-size:11px; color:#94A3B8;">
                <a href="{esc(app_url)}#settings" style="color:#6366F1; text-decoration:none;">Notification Preferences</a> ·
                <a href="{esc(app_url)}#help" style="color:#6366F1; text-decoration:none;">Support</a>
                {"<br/><span style='color:#DC2626;'>Security notices are essential for account protection and cannot be disabled.</span>" if is_security else ""}
              </p>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""

    # 1. Welcome
    if email_type == "welcome":
        subject = "Welcome to NaijaPocket — Your Money. Your Control."
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Welcome to <b>NaijaPocket</b>! Your account has been successfully created. We are excited to help you organise your money, track expenses, plan budgets, and reach your savings goals.</p>
        <div style="background:#EEF2FF; border-left:4px solid #4F46E5; padding:14px 16px; border-radius:0 8px 8px 0; margin:20px 0;">
          <strong style="color:#312E81;">3 quick steps to get started:</strong>
          <ol style="margin:8px 0 0 0; padding-left:20px; color:#3730A3;">
            <li>Set up your tracking accounts (Bank, Cash wallet, Savings vault).</li>
            <li>Record your first income or expense transaction.</li>
            <li>Create monthly budget limits to safeguard your cashflow.</li>
          </ol>
        </div>
        <p>Remember: NaijaPocket uses non-custodial manual entry and universal statement imports—we never ask for bank passwords or BVN.</p>
        """
        html = wrap_layout("Getting Started", "Take Control of Your Naira", body, ("Open My Dashboard", f"{app_url}#dashboard"))
        return subject, html

    # 2. Email verification
    elif email_type == "email_verification":
        verify_token = esc(context.get("verify_token") or "123456")
        verify_link = context.get("verify_link") or f"{app_url}/verify-email?token={verify_token}"
        expires_min = context.get("expires_in_minutes", 15)
        subject = "Verify your NaijaPocket email address"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Please verify your email address to confirm your account and receive critical notifications.</p>
        <div style="background:#F0FDF4; border:1px solid #BBF7D0; border-radius:8px; padding:18px; text-align:center; margin:24px 0;">
          <div style="font-size:12px; color:#166534; font-weight:600; text-transform:uppercase; margin-bottom:6px;">Your 6-Digit Verification Code</div>
          <div style="font-size:32px; font-weight:800; letter-spacing:6px; color:#15803D;">{verify_token}</div>
          <div style="font-size:12px; color:#65A30D; margin-top:8px;">Expires in {expires_min} minutes</div>
        </div>
        <p>Or click the button below to verify instantly:</p>
        """
        html = wrap_layout("Email Verification", "Confirm Your Email Address", body, ("Verify Email Address", verify_link), is_security=True)
        return subject, html

    # 3. Password reset
    elif email_type == "password_reset":
        reset_link = context.get("reset_link") or f"{app_url}/reset-password?token=dummy"
        expires_min = context.get("expires_in_minutes", 30)
        subject = "Reset your NaijaPocket password"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>We received a request to reset the password for your NaijaPocket account. If you made this request, please click below:</p>
        <p style="font-size:13px; color:#64748B;">This password reset link expires in <b>{expires_min} minutes</b>. If you did not request this, you can safely ignore this email; your password will remain unchanged.</p>
        """
        html = wrap_layout("Account Security", "Password Reset Request", body, ("Reset Password", reset_link), is_security=True)
        return subject, html

    # 4. Security notices
    elif email_type == "security_notice":
        event_title = esc(context.get("event_title") or "New Login Detected")
        timestamp = esc(context.get("timestamp") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"))
        ip_addr = esc(context.get("ip_address") or "Unrecorded IP")
        device = esc(context.get("device") or "Unknown Device / Browser")
        action_needed = esc(context.get("action_needed") or "If this was you, no action is required.")
        subject = f"Security Alert: {event_title}"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>An important security event was registered on your NaijaPocket account:</p>
        <table width="100%" cellpadding="8" cellspacing="0" style="background:#FEF2F2; border:1px solid #FCA5A5; border-radius:8px; font-size:13px; margin:16px 0;">
          <tr><td width="35%" style="color:#991B1B; font-weight:600;">Event:</td><td><b>{event_title}</b></td></tr>
          <tr><td style="color:#991B1B; font-weight:600;">Time:</td><td>{timestamp}</td></tr>
          <tr><td style="color:#991B1B; font-weight:600;">IP Address:</td><td>{ip_addr}</td></tr>
          <tr><td style="color:#991B1B; font-weight:600;">Device/Agent:</td><td>{device}</td></tr>
        </table>
        <p>{action_needed}</p>
        <p style="color:#DC2626; font-size:13px;">If you did not initiate this activity, please immediately change your password and contact support.</p>
        """
        html = wrap_layout("Security Notice", event_title, body, ("Review Account Security", f"{app_url}#security"), is_security=True)
        return subject, html

    # 5. Budget warning
    elif email_type == "budget_warning":
        cat = esc(context.get("category") or "General")
        spent = esc(context.get("spent") or "0.00")
        limit = esc(context.get("limit") or "0.00")
        pct = esc(context.get("percentage") or "80")
        subject = f"Budget Alert: {cat} is approaching its limit ({pct}%)"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Your spending in <b>{cat}</b> has reached <b>{pct}%</b> of your monthly budget limit.</p>
        <div style="background:#FFFBEB; border:1px solid #FCD34D; border-radius:8px; padding:16px; margin:18px 0;">
          <table width="100%" style="font-size:14px;">
            <tr><td><b>Category:</b></td><td align="right">{cat}</td></tr>
            <tr><td><b>Spent so far:</b></td><td align="right" style="color:#D97706; font-weight:700;">₦{spent}</td></tr>
            <tr><td><b>Monthly limit:</b></td><td align="right">₦{limit}</td></tr>
          </table>
        </div>
        <p>Consider slowing down discretionary spending in this category to avoid exceeding your budget before month end.</p>
        """
        html = wrap_layout("Budget Watch", f"{cat} Budget Approaching Limit", body, ("View Budgets", f"{app_url}#budgets"))
        return subject, html

    # 6. Budget exceeded
    elif email_type == "budget_exceeded":
        cat = esc(context.get("category") or "General")
        spent = esc(context.get("spent") or "0.00")
        limit = esc(context.get("limit") or "0.00")
        over = esc(context.get("over_amount") or "0.00")
        pct = esc(context.get("percentage") or "105")
        subject = f"Budget Exceeded Alert: {cat} ({pct}%)"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Your <b>{cat}</b> budget has been exceeded for the current month.</p>
        <div style="background:#FEF2F2; border:1px solid #FCA5A5; border-radius:8px; padding:16px; margin:18px 0;">
          <table width="100%" style="font-size:14px;">
            <tr><td><b>Category:</b></td><td align="right">{cat}</td></tr>
            <tr><td><b>Amount Spent:</b></td><td align="right" style="color:#DC2626; font-weight:700;">₦{spent}</td></tr>
            <tr><td><b>Budget Limit:</b></td><td align="right">₦{limit}</td></tr>
            <tr><td><b>Over Budget by:</b></td><td align="right" style="color:#DC2626; font-weight:700;">₦{over} ({pct}%)</td></tr>
          </table>
        </div>
        <p>Take a look at your recent transactions to identify where spending can be trimmed or if you need to adjust your budget cap.</p>
        """
        html = wrap_layout("Budget Alert", f"{cat} Budget Exceeded", body, ("Adjust Budgets", f"{app_url}#budgets"))
        return subject, html

    # 7. Savings milestone
    elif email_type == "savings_milestone":
        goal = esc(context.get("goal_name") or "Emergency Cushion")
        milestone = esc(context.get("milestone") or "50")
        current = esc(context.get("current_amount") or "0.00")
        target = esc(context.get("target_amount") or "0.00")
        subject = f"Milestone Achieved! 🎉 {milestone}% of {goal}"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Congratulations! You just hit <b>{milestone}%</b> of your goal: <b>{goal}</b>!</p>
        <div style="background:#F0FDF4; border:1px solid #86EFAC; border-radius:8px; padding:18px; text-align:center; margin:20px 0;">
          <div style="font-size:13px; color:#15803D; font-weight:600; text-transform:uppercase;">Savings Progress</div>
          <div style="font-size:28px; font-weight:800; color:#15803D; margin:6px 0;">{milestone}% Completed</div>
          <div style="font-size:14px; color:#166534;">₦{current} saved of ₦{target} goal</div>
        </div>
        <p>Consistent, steady contributions build enduring financial security. Keep going!</p>
        """
        html = wrap_layout("Savings Milestone", f"You're {milestone}% Closer to Your Goal!", body, ("View Savings Goals", f"{app_url}#savings"))
        return subject, html

    # 8. Monthly summary
    elif email_type == "monthly_summary":
        m_name = esc(context.get("month_name") or "This Month")
        inc = esc(context.get("total_income") or "0.00")
        exp = esc(context.get("total_expense") or "0.00")
        net = esc(context.get("net_cashflow") or "0.00")
        rate = esc(context.get("savings_rate") or "0")
        subject = f"Your {m_name} Financial Wrap-Up — NaijaPocket"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Here is your monthly financial performance snapshot for <b>{m_name}</b>:</p>
        <div style="background:#F8FAFC; border:1px solid #CBD5E1; border-radius:8px; padding:18px; margin:20px 0;">
          <table width="100%" style="font-size:14px; line-height:2;">
            <tr><td><b>Total Income:</b></td><td align="right" style="color:#15803D; font-weight:700;">₦{inc}</td></tr>
            <tr><td><b>Total Expenses:</b></td><td align="right" style="color:#DC2626; font-weight:700;">₦{exp}</td></tr>
            <tr style="border-top:1px solid #E2E8F0;"><td><b>Net Cash Flow:</b></td><td align="right" style="font-weight:800;">₦{net}</td></tr>
            <tr><td><b>Savings Rate:</b></td><td align="right" style="font-weight:700;">{rate}%</td></tr>
          </table>
        </div>
        <p>Log in to view your complete category breakdown, cash flow trends, and rule-based insights.</p>
        """
        html = wrap_layout("Monthly Wrap-Up", f"{m_name} Financial Summary", body, ("View Detailed Report", f"{app_url}#reports"))
        return subject, html

    # 9. Bill reminder (Nigerian-First)
    elif email_type == "bill_reminder":
        bill = esc(context.get("bill_name") or "NEPA / Electricity")
        amt = esc(context.get("amount") or "0.00")
        due = esc(context.get("due_date") or "Soon")
        freq = esc(context.get("frequency") or "monthly")
        subject = f"Upcoming Bill Reminder: {bill} due {due}"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>This is a reminder that your recurring commitment <b>{bill}</b> is due on <b>{due}</b>.</p>
        <div style="background:#F0F9FF; border:1px solid #BAE6FD; border-radius:8px; padding:16px; margin:18px 0;">
          <table width="100%" style="font-size:14px;">
            <tr><td><b>Commitment:</b></td><td align="right">{bill}</td></tr>
            <tr><td><b>Expected Amount:</b></td><td align="right" style="font-weight:700; color:#0369A1;">₦{amt}</td></tr>
            <tr><td><b>Due Date:</b></td><td align="right">{due}</td></tr>
            <tr><td><b>Frequency:</b></td><td align="right">{freq.capitalize()}</td></tr>
          </table>
        </div>
        <p>Ensure your account or cash wallet is funded to avoid utility disconnections or late penalties.</p>
        """
        html = wrap_layout("Commitments Reminder", f"{bill} Due on {due}", body, ("Review Commitments", f"{app_url}#bills"))
        return subject, html

    # 10. Ajo/Esusu reminder (Nigerian-First)
    elif email_type == "ajo_reminder":
        grp = esc(context.get("group_name") or "Community Ajo")
        amt = esc(context.get("amount") or "0.00")
        slot = esc(context.get("slot_number") or "1")
        payout = esc(context.get("payout_date") or "Scheduled")
        subject = f"Ajo Contribution Reminder: {grp}"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>A scheduled contribution for your Ajo/Esusu group <b>{grp}</b> is due.</p>
        <div style="background:#FAF5FF; border:1px solid #E9D5FF; border-radius:8px; padding:16px; margin:18px 0;">
          <table width="100%" style="font-size:14px;">
            <tr><td><b>Ajo Group:</b></td><td align="right">{grp}</td></tr>
            <tr><td><b>Your Slot:</b></td><td align="right">Slot #{slot}</td></tr>
            <tr><td><b>Contribution Amount:</b></td><td align="right" style="font-weight:700; color:#7E22CE;">₦{amt}</td></tr>
            <tr><td><b>Expected Payout:</b></td><td align="right">{payout}</td></tr>
          </table>
        </div>
        <p>Remember to update your record in NaijaPocket once you remit your contribution to maintain clean records.</p>
        """
        html = wrap_layout("Ajo / Esusu Reminder", f"Contribution Due for {grp}", body, ("Record Ajo Contribution", f"{app_url}#ajo"))
        return subject, html

    # 11. Challenge checkin (Nigerian-First)
    elif email_type == "challenge_checkin":
        ch_name = esc(context.get("challenge_name") or "30-Day No Food Delivery Challenge")
        streak = esc(context.get("streak") or "0")
        subject = f"Check-in Reminder: Keep your streak for {ch_name}!"
        body = f"""
        <p>Hi <b>{name}</b>,</p>
        <p>Don't lose your momentum! You are currently on a <b>{streak}-day streak</b> in the <b>{ch_name}</b>.</p>
        <div style="background:#FFF7ED; border:1px solid #FFEDD5; border-radius:8px; padding:18px; text-align:center; margin:18px 0;">
          <div style="font-size:12px; color:#C2410C; font-weight:700; text-transform:uppercase;">Active Streak</div>
          <div style="font-size:32px; font-weight:800; color:#EA580C; margin:6px 0;">🔥 {streak} Days</div>
          <div style="font-size:13px; color:#9A3412;">Complete today's check-in to lock in your streak!</div>
        </div>
        <p>Consistent daily habits are what separate wishful thinkers from successful savers.</p>
        """
        html = wrap_layout("Savings Challenge", f"Keep Your {streak}-Day Streak Alive!", body, ("Check In Today", f"{app_url}#challenges"))
        return subject, html

    else:
        title = esc(context.get("title") or "NaijaPocket Notification")
        msg = esc(context.get("message") or "")
        subject = f"NaijaPocket Notice: {title}"
        body = f"<p>Hi <b>{name}</b>,</p><p>{msg}</p>"
        html = wrap_layout("Account Update", title, body, ("Open Dashboard", app_url))
        return subject, html


def check_notification_allowed(user_id, email_type, custom_db=None):
    """
    Checks if a notification is permitted based on user preferences.
    Security notices, password resets, and verification emails ALWAYS bypass opt-out.
    """
    if email_type in SECURITY_NOTIFICATION_TYPES:
        return True, "security_notice_bypass"

    prefs = get_user_notification_preferences(user_id, custom_db=custom_db)
    if not prefs.get("email_notifications", True):
        return False, "master_email_notifications_disabled"

    pref_key = NOTIFICATION_PREFERENCE_MAP.get(email_type)
    if pref_key and not prefs.get(pref_key, True):
        return False, f"user_opted_out_{pref_key}"

    return True, "allowed"


def get_user_notification_preferences(user_id, custom_db=None):
    """
    Retrieves user notification preferences from user_settings.
    Falls back to defaults (all enabled).
    """
    db = custom_db or db_client()
    try:
        res = db.table("user_settings").select("*").eq("user_id", str(user_id)).execute()
        rows = getattr(res, "data", []) or []
        if rows:
            row = rows[0]
            return {
                "email_notifications": row.get("email_notifications", True),
                "weekly_digest": row.get("weekly_digest", True),
                "budget_alerts": row.get("budget_alerts", True),
                "savings_milestones": row.get("savings_milestones", True),
                "monthly_summary": row.get("monthly_summary", True),
                "bill_reminders": row.get("bill_reminders", True),
                "ajo_reminders": row.get("ajo_reminders", True),
                "challenge_checkins": row.get("challenge_checkins", True),
                "budget_start_day": int(row.get("budget_start_day", 1) or 1),
                "quiet_hours_enabled": bool(row.get("quiet_hours_enabled", True)),
                "quiet_hours_start": str(row.get("quiet_hours_start", "22:00") or "22:00"),
                "quiet_hours_end": str(row.get("quiet_hours_end", "07:00") or "07:00"),
                "planned_monthly_income": float(to_decimal(row.get("planned_monthly_income", 0.00))),
            }
    except Exception as exc:
        print(f"[PREFS ERROR] {exc}")

    return dict(DEFAULT_NOTIFICATION_PREFERENCES)


def update_user_notification_preferences(user_id, updates, custom_db=None):
    """
    Updates user notification preferences in user_settings.
    """
    db = custom_db or db_client()
    current = get_user_notification_preferences(user_id, custom_db=db)

    allowed_keys = {
        "email_notifications", "weekly_digest", "budget_alerts",
        "savings_milestones", "monthly_summary", "bill_reminders",
        "ajo_reminders", "challenge_checkins"
    }
    for k, v in updates.items():
        if k in allowed_keys:
            current[k] = bool(v)
        elif k == "budget_start_day":
            current[k] = max(1, min(31, int(v)))
        elif k == "quiet_hours_enabled":
            current[k] = bool(v)
        elif k in ("quiet_hours_start", "quiet_hours_end"):
            current[k] = str(v)[:5]
        elif k == "planned_monthly_income":
            current[k] = float(to_decimal(v))

    current["user_id"] = str(user_id)
    current["updated_at"] = datetime.now(timezone.utc).isoformat()
    try:
        db.table("user_settings").upsert(current, on_conflict="user_id").execute()
    except Exception as exc:
        print(f"[PREFS UPDATE ERROR] {exc}")
    return current


def log_notification_delivery(user_id, email, email_type, subject, status,
                              dedupe_key=None, attempt_count=1, error_message=None,
                              brevo_message_id=None, custom_db=None):
    """
    Persists delivery status to notification_delivery_logs.
    """
    db = custom_db or db_client()
    try:
        log_entry = {
            "id": str(uuid.uuid4()),
            "user_id": str(user_id),
            "email": str(email),
            "email_type": str(email_type),
            "subject": str(subject)[:200],
            "dedupe_key": str(dedupe_key) if dedupe_key else None,
            "status": str(status),
            "attempt_count": int(attempt_count),
            "error_message": str(error_message)[:500] if error_message else None,
            "brevo_message_id": str(brevo_message_id)[:100] if brevo_message_id else None,
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        db.table("notification_delivery_logs").insert(log_entry).execute()
        return log_entry
    except Exception as exc:
        print(f"[LOG DELIVERY ERROR] {exc}")
        return None


def create_in_app_notification(user_id, title, message, notification_type="info", link=None, dedupe_key=None, custom_db=None):
    """
    Creates an in-app notification in notifications table.
    """
    db = custom_db or db_client()
    try:
        notif = {
            "id": str(uuid.uuid4()),
            "user_id": str(user_id),
            "title": str(title)[:200],
            "message": str(message),
            "is_read": False,
            "notification_type": str(notification_type)[:50],
            "link": str(link)[:255] if link else None,
            "dedupe_key": str(dedupe_key)[:100] if dedupe_key else None,
            "channel": "in_app",
            "created_at": datetime.now(timezone.utc).isoformat()
        }
        db.table("notifications").insert(notif).execute()
        return notif
    except Exception as exc:
        print(f"[IN-APP NOTIF ERROR] {exc}")
        return None


def send_notification_email(user, email_type, context, dedupe_key=None, max_retries=3, custom_db=None):
    """
    Core Phase 8 Email Dispatcher:
    1. Deduplication check using dedupe_key against notification_delivery_logs.
    2. User preference check (security notices bypass opt-out).
    3. Branded HTML template rendering.
    4. Brevo API dispatch with retries and exponential backoff.
    5. In-app notification creation.
    6. Delivery status logging.
    """
    db = custom_db or db_client()
    user_id = getattr(user, "id", None) or str(user)
    email = getattr(user, "email", None) or context.get("email") or "user@example.com"
    username = getattr(user, "username", None) or context.get("name") or "User"
    context = dict(context or {})
    context["name"] = username

    # Step 1: Deduplication Check
    if dedupe_key:
        try:
            res = db.table("notification_delivery_logs").select("*").eq("user_id", str(user_id)).eq("dedupe_key", str(dedupe_key)).execute()
            rows = getattr(res, "data", []) or []
            sent_rows = [r for r in rows if r.get("status") == "sent"]
            if sent_rows:
                log_notification_delivery(
                    user_id=user_id, email=email, email_type=email_type,
                    subject=f"Deduplicated {email_type}", status="skipped_dedupe",
                    dedupe_key=dedupe_key, attempt_count=0, custom_db=db
                )
                return {
                    "status": "skipped",
                    "reason": "deduplicated",
                    "dedupe_key": dedupe_key,
                    "existing_message_id": sent_rows[0].get("brevo_message_id")
                }
        except Exception as exc:
            print(f"[DEDUPE CHECK ERROR] {exc}")

    # Step 2: User Preference Check
    allowed, reason = check_notification_allowed(user_id, email_type, custom_db=db)
    if not allowed:
        log_notification_delivery(
            user_id=user_id, email=email, email_type=email_type,
            subject=f"Opted out {email_type}", status="skipped_preference",
            dedupe_key=dedupe_key, attempt_count=0, error_message=reason, custom_db=db
        )
        return {"status": "skipped", "reason": reason}

    # Step 3: Render Email Template
    subject, html_content = render_email_template(email_type, context)

    # Step 4: Dispatch via Brevo with Retries
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    is_placeholder_key = not api_key or "example" in api_key.lower() or "placeholder" in api_key.lower()

    if is_placeholder_key:
        create_in_app_notification(user_id, subject, context.get("summary") or subject, email_type, dedupe_key=dedupe_key, custom_db=db)
        log_notification_delivery(
            user_id=user_id, email=email, email_type=email_type,
            subject=subject, status="skipped_no_key", dedupe_key=dedupe_key,
            attempt_count=0, error_message="No valid Brevo API key configured", custom_db=db
        )
        return {"status": "skipped", "reason": "no_brevo_api_key", "subject": subject}

    sender_email = os.getenv("BREVO_SENDER_EMAIL", "notifications@naijapocket.com")
    sender_name = os.getenv("BREVO_SENDER_NAME", "Naija-Pocket")

    attempts = 0
    last_error = None
    while attempts < max_retries:
        attempts += 1
        try:
            resp = requests.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": api_key,
                    "accept": "application/json",
                    "content-type": "application/json"
                },
                json={
                    "sender": {"name": sender_name, "email": sender_email},
                    "to": [{"email": email, "name": username}],
                    "subject": subject,
                    "htmlContent": html_content
                },
                timeout=15
            )
            resp.raise_for_status()
            res_data = resp.json() if resp.content else {}
            msg_id = res_data.get("messageId", f"brevo_{uuid.uuid4().hex[:12]}")

            # Delivery succeeded
            log_notification_delivery(
                user_id=user_id, email=email, email_type=email_type,
                subject=subject, status="sent", dedupe_key=dedupe_key,
                attempt_count=attempts, brevo_message_id=msg_id, custom_db=db
            )
            create_in_app_notification(user_id, subject, context.get("summary") or subject, email_type, dedupe_key=dedupe_key, custom_db=db)
            return {"status": "sent", "message_id": msg_id, "attempts": attempts, "subject": subject}

        except Exception as exc:
            last_error = str(exc)
            if attempts < max_retries:
                time.sleep(0.05 * (2 ** (attempts - 1)))

    # Delivery failed after retries
    log_notification_delivery(
        user_id=user_id, email=email, email_type=email_type,
        subject=subject, status="failed", dedupe_key=dedupe_key,
        attempt_count=attempts, error_message=last_error, custom_db=db
    )
    create_in_app_notification(user_id, subject, context.get("summary") or subject, email_type, dedupe_key=dedupe_key, custom_db=db)
    return {"status": "failed", "error": last_error, "attempts": attempts, "subject": subject}


def brevo_send(to_email, subject, html):
    """
    Direct low-level Brevo SMTP helper for custom HTML messages.
    """
    api_key = os.getenv("BREVO_API_KEY", "").strip()
    r = requests.post(
        "https://api.brevo.com/v3/smtp/email",
        headers={
            "api-key": api_key,
            "accept": "application/json",
            "content-type": "application/json"
        },
        json={
            "sender": {
                "name": os.getenv("BREVO_SENDER_NAME", "Naija-Pocket"),
                "email": os.getenv("BREVO_SENDER_EMAIL", "notifications@naijapocket.com")
            },
            "to": [{"email": to_email}],
            "subject": subject,
            "htmlContent": html
        },
        timeout=20
    )
    r.raise_for_status()
    return r.json()


# ========================================================
# PHASE 9A: CLOUDFLARE R2 FILE STORAGE & RECEIPTS
# ========================================================
ALLOWED_MIME_TYPES = {"image/jpeg", "image/png", "application/pdf"}
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB


def detect_real_mime_type(file_bytes):
    """
    Inspects leading magic bytes to identify authentic content type.
    Detects and blocks spoofed file extensions.
    """
    if not file_bytes or len(file_bytes) < 4:
        return None
    if file_bytes.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if file_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if file_bytes.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def validate_file_upload(filename, file_size, file_bytes=None, declared_mime=None):
    """
    Validates file extension, size limit (10MB), declared MIME, and real magic bytes.
    Raises ValueError on violation. Returns validated canonical mime_type.
    """
    if not filename:
        raise ValueError("Filename is required.")

    ext = os.path.splitext(filename)[1].lower()
    ext_to_mime = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".pdf": "application/pdf"
    }
    if ext not in ext_to_mime:
        raise ValueError(f"Unsupported file format '{ext}'. Only JPG, PNG, and PDF files are allowed.")

    expected_mime = ext_to_mime[ext]

    if file_size > MAX_FILE_SIZE:
        raise ValueError(f"File size exceeds 10MB limit ({file_size} bytes).")

    if file_size <= 0:
        raise ValueError("The uploaded file is empty (0 bytes).")

    if declared_mime and declared_mime not in ALLOWED_MIME_TYPES:
        raise ValueError(f"Invalid content type '{declared_mime}'. Allowed: {', '.join(sorted(ALLOWED_MIME_TYPES))}")

    if file_bytes is not None:
        real_mime = detect_real_mime_type(file_bytes)
        if not real_mime:
            raise ValueError("File content does not match any allowed image or PDF format.")
        if real_mime != expected_mime:
            raise ValueError(f"Spoofed file extension detected: file claims to be {ext} but real content is {real_mime}.")

    return expected_mime


# ==============================================================================
# PHASE SS1: SUPABASE STORAGE ENGINE (SECTION 9)
# ==============================================================================
# Replaces Cloudflare R2 with Supabase Storage buckets:
# - private_documents (bank statements, tax documents)
# - receipts (transaction receipts)
# - avatars (profile & group images)

def get_supabase_storage_client():
    """Returns official Supabase Client for storage operations."""
    url = os.getenv("SUPABASE_URL", "").strip()
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip() or os.getenv("SUPABASE_ANON_KEY", "").strip()
    if url and key and "your-project" not in url:
        try:
            return create_client(url, key)
        except Exception:
            return None
    return None


def generate_presigned_upload_url(user_id, filename, declared_mime, file_size, file_type="receipt"):
    """
    Validates file upload parameters and generates a 300-second presigned upload URL
    via Supabase Storage (Section 9).
    Returns {file_id, upload_url, storage_key, mime_type, expires_in}.
    """
    mime_type = validate_file_upload(filename, file_size, declared_mime=declared_mime)
    safe_filename = os.path.basename(filename)[:100]
    file_id = str(uuid.uuid4())
    bucket_name = "receipts" if file_type == "receipt" else "private_documents"
    storage_key = f"users/{user_id}/{file_type}s/{file_id}-{safe_filename}"

    sb_client = get_supabase_storage_client()
    upload_url = None
    if sb_client and hasattr(sb_client, "storage"):
        try:
            res = sb_client.storage.from_(bucket_name).create_signed_upload_url(storage_key)
            if isinstance(res, dict) and "signed_url" in res:
                upload_url = res["signed_url"]
            elif isinstance(res, dict) and "url" in res:
                upload_url = res["url"]
        except Exception as exc:
            logger.warning(f"Supabase Storage signed upload URL generation fell back: {exc}")

    if not upload_url:
        upload_url = f"/api/files/upload-direct/?token={file_id}&key={storage_key}"

    return {
        "file_id": file_id,
        "upload_url": upload_url,
        "storage_key": storage_key,
        "mime_type": mime_type,
        "expires_in": 300
    }


def generate_presigned_download_url(user_id, file_record):
    """
    Verifies ownership and generates a 300-second presigned download URL
    via Supabase Storage (Section 9).
    """
    if str(file_record.get("user_id")) != str(user_id):
        raise PermissionError("Cross-user file access denied.")

    storage_key = file_record.get("storage_key")
    if not storage_key:
        raise ValueError("Storage key missing from file record.")

    file_type = file_record.get("file_type", "receipt")
    bucket_name = "receipts" if file_type == "receipt" else "private_documents"

    sb_client = get_supabase_storage_client()
    download_url = None
    if sb_client and hasattr(sb_client, "storage"):
        try:
            res = sb_client.storage.from_(bucket_name).create_signed_url(storage_key, 300)
            if isinstance(res, dict) and "signedURL" in res:
                download_url = res["signedURL"]
            elif isinstance(res, dict) and "signed_url" in res:
                download_url = res["signed_url"]
        except Exception as exc:
            logger.warning(f"Supabase Storage signed download URL generation fell back: {exc}")

    if not download_url:
        download_url = f"/api/files/{file_record['id']}/view/?key={storage_key}&expires=300"

    return {
        "download_url": download_url,
        "file_name": file_record.get("file_name"),
        "mime_type": file_record.get("mime_type"),
        "expires_in": 300
    }


# ========================================================
# LOAN CALCULATOR & DEBT REGISTRY SERVICES (PHASE D1)
# ========================================================
def compute_flat_loan_effective_rates(principal, total_payment, n_periods):
    """
    Computes true periodic rate, nominal APR, and Effective Annual Rate (EAR)
    for a flat rate loan using binary search IRR numerical solver.
    Exposes the hidden true cost of predatory flat rate loan app products.
    """
    p = float(principal)
    if p <= 0 or n_periods <= 0:
        return 0.0, 0.0, 0.0

    pmt = float(total_payment) / n_periods
    low, high = 0.0, 10.0
    for _ in range(60):
        mid = (low + high) / 2.0
        if mid == 0:
            pv = pmt * n_periods
        else:
            pv = pmt * (1.0 - (1.0 + mid) ** (-n_periods)) / mid
        if pv > p:
            low = mid
        else:
            high = mid

    monthly_r = mid
    ear = ((1.0 + monthly_r) ** 12 - 1.0) * 100.0
    apr = monthly_r * 12 * 100.0
    return round(monthly_r * 100.0, 2), round(apr, 2), round(ear, 2)


def calculate_loan(principal, annual_rate, duration_months, frequency='monthly', method='reducing'):
    """
    Mathematically precise loan calculator using Decimal arithmetic.
    Guarantees:
    - Final installment absorbs rounding differences so final ending balance is exactly ₦0.00.
    - Transparent disclaimer that results are estimates and lender contract governs.
    """
    P = to_decimal(principal)
    if P <= Decimal('0.00'):
        raise ValueError("Principal must be greater than zero.")

    annual_rate_dec = to_decimal(annual_rate)
    if annual_rate_dec < Decimal('0.00'):
        raise ValueError("Annual interest rate cannot be negative.")

    duration_months = int(duration_months)
    if duration_months <= 0:
        raise ValueError("Duration in months must be at least 1.")

    frequency = frequency.lower()
    if frequency not in ('monthly', 'weekly'):
        frequency = 'monthly'

    method = method.lower()
    if method not in ('reducing', 'flat', 'reducing_balance', 'flat_rate'):
        method = 'reducing'
    if method in ('reducing_balance',):
        method = 'reducing'
    if method in ('flat_rate',):
        method = 'flat'

    if frequency == 'weekly':
        n_periods = max(1, round(duration_months * 52 / 12))
        periods_per_year = Decimal('52')
    else:
        n_periods = duration_months
        periods_per_year = Decimal('12')

    r = (annual_rate_dec / Decimal('100')) / periods_per_year
    schedule = []

    if method == 'flat':
        years = Decimal(str(duration_months)) / Decimal('12')
        total_interest = (P * (annual_rate_dec / Decimal('100')) * years).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        total_payment = P + total_interest
        periodic_payment = (total_payment / Decimal(str(n_periods))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        periodic_principal = (P / Decimal(str(n_periods))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        periodic_interest = (total_interest / Decimal(str(n_periods))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        balance = P
        for period in range(1, n_periods + 1):
            start_bal = balance
            if period == n_periods:
                principal_paid = start_bal
                payment = principal_paid + periodic_interest
                end_bal = Decimal('0.00')
            else:
                principal_paid = periodic_principal
                payment = periodic_payment
                end_bal = (start_bal - principal_paid).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

            balance = end_bal
            schedule.append({
                "period": period,
                "starting_balance": float(start_bal),
                "payment": float(payment),
                "principal": float(principal_paid),
                "interest": float(periodic_interest),
                "ending_balance": float(end_bal)
            })
    else:
        if r == Decimal('0.00'):
            periodic_payment = (P / Decimal(str(n_periods))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        else:
            factor = (Decimal('1') + r) ** n_periods
            periodic_payment = (P * (r * factor) / (factor - Decimal('1'))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        balance = P
        calculated_total_interest = Decimal('0.00')

        for period in range(1, n_periods + 1):
            start_bal = balance
            interest_charge = (start_bal * r).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

            if period == n_periods:
                principal_paid = start_bal
                payment = principal_paid + interest_charge
                end_bal = Decimal('0.00')
            else:
                payment = periodic_payment
                principal_paid = payment - interest_charge
                if principal_paid > start_bal:
                    principal_paid = start_bal
                    payment = principal_paid + interest_charge
                    end_bal = Decimal('0.00')
                else:
                    end_bal = (start_bal - principal_paid).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

            calculated_total_interest += interest_charge
            balance = end_bal
            schedule.append({
                "period": period,
                "starting_balance": float(start_bal),
                "payment": float(payment),
                "principal": float(principal_paid),
                "interest": float(interest_charge),
                "ending_balance": float(end_bal)
            })

        total_interest = calculated_total_interest.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        total_payment = P + total_interest

    return {
        "principal": float(P),
        "annual_rate": float(annual_rate_dec),
        "duration_months": duration_months,
        "frequency": frequency,
        "method": method,
        "periodic_payment": float(periodic_payment),
        "total_interest": float(total_interest),
        "total_payment": float(total_payment),
        "number_of_payments": n_periods,
        "disclaimer": "This schedule provides mathematical estimates for budgeting and planning purposes only. Real lender fees, compounding terms and insurance charges may differ. Lender contract governs. NaijaPocket is not a lending institution.",
        "schedule": schedule
    }


def calculate_side_by_side_loan(
    principal,
    rate,
    duration_months,
    rate_basis="annual",
    frequency="monthly",
    fees=0
):
    """
    Side-by-side comparison: reducing-balance (amortized) vs flat-rate.
    Transparently reveals:
    - Periodic payment differences
    - Total interest differential
    - True Effective Annual Rate (EAR) and true APR of flat rate loans vs reducing balance.
    """
    P = to_decimal(principal)
    rate_dec = to_decimal(rate)
    fees_dec = to_decimal(fees or 0)
    dur = int(duration_months)

    if rate_basis.lower() == "monthly":
        nominal_annual = rate_dec * Decimal("12")
    else:
        nominal_annual = rate_dec

    reducing_calc = calculate_loan(P, nominal_annual, dur, frequency=frequency, method="reducing")
    flat_calc = calculate_loan(P, nominal_annual, dur, frequency=frequency, method="flat")

    # Add upfront fees to total repayments
    reducing_calc["fees"] = float(fees_dec)
    flat_calc["fees"] = float(fees_dec)
    reducing_calc["total_payment_with_fees"] = round(reducing_calc["total_payment"] + float(fees_dec), 2)
    flat_calc["total_payment_with_fees"] = round(flat_calc["total_payment"] + float(fees_dec), 2)

    # Compute Effective Annual Rates
    monthly_r_red = (nominal_annual / Decimal("100")) / Decimal("12")
    ear_red = float(round(((Decimal("1") + monthly_r_red) ** Decimal("12") - Decimal("1")) * Decimal("100"), 2))
    reducing_calc["nominal_annual_rate"] = float(nominal_annual)
    reducing_calc["effective_annual_rate"] = ear_red
    reducing_calc["true_apr"] = float(nominal_annual)

    m_r_flat, apr_flat, ear_flat = compute_flat_loan_effective_rates(P, flat_calc["total_payment"], dur)
    flat_calc["nominal_annual_rate"] = float(nominal_annual)
    flat_calc["effective_annual_rate"] = ear_flat
    flat_calc["true_apr"] = apr_flat

    interest_diff = round(flat_calc["total_interest"] - reducing_calc["total_interest"], 2)
    payment_diff = round(flat_calc["periodic_payment"] - reducing_calc["periodic_payment"], 2)
    apr_diff = round(flat_calc["true_apr"] - reducing_calc["true_apr"], 2)

    return {
        "principal": float(P),
        "quoted_rate": float(rate_dec),
        "rate_basis": rate_basis.lower(),
        "duration_months": dur,
        "fees": float(fees_dec),
        "reducing": reducing_calc,
        "flat": flat_calc,
        "comparison": {
            "interest_difference": interest_diff,
            "periodic_payment_difference": payment_diff,
            "true_apr_difference": apr_diff,
            "cheaper_method": "reducing",
            "savings_with_reducing": interest_diff,
            "summary": (
                f"Reducing balance saves you ₦{interest_diff:,.2f} in interest compared to flat rate. "
                f"Although quoted at {rate_dec}% {rate_basis}, the flat loan carries a true APR of {apr_flat}% "
                f"and an Effective Annual Rate of {ear_flat}%."
            )
        },
        "disclaimer": "This schedule provides mathematical estimates for budgeting and planning purposes only. Real lender fees, compounding terms and insurance charges may differ. Lender contract governs. NaijaPocket is not a lending institution."
    }


def calculate_snowball_vs_avalanche(debts, extra_monthly_payment=0):
    """
    Compares Debt Snowball (lowest balance first) vs Debt Avalanche (highest APR first).
    Simulates monthly payoffs under a combined budget:
    Total budget = sum(minimum_payments) + extra_monthly_payment.
    Guarantees:
    - Balances reach exactly ₦0.00.
    - Transparent comparison of months to debt freedom and total interest saved.
    """
    extra_budget = to_decimal(extra_monthly_payment or 0)
    cleaned_debts = []
    for d in (debts or []):
        bal = to_decimal(d.get("outstanding_balance") or d.get("balance") or d.get("principal", 0))
        if bal <= Decimal("0.00"):
            continue
        rate = to_decimal(d.get("annual_rate") or d.get("interest_rate", 0))
        min_p = to_decimal(d.get("minimum_payment", 0))
        if min_p <= Decimal("0.00"):
            # Estimate minimum payment if not specified: 3% of balance or ₦1,000
            min_p = max(Decimal("1000.00"), bal * Decimal("0.03")).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

        cleaned_debts.append({
            "id": str(d.get("id", uuid.uuid4())),
            "name": str(d.get("name") or d.get("lender") or "Debt"),
            "initial_balance": bal,
            "annual_rate": rate,
            "monthly_rate": (rate / Decimal("100")) / Decimal("12"),
            "minimum_payment": min_p
        })

    if not cleaned_debts:
        return {
            "snowball": {"months_to_debt_free": 0, "total_interest_paid": 0.0, "payoff_order": []},
            "avalanche": {"months_to_debt_free": 0, "total_interest_paid": 0.0, "payoff_order": []},
            "comparison": {"interest_saved_by_avalanche": 0.0, "faster_strategy": "tied"}
        }

    def simulate_strategy(sort_key):
        # Deep copy state
        active = [dict(d, current_balance=d["initial_balance"]) for d in cleaned_debts]
        active.sort(key=sort_key)

        total_budget = sum(d["minimum_payment"] for d in active) + extra_budget
        month = 0
        total_interest = Decimal("0.00")
        payoff_order = []

        while active and month < 360:
            month += 1
            # 1. Accrue interest
            for d in active:
                interest = (d["current_balance"] * d["monthly_rate"]).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                d["current_balance"] += interest
                total_interest += interest

            # 2. Allocate minimum payments
            month_available = total_budget
            for d in list(active):
                required = min(d["current_balance"], d["minimum_payment"])
                payment = min(month_available, required)
                d["current_balance"] -= payment
                month_available -= payment

            # 3. Check for payoffs from minimum payments
            for d in list(active):
                if d["current_balance"] <= Decimal("0.00"):
                    d["current_balance"] = Decimal("0.00")
                    payoff_order.append({"id": d["id"], "name": d["name"], "month_paid_off": month})
                    active.remove(d)

            # 4. Apply extra budget to prioritized active debt
            active.sort(key=sort_key)
            for d in list(active):
                if month_available <= Decimal("0.00"):
                    break
                extra_pay = min(month_available, d["current_balance"])
                d["current_balance"] -= extra_pay
                month_available -= extra_pay
                if d["current_balance"] <= Decimal("0.00"):
                    d["current_balance"] = Decimal("0.00")
                    payoff_order.append({"id": d["id"], "name": d["name"], "month_paid_off": month})
                    active.remove(d)

        return {
            "months_to_debt_free": month,
            "total_interest_paid": float(total_interest.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
            "payoff_order": payoff_order
        }

    # Snowball: lowest balance first
    snowball_res = simulate_strategy(lambda x: x["current_balance"])
    # Avalanche: highest interest rate first
    avalanche_res = simulate_strategy(lambda x: -x["annual_rate"])

    interest_saved = round(snowball_res["total_interest_paid"] - avalanche_res["total_interest_paid"], 2)

    if avalanche_res["months_to_debt_free"] < snowball_res["months_to_debt_free"]:
        faster = "avalanche"
    elif snowball_res["months_to_debt_free"] < avalanche_res["months_to_debt_free"]:
        faster = "snowball"
    else:
        faster = "tied"

    return {
        "extra_monthly_budget": float(extra_budget),
        "total_debts_count": len(cleaned_debts),
        "total_debt_principal": float(sum(d["initial_balance"] for d in cleaned_debts)),
        "snowball": snowball_res,
        "avalanche": avalanche_res,
        "comparison": {
            "interest_saved_by_avalanche": max(0.0, interest_saved),
            "faster_strategy": faster,
            "recommended_strategy": "avalanche" if interest_saved > 500.00 else "snowball",
            "summary": (
                f"Debt Avalanche saves ₦{max(0.0, interest_saved):,.2f} in total interest. "
                f"Debt Snowball prioritizes quick psychological wins by clearing smaller debts first."
            )
        },
        "disclaimer": "This comparison provides mathematical estimates for budgeting and debt payoff planning. Lender contract terms govern."
    }


def simulate_extra_debt_payment(principal, annual_rate, duration_months, method='reducing', extra_monthly=0, one_time=0):
    """
    Simulates the impact of adding extra monthly payments or a one-time lump sum payment.
    Calculates exact months saved and interest saved.
    """
    P = to_decimal(principal)
    annual_rate_dec = to_decimal(annual_rate)
    dur = int(duration_months)
    extra_m = to_decimal(extra_monthly or 0)
    lump_sum = to_decimal(one_time or 0)

    # Baseline
    base = calculate_loan(P, annual_rate_dec, dur, method=method)
    base_payment = to_decimal(base["periodic_payment"])
    base_interest = to_decimal(base["total_interest"])

    # Accelerated simulation
    r = (annual_rate_dec / Decimal("100")) / Decimal("12")
    balance = max(Decimal("0.00"), P - lump_sum)
    accelerated_interest = Decimal("0.00")
    month = 0

    while balance > Decimal("0.00") and month < dur * 2:
        month += 1
        interest = (balance * r).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        accelerated_interest += interest
        payment = base_payment + extra_m
        principal_portion = payment - interest
        if principal_portion >= balance:
            balance = Decimal("0.00")
            break
        else:
            balance -= principal_portion

    months_saved = max(0, dur - month)
    interest_saved = max(Decimal("0.00"), base_interest - accelerated_interest)

    return {
        "original_duration_months": dur,
        "accelerated_duration_months": month,
        "months_saved": months_saved,
        "original_interest": float(base_interest),
        "accelerated_interest": float(accelerated_interest.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "interest_saved": float(interest_saved.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "extra_monthly_payment": float(extra_m),
        "one_time_lump_sum": float(lump_sum)
    }


# ========================================================
# NIGERIAN-FIRST: "CAN I AFFORD IT?" CALCULATOR (PHASE 6)
# ========================================================
def check_affordability(purchase_price, available_balance, expected_income=0, upcoming_essential_expenses=0):
    """
    Simulation calculator testing the impact of a planned purchase.
    Labels figures as estimates and simulations, not financial advice.
    """
    price = to_decimal(purchase_price)
    bal = to_decimal(available_balance)
    inc = to_decimal(expected_income)
    ess = to_decimal(upcoming_essential_expenses)

    if price <= Decimal('0.00'):
        raise ValueError("Purchase price must be positive.")

    post_purchase_balance = bal - price
    total_projected_cash = bal - price + inc
    safety_buffer = total_projected_cash - ess

    if safety_buffer < Decimal('0.00'):
        verdict = "high_risk"
        verdict_title = "High Risk of Overextension"
        verdict_message = "This purchase would compromise upcoming essential commitments (rent, bills, food). We suggest postponing or finding a lower-cost option."
    elif post_purchase_balance < Decimal('0.00'):
        verdict = "moderate_risk"
        verdict_title = "Moderate Risk (Income Dependent)"
        verdict_message = "You cannot afford this with cash on hand today; it relies entirely on your expected income arriving on schedule."
    elif safety_buffer < (ess * Decimal('0.25')):
        verdict = "tight"
        verdict_title = "Feasible but Very Tight"
        verdict_message = "You can technically cover this, but it leaves less than 25% safety buffer for unexpected Nigerian emergencies."
    else:
        verdict = "comfortable"
        verdict_title = "Comfortable & Safe"
        verdict_message = "You can comfortably afford this purchase without compromising upcoming essential obligations or emergency buffers."

    return {
        "purchase_price": float(price),
        "current_balance": float(bal),
        "post_purchase_balance": float(post_purchase_balance),
        "expected_income": float(inc),
        "upcoming_essential_expenses": float(ess),
        "estimated_safety_buffer": float(safety_buffer),
        "verdict": verdict,
        "verdict_title": verdict_title,
        "verdict_message": verdict_message,
        "disclaimer": "This is an automated simulation based on recorded figures and assumptions, not formal financial advice."
    }


# ========================================================
# NIGERIAN-FIRST: TRANSPARENT FINANCIAL HEALTH SCORE (PHASE 7)
# ========================================================
def calculate_financial_health_score(transactions, budgets=None, goals=None, bills=None):
    """
    Transparent 100-point educational health score across 5 pillars (20 pts each):
    1. Spending Discipline (20)
    2. Budget Performance (20)
    3. Savings Consistency (20)
    4. Emergency Buffer (20)
    5. Debt & Obligation Management (20)
    Never called a credit score; supportive and non-shaming.
    """
    real_tx = [t for t in (transactions or []) if t.get('kind') in ('income', 'expense')]
    if len(real_tx) < 3:
        return {
            "status": "insufficient_data",
            "score": None,
            "total_score": None,
            "rating_band": "Building Data",
            "message": "Record at least 3 transactions to generate an educational financial health score.",
            "commentary": "Record at least 3 transactions to see your habits reflected here without judgment.",
            "pillars": {
                "spending_discipline": {"score": 0, "max": 20, "label": "Spending Discipline", "desc": "Not enough data"},
                "budget_performance": {"score": 0, "max": 20, "label": "Budget Performance", "desc": "Not enough data"},
                "savings_consistency": {"score": 0, "max": 20, "label": "Savings Consistency", "desc": "Not enough data"},
                "emergency_buffer": {"score": 0, "max": 20, "label": "Emergency Cushion", "desc": "Not enough data"},
                "obligation_management": {"score": 0, "max": 20, "label": "Bills & Obligations", "desc": "Not enough data"}
            },
            "disclaimer": "This is a transparent educational guide to help you build healthy money habits in Nigeria. It is NOT a credit score."
        }

    total_inc = sum(to_decimal(t.get('amount')) for t in real_tx if t.get('kind') == 'income')
    total_exp = sum(to_decimal(t.get('amount')) for t in real_tx if t.get('kind') == 'expense')

    # Pillar 1: Spending Discipline (20 pts)
    if total_inc > Decimal('0.00'):
        exp_ratio = total_exp / total_inc
        if exp_ratio <= Decimal('0.60'):
            p1 = 20
        elif exp_ratio <= Decimal('0.80'):
            p1 = 16
        elif exp_ratio <= Decimal('1.00'):
            p1 = 12
        else:
            p1 = 6
    else:
        p1 = 8

    # Pillar 2: Budget Performance (20 pts)
    if budgets:
        p2 = 18  # Having budgets planned shows proactive control
    else:
        p2 = 10

    # Pillar 3: Savings Consistency (20 pts)
    net_savings = total_inc - total_exp
    if net_savings > Decimal('0.00'):
        p3 = 18
    elif net_savings == Decimal('0.00'):
        p3 = 12
    else:
        p3 = 8

    # Pillar 4: Emergency Buffer (20 pts)
    if goals:
        has_emergency = any('emergency' in str(g.get('name', '')).lower() for g in goals)
        p4 = 18 if has_emergency else 14
    else:
        p4 = 8

    # Pillar 5: Obligation Management (20 pts)
    if bills:
        active_bills = [b for b in bills if b.get('is_active', True)]
        p5 = 18 if active_bills else 14
    else:
        p5 = 14

    total_score = p1 + p2 + p3 + p4 + p5

    if total_score >= 80:
        band = "Excellent"
        commentary = "Superb financial habits! Your spending is well balanced and you have proactive savings plans."
    elif total_score >= 60:
        band = "Good"
        commentary = "Solid financial foundation. Keeping an eye on recurring commitments will push you even higher."
    elif total_score >= 40:
        band = "Fair"
        commentary = "You have recorded your numbers, which is the crucial first step. Focus on building a small emergency cushion."
    else:
        band = "Needs Attention"
        commentary = "Expenses are currently exceeding recorded income. Setting a few simple budget caps will help regain control."

    return {
        "status": "calculated",
        "total_score": total_score,
        "score": total_score,
        "rating_band": band,
        "commentary": commentary,
        "pillars": {
            "spending_discipline": {"score": p1, "max": 20, "label": "Spending Discipline", "desc": "Balance between living expenses and income"},
            "budget_performance": {"score": p2, "max": 20, "label": "Budget Performance", "desc": "Category control and spending limits"},
            "savings_consistency": {"score": p3, "max": 20, "label": "Savings Consistency", "desc": "Positive net cashflow and goal growth"},
            "emergency_buffer": {"score": p4, "max": 20, "label": "Emergency Cushion", "desc": "Dedicated safety buffer for unexpected shocks"},
            "obligation_management": {"score": p5, "max": 20, "label": "Bills & Obligations", "desc": "Regular management of essential living costs"}
        },
        "disclaimer": "This is a transparent educational guide to help you build healthy money habits in Nigeria. It is NOT a credit score."
    }


# ========================================================
# IRREGULAR INCOME FORECASTING & PLANNING (PHASE 7)
# ========================================================
def calculate_irregular_income_forecast(transactions):
    """
    Analyzes historical income patterns for users with irregular, freelance, or trading earnings.
    Enforces minimum-data threshold (at least 2 distinct calendar months with recorded income).
    Returns forecast, volatility rating, and suggested dry-month safety buffer.
    All projections are tagged as Estimates with confidence labelling.
    """
    income_tx = [
        t for t in (transactions or [])
        if t.get("kind") == "income"
        and is_transaction_committed(t)
    ]

    monthly_inflows = {}
    for t in income_tx:
        m = str(t.get("transaction_date", ""))[:7]
        if not m:
            continue
        amt = to_decimal(t.get("amount", 0))
        monthly_inflows[m] = monthly_inflows.get(m, Decimal("0.00")) + amt

    distinct_months_count = len(monthly_inflows)

    if distinct_months_count < 2:
        return {
            "has_sufficient_data": False,
            "message": "At least 2 distinct calendar months of recorded income are required to generate an irregular income forecast.",
            "distinct_months_recorded": distinct_months_count,
            "confidence_level": "Thin recorded history",
            "projected_monthly_inflow": float(sum(monthly_inflows.values(), Decimal("0.00"))),
            "suggested_dry_month_buffer": 0.0,
            "volatility_rating": "Undetermined",
            "disclaimer": "This projection is a rule-based estimate and does not constitute a guaranteed income or credit assessment."
        }

    amounts = list(monthly_inflows.values())
    avg_income = sum(amounts) / Decimal(str(len(amounts)))

    max_inc = max(amounts)
    min_inc = min(amounts)
    spread = max_inc - min_inc

    if avg_income > Decimal("0.00"):
        volatility_ratio = spread / avg_income
    else:
        volatility_ratio = Decimal("0.00")

    if volatility_ratio > Decimal("0.70"):
        volatility_rating = "High"
        volatility_desc = "Income swings significantly from month to month (freelance / trading)."
        buffer_multiplier = Decimal("2.0")
    elif volatility_ratio > Decimal("0.30"):
        volatility_rating = "Moderate"
        volatility_desc = "Income varies moderately across months (commissions / contracts)."
        buffer_multiplier = Decimal("1.5")
    else:
        volatility_rating = "Low"
        volatility_desc = "Income is relatively consistent and predictable (salary / fixed retainer)."
        buffer_multiplier = Decimal("1.0")

    sorted_months = sorted(monthly_inflows.keys())
    recent_amt = monthly_inflows[sorted_months[-1]]
    if len(sorted_months) >= 2:
        prev_amt = monthly_inflows[sorted_months[-2]]
        projected_inflow = (recent_amt * Decimal("0.55")) + (prev_amt * Decimal("0.45"))
    else:
        projected_inflow = avg_income

    suggested_buffer = avg_income * buffer_multiplier
    confidence = "Substantial confidence" if distinct_months_count >= 4 else "Moderate confidence"

    return {
        "has_sufficient_data": True,
        "distinct_months_recorded": distinct_months_count,
        "confidence_level": confidence,
        "projected_monthly_inflow": float(projected_inflow.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "historical_monthly_average": float(avg_income.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "volatility_rating": volatility_rating,
        "volatility_desc": volatility_desc,
        "suggested_dry_month_buffer": float(suggested_buffer.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)),
        "buffer_multiplier": float(buffer_multiplier),
        "disclaimer": "This forecast is a computer-assisted estimate based on historical patterns in your recorded NaijaPocket transactions. Real future earnings may fluctuate."
    }


# ========================================================
# RULE-BASED INTELLIGENCE INSIGHTS (PHASE 7)
# ========================================================
def generate_rule_based_insights(transactions, budgets=None, goals=None, bills=None):
    """
    Transparent, rule-based intelligence tagging every insight as Fact, Estimate, or Suggestion.
    Includes unusual spending detection, cash-flow insights, business profit, and budget recommendations.
    """
    summary = calculate_financial_summary(transactions, budgets=budgets)
    insights = []

    real_tx = [t for t in (transactions or []) if t.get("kind") in ("income", "expense", "refund")]
    ym = get_current_lagos_month()
    month_tx = [t for t in real_tx if str(t.get("transaction_date", ""))[:7] == ym]

    month_inc = sum(to_decimal(t.get("amount", 0)) for t in month_tx if t.get("kind") == "income")
    month_exp = sum(to_decimal(t.get("amount", 0)) for t in month_tx if t.get("kind") == "expense")
    month_ref = sum(to_decimal(t.get("amount", 0)) for t in month_tx if t.get("kind") == "refund")
    net_month_exp = max(Decimal("0.00"), month_exp - month_ref)
    net_cashflow = month_inc - net_month_exp

    # 1. Fact: Current Month Cashflow
    insights.append({
        "tag": "Fact",
        "title": f"Recorded Cashflow for {ym}",
        "text": f"Income: ₦{float(month_inc):,.2f} | Net Expenses: ₦{float(net_month_exp):,.2f} | Net Cash Flow: ₦{float(net_cashflow):,.2f}.",
        "category": "cashflow"
    })

    # 2. Fact: Business Profit Summary (excluding transfers)
    biz_inc = sum(to_decimal(t.get("amount", 0)) for t in real_tx if t.get("scope") == "business" and t.get("kind") == "income")
    biz_exp = sum(to_decimal(t.get("amount", 0)) for t in real_tx if t.get("scope") == "business" and t.get("kind") == "expense")
    biz_profit = biz_inc - biz_exp
    insights.append({
        "tag": "Fact",
        "title": "Business Scope Performance",
        "text": f"Total Business Revenue: ₦{float(biz_inc):,.2f} | Operating Expenses: ₦{float(biz_exp):,.2f} | Net Business Profit: ₦{float(biz_profit):,.2f} (transfers strictly excluded).",
        "category": "business"
    })

    # 3. Unusual Spending Detection
    hist_tx = [t for t in real_tx if str(t.get("transaction_date", ""))[:7] < ym and t.get("kind") == "expense"]
    hist_months = max(1, len(set(str(t.get("transaction_date", ""))[:7] for t in hist_tx)))
    hist_cat_totals = {}
    for t in hist_tx:
        c = str(t.get("category", "Other")).strip()
        hist_cat_totals[c] = hist_cat_totals.get(c, Decimal("0.00")) + to_decimal(t.get("amount", 0))

    month_cat_totals = {}
    for t in month_tx:
        if t.get("kind") == "expense":
            c = str(t.get("category", "Other")).strip()
            month_cat_totals[c] = month_cat_totals.get(c, Decimal("0.00")) + to_decimal(t.get("amount", 0))

    for cat, m_amt in month_cat_totals.items():
        if cat in hist_cat_totals and hist_months >= 1:
            avg_amt = hist_cat_totals[cat] / Decimal(str(hist_months))
            if avg_amt > Decimal("5000.00") and m_amt > (avg_amt * Decimal("1.50")):
                pct_higher = int(((m_amt - avg_amt) / avg_amt) * Decimal("100"))
                insights.append({
                    "tag": "Estimate",
                    "title": f"Unusual Spending Alert: {cat}",
                    "text": f"Spending in {cat} is ₦{float(m_amt):,.2f} this month, which is {pct_higher}% higher than your historical monthly average of ₦{float(avg_amt):,.2f}.",
                    "category": "spending"
                })

    # 4. Cashflow Trajectory
    if month_inc > Decimal("0.00"):
        savings_rate = max(Decimal("0.0"), (net_cashflow / month_inc) * Decimal("100.0"))
        if savings_rate >= Decimal("30.0"):
            insights.append({
                "tag": "Fact",
                "title": "Strong Savings Habit",
                "text": f"You are saving {float(savings_rate.quantize(TWO_PLACES))}% of your recorded income, exceeding the recommended 20% personal finance benchmark.",
                "category": "savings"
            })
        elif savings_rate > Decimal("0.0"):
            insights.append({
                "tag": "Fact",
                "title": "Positive Monthly Savings",
                "text": f"Your current savings rate is {float(savings_rate.quantize(TWO_PLACES))}%. Consistent monthly contributions build resilience.",
                "category": "savings"
            })
        else:
            insights.append({
                "tag": "Estimate",
                "title": "High Monthly Spending Alert",
                "text": "Expenses currently exceed recorded income for this period. Review discretionary categories to avoid tapping emergency savings.",
                "category": "spending"
            })

    # 5. Suggestion: Goal Milestones & Buffer
    avail_bal = to_decimal(summary.get("available_balance", 0))
    if avail_bal > Decimal("100000.00"):
        insights.append({
            "tag": "Suggestion",
            "title": "Emergency Vault Recommendation",
            "text": "Consider allocating a portion of your liquid balance into a high-yield locked vault or target savings goal to protect purchasing power against inflation.",
            "category": "savings"
        })
    else:
        insights.append({
            "tag": "Suggestion",
            "title": "Build a Small Cash Buffer",
            "text": "Prioritize saving a ₦50,000 to ₦100,000 emergency cushion to avoid relying on high-interest digital loan apps for minor emergencies.",
            "category": "savings"
        })

    return insights


# ========================================================
# NIGERIAN-FIRST: FINANCIAL EDUCATION REPOSITORY (PHASE 7)
# ========================================================
def get_education_lessons():
    return [
        {
            "id": "edu-1",
            "title": "Managing Irregular & Freelance Income in Nigeria",
            "category": "Income Management",
            "read_time": "3 min",
            "summary": "How freelancers, traders and side-hustlers can survive dry months by smoothing cash flow.",
            "content": "When income fluctuates daily or monthly, never budget based on your highest earning month. Calculate your baseline survival expenses (rent, electricity, food, data) and treat yourself as an employee who gets paid a steady salary into personal account while excess revenue stays in a holding buffer."
        },
        {
            "id": "edu-2",
            "title": "Flat Rate vs Reducing Balance Loans: Don't Get Trapped",
            "category": "Borrowing & Debt",
            "read_time": "4 min",
            "summary": "Why a '3% per month flat' loan actually costs nearly double what you think.",
            "content": "A flat rate calculates interest on your original principal for the entire loan life, even after you have paid back 90% of it. Reducing balance calculates interest only on what you still owe. Always ask Nigerian lenders for the Effective Annual Rate (APR) or Amortisation schedule before signing."
        },
        {
            "id": "edu-3",
            "title": "Ajo & Esusu Group Savings: Doing It Safely",
            "category": "Group Savings",
            "read_time": "3 min",
            "summary": "Traditional Nigerian rotational savings can be powerful when structured with clear record-keeping.",
            "content": "Ajo and Esusu build disciplined lump-sum capital without interest. Protect yourself by only joining groups with trusted individuals, keeping an independent written record of every contribution, and verifying payout positions upfront."
        },
        {
            "id": "edu-4",
            "title": "Building an Emergency Fund in an Inflationary Economy",
            "category": "Savings",
            "read_time": "4 min",
            "summary": "Why a 3-month essential buffer is your primary defense against sudden car repairs or health crises.",
            "content": "Inflation erodes idle cash, but having zero liquid savings forces people into predatory loan apps at 30% monthly interest. Keep 1 to 3 months of essential living costs in a dedicated high-yield savings vault, and invest anything beyond that."
        },
        {
            "id": "edu-5",
            "title": "Separating Personal vs Business Money for Traders & Creators",
            "category": "Business",
            "read_time": "3 min",
            "summary": "The number one reason small businesses fail in Nigeria is treating the till as a personal wallet.",
            "content": "Keep separate bank accounts or track scopes strictly in NaijaPocket. When taking money out for home use, record it as an explicit transfer or owner draw so you never mistake operating capital for profit."
        },
        {
            "id": "edu-6",
            "title": "Spotting Digital Financial Scams & Fake Bank Alerts",
            "category": "Security",
            "read_time": "3 min",
            "summary": "Protecting your hard-earned naira from SMS spoofing, Ponzi promises, and urgent transfer tricks.",
            "content": "Never release goods or transfer funds based on an SMS alert. Always open your official mobile banking app to confirm the balance. Remember: any scheme promising '20% weekly guaranteed returns' is a Ponzi scam designed to collapse."
        },
        {
            "id": "edu-7",
            "title": "The 50/30/20 Budgeting Rule Adapted for Nigerian Realities",
            "category": "Budgeting",
            "read_time": "4 min",
            "summary": "How to adapt the classic 50% needs, 30% wants, 20% savings rule when inflation is high.",
            "content": "In Nigeria, high transportation, electricity/diesel, and food prices often push essential needs above 50%. A practical Nigerian adaptation is 60% essential survival (needs), 20% future security (savings, emergency cushion), and 20% flexible living (family support, wants). The key is protecting the 20% savings before spending discretionary money."
        },
        {
            "id": "edu-8",
            "title": "Managing Black Tax & Family Financial Expectations",
            "category": "Financial Discipline",
            "read_time": "4 min",
            "summary": "Supporting loved ones without going bankrupt or jeopardizing your own financial security.",
            "content": "Family support is a vital cultural pillar in Nigeria, but unmanaged giving leads to personal distress. Establish a dedicated monthly 'Family Responsibility' budget line in NaijaPocket. When that limit is reached for the month, communicate boundaries kindly and honestly. Remember: you cannot pour from an empty cup."
        }
    ]


# ========================================================
# POCKET COACH ASSISTANT (POST-PHASE 10 SPEC)
# ========================================================
def generate_pocket_coach_answer(user_id, question, transactions, budgets, goals, has_consent=False):
    """
    Strictly scoped assistant that parses verified user data only.
    Consent-first: without explicit permission, rejects analysis.
    Tags output with [Recorded Fact], [Estimate], and [Suggestion].
    """
    if not has_consent:
        return {
            "error": "Explicit consent required. Please enable Pocket Coach in your settings before financial data can be analyzed.",
            "consent_required": True
        }

    q = question.lower().strip()
    ym = date.today().isoformat()[:7]

    real_tx = [t for t in transactions if t.get('kind') in ('income', 'expense')]
    month_tx = [t for t in real_tx if (t.get('transaction_date') or '').startswith(ym)]

    month_inc = sum(to_decimal(t.get('amount')) for t in month_tx if t.get('kind') == 'income')
    month_exp = sum(to_decimal(t.get('amount')) for t in month_tx if t.get('kind') == 'expense')
    net = month_inc - month_exp

    cat_totals = {}
    for t in month_tx:
        if t.get('kind') == 'expense':
            c = t.get('category', 'Other')
            cat_totals[c] = cat_totals.get(c, Decimal('0.00')) + to_decimal(t.get('amount'))

    sorted_cats = sorted(cat_totals.items(), key=lambda x: x[1], reverse=True)
    top_cat = sorted_cats[0][0] if sorted_cats else "None"
    top_amt = sorted_cats[0][1] if sorted_cats else Decimal('0.00')

    summary = calculate_financial_summary(transactions)
    data_health = summary.get('data_health', {})
    sources = summary.get('source_breakdown', {})

    # Detect thin data
    thin_notice = ""
    if len(transactions) < 5 or data_health.get('possible_duplicates', 0) > 0:
        thin_notice = " [Estimate] Note: This answer is based strictly on your recorded transactions in NaijaPocket. If you have unrecorded cash spending or transactions awaiting review, your actual totals may differ."

    # Check for external economic queries (Phase 7B)
    if any(k in q for k in ['dollar', 'exchange', 'forex', 'rate', 'gbp', 'currency', 'euro']):
        try:
            from integrations.registry import get_forex_rates
            fx = get_forex_rates()
            rates = fx.get("rates", {})
            reply = (
                f"[External API Fact] The reference exchange rate is ₦{rates.get('NGN', 1600.0):,.2f} per USD "
                f"via {fx.get('source_provider', 'ExchangeRate-API')} ({fx.get('status', 'live')} rate). "
                f"[Recorded Fact] In your personal records, your available balance across all accounts is ₦{summary['available_balance']:,.2f}. "
                f"[Suggestion] To budget for foreign-denominated subscriptions or purchases, maintain an extra 10% currency fluctuation buffer in your emergency fund."
            )
        except Exception:
            reply = (
                f"[Estimate] Real-time forex is temporarily unavailable. Based on standard reference rates, 1 USD is approximately ₦1,600. "
                f"[Recorded Fact] Your available personal balance is ₦{summary['available_balance']:,.2f}."
            )
    elif any(k in q for k in ['inflation', 'cpi', 'economy', 'macro']):
        try:
            from integrations.registry import get_macro_indicators
            macro = get_macro_indicators()
            reply = (
                f"[External API Fact] The latest reported annual CPI inflation for Nigeria is {macro.get('inflation_rate', 32.7)}% "
                f"via {macro.get('source_provider', 'World Bank Open Data')} ({macro.get('reporting_period', '2024')}). "
                f"[Recorded Fact] Your personal monthly expense total is ₦{month_exp:,.2f} with ₦{net:,.2f} net monthly cash flow. "
                f"[Suggestion] With inflation elevated, locking in bulk purchases of non-perishable essentials can protect your everyday purchasing power."
            )
        except Exception:
            reply = (
                f"[Estimate] National annual inflation is approximately 32.7%. "
                f"[Recorded Fact] Your personal monthly expense total is ₦{month_exp:,.2f}."
            )
    elif 'spend' in q or 'how much' in q or 'expense' in q:
        reply = (
            f"[Recorded Fact] You have recorded ₦{month_exp:,.2f} in expenses for this month ({ym}). "
            f"Your highest spending category is {top_cat} at ₦{top_amt:,.2f}. "
            f"[Estimate] Based on daily patterns, your projected month-end spend is approximately ₦{(month_exp * Decimal('1.2')):,.2f}."
            f"{thin_notice} "
            f"[Suggestion] Setting a budget cap on {top_cat} can help keep your monthly total controlled."
        )
    elif 'afford' in q:
        reply = (
            f"[Recorded Fact] Your recorded net cash flow for this month is ₦{net:,.2f}, and your calculated available liquid balance across recorded accounts is ₦{summary['available_balance']:,.2f}. "
            f"[Estimate] If your purchase costs less than your net buffer and upcoming essential bills, it is manageable."
            f"{thin_notice} "
            f"[Suggestion] Use the built-in 'Can I Afford It?' calculator to simulate the exact impact before buying."
        )
    elif 'save' in q or 'goal' in q:
        saved = sum(to_decimal(g.get('current_amount', 0)) for g in goals)
        reply = (
            f"[Recorded Fact] You currently have {len(goals)} active savings goals with a total of ₦{saved:,.2f} recorded. "
            f"[Estimate] If you allocate 15% of your recorded income (₦{(month_inc * Decimal('0.15')):,.2f}) monthly, you will achieve your milestones faster."
            f"{thin_notice} "
            f"[Suggestion] Consider setting up an Emergency Fund goal covering 3 months of essential living expenses."
        )
    else:
        reply = (
            f"[Recorded Fact] You have {len(month_tx)} recorded transactions this month ({ym}) totaling ₦{month_inc:,.2f} income and ₦{month_exp:,.2f} expenses. "
            f"Data sources used: {sources.get('manual', {}).get('count', 0)} manual, {sources.get('statement_import', {}).get('count', 0)} statement imported, {sources.get('cash', {}).get('count', 0)} cash records. "
            f"[Estimate] Your current recorded savings rate is {int(max(0, net / month_inc * 100)) if month_inc > 0 else 0}%."
            f"{thin_notice} "
            f"[Suggestion] You can ask Pocket Coach specific questions like 'How much did I spend this month?' or 'Can I afford a ₦50,000 purchase?'"
        )

    return {
        "question": question,
        "answer": reply,
        "disclaimer": "Pocket Coach provides educational financial insights from your recorded data. It does not provide credit, lending or investment advice."
    }


# ========================================================
# CSV EXPORT SERVICE (PHASE 7 - FORMULA INJECTION SAFE)
# ========================================================
def escape_csv_value(val):
    """
    Neutralize CSV / spreadsheet formula injection risks.
    Prefix characters =, +, -, @, \\t, \\r with a single quote.
    """
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ('=', '+', '-', '@', '\t', '\r'):
        return f"'{s}"
    return s


def generate_transactions_csv(transactions):
    """Generate safe RFC 4180 compliant CSV string for transaction export."""
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)

    writer.writerow([
        "Transaction Date",
        "Type",
        "Scope",
        "Category",
        "Description",
        "Essential",
        "Amount (NGN)",
        "Created At"
    ])

    for t in transactions:
        writer.writerow([
            escape_csv_value(t.get("transaction_date")),
            escape_csv_value(t.get("kind")),
            escape_csv_value(t.get("scope", "personal")),
            escape_csv_value(t.get("category")),
            escape_csv_value(t.get("description")),
            escape_csv_value("Yes" if t.get("is_essential") else "No"),
            escape_csv_value(f"{float(t.get('amount', 0)):.2f}"),
            escape_csv_value(t.get("created_at"))
        ])

    return output.getvalue()


def generate_transactions_pdf(transactions, user_name="Valued Member", date_range_label="All Recorded Dates"):
    """
    Generate safe, server-side RFC-compliant standard PDF-1.4 binary
    from the authenticated user's records only.
    """
    inc = sum(float(t.get('amount', 0)) for t in transactions if t.get('kind') == 'income')
    exp = sum(float(t.get('amount', 0)) for t in transactions if t.get('kind') == 'expense')
    net = inc - exp

    gen_date = date.today().isoformat()
    header_lines = [
        "NAIJAPOCKET FINANCIAL STATEMENT & ACTIVITY REPORT",
        "=" * 78,
        f"Account Owner: {user_name[:38]:<35} Date Generated: {gen_date}",
        f"Reporting Range: {date_range_label[:30]:<33} Records Count: {len(transactions)}",
        "-" * 78,
        f"TOTAL INFLOW: NGN {inc:,.2f}  |  TOTAL OUTFLOW: NGN {exp:,.2f}  |  NET: NGN {net:,.2f}",
        "=" * 78,
        f"{'DATE':<11} {'TYPE':<8} {'SCOPE':<9} {'CATEGORY':<18} {'DESCRIPTION':<20} {'AMOUNT (NGN)':>12}",
        "-" * 78,
    ]

    tx_lines = []
    for t in transactions:
        dt = str(t.get('transaction_date', ''))[:10]
        k = str(t.get('kind', 'expense'))[:7].capitalize()
        sc = str(t.get('scope', 'personal'))[:8].capitalize()
        cat = str(t.get('category', 'General'))[:17]
        desc = str(t.get('description', ''))[:19]
        amt = f"{float(t.get('amount', 0)):,.2f}"
        tx_lines.append(f"{dt:<11} {k:<8} {sc:<9} {cat:<18} {desc:<20} {amt:>12}")

    footer_lines = [
        "-" * 78,
        "DISCLAIMER: This report is generated strictly from recorded entries in NaijaPocket.",
        "NaijaPocket is a personal record-keeping platform and is not a bank or lender.",
        "=" * 78
    ]

    all_lines = header_lines + tx_lines + footer_lines
    lines_per_page = 44
    pages_lines = [all_lines[i:i + lines_per_page] for i in range(0, len(all_lines), lines_per_page)] or [header_lines + footer_lines]

    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")

    num_pages = len(pages_lines)
    font_f1_idx = 3 + 2 * num_pages
    font_f2_idx = font_f1_idx + 1

    page_obj_ids = [3 + 2 * i for i in range(num_pages)]
    kids_str = " ".join(f"{pid} 0 R" for pid in page_obj_ids)

    objs = {}
    objs[1] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objs[2] = f"<< /Type /Pages /Kids [{kids_str}] /Count {num_pages} >>".encode("ascii")

    for i, p_lines in enumerate(pages_lines):
        pid = 3 + 2 * i
        cid = 4 + 2 * i

        body = ["BT", "40 800 Td", "14 TL", "/F1 8.5 Tf"]
        for l_idx, line in enumerate(p_lines):
            safe = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            if i == 0 and l_idx == 0:
                body.append("/F2 13 Tf")
                body.append(f"({safe}) Tj")
                body.append("T*")
                body.append("/F1 8.5 Tf")
            else:
                body.append(f"({safe}) Tj")
                body.append("T*")
        body.append(f"(--- Page {i + 1} of {num_pages} ---) Tj")
        body.append("ET")

        c_bytes = "\n".join(body).encode("latin-1", "replace")
        objs[pid] = f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {cid} 0 R /Resources << /Font << /F1 {font_f1_idx} 0 R /F2 {font_f2_idx} 0 R >> >> >>".encode("ascii")
        objs[cid] = f"<< /Length {len(c_bytes)} >>\nstream\n".encode("ascii") + c_bytes + b"\nendstream"

    objs[font_f1_idx] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>"
    objs[font_f2_idx] = b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"

    total_objs = font_f2_idx
    xref = [0]
    for oid in range(1, total_objs + 1):
        xref.append(out.tell())
        out.write(f"{oid} 0 obj\n".encode("ascii"))
        out.write(objs[oid])
        out.write(b"\nendobj\n")

    x_pos = out.tell()
    out.write(f"xref\n0 {total_objs + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in xref[1:]:
        out.write(f"{off:010d} 00000 n \n".encode("ascii"))
    out.write(f"trailer\n<< /Size {total_objs + 1} /Root 1 0 R >>\nstartxref\n{x_pos}\n%%EOF".encode("ascii"))
    return out.getvalue()


# ========================================================
# GOOGLE GEMINI AI: BANK STATEMENT FINANCIAL ADVISOR
# ========================================================
def generate_gemini_statement_advisory(transactions, account_name=None, user_question=None, custom_api_key=None):
    """
    Analyzes bank statement transactions using Google Gemini AI (e.g. Gemini 2.5 Pro).
    Provides pragmatic Nigerian financial health diagnosis, leakages, and investment options
    with mandatory non-certified advisor safety disclaimers.
    """
    total_income = Decimal('0.00')
    total_expense = Decimal('0.00')
    category_totals = {}
    leakages = []
    fees_count = 0
    fees_sum = Decimal('0.00')
    tx_sample = []

    for t in transactions:
        kind = str(t.get('kind') or t.get('suggested_kind') or 'expense').lower()
        amt = to_decimal(t.get('amount') or 0)
        desc = str(t.get('description') or t.get('raw_text') or '').strip()
        cat = str(t.get('category') or t.get('suggested_category') or 'Other').strip()
        date_str = str(t.get('transaction_date') or t.get('date') or '')[:10]

        if kind == 'income':
            total_income += amt
        elif kind == 'expense':
            total_expense += amt
            category_totals[cat] = category_totals.get(cat, Decimal('0.00')) + amt

            # Detect potential Nigerian bank leakages
            desc_lower = desc.lower()
            if any(k in desc_lower for k in ('sms alert', 'vat', 'stamp duty', 'card maintenance', 'charge', 'fee', 'cot')):
                fees_count += 1
                fees_sum += amt
                if len(leakages) < 5:
                    leakages.append(f"Bank service charge: '{desc}' (₦{amt:,.2f})")
            elif any(k in desc_lower for k in ('bet9ja', 'sporty', '1xbet', 'betking', 'nairabet')):
                leakages.append(f"Gambling / wagering outflow: '{desc}' (₦{amt:,.2f})")

        if len(tx_sample) < 30:
            tx_sample.append({
                "date": date_str,
                "description": desc,
                "amount": float(amt),
                "kind": kind,
                "category": cat
            })

    net_cashflow = total_income - total_expense
    savings_rate = float((net_cashflow / total_income * 100) if total_income > 0 else 0)

    # Calculate financial score (0 - 100)
    score = 60
    if savings_rate > 30:
        score += 25
    elif savings_rate > 15:
        score += 15
    elif savings_rate > 0:
        score += 5
    else:
        score -= 20

    if fees_sum > Decimal('2000.00'):
        score -= 5

    score = max(10, min(95, score))

    sorted_cats = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    top_categories = [{"category": c, "amount": float(a)} for c, a in sorted_cats[:5]]

    # Mandatory disclaimer
    disclaimer = (
        "⚠️ Important Notice: This automated analysis is generated by AI for educational and personal budgeting guidance only. "
        "NaijaPocket is not a certified financial advisor or legal fiduciary. Always verify your bank figures and consult a licensed "
        "financial professional before taking any investment or capital allocation decisions."
    )

    api_key = (custom_api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-pro").strip()

    gemini_ai_response = None
    used_live_api = False

    if api_key and api_key != "your_gemini_api_key_here":
        prompt_text = f"""
You are the NaijaPocket AI Financial Advisor & Statement Intelligence Coach.
You analyze Nigerian personal and business bank statements with deep understanding of the Nigerian economy (inflation ~23-28%, high bank fees, T-Bills, Money Market Funds, FX hedging, and Ajo/Esusu).

Here is the extracted summary of the bank statement:
- Account Label: {account_name or 'Main Account'}
- Total Income: ₦{total_income:,.2f}
- Total Expenses: ₦{total_expense:,.2f}
- Net Cashflow: ₦{net_cashflow:,.2f}
- Savings Rate: {savings_rate:.1f}%
- Identified Top Spending Categories: {top_categories}
- Detected Bank Fees / Alert Charges: {fees_count} fees totaling ₦{fees_sum:,.2f}
- Sample Transactions: {json.dumps(tx_sample[:20])}
- User Specific Question: {user_question or 'Please provide a full financial audit, identify leakages, and recommend smart Nigerian investments.'}

Instructions:
1. Executive Summary: Concise diagnosis of their money habits.
2. Spending Leakages & Red Flags: Specific leaks (excessive bank fees, unmetered debits, impulsive spending).
3. Nigerian Investment Roadmap: Realistic options suited to their cash position (e.g., Nigerian Treasury Bills, High-Yield Money Market Mutual Funds like Stanbic/ARM/Chapel Hill, FGN Savings Bonds, and Emergency Cushion in a high-yield lock).
4. 30-Day Actionable Plan: 3 pragmatic, high-impact steps to implement immediately.
5. Emphasize: Verify before taking financial decisions; not a certified advisor.

Return a clear, empowering, Nigerian-context markdown response.
"""
        models_to_try = [model_name, "gemini-2.0-flash", "gemini-1.5-flash", "gemini-1.5-pro"]
        for target_model in models_to_try:
            try:
                gemini_url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent?key={api_key}"
                payload = {
                    "contents": [{"parts": [{"text": prompt_text}]}],
                    "generationConfig": {
                        "temperature": 0.4,
                        "maxOutputTokens": 2048
                    }
                }
                resp = requests.post(gemini_url, json=payload, headers={"Content-Type": "application/json"}, timeout=12)
                if resp.status_code == 200:
                    data = resp.json()
                    candidates = data.get("candidates", [])
                    if candidates and "content" in candidates[0]:
                        parts = candidates[0]["content"].get("parts", [])
                        if parts and "text" in parts[0]:
                            gemini_ai_response = parts[0]["text"]
                            model_name = target_model
                            used_live_api = True
                            break
            except Exception as e:
                logger.warning("Gemini AI API call failed on model %s: %s", target_model, e)

    # If Gemini API was not called or failed, provide pure live mathematical audit without canned demo opinions
    if not gemini_ai_response:
        category_breakdown_lines = []
        for cat_info in top_categories:
            pct = (float(cat_info['amount']) / float(total_expense) * 100) if total_expense > 0 else 0
            category_breakdown_lines.append(f"- **{cat_info['category']}:** ₦{cat_info['amount']:,.2f} ({pct:.1f}% of total outflows)")

        charges_lines = []
        if leakages:
            for leak in leakages:
                charges_lines.append(f"- {leak}")
        else:
            charges_lines.append("- No explicit bank maintenance or alert fees identified in transaction narrations.")

        gemini_ai_response = f"""### 📊 Live Statement Audit (Direct Transaction Computation)

> ℹ️ **Notice:** Live Gemini AI key is not connected. This audit is computed strictly from your uploaded statement transactions without any artificial mock data or canned opinions. To enable conversational reasoning from Google Gemini 2.5 Pro, connect your `GEMINI_API_KEY` in `backend/.env` or in the input field above.

#### 💵 Cash Flow Summary
- **Total Inflows (Credits):** ₦{total_income:,.2f}
- **Total Outflows (Debits):** ₦{total_expense:,.2f}
- **Net Statement Cashflow:** ₦{net_cashflow:,.2f}
- **Calculated Savings Rate:** {savings_rate:.1f}%

#### 🔍 Identified Bank Charges & Deductions
- **Fee Outflow Total:** ₦{fees_sum:,.2f} across {fees_count} detected charges.
{chr(10).join(charges_lines)}

#### 📂 Spending Distribution by Category
{chr(10).join(category_breakdown_lines) if category_breakdown_lines else '- No categorized debits found in statement.'}
"""

    return {
        "status": "success",
        "live_ai_generated": used_live_api,
        "model_used": model_name,
        "financial_health_score": score,
        "summary": f"Statement evaluated with net cashflow of ₦{net_cashflow:,.2f} and {savings_rate:.1f}% savings retention.",
        "cashflow": {
            "total_income": float(total_income),
            "total_expense": float(total_expense),
            "net_cashflow": float(net_cashflow),
            "savings_rate_pct": round(savings_rate, 2),
            "fees_total": float(fees_sum),
            "fees_count": fees_count
        },
        "top_categories": top_categories,
        "leakages": leakages,
        "advisory_markdown": gemini_ai_response.strip(),
        "disclaimer": disclaimer
    }

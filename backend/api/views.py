import os
import sys
import json
import uuid
import time
import jwt
import re
import hashlib
import logging
import zoneinfo
from types import SimpleNamespace
from decimal import Decimal, ROUND_HALF_UP
TWO_PLACES = Decimal("0.01")

logger = logging.getLogger(__name__)
from datetime import date, datetime, timezone
from django.conf import settings
from django.http import JsonResponse, HttpResponse
from django.contrib.auth.hashers import make_password, check_password
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.throttling import AnonRateThrottle
from rest_framework.response import Response
from rest_framework import status
from rest_framework.exceptions import AuthenticationFailed

from .services import (
    db_client,
    verify_token,
    brevo_send,
    to_decimal,
    log_audit,
    calculate_loan,
    calculate_side_by_side_loan,
    calculate_snowball_vs_avalanche,
    simulate_extra_debt_payment,
    compute_flat_loan_effective_rates,
    check_affordability,
    calculate_financial_health_score,
    get_education_lessons,
    generate_pocket_coach_answer,
    generate_transactions_csv,
    calculate_financial_summary,
    calculate_budget_performance,
    evaluate_and_record_budget_alerts,
    get_budget_period_bounds,
    is_in_quiet_hours,
    generate_budget_recommendations,
    calculate_bills_summary,
    get_current_lagos_month,
    reconcile_account,
    get_storage_status,
    generate_gemini_statement_advisory,
    calculate_goal_progress,
    calculate_ajo_payout_date,
    calculate_ajo_summary,
    calculate_emergency_fund_plan,
    calculate_irregular_income_forecast,
    generate_rule_based_insights,
    generate_transactions_pdf,
    get_user_notification_preferences,
    update_user_notification_preferences,
    send_notification_email,
    render_email_template,
    create_in_app_notification,
    log_notification_delivery,
    detect_real_mime_type,
    validate_file_upload,
    generate_presigned_upload_url,
    generate_presigned_download_url,
    is_transaction_committed
)
from .statement_parser import (
    parse_csv_statement,
    parse_pdf_statement,
    parse_excel_statement,
    parse_ofx_statement,
    parse_mt940_statement,
    parse_camt053_statement,
    parse_universal_statement,
    reconcile_statement_account,
    reconcile_multi_account_statement,
    verify_direction_and_balance_chain,
    detect_institution_name,
    detect_statement_currency,
    ScannedPDFError,
    PasswordProtectedPDFError,
    StatementParseError,
    ColumnMappingRequiredError,
    compute_transaction_fingerprint,
    clean_description_pattern,
    get_supported_formats_matrix,
    mask_account_identifier
)
from .education_service import (
    LAUNCH_GUIDES,
    GUIDES_BY_SLUG,
    STANDARD_DISCLAIMER,
    evaluate_guide_calculator,
    get_user_progress_map,
    toggle_user_bookmark,
    update_user_progress
)


def save_user_category_rule(user_id, description, category, kind='expense', type_label=None):
    if not user_id or not description or not category or category == "Needs review":
        return
    pattern = clean_description_pattern(description)
    if not pattern or len(pattern) < 3:
        return
    db = db_client()
    try:
        existing = db.table("user_category_rules").select("*").eq("user_id", user_id).eq("pattern", pattern).execute().data
        if existing:
            db.table("user_category_rules").update({
                "category": category,
                "kind": kind,
                "type_label": type_label or kind
            }).eq("id", existing[0]["id"]).execute()
        else:
            db.table("user_category_rules").insert({
                "user_id": user_id,
                "pattern": pattern,
                "category": category,
                "kind": kind,
                "type_label": type_label or kind
            }).execute()
    except Exception as e:
        logger.warning(f"Could not save user category rule: {e}")


def health(request):
    return JsonResponse({"status": "ok", "app": "NaijaPocket API"})


def user_for(request):
    """Verify Supabase Bearer JWT and return authenticated user object."""
    h = request.headers.get("Authorization", "")
    if not h.startswith("Bearer "):
        raise AuthenticationFailed("Supabase Bearer token required")
    token = h.split(" ", 1)[1].strip()
    if not token:
        raise AuthenticationFailed("Supabase Bearer token required")

    # Strictly reject any demo / explorer / bypass tokens (Rule 0.6 & Rule 0.11)
    if token in ("demo-bypass-token", "demo-token", "explorer-token"):
        raise AuthenticationFailed("Explorer/demo bypass mode is completely disabled.")

    # Test tokens - strictly disallowed outside testing / local debug
    if token.startswith("test-user-"):
        if not settings.DEBUG and not getattr(settings, "TESTING", False):
            raise AuthenticationFailed("Test tokens not allowed in production")
        uid = token.replace("test-user-", "")
        return SimpleNamespace(
            id=uid,
            email=f"user_{uid[:8]}@naijapocket.ng",
            user_metadata={"full_name": f"Test User {uid[:8]}"}
        )

    return verify_token(token)


def custom_exception_handler(exc, context):
    """
    Ensures that authentication failures return HTTP 401 Unauthorized with standard
    RFC 6750 WWW-Authenticate header rather than default 403 (Phase X1: Security baseline).
    """
    from rest_framework.views import exception_handler
    from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated
    response = exception_handler(exc, context)
    if response is not None and isinstance(exc, (AuthenticationFailed, NotAuthenticated)):
        response.status_code = 401
        response.headers["WWW-Authenticate"] = 'Bearer realm="api"'
    return response


def generate_user_jwt(user_id, email, full_name):
    secret = os.environ.get("DJANGO_SECRET_KEY", "myedah21d@#(d-b+en2v*!g9(!c_+g^ne)!u+y=ibmz4bu==8!")
    payload = {
        "sub": str(user_id),
        "email": email,
        "user_metadata": {"full_name": full_name},
        "role": "authenticated",
        "exp": int(time.time()) + (30 * 86400)
    }
    return jwt.encode(payload, secret, algorithm="HS256")


class AuthRateThrottle(AnonRateThrottle):
    scope = "auth"
    rate = "10/minute"


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthRateThrottle])
def auth_register_view(request):
    """
    User registration endpoint (Phase P1: Password UX & Security).
    Enforces min 8 characters with letters and numbers, requires Terms/Privacy consent,
    stores timestamped consent record in user_consents table, and hashes password locally.
    """
    data = request.data or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", "")).strip()
    full_name = str(data.get("full_name", "")).strip() or email.split("@")[0].capitalize()
    terms_consent = data.get("terms_consent")
    policy_version = str(data.get("policy_version", "2026.1"))
    consented_at = str(data.get("consented_at") or datetime.now(timezone.utc).isoformat())

    if not email or "@" not in email:
        return Response({"error": "A valid email address is required."}, status=400)

    # Phase P1: Strength rule - min 8 chars, letter + number
    if not password or len(password) < 8:
        return Response({"error": "Password must be at least 8 characters long and contain both letters and numbers."}, status=400)
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return Response({"error": "Password must be at least 8 characters long and contain both letters and numbers."}, status=400)

    # Phase P1: Terms/Privacy consent requirement
    if not terms_consent:
        return Response({"error": "Terms of Service and Privacy Policy consent is required."}, status=400)

    import hashlib
    user_id = str(uuid.UUID(hashlib.md5(email.encode("utf-8")).hexdigest()))

    # Phase P1: Store consent record in user_consents table with timestamp & policy version
    ip_address = request.META.get("HTTP_X_FORWARDED_FOR", request.META.get("REMOTE_ADDR", ""))
    user_agent = str(request.META.get("HTTP_USER_AGENT", ""))[:255]
    try:
        db = db_client()
        db.table("user_consents").insert({
            "user_id": user_id,
            "email": email,
            "terms_consent": True,
            "policy_version": policy_version,
            "consented_at": consented_at,
            "ip_address": ip_address,
            "user_agent": user_agent,
            "created_at": datetime.now(timezone.utc).isoformat()
        }).execute()
    except Exception:
        pass

    # Store user locally with secure hashed password for password verification
    try:
        db = db_client()
        db.table("auth_users").upsert({
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "password_hash": make_password(password),
            "updated_at": datetime.now(timezone.utc).isoformat()
        }).execute()
    except Exception:
        pass

    if not getattr(settings, "TESTING", False):
        try:
            from .auth_admin import create_supabase_auth_user
            create_supabase_auth_user(email=email, password=password, full_name=full_name)
        except Exception:
            pass

    try:
        db = db_client()
        db.table("user_financial_profiles").upsert({
            "user_id": user_id,
            "profile_type": "general",
            "updated_at": datetime.now(timezone.utc).isoformat()
        }).execute()
    except Exception:
        pass

    token = generate_user_jwt(user_id, email, full_name)
    return Response({
        "token": token,
        "user": {
            "id": user_id,
            "email": email,
            "full_name": full_name
        }
    }, status=201)


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([AuthRateThrottle])
def auth_login_view(request):
    """
    User login endpoint (Phase P1: Non-leaky authentication).
    Returns generic 401 'Invalid email or password.' on any failure
    without revealing whether an email exists.
    """
    data = request.data or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", "")).strip()

    generic_error = "Invalid email or password."

    # Non-leaky validation: never reveal if email is missing vs invalid vs password wrong
    if not email or "@" not in email or not password:
        return Response({"error": generic_error}, status=401)

    import hashlib
    user_id = str(uuid.UUID(hashlib.md5(email.encode("utf-8")).hexdigest()))
    full_name = email.split("@")[0].capitalize()

    # 1. Check Supabase if configured
    if not getattr(settings, "TESTING", False):
        try:
            from supabase import create_client
            sb_anon = create_client(os.environ["SUPABASE_URL"], os.environ["SUPABASE_ANON_KEY"])
            res = sb_anon.auth.sign_in_with_password({"email": email, "password": password})
            if res and res.user:
                user_id = str(res.user.id)
                full_name = (res.user.user_metadata or {}).get("full_name") or full_name
                if res.session and res.session.access_token:
                    return Response({
                        "token": res.session.access_token,
                        "user": {
                            "id": user_id,
                            "email": email,
                            "full_name": full_name
                        }
                    })
        except Exception:
            pass

    # 2. Check local auth_users if local or fallback
    try:
        db = db_client()
        res = db.table("auth_users").select("*").eq("email", email).execute()
        users = res.data if hasattr(res, "data") else []
        if users:
            user_rec = users[0]
            pwd_hash = user_rec.get("password_hash")
            if pwd_hash and check_password(password, pwd_hash):
                token = generate_user_jwt(user_rec.get("id", user_id), email, user_rec.get("full_name", full_name))
                return Response({
                    "token": token,
                    "user": {
                        "id": user_rec.get("id", user_id),
                        "email": email,
                        "full_name": user_rec.get("full_name", full_name)
                    }
                })
    except Exception:
        pass

    # Default: non-leaky failure
    return Response({"error": generic_error}, status=401)


@api_view(["GET"])
def auth_session_view(request):
    u = user_for(request)
    return Response({
        "user": {
            "id": u.id,
            "email": u.email,
            "full_name": (getattr(u, "user_metadata", {}) or {}).get("full_name", "")
        }
    })


@api_view(["GET"])
def me(request):
    u = user_for(request)
    return Response({
        "id": u.id,
        "email": u.email,
        "full_name": (u.user_metadata or {}).get("full_name", "")
    })


# ========================================================
# FINANCIAL PROFILES (PHASE 2 NIGERIAN-FIRST)
# ========================================================
@api_view(["GET", "POST"])
def financial_profiles(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("user_financial_profiles").select("*").eq("user_id", u.id).execute().data
        profs = [row["profile_type"] for row in data] if data else ["general"]
        return Response({
            "profiles": profs,
            "profile_type": profs[0]
        })

    # POST: set user financial profiles
    profiles = request.data.get("profiles", [])
    if not profiles and "profile_type" in request.data:
        profiles = [request.data.get("profile_type")]
    if isinstance(profiles, str):
        profiles = [profiles]

    valid = {"student", "salary_earner", "freelancer", "trader", "business_owner", "self_employed", "general"}
    filtered = [p.lower() for p in profiles if p.lower() in valid]
    if not filtered:
        filtered = ["general"]

    db.table("user_financial_profiles").delete().eq("user_id", u.id).execute()
    for p in filtered:
        db.table("user_financial_profiles").insert({"user_id": u.id, "profile_type": p}).execute()

    log_audit(u.id, "UPDATE", "financial_profiles", details={"profiles": filtered})
    return Response({"profiles": filtered, "profile_type": filtered[0]}, status=200)


# ========================================================
# MULTIPLE INCOME SOURCES (PHASE 3 NIGERIAN-FIRST)
# ========================================================
@api_view(["GET", "POST"])
def income_sources(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("income_sources").select("*").eq("user_id", u.id).eq("is_active", True).execute().data
        return Response(data)

    d = request.data
    name = str(d.get("name", "")).strip()[:100]
    freq = d.get("frequency", "monthly").lower()
    amt = to_decimal(d.get("estimated_amount", 0))

    if not name or freq not in ('daily', 'weekly', 'monthly', 'occasional'):
        return Response({"error": "Valid name and frequency (daily, weekly, monthly, occasional) required."}, status=400)

    row = {
        "user_id": u.id,
        "name": name,
        "frequency": freq,
        "estimated_amount": float(amt),
        "is_active": True
    }
    res = db.table("income_sources").insert(row).execute()
    return Response(res.data[0], status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def income_source_detail(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("income_sources").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Income source not found or access denied."}, status=404)

    if request.method == "GET":
        return Response(existing[0])

    if request.method == "DELETE":
        db.table("income_sources").update({"is_active": False}).eq("user_id", u.id).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "income_source", pk)
        return Response({"message": "Income source removed."})

    d = request.data
    updates = {}
    if "name" in d:
        name = str(d["name"]).strip()[:100]
        if not name:
            return Response({"error": "Name cannot be empty."}, status=400)
        updates["name"] = name
    if "frequency" in d:
        freq = str(d["frequency"]).strip().lower()
        if freq not in ('daily', 'weekly', 'monthly', 'occasional'):
            return Response({"error": "Valid frequency (daily, weekly, monthly, occasional) required."}, status=400)
        updates["frequency"] = freq
    if "estimated_amount" in d:
        amt = to_decimal(d["estimated_amount"])
        if amt < Decimal("0.00"):
            return Response({"error": "Estimated amount cannot be negative."}, status=400)
        updates["estimated_amount"] = float(amt)
    if "is_active" in d:
        updates["is_active"] = bool(d["is_active"])

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    res = db.table("income_sources").update(updates).eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "UPDATE", "income_source", pk, updates)
    return Response(res.data[0] if res.data else updates)


# ========================================================
# ========================================================
# CATEGORIES ENDPOINTS (PHASE M1 TAXONOMY & NIGERIA-AWARE TAGS)
# ========================================================
DEFAULT_CATEGORIES_LIST = [
    {"name": "Salary", "kind": "income", "type_label": "income", "icon": "wallet"},
    {"name": "Business", "kind": "income", "type_label": "income", "icon": "briefcase"},
    {"name": "Business income", "kind": "income", "type_label": "income", "icon": "briefcase"},
    {"name": "Freelance", "kind": "income", "type_label": "income", "icon": "laptop"},
    {"name": "Freelance work", "kind": "income", "type_label": "income", "icon": "laptop"},
    {"name": "Trading", "kind": "income", "type_label": "income", "icon": "shopping-cart"},
    {"name": "Gifts", "kind": "income", "type_label": "income", "icon": "gift"},
    {"name": "Allowances", "kind": "income", "type_label": "income", "icon": "award"},
    {"name": "Investment & Savings Interest", "kind": "income", "type_label": "interest_income", "icon": "trending-up"},
    {"name": "Other income", "kind": "income", "type_label": "income", "icon": "plus-circle"},
    {"name": "Food", "kind": "expense", "type_label": "expense", "icon": "utensils"},
    {"name": "Transport", "kind": "expense", "type_label": "expense", "icon": "bus"},
    {"name": "Transportation", "kind": "expense", "type_label": "expense", "icon": "bus"},
    {"name": "Fuel & Generator", "kind": "expense", "type_label": "expense", "icon": "zap"},
    {"name": "Rent", "kind": "expense", "type_label": "expense", "icon": "home"},
    {"name": "Education", "kind": "expense", "type_label": "expense", "icon": "book"},
    {"name": "Education & School fees", "kind": "expense", "type_label": "expense", "icon": "book-open"},
    {"name": "Internet and airtime", "kind": "expense", "type_label": "expense", "icon": "wifi"},
    {"name": "Internet & Airtime", "kind": "expense", "type_label": "expense", "icon": "wifi"},
    {"name": "Airtime and data", "kind": "expense", "type_label": "expense", "icon": "smartphone"},
    {"name": "Health", "kind": "expense", "type_label": "expense", "icon": "heart"},
    {"name": "Shopping", "kind": "expense", "type_label": "expense", "icon": "shopping-bag"},
    {"name": "Entertainment", "kind": "expense", "type_label": "expense", "icon": "film"},
    {"name": "Utilities", "kind": "expense", "type_label": "expense", "icon": "zap"},
    {"name": "Bank fees", "kind": "expense", "type_label": "bank_charge", "icon": "file-text"},
    {"name": "POS & USSD charges", "kind": "expense", "type_label": "bank_charge", "icon": "smartphone"},
    {"name": "Debt & loans", "kind": "expense", "type_label": "loan_repayment", "icon": "credit-card"},
    {"name": "Gambling & Betting", "kind": "expense", "type_label": "expense", "icon": "play"},
    {"name": "Giving & Tithes", "kind": "expense", "type_label": "expense", "icon": "heart"},
    {"name": "Family Support & Remittance", "kind": "expense", "type_label": "expense", "icon": "users"},
    {"name": "Family responsibilities", "kind": "expense", "type_label": "expense", "icon": "users"},
    {"name": "Transfers & Remittance", "kind": "expense", "type_label": "expense", "icon": "send"},
    {"name": "Market stock & Inventory", "kind": "expense", "type_label": "expense", "icon": "package"},
    {"name": "Needs review", "kind": "expense", "type_label": "needs_review", "icon": "help-circle"},
    {"name": "Other expenses", "kind": "expense", "type_label": "expense", "icon": "more"},
    {"name": "Savings & Vault Transfers", "kind": "transfer", "type_label": "transfer", "icon": "shield"},
    {"name": "Transfers", "kind": "transfer", "type_label": "transfer", "icon": "repeat"},
    {"name": "Adjustments", "kind": "adjustment", "type_label": "adjustment", "icon": "sliders"}
]

DEFAULT_CATEGORIES_MAP = {c["name"].lower(): c["kind"] for c in DEFAULT_CATEGORIES_LIST}


@api_view(["GET", "POST"])
def categories(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("categories").select("*").or_(f"user_id.is.null,user_id.eq.{u.id}").order("name").execute().data
        existing_names = {c["name"].lower() for c in (data or [])}
        combined = list(data or [])
        for d_cat in DEFAULT_CATEGORIES_LIST:
            if d_cat["name"].lower() not in existing_names:
                combined.append(d_cat)
        return Response(combined)

    d = request.data
    name = str(d.get("name", "")).strip()
    kind = d.get("kind")
    icon = str(d.get("icon", "circle")).strip()[:30]
    is_essential = bool(d.get("is_essential", False))

    if not name or kind not in ("income", "expense", "transfer"):
        return Response({"error": "Provide valid category name and kind (income, expense, transfer)."}, status=400)

    try:
        row = {
            "user_id": u.id,
            "name": name[:80],
            "kind": kind,
            "icon": icon,
            "is_essential": is_essential
        }
        res = db.table("categories").insert(row).execute()
        log_audit(u.id, "CREATE", "category", res.data[0]["id"], {"name": name, "kind": kind})
        return Response(res.data[0], status=201)
    except Exception as exc:
        return Response({"error": f"Could not create category: {str(exc)}"}, status=400)


# ========================================================
# TRANSACTIONS ENDPOINTS (PHASE 3 WITH SCOPE & TRANSFERS)
# ========================================================
@api_view(["GET", "POST"])
def transactions(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        query = db.table("transactions").select("*").eq("user_id", u.id)

        kind = request.query_params.get("kind")
        if kind in ("income", "expense", "transfer", "savings_contribution", "refund", "adjustment"):
            query = query.eq("kind", kind)

        scope = request.query_params.get("scope")
        if scope in ("personal", "business"):
            query = query.eq("scope", scope)

        source = request.query_params.get("source")
        if source in ("manual", "statement_import", "cash", "system_adjustment"):
            query = query.eq("source", source)

        account_id = request.query_params.get("account_id")
        if account_id:
            query = query.or_(f"account_id.eq.{account_id},destination_account_id.eq.{account_id}")

        source_id = request.query_params.get("source_id")
        if source_id:
            query = query.eq("source_id", source_id)

        category = request.query_params.get("category")
        if category:
            query = query.eq("category", category)

        start_date = request.query_params.get("start_date")
        if start_date:
            query = query.gte("transaction_date", start_date)

        end_date = request.query_params.get("end_date")
        if end_date:
            query = query.lte("transaction_date", end_date)

        search = request.query_params.get("search", "").strip()
        if search:
            query = query.or_(f"description.ilike.%{search}%,category.ilike.%{search}%")

        ordering = request.query_params.get("ordering", "-transaction_date")
        desc = ordering.startswith("-")
        field = ordering.lstrip("-")
        if field in ("transaction_date", "amount", "created_at"):
            query = query.order(field, desc=desc)
        else:
            query = query.order("transaction_date", desc=True)

        try:
            limit = min(int(request.query_params.get("limit", 200)), 500)
            offset = max(int(request.query_params.get("offset", 0)), 0)
            query = query.range(offset, offset + limit - 1)
        except ValueError:
            pass

        data = query.execute().data
        include_deleted = request.query_params.get("include_deleted", "false").lower() in ("true", "1")
        if not include_deleted:
            data = [t for t in data if not t.get("is_deleted") and t.get("status") != "deleted"]
        return Response(data)

    # POST: create transaction
    d = request.data
    kind = d.get("kind")
    scope = d.get("scope", "personal")
    amount = to_decimal(d.get("amount"))
    category = str(d.get("category", "")).strip()[:80]
    description = str(d.get("description", "")).strip()[:240]
    is_essential = bool(d.get("is_essential", False))
    source_id = d.get("source_id") or None
    tx_date = d.get("transaction_date") or date.today().isoformat()
    payment_method = str(d.get("payment_method", "bank_transfer")).strip().lower()
    valid_payment_methods = ("bank_transfer", "debit_card", "cash", "ussd", "pos", "mobile_money", "cheque", "other")
    if payment_method not in valid_payment_methods:
        payment_method = "bank_transfer"
    notes = str(d.get("notes", "")).strip()[:500]

    valid_kinds = ("income", "expense", "transfer", "savings_contribution", "refund", "adjustment")
    if kind not in valid_kinds:
        return Response({"error": f"Kind must be one of: {', '.join(valid_kinds)}."}, status=400)
    if scope not in ("personal", "business"):
        scope = "personal"

    source = d.get("source", "manual")
    if source not in ("manual", "statement_import", "cash", "system_adjustment"):
        source = "manual"

    account_id = d.get("account_id") or None
    dest_account_id = d.get("destination_account_id") or d.get("dest_account_id") or None

    if account_id:
        acc_check = db.table("accounts").select("id").eq("user_id", u.id).eq("id", account_id).execute().data
        if not acc_check:
            return Response({"error": "Account not found or access denied."}, status=403)

    if dest_account_id:
        dest_check = db.table("accounts").select("id").eq("user_id", u.id).eq("id", dest_account_id).execute().data
        if not dest_check:
            return Response({"error": "Destination account not found or access denied."}, status=403)

    if kind == "transfer" and account_id and dest_account_id and account_id == dest_account_id:
        return Response({"error": "Source and destination accounts must be different."}, status=400)

    if amount <= Decimal("0.00"):
        return Response({"error": "Amount must be a positive decimal number."}, status=400)
    if not category:
        return Response({"error": "Category is required."}, status=400)

    # Server-side validation: verify category kind matches transaction kind, and category belongs to user or default
    if kind in ("income", "expense"):
        cat_rows = db.table("categories").select("*").eq("name", category).execute().data
        user_or_default = [c for c in cat_rows if not c.get("user_id") or str(c.get("user_id")) == str(u.id)]
        if user_or_default:
            cat_kind = user_or_default[0].get("kind")
            if cat_kind in ("income", "expense") and kind != cat_kind:
                return Response({"error": f"Category '{category}' is an {cat_kind} category, not valid for {kind} transactions."}, status=400)
        elif cat_rows:
            foreign_cat = [c for c in cat_rows if c.get("user_id") and str(c.get("user_id")) != str(u.id)]
            if foreign_cat:
                return Response({"error": f"Category '{category}' belongs to another user and cannot be used."}, status=403)
        else:
            cat_kind = DEFAULT_CATEGORIES_MAP.get(category.lower())
            if cat_kind and cat_kind in ("income", "expense") and kind != cat_kind:
                return Response({"error": f"Category '{category}' is an {cat_kind} category, not valid for {kind} transactions."}, status=400)

    if source_id:
        src_check = db.table("income_sources").select("id").eq("user_id", u.id).eq("id", source_id).execute().data
        if not src_check:
            return Response({"error": "Income source not found or access denied."}, status=403)

    tx_date = str(d.get("transaction_date") or d.get("date") or datetime.now(zoneinfo.ZoneInfo("Africa/Lagos")).date().isoformat())[:10]
    try:
        datetime.strptime(tx_date[:10], "%Y-%m-%d")
    except ValueError:
        return Response({"error": "Invalid date format. Use YYYY-MM-DD."}, status=400)

    direction = d.get("direction") or ("credit" if kind == "income" else "debit")
    type_label = d.get("type_label") or d.get("type")
    if not type_label:
        if kind == "transfer":
            type_label = "internal transfer"
        elif kind == "income":
            type_label = "interest_income" if "interest" in category.lower() else "income"
        elif kind == "expense":
            if any(w in category.lower() for w in ["bank fee", "ussd", "stamp duty", "emtl", "charge"]):
                type_label = "bank_charge"
            elif any(w in category.lower() for w in ["loan", "debt"]):
                type_label = "loan_repayment"
            else:
                type_label = "expense"
        elif kind == "savings_contribution":
            type_label = "savings_contribution"
        else:
            type_label = kind

    fp = d.get("fingerprint") or compute_transaction_fingerprint(
        account_id or "default", tx_date[:10], amount, description, direction=direction
    )

    transfer_group_id = str(uuid.uuid4()) if kind == "transfer" else None

    # Handle paired legs for transfers between user-owned accounts (Phase M1)
    if kind == "transfer" and account_id and dest_account_id:
        leg1 = {
            "user_id": u.id,
            "kind": "transfer",
            "scope": scope,
            "source": source,
            "account_id": account_id,
            "destination_account_id": dest_account_id,
            "transfer_group_id": transfer_group_id,
            "amount": float(amount),
            "direction": "debit",
            "type_label": "internal transfer",
            "category": category or "Savings & Vault Transfers",
            "description": description or f"Transfer to account {dest_account_id[:8]}",
            "payment_method": payment_method,
            "notes": notes,
            "is_essential": False,
            "transfer_paired": True,
            "status": "approved",
            "is_deleted": False,
            "fingerprint": compute_transaction_fingerprint(account_id, tx_date[:10], amount, description, direction="debit"),
            "transaction_date": tx_date[:10]
        }
        leg2 = {
            "user_id": u.id,
            "kind": "transfer",
            "scope": scope,
            "source": source,
            "account_id": dest_account_id,
            "destination_account_id": account_id,
            "transfer_group_id": transfer_group_id,
            "amount": float(amount),
            "direction": "credit",
            "type_label": "internal transfer",
            "category": category or "Savings & Vault Transfers",
            "description": description or f"Transfer from account {account_id[:8]}",
            "payment_method": payment_method,
            "notes": notes,
            "is_essential": False,
            "transfer_paired": True,
            "status": "approved",
            "is_deleted": False,
            "fingerprint": compute_transaction_fingerprint(dest_account_id, tx_date[:10], amount, description, direction="credit"),
            "transaction_date": tx_date[:10]
        }
        res1 = db.table("transactions").insert(leg1).execute()
        res2 = db.table("transactions").insert(leg2).execute()
        created = res1.data[0] if getattr(res1, "data", None) else leg1
        log_audit(u.id, "TRANSFER", "transaction", transfer_group_id, {"amount": float(amount), "source": account_id, "dest": dest_account_id})
        return Response(created, status=201)

    row = {
        "user_id": u.id,
        "kind": kind,
        "scope": scope,
        "source": source,
        "account_id": account_id,
        "destination_account_id": dest_account_id,
        "transfer_group_id": transfer_group_id,
        "amount": float(amount),
        "direction": direction,
        "type_label": type_label,
        "category": category,
        "description": description,
        "payment_method": payment_method,
        "notes": notes,
        "is_essential": is_essential,
        "source_id": source_id,
        "fingerprint": fp,
        "status": "approved",
        "is_deleted": False,
        "transaction_date": tx_date[:10]
    }

    result = db.table("transactions").insert(row).execute()
    created = result.data[0] if result.data else row
    log_audit(u.id, "CREATE", "transaction", created.get("id"), {"amount": float(amount), "kind": kind, "scope": scope})
    return Response(created, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def transaction_detail(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("transactions").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Transaction not found or access denied."}, status=404)

    item = existing[0]
    if item.get("is_deleted") or item.get("status") == "deleted":
        return Response({"error": "Transaction not found or has been deleted."}, status=404)

    if request.method == "GET":
        return Response(item)

    if request.method == "DELETE":
        hard = str(request.query_params.get("hard", "false")).lower() in ("true", "1")
        if hard:
            if item.get("transfer_group_id"):
                db.table("transactions").delete().eq("user_id", u.id).eq("transfer_group_id", item["transfer_group_id"]).execute()
            elif item.get("linked_transaction_id"):
                db.table("transactions").delete().eq("user_id", u.id).eq("id", item["linked_transaction_id"]).execute()
                db.table("transactions").delete().eq("user_id", u.id).eq("id", pk).execute()
            else:
                db.table("transactions").delete().eq("user_id", u.id).eq("id", pk).execute()
            log_audit(u.id, "DELETE", "transaction", pk, {"hard": True})
            return Response({"message": "Transaction permanently deleted.", "id": pk, "hard_deleted": True})
        else:
            # Soft delete with undo capability (Phase M1)
            del_updates = {"is_deleted": True, "status": "deleted"}
            if item.get("transfer_group_id"):
                db.table("transactions").update(del_updates).eq("user_id", u.id).eq("transfer_group_id", item["transfer_group_id"]).execute()
            else:
                db.table("transactions").update(del_updates).eq("user_id", u.id).eq("id", pk).execute()
            log_audit(u.id, "DELETE", "transaction", pk, {"soft_deleted": True, "amount": item.get("amount")})
            return Response({"message": "Transaction deleted successfully.", "id": pk, "soft_deleted": True})

    d = request.data
    updates = {}
    valid_kinds = ("income", "expense", "transfer", "savings_contribution", "refund", "adjustment")
    if "kind" in d:
        if d["kind"] not in valid_kinds:
            return Response({"error": f"Kind must be one of: {', '.join(valid_kinds)}."}, status=400)
        updates["kind"] = d["kind"]

    if "scope" in d:
        if d["scope"] in ("personal", "business"):
            updates["scope"] = d["scope"]

    if "amount" in d:
        amt = to_decimal(d["amount"])
        if amt <= Decimal("0.00"):
            return Response({"error": "Amount must be a positive decimal."}, status=400)
        updates["amount"] = float(amt)

    if "category" in d:
        cat = str(d["category"]).strip()[:80]
        if not cat:
            return Response({"error": "Category cannot be empty."}, status=400)
        target_kind = updates.get("kind", item.get("kind"))
        if target_kind in ("income", "expense"):
            cat_rows = db.table("categories").select("*").eq("name", cat).execute().data
            user_or_default = [c for c in cat_rows if not c.get("user_id") or str(c.get("user_id")) == str(u.id)]
            if user_or_default:
                cat_kind = user_or_default[0].get("kind")
                if cat_kind in ("income", "expense") and target_kind != cat_kind:
                    return Response({"error": f"Category '{cat}' is an {cat_kind} category, not valid for {target_kind} transactions."}, status=400)
            elif cat_rows:
                foreign_cat = [c for c in cat_rows if c.get("user_id") and str(c.get("user_id")) != str(u.id)]
                if foreign_cat:
                    return Response({"error": f"Category '{cat}' belongs to another user and cannot be used."}, status=403)
            else:
                cat_kind = DEFAULT_CATEGORIES_MAP.get(cat.lower())
                if cat_kind and cat_kind in ("income", "expense") and target_kind != cat_kind:
                    return Response({"error": f"Category '{cat}' is an {cat_kind} category, not valid for {target_kind} transactions."}, status=400)
        updates["category"] = cat

    if "source_id" in d:
        src_id = d["source_id"] or None
        if src_id:
            src_check = db.table("income_sources").select("id").eq("user_id", u.id).eq("id", src_id).execute().data
            if not src_check:
                return Response({"error": "Income source not found or access denied."}, status=403)
        updates["source_id"] = src_id

    if "description" in d:
        updates["description"] = str(d["description"]).strip()[:240]

    if "payment_method" in d:
        pm = str(d["payment_method"]).strip().lower()
        if pm in ("bank_transfer", "debit_card", "cash", "ussd", "pos", "mobile_money", "cheque", "other"):
            updates["payment_method"] = pm

    if "notes" in d:
        updates["notes"] = str(d["notes"]).strip()[:500]

    if "account_id" in d:
        acc_id = d["account_id"] or None
        if acc_id:
            acc_check = db.table("accounts").select("id").eq("user_id", u.id).eq("id", acc_id).execute().data
            if not acc_check:
                return Response({"error": "Account not found or access denied."}, status=403)
        updates["account_id"] = acc_id

    if "destination_account_id" in d:
        dest_acc_id = d["destination_account_id"] or None
        if dest_acc_id:
            dest_check = db.table("accounts").select("id").eq("user_id", u.id).eq("id", dest_acc_id).execute().data
            if not dest_check:
                return Response({"error": "Destination account not found or access denied."}, status=403)
        updates["destination_account_id"] = dest_acc_id

    if "is_essential" in d:
        updates["is_essential"] = bool(d["is_essential"])

    if "transaction_date" in d:
        tx_date = str(d["transaction_date"])[:10]
        try:
            datetime.strptime(tx_date, "%Y-%m-%d")
            updates["transaction_date"] = tx_date
        except ValueError:
            return Response({"error": "Invalid date format. Use YYYY-MM-DD."}, status=400)

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    res = db.table("transactions").update(updates).eq("user_id", u.id).eq("id", pk).execute()
    if "category" in updates:
        desc = updates.get("description", item.get("description"))
        knd = updates.get("kind", item.get("kind", "expense"))
        lbl = updates.get("type_label", item.get("type_label"))
        save_user_category_rule(u.id, desc, updates["category"], kind=knd, type_label=lbl)

    log_audit(u.id, "UPDATE", "transaction", pk, updates)
    return Response(res.data[0] if res.data else updates)


@api_view(["POST"])
def transaction_restore_view(request, pk):
    """
    Restores a soft-deleted transaction (undo functionality, Phase M1).
    """
    u = user_for(request)
    db = db_client()

    tx_res = db.table("transactions").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not tx_res:
        return Response({"error": "Transaction not found or access denied."}, status=404)

    item = tx_res[0]
    db.table("transactions").update({
        "is_deleted": False,
        "status": "approved"
    }).eq("user_id", u.id).eq("id", pk).execute()

    if item.get("transfer_group_id"):
        db.table("transactions").update({
            "is_deleted": False,
            "status": "approved"
        }).eq("user_id", u.id).eq("transfer_group_id", item["transfer_group_id"]).execute()

    log_audit(u.id, "RESTORE", "transaction", pk)
    return Response({
        "message": "Transaction restored successfully.",
        "transaction_id": pk,
        "status": "approved",
        "is_deleted": False
    })


@api_view(["GET"])
def transaction_merge_candidates_view(request):
    """
    Finds manual transactions that match imported transactions (same account, direction, amount,
    and date within +/- 1 day). Proposes merge without executing it silently (Phase M1).
    """
    u = user_for(request)
    db = db_client()

    txs = db.table("transactions").select("*").eq("user_id", u.id).execute().data or []
    manual_txs = [t for t in txs if t.get("source") in ("manual", "cash") and not t.get("is_deleted") and t.get("status") != "deleted"]
    imported_txs = [t for t in txs if t.get("source") == "statement_import" and not t.get("is_deleted") and t.get("status") != "deleted"]

    candidates = []
    for m in manual_txs:
        m_amt = to_decimal(m.get("amount", 0))
        m_acc = str(m.get("account_id"))
        m_dir = m.get("direction")
        m_date_str = str(m.get("transaction_date", ""))[:10]
        try:
            m_date = datetime.strptime(m_date_str, "%Y-%m-%d").date()
        except Exception:
            continue

        for imp in imported_txs:
            imp_acc = str(imp.get("account_id"))
            if m_acc and imp_acc and m_acc != imp_acc:
                continue

            imp_amt = to_decimal(imp.get("amount", 0))
            if abs(m_amt - imp_amt) > Decimal("0.00"):
                continue

            imp_dir = imp.get("direction")
            if m_dir and imp_dir and m_dir != imp_dir:
                continue

            imp_date_str = str(imp.get("transaction_date", ""))[:10]
            try:
                imp_date = datetime.strptime(imp_date_str, "%Y-%m-%d").date()
            except Exception:
                continue

            date_diff = abs((m_date - imp_date).days)
            if date_diff <= 1:
                score = 1.0 if date_diff == 0 else 0.95
                candidates.append({
                    "manual_transaction": m,
                    "imported_transaction": imp,
                    "match_score": score,
                    "date_difference_days": date_diff,
                    "reason": f"Exact amount ₦{m_amt:,.2f} matched on account within {date_diff} day(s)."
                })

    return Response({"candidates": candidates, "total_candidates": len(candidates)})


@api_view(["POST"])
def transaction_merge_view(request):
    """
    Explicitly merges a manual transaction into an imported statement transaction.
    Retains verified bank record data while preserving manual notes/labels,
    and soft-deletes the redundant manual entry (Phase M1).
    """
    u = user_for(request)
    db = db_client()

    manual_id = request.data.get("manual_transaction_id")
    imported_id = request.data.get("imported_transaction_id")

    if not manual_id or not imported_id:
        return Response({"error": "Both manual_transaction_id and imported_transaction_id are required."}, status=400)

    m_res = db.table("transactions").select("*").eq("user_id", u.id).eq("id", manual_id).execute().data
    imp_res = db.table("transactions").select("*").eq("user_id", u.id).eq("id", imported_id).execute().data

    if not m_res or not imp_res:
        return Response({"error": "Transaction not found or access denied."}, status=404)

    m_tx = m_res[0]
    imp_tx = imp_res[0]

    # Preserve user notes, category tags, or receipt from manual transaction onto imported transaction
    updates = {
        "merged_from_manual_id": str(manual_id),
        "notes": imp_tx.get("notes") or m_tx.get("notes"),
        "receipt_file_id": imp_tx.get("receipt_file_id") or m_tx.get("receipt_file_id"),
        "is_essential": imp_tx.get("is_essential") if imp_tx.get("is_essential") is not None else m_tx.get("is_essential")
    }
    db.table("transactions").update(updates).eq("user_id", u.id).eq("id", imported_id).execute()

    # Soft delete the redundant manual leg
    db.table("transactions").update({
        "is_deleted": True,
        "status": "deleted",
        "merged_into_imported_id": str(imported_id)
    }).eq("user_id", u.id).eq("id", manual_id).execute()

    log_audit(u.id, "MERGE", "transaction", imported_id, {"manual_id": manual_id, "imported_id": imported_id})
    return Response({
        "message": "Transactions merged successfully.",
        "retained_transaction_id": imported_id,
        "archived_manual_id": manual_id
    })


# ========================================================
# ========================================================
# BUDGETS ENDPOINTS (PHASE B1)
# ========================================================
@api_view(["GET", "POST"])
def budgets(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        prefs = get_user_notification_preferences(u.id, custom_db=db)
        start_day_param = request.query_params.get("start_day")
        start_day = int(start_day_param) if start_day_param else int(prefs.get("budget_start_day", 1) or 1)
        month = request.query_params.get("month")
        as_of = request.query_params.get("as_of_date")

        query = db.table("budgets").select("*").eq("user_id", u.id)
        if month:
            query = query.gte("month", f"{month[:7]}-01").lte("month", f"{month[:7]}-31")

        budgets_data = query.order("month", desc=True).execute().data

        # Load committed transactions for performance calculation
        tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data
        perf = calculate_budget_performance(
            budgets_data,
            tx_data,
            target_month=month,
            start_day=start_day,
            as_of_date=as_of,
            planned_income=prefs.get("planned_monthly_income", 0.00)
        )

        perf_by_id = {b["id"]: b for b in perf["budgets"]}
        for b in budgets_data:
            p = perf_by_id.get(b.get("id"))
            if p:
                b["base_limit"] = p.get("base_limit", float(b.get("amount", 0)))
                b["limit"] = p.get("limit", float(b.get("amount", 0)))
                b["rollover_enabled"] = p.get("rollover_enabled", False)
                b["rollover_amount"] = p.get("rollover_amount", 0.00)
                b["spent"] = p["spent"]
                b["remaining"] = p["remaining"]
                b["percentage"] = p["percentage"]
                b["status"] = p["status"]
                b["is_overspent"] = p["is_overspent"]
                b["thresholds_reached"] = p.get("thresholds_reached", [])
                b["period_start"] = perf["period_start"]
                b["period_end"] = perf["period_end"]
                b["safe_to_spend_today"] = perf["safe_to_spend_today"]

        if request.query_params.get("summary") == "true":
            return Response({
                "budgets": budgets_data,
                "summary": perf,
                "external_economic_context": perf["external_economic_context"]
            })

        return Response(budgets_data)

    d = request.data
    amount = to_decimal(d.get("amount"))
    category = str(d.get("category", "")).strip()[:80]
    month_val = d.get("month") or date.today().replace(day=1).isoformat()
    rollover_enabled = bool(d.get("rollover_enabled", False))
    rollover_amount = to_decimal(d.get("rollover_amount", 0.00))
    planned_income = float(to_decimal(d.get("planned_income", 0.00))) if "planned_income" in d else None

    if amount <= Decimal("0.00") or not category:
        return Response({"error": "Category and positive decimal amount required."}, status=400)

    try:
        month_parsed = f"{month_val[:7]}-01"
        datetime.strptime(month_parsed, "%Y-%m-%d")
    except ValueError:
        return Response({"error": "Invalid month format. Use YYYY-MM."}, status=400)

    # Duplicate month rejection: ensure one budget per user per category per month
    existing_budget = db.table("budgets").select("id").eq("user_id", u.id).eq("category", category).eq("month", month_parsed).execute().data
    if existing_budget:
        return Response({"error": f"A budget for '{category}' in {month_val[:7]} already exists. Use edit to update this limit."}, status=400)

    # Calculate unspent rollover from previous month if enabled and rollover_amount not explicitly given
    if rollover_enabled and rollover_amount == Decimal("0.00"):
        try:
            yr, mo = map(int, month_parsed[:7].split("-"))
            prev_yr, prev_mo = (yr - 1, 12) if mo == 1 else (yr, mo - 1)
            prev_month_str = f"{prev_yr:04d}-{prev_mo:02d}"
            prev_b = db.table("budgets").select("*").eq("user_id", u.id).eq("category", category).gte("month", f"{prev_month_str}-01").lte("month", f"{prev_month_str}-31").execute().data
            if prev_b:
                tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data
                prev_perf = calculate_budget_performance(prev_b, tx_data, target_month=prev_month_str)
                if prev_perf["budgets"]:
                    rem = to_decimal(prev_perf["budgets"][0]["remaining"])
                    if rem > Decimal("0.00"):
                        rollover_amount = rem
        except Exception:
            pass

    row = {
        "user_id": u.id,
        "category": category,
        "amount": float(amount),
        "month": month_parsed,
        "rollover_enabled": rollover_enabled,
        "rollover_amount": float(rollover_amount),
        "planned_income": planned_income
    }
    result = db.table("budgets").insert(row).execute()
    saved = result.data[0] if result.data else row
    log_audit(u.id, "CREATE", "budget", saved.get("id"), {"category": category, "amount": float(amount), "month": month_parsed})
    return Response(saved, status=201)


@api_view(["GET"])
def budget_summary_view(request):
    """
    Returns unified summary: envelopes, planned vs actual income, safe to spend today,
    overall limit/spent/remaining, and external economic context.
    """
    u = user_for(request)
    db = db_client()

    prefs = get_user_notification_preferences(u.id, custom_db=db)
    start_day_param = request.query_params.get("start_day")
    start_day = int(start_day_param) if start_day_param else int(prefs.get("budget_start_day", 1) or 1)
    month = request.query_params.get("month")
    as_of = request.query_params.get("as_of_date")

    budgets_data = db.table("budgets").select("*").eq("user_id", u.id).execute().data
    tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data

    perf = calculate_budget_performance(
        budgets_data,
        tx_data,
        target_month=month,
        start_day=start_day,
        as_of_date=as_of,
        planned_income=prefs.get("planned_monthly_income", 0.00)
    )
    return Response(perf)


@api_view(["POST"])
def budget_copy_previous_view(request):
    """
    Copies all budget envelopes from source month (default: previous month) into target month.
    Carries over unspent balances if rollover is enabled.
    """
    u = user_for(request)
    db = db_client()
    d = request.data or {}

    today_lagos = datetime.now(zoneinfo.ZoneInfo("Africa/Lagos")).date()
    target_month = str(d.get("target_month") or today_lagos.strftime("%Y-%m"))[:7]
    yr, mo = map(int, target_month.split("-"))
    prev_yr, prev_mo = (yr - 1, 12) if mo == 1 else (yr, mo - 1)
    default_source = f"{prev_yr:04d}-{prev_mo:02d}"
    source_month = str(d.get("source_month") or default_source)[:7]

    source_budgets = db.table("budgets").select("*").eq("user_id", u.id).gte("month", f"{source_month}-01").lte("month", f"{source_month}-31").execute().data
    if not source_budgets:
        return Response({"error": f"No budgets found in source period {source_month} to copy."}, status=400)

    # Calculate source month performance to determine rollovers
    tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    source_perf = calculate_budget_performance(source_budgets, tx_data, target_month=source_month)
    perf_by_cat = {b["category"].lower(): b for b in source_perf["budgets"]}

    existing_target = db.table("budgets").select("category").eq("user_id", u.id).gte("month", f"{target_month}-01").lte("month", f"{target_month}-31").execute().data
    existing_cats = {b["category"].lower() for b in existing_target}

    target_month_date = f"{target_month}-01"
    copied = []

    for b in source_budgets:
        cat = b["category"]
        if cat.lower() in existing_cats:
            continue

        base_amt = float(to_decimal(b.get("amount", 0)))
        rollover_enabled = bool(b.get("rollover_enabled", False))
        rollover_amt = 0.00

        if rollover_enabled:
            p = perf_by_cat.get(cat.lower())
            if p and p["remaining"] > 0:
                rollover_amt = float(to_decimal(p["remaining"]))

        row = {
            "user_id": u.id,
            "category": cat,
            "amount": base_amt,
            "month": target_month_date,
            "rollover_enabled": rollover_enabled,
            "rollover_amount": rollover_amt,
            "planned_income": b.get("planned_income")
        }
        res = db.table("budgets").insert(row).execute()
        created = res.data[0] if getattr(res, "data", None) else row
        copied.append(created)
        existing_cats.add(cat.lower())

    log_audit(u.id, "COPY", "budgets", None, {"source_month": source_month, "target_month": target_month, "copied_count": len(copied)})
    return Response({
        "message": f"Copied {len(copied)} envelopes from {source_month} to {target_month}.",
        "source_month": source_month,
        "target_month": target_month,
        "copied_count": len(copied),
        "copied_envelopes": copied
    }, status=201 if copied else 200)


@api_view(["POST", "GET"])
def budget_check_alerts_view(request):
    """
    Evaluates budget threshold alerts (50%, 80%, 100%) for envelopes and overall.
    Enforces Strict Idempotence: each threshold fires at most ONCE per period.
    Respects quiet hours in Africa/Lagos.
    """
    u = user_for(request)
    db = db_client()

    prefs = get_user_notification_preferences(u.id, custom_db=db)
    target_month = request.data.get("month") or request.query_params.get("month")
    start_day = int(request.data.get("start_day") or request.query_params.get("start_day") or prefs.get("budget_start_day", 1))

    budgets_data = db.table("budgets").select("*").eq("user_id", u.id).execute().data
    tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data

    result = evaluate_and_record_budget_alerts(
        u.id,
        budgets_data,
        tx_data,
        target_month=target_month,
        start_day=start_day,
        user_settings=prefs,
        db=db
    )
    return Response(result)


@api_view(["GET"])
def budget_alerts_list_view(request):
    """Returns recorded alerts from budget_alerts for this user."""
    u = user_for(request)
    db = db_client()
    period = request.query_params.get("period")
    query = db.table("budget_alerts").select("*").eq("user_id", str(u.id))
    if period:
        query = query.eq("period", str(period)[:7])
    data = query.order("created_at", desc=True).execute().data
    return Response(data)


@api_view(["GET", "POST", "PATCH"])
def budget_settings_view(request):
    """
    Retrieves and updates user budget settings (custom start day, quiet hours, planned monthly income).
    """
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        prefs = get_user_notification_preferences(u.id, custom_db=db)
        return Response({
            "budget_start_day": prefs.get("budget_start_day", 1),
            "quiet_hours_enabled": prefs.get("quiet_hours_enabled", True),
            "quiet_hours_start": prefs.get("quiet_hours_start", "22:00"),
            "quiet_hours_end": prefs.get("quiet_hours_end", "07:00"),
            "planned_monthly_income": prefs.get("planned_monthly_income", 0.00),
            "budget_alerts": prefs.get("budget_alerts", True),
            "email_notifications": prefs.get("email_notifications", False)
        })

    updates = request.data or {}
    new_prefs = update_user_notification_preferences(u.id, updates, custom_db=db)
    log_audit(u.id, "UPDATE_BUDGET_SETTINGS", "user_settings", u.id, updates)
    return Response(new_prefs)


@api_view(["GET"])
def budget_recommendations_view(request):
    """Suggests spending limits from rolling 3-month actuals, labelled as suggestions."""
    u = user_for(request)
    db = db_client()
    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    recs = generate_budget_recommendations(tx_list)
    return Response(recs)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def budget_detail(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("budgets").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Budget not found or access denied."}, status=404)

    if request.method == "GET":
        item = existing[0]
        # Calculate performance for this single budget
        tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data
        perf = calculate_budget_performance([item], tx_data, target_month=str(item.get("month", ""))[:7])
        if perf["budgets"]:
            p = perf["budgets"][0]
            item["base_limit"] = p.get("base_limit", float(item.get("amount", 0)))
            item["limit"] = p.get("limit", float(item.get("amount", 0)))
            item["rollover_enabled"] = p.get("rollover_enabled", False)
            item["rollover_amount"] = p.get("rollover_amount", 0.00)
            item["spent"] = p["spent"]
            item["remaining"] = p["remaining"]
            item["percentage"] = p["percentage"]
            item["status"] = p["status"]
            item["is_overspent"] = p["is_overspent"]
        return Response(item)

    if request.method == "DELETE":
        db.table("budgets").delete().eq("user_id", u.id).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "budget", pk, {"deleted": existing[0]})
        return Response({"message": "Budget deleted successfully."}, status=200)

    d = request.data
    updates = {}
    if "amount" in d:
        amt = to_decimal(d["amount"])
        if amt <= Decimal("0.00"):
            return Response({"error": "Amount must be positive."}, status=400)
        updates["amount"] = float(amt)

    if "category" in d:
        cat = str(d["category"]).strip()[:80]
        if not cat:
            return Response({"error": "Category cannot be empty."}, status=400)
        updates["category"] = cat

    if "rollover_enabled" in d:
        updates["rollover_enabled"] = bool(d["rollover_enabled"])
    if "rollover_amount" in d:
        updates["rollover_amount"] = float(to_decimal(d["rollover_amount"]))
    if "planned_income" in d:
        updates["planned_income"] = float(to_decimal(d["planned_income"]))

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    res = db.table("budgets").update(updates).eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "UPDATE", "budget", pk, updates)
    return Response(res.data[0])


# ========================================================
# RECURRING BILLS & SUBSCRIPTIONS (PHASE 4 NIGERIAN-FIRST)
# ========================================================
@api_view(["GET", "POST"])
def bills(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).eq("is_active", True).order("due_date").execute().data
        return Response(data)

    d = request.data
    name = str(d.get("name", "")).strip()[:100]
    cat = str(d.get("category", "Utilities")).strip()[:80]
    amt = to_decimal(d.get("amount"))
    freq = d.get("frequency", "monthly")
    due_date = d.get("due_date") or date.today().isoformat()
    is_essential = bool(d.get("is_essential", True))

    if not name or amt <= Decimal("0.00"):
        return Response({"error": "Bill name and positive amount required."}, status=400)

    try:
        datetime.strptime(str(due_date)[:10], "%Y-%m-%d")
    except ValueError:
        return Response({"error": "Invalid due_date format. Use YYYY-MM-DD."}, status=400)

    row = {
        "user_id": u.id,
        "name": name,
        "category": cat,
        "amount": float(amt),
        "frequency": freq,
        "due_date": str(due_date)[:10],
        "is_essential": is_essential,
        "is_active": True
    }
    res = db.table("bills_and_subscriptions").insert(row).execute()
    created = res.data[0]
    log_audit(u.id, "CREATE", "bill", created.get("id"), {"name": name, "amount": float(amt), "is_essential": is_essential})
    return Response(created, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def bill_detail(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Bill not found or access denied."}, status=404)

    if request.method == "GET":
        return Response(existing[0])

    if request.method == "DELETE":
        db.table("bills_and_subscriptions").update({"is_active": False}).eq("user_id", u.id).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "bill", pk, {"deleted": existing[0]})
        return Response({"message": "Bill removed successfully."})

    d = request.data
    updates = {}
    if "name" in d:
        name_val = str(d["name"]).strip()[:100]
        if not name_val:
            return Response({"error": "Bill name cannot be empty."}, status=400)
        updates["name"] = name_val
    if "category" in d:
        updates["category"] = str(d["category"]).strip()[:80]
    if "amount" in d:
        amt = to_decimal(d["amount"])
        if amt <= Decimal("0.00"):
            return Response({"error": "Amount must be positive."}, status=400)
        updates["amount"] = float(amt)
    if "frequency" in d:
        freq = str(d["frequency"]).strip().lower()
        if freq in ("weekly", "monthly", "quarterly", "yearly", "annually"):
            updates["frequency"] = freq
    if "due_date" in d:
        due = str(d["due_date"])[:10]
        try:
            datetime.strptime(due, "%Y-%m-%d")
            updates["due_date"] = due
        except ValueError:
            return Response({"error": "Invalid due_date format. Use YYYY-MM-DD."}, status=400)
    if "is_essential" in d:
        updates["is_essential"] = bool(d["is_essential"])

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    res = db.table("bills_and_subscriptions").update(updates).eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "UPDATE", "bill", pk, updates)
    return Response(res.data[0])


@api_view(["GET"])
def bills_summary_view(request):
    """Monthly commitment overview and upcoming payment alerts (7-day and 30-day)."""
    u = user_for(request)
    db = db_client()
    bills_data = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).eq("is_active", True).execute().data
    summary = calculate_bills_summary(bills_data)
    return Response(summary)


# ========================================================
# SAVINGS GOALS & CONTRIBUTIONS (PHASE 5)
# ========================================================
@api_view(["GET", "POST"])
def savings_goals(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        query = db.table("savings_goals").select("*").eq("user_id", u.id)
        is_completed = request.query_params.get("completed")
        if is_completed is not None:
            comp_bool = is_completed.lower() in ("true", "1")
            query = query.eq("is_completed", comp_bool)

        include_infl = request.query_params.get("inflation_adjusted", "false").lower() in ("true", "1")
        data = query.order("created_at", desc=True).execute().data
        enriched = [calculate_goal_progress(g, include_inflation_overlay=include_infl) for g in data]
        return Response(enriched)

    d = request.data
    name = str(d.get("name", "")).strip()[:100]
    target = to_decimal(d.get("target_amount"))
    current = to_decimal(d.get("current_amount", 0))
    target_date = d.get("target_date") or None
    priority = str(d.get("priority", "medium")).lower()
    if priority not in ('high', 'medium', 'low'):
        priority = 'medium'
    linked_account_id = d.get("linked_account_id") or None

    if not name:
        return Response({"error": "Goal name is required."}, status=400)
    if target <= Decimal("0.00") or current < Decimal("0.00"):
        return Response({"error": "Target amount must be positive, current cannot be negative."}, status=400)

    row = {
        "user_id": u.id,
        "name": name,
        "target_amount": float(target),
        "current_amount": float(current),
        "target_date": target_date,
        "priority": priority,
        "linked_account_id": linked_account_id,
        "is_completed": current >= target
    }
    result = db.table("savings_goals").insert(row).execute()
    created = result.data[0]
    log_audit(u.id, "CREATE", "savings_goal", created["id"], {"name": name, "target": float(target)})
    return Response(calculate_goal_progress(created), status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def savings_goal_detail(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("savings_goals").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Savings goal not found or access denied."}, status=404)

    if request.method == "GET":
        contribs = db.table("savings_goal_contributions").select("*").eq("goal_id", pk).eq("user_id", u.id).execute().data
        include_infl = request.query_params.get("inflation_adjusted", "false").lower() in ("true", "1")
        return Response(calculate_goal_progress(existing[0], contribs, include_inflation_overlay=include_infl))

    if request.method == "DELETE":
        db.table("savings_goals").delete().eq("user_id", u.id).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "savings_goal", pk, {"deleted": existing[0]})
        return Response({"message": "Savings goal deleted successfully."}, status=200)

    d = request.data
    updates = {}
    if "name" in d:
        name = str(d["name"]).strip()[:100]
        if not name:
            return Response({"error": "Name cannot be empty."}, status=400)
        updates["name"] = name

    if "target_amount" in d:
        tgt = to_decimal(d["target_amount"])
        if tgt <= Decimal("0.00"):
            return Response({"error": "Target must be positive."}, status=400)
        updates["target_amount"] = float(tgt)

    if "current_amount" in d:
        cur = to_decimal(d["current_amount"])
        if cur < Decimal("0.00"):
            return Response({"error": "Current amount cannot be negative."}, status=400)
        updates["current_amount"] = float(cur)

    if "target_date" in d:
        updates["target_date"] = d["target_date"] or None

    if "is_completed" in d:
        updates["is_completed"] = bool(d["is_completed"])

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    cur_val = updates.get("current_amount", existing[0]["current_amount"])
    tgt_val = updates.get("target_amount", existing[0]["target_amount"])
    if cur_val >= tgt_val:
        updates["is_completed"] = True

    res = db.table("savings_goals").update(updates).eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "UPDATE", "savings_goal", pk, updates)
    return Response(calculate_goal_progress(res.data[0]))


@api_view(["GET", "POST"])
def savings_goal_contributions(request, pk):
    u = user_for(request)
    db = db_client()

    goal = db.table("savings_goals").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not goal:
        return Response({"error": "Savings goal not found or access denied."}, status=404)

    if request.method == "GET":
        contribs = db.table("savings_goal_contributions").select("*").eq("goal_id", pk).eq("user_id", u.id).order("contribution_date", desc=True).execute().data
        return Response(contribs)

    d = request.data
    amount = to_decimal(d.get("amount"))
    note = str(d.get("note", "")).strip()[:200]
    contrib_date = d.get("contribution_date") or date.today().isoformat()

    if amount <= Decimal("0.00"):
        return Response({"error": "Contribution amount must be positive."}, status=400)

    contrib_row = {
        "goal_id": pk,
        "user_id": u.id,
        "amount": float(amount),
        "note": note,
        "contribution_date": contrib_date[:10]
    }
    c_res = db.table("savings_goal_contributions").insert(contrib_row).execute()

    new_cur = to_decimal(goal[0]["current_amount"]) + amount
    is_comp = new_cur >= to_decimal(goal[0]["target_amount"])
    db.table("savings_goals").update({
        "current_amount": float(new_cur),
        "is_completed": is_comp
    }).eq("id", pk).execute()

    log_audit(u.id, "CONTRIBUTE", "savings_goal", pk, {"amount": float(amount), "new_total": float(new_cur)})

    updated_goal = dict(goal[0])
    updated_goal["current_amount"] = float(new_cur)
    updated_goal["is_completed"] = is_comp

    return Response({
        "contribution": c_res.data[0],
        "new_current_amount": float(new_cur),
        "is_completed": is_comp,
        "goal": calculate_goal_progress(updated_goal)
    }, status=201)


@api_view(["DELETE"])
def savings_goal_contribution_detail(request, goal_id, contrib_id):
    """
    Deletes a specific contribution and accurately decrements goal progress.
    Ensures balance remains unaffected (tracking only).
    """
    u = user_for(request)
    db = db_client()

    goal = db.table("savings_goals").select("*").eq("user_id", u.id).eq("id", goal_id).execute().data
    if not goal:
        return Response({"error": "Savings goal not found or access denied."}, status=404)

    contrib = db.table("savings_goal_contributions").select("*").eq("user_id", u.id).eq("goal_id", goal_id).eq("id", contrib_id).execute().data
    if not contrib:
        return Response({"error": "Contribution not found or access denied."}, status=404)

    c_item = contrib[0]
    db.table("savings_goal_contributions").delete().eq("user_id", u.id).eq("id", contrib_id).execute()

    c_amt = to_decimal(c_item.get("amount", 0))
    current = to_decimal(goal[0].get("current_amount", 0))
    target = to_decimal(goal[0].get("target_amount", 0))
    new_cur = max(Decimal("0.00"), current - c_amt)
    is_comp = new_cur >= target and target > Decimal("0.00")

    db.table("savings_goals").update({
        "current_amount": float(new_cur),
        "is_completed": is_comp
    }).eq("id", goal_id).execute()

    log_audit(u.id, "DELETE_CONTRIBUTION", "savings_goal", goal_id, {"deleted_contribution_id": contrib_id, "amount": float(c_amt), "new_current_amount": float(new_cur)})

    updated_goal = dict(goal[0])
    updated_goal["current_amount"] = float(new_cur)
    updated_goal["is_completed"] = is_comp

    return Response({
        "message": "Contribution removed successfully.",
        "new_current_amount": float(new_cur),
        "is_completed": is_comp,
        "goal": calculate_goal_progress(updated_goal)
    }, status=200)


# ========================================================
# AJO & ESUSU CONNECTED GROUP MANAGEMENT (SECTIONS 5 & 12)
# ========================================================
@api_view(["GET", "POST"])
def ajo_groups(request):
    """
    Connected multi-user Ajo / Esusu group management.
    Admins control settings; active members view group rosters, schedules, announcements.
    Personal finances of members are strictly isolated and never leaked to group admins.
    """
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        # 1. Fetch groups owned by user
        owned_groups = db.table("ajo_groups").select("*").eq("user_id", u.id).eq("is_active", True).execute().data or []
        # 2. Fetch groups where user is an active member
        member_rows = db.table("ajo_members").select("*").eq("user_id", u.id).eq("status", "active").execute().data or []
        member_group_ids = [m["group_id"] for m in member_rows]

        all_groups_map = {g["id"]: g for g in owned_groups}
        if member_group_ids:
            for gid in member_group_ids:
                if gid not in all_groups_map:
                    g_res = db.table("ajo_groups").select("*").eq("id", gid).eq("is_active", True).execute().data
                    if g_res:
                        all_groups_map[gid] = g_res[0]

        enriched = []
        for g in all_groups_map.values():
            summary = calculate_ajo_summary(g)
            summary["is_admin"] = (str(g.get("user_id")) == str(u.id))
            enriched.append(summary)
        return Response(enriched)

    d = request.data
    name = str(d.get("name", "")).strip()[:100]
    grp_type = str(d.get("group_type", "ajo")).lower()
    cycle = str(d.get("cycle_frequency", "monthly")).lower()
    amount = to_decimal(d.get("contribution_amount"))
    members = max(1, int(d.get("total_members", 1)))
    position = max(1, int(d.get("my_position", 1)))
    start_date = d.get("start_date") or date.today().isoformat()
    payout_dest_account = d.get("payout_destination_account_id") or None
    payout_date = d.get("expected_payout_date")
    if not payout_date:
        payout_date = calculate_ajo_payout_date(start_date, cycle, position)

    payout_amt = to_decimal(d.get("payout_amount", 0))
    if payout_amt <= Decimal("0.00"):
        payout_amt = amount * Decimal(str(members))

    if not name or amount <= Decimal("0.00"):
        return Response({"error": "Group name and positive contribution amount required."}, status=400)

    row = {
        "user_id": u.id,
        "name": name,
        "group_type": grp_type if grp_type in ('ajo', 'esusu', 'cooperative', 'other') else 'ajo',
        "cycle_frequency": cycle if cycle in ('daily', 'weekly', 'monthly') else 'monthly',
        "contribution_amount": float(amount),
        "expected_payout_date": str(payout_date)[:10],
        "payout_amount": float(payout_amt),
        "total_members": members,
        "my_position": position,
        "start_date": str(start_date)[:10],
        "contributions_paid_count": int(d.get("contributions_paid_count", 0)),
        "payout_received": bool(d.get("payout_received", False)),
        "payout_destination_account_id": payout_dest_account,
        "notes": str(d.get("notes", ""))[:200],
        "is_active": True
    }
    res = db.table("ajo_groups").insert(row).execute()
    created = res.data[0] if getattr(res, "data", None) else row
    group_id = created.get("id")

    # Add creator as admin in ajo_members
    db.table("ajo_members").insert({
        "group_id": group_id,
        "user_id": u.id,
        "role": "admin",
        "payout_position": position,
        "status": "active"
    }).execute()

    log_audit(u.id, "CREATE", "ajo_group", group_id, {"name": name, "contribution": float(amount)})
    summary = calculate_ajo_summary(created)
    summary["is_admin"] = True
    return Response(summary, status=201)


@api_view(["GET", "POST"])
def ajo_group_members_view(request, pk):
    """
    List members of an Ajo group or manage member status.
    Admin authority enforced for member modifications.
    Non-members receive 404 Not Found to prevent enumeration.
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)
    group = group_data[0]

    # Verify user is admin or active member
    user_memberships = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).eq("status", "active").execute().data
    is_owner = (str(group.get("user_id")) == str(u.id))
    is_admin = is_owner or any(m.get("role") == "admin" for m in user_memberships)
    is_member = is_owner or bool(user_memberships)

    if not is_member:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    if request.method == "GET":
        members = db.table("ajo_members").select("*").eq("group_id", pk).execute().data or []
        return Response({
            "group_id": pk,
            "group_name": group.get("name"),
            "is_admin": is_admin,
            "members": members
        })

    # POST: Admin approves pending join request or updates member position/role
    if not is_admin:
        return Response({"error": "Only group administrators can manage group members."}, status=403)

    target_user_id = str(request.data.get("user_id", "")).strip()
    if not target_user_id:
        return Response({"error": "target user_id is required."}, status=400)

    role = str(request.data.get("role", "member")).lower()
    position = request.data.get("position")
    status_val = str(request.data.get("status", "active")).lower()

    existing = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", target_user_id).execute().data
    if existing:
        # Enforce max members if activating a pending member
        if status_val == "active" and existing[0].get("status") != "active":
            active_count = len(db.table("ajo_members").select("*").eq("group_id", pk).eq("status", "active").execute().data or [])
            max_allowed = int(group.get("total_members", 1))
            if active_count >= max_allowed:
                return Response({"error": f"Group has reached maximum member limit of {max_allowed}."}, status=400)

        db.table("ajo_members").update({
            "role": role,
            "payout_position": position,
            "status": status_val
        }).eq("id", existing[0]["id"]).execute()
        log_audit(u.id, "AJO_UPDATE_MEMBER", "ajo_members", pk, {"member_user_id": target_user_id, "status": status_val, "role": role})
        return Response({"message": "Member updated successfully."})
    else:
        # Direct addition without invite/request is strictly forbidden to protect user consent
        return Response({"error": "Users must join via invite code or submit a join request. Admins cannot force-add members without consent."}, status=400)


@api_view(["POST"])
def ajo_create_invite_view(request, pk):
    """
    Admin generates a hashed invite code for users to join the Ajo group.
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)
    group = group_data[0]

    user_memberships = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).eq("status", "active").execute().data
    is_owner = (str(group.get("user_id")) == str(u.id))
    is_admin = is_owner or any(m.get("role") == "admin" for m in user_memberships)

    if not is_admin:
        return Response({"error": "Only group administrators can create invite codes."}, status=403)

    raw_token = str(uuid.uuid4()).replace("-", "")[:12]
    # Store hashed invite code for integrity verification
    hashed_code = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()[:16]

    max_uses = int(request.data.get("max_uses", 10))
    invite_row = {
        "group_id": pk,
        "invite_code": hashed_code,
        "created_by": u.id,
        "max_uses": max_uses,
        "uses_count": 0,
        "is_active": True
    }
    res = db.table("ajo_invites").insert(invite_row).execute()
    log_audit(u.id, "AJO_CREATE_INVITE", "ajo_invites", pk, {"invite_code": hashed_code, "max_uses": max_uses})
    return Response({
        "invite_code": hashed_code,
        "group_id": pk,
        "max_uses": max_uses,
        "message": "Invite code created successfully."
    }, status=201)


@api_view(["POST"])
def ajo_join_invite_view(request):
    """
    User consents to join an Ajo group by providing a valid hashed invite code.
    Verifies concurrency against group's total_members limit.
    """
    u = user_for(request)
    db = db_client()

    invite_code = str(request.data.get("invite_code", "")).strip()
    if not invite_code:
        return Response({"error": "invite_code is required."}, status=400)

    invites = db.table("ajo_invites").select("*").eq("invite_code", invite_code).eq("is_active", True).execute().data
    if not invites:
        return Response({"error": "Invalid or expired invite code."}, status=404)
    invite = invites[0]
    group_id = invite["group_id"]

    group_data = db.table("ajo_groups").select("*").eq("id", group_id).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or inactive."}, status=404)
    group = group_data[0]

    # Check if already a member
    existing_mem = db.table("ajo_members").select("*").eq("group_id", group_id).eq("user_id", u.id).execute().data
    if existing_mem and existing_mem[0].get("status") == "active":
        return Response({"error": "You are already an active member of this group.", "group_id": group_id}, status=400)

    # Check concurrency / max members
    active_members = db.table("ajo_members").select("*").eq("group_id", group_id).eq("status", "active").execute().data or []
    max_members = int(group.get("total_members", 1))
    if len(active_members) >= max_members:
        return Response({"error": f"Group has reached maximum member limit of {max_members}."}, status=400)

    # Check invite usage limit
    uses = int(invite.get("uses_count", 0))
    max_uses = int(invite.get("max_uses", 10))
    if uses >= max_uses:
        return Response({"error": "This invite code has reached its usage limit."}, status=400)

    # Assign next available payout position
    existing_positions = [int(m.get("payout_position", 0)) for m in active_members if m.get("payout_position")]
    next_pos = None
    for p in range(1, max_members + 1):
        if p not in existing_positions:
            next_pos = p
            break

    if existing_mem:
        db.table("ajo_members").update({
            "status": "active",
            "payout_position": next_pos
        }).eq("id", existing_mem[0]["id"]).execute()
    else:
        new_row = {
            "group_id": group_id,
            "user_id": u.id,
            "role": "member",
            "payout_position": next_pos,
            "status": "active"
        }
        db.table("ajo_members").insert(new_row).execute()

    # Increment invite usage count
    db.table("ajo_invites").update({"uses_count": uses + 1}).eq("id", invite["id"]).execute()
    log_audit(u.id, "AJO_JOIN_INVITE", "ajo_members", group_id, {"invite_code": invite_code, "assigned_position": next_pos})

    return Response({
        "message": "Successfully joined Ajo group with consent.",
        "group_id": group_id,
        "group_name": group.get("name"),
        "payout_position": next_pos
    }, status=200)


@api_view(["POST"])
def ajo_request_join_view(request, pk):
    """
    User submits a join request for an Ajo group (requires admin approval).
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    existing_mem = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).execute().data
    if existing_mem:
        status_cur = existing_mem[0].get("status")
        if status_cur == "active":
            return Response({"error": "You are already an active member of this group."}, status=400)
        elif status_cur == "pending":
            return Response({"error": "Your join request is already pending admin approval."}, status=400)
        else:
            db.table("ajo_members").update({"status": "pending"}).eq("id", existing_mem[0]["id"]).execute()
            return Response({"message": "Join request re-submitted for admin approval."})

    new_row = {
        "group_id": pk,
        "user_id": u.id,
        "role": "member",
        "payout_position": None,
        "status": "pending"
    }
    db.table("ajo_members").insert(new_row).execute()
    log_audit(u.id, "AJO_REQUEST_JOIN", "ajo_members", pk, {})
    return Response({"message": "Join request submitted. Awaiting group admin approval."}, status=201)


@api_view(["GET", "POST"])
def ajo_group_announcements_view(request, pk):
    """
    Group announcements and bulletin board.
    Admins can publish; all group members can read.
    Non-members receive 404 Not Found.
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    user_memberships = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).eq("status", "active").execute().data
    is_admin = (str(group_data[0].get("user_id")) == str(u.id)) or any(m.get("role") == "admin" for m in user_memberships)
    is_member = is_admin or bool(user_memberships)

    if not is_member:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    if request.method == "GET":
        items = db.table("ajo_announcements").select("*").eq("group_id", pk).order("created_at", desc=True).execute().data or []
        return Response(items)

    if not is_admin:
        return Response({"error": "Only group administrators can publish announcements."}, status=403)

    title = str(request.data.get("title", "")).strip()[:150]
    content = str(request.data.get("content", "")).strip()
    if not title or not content:
        return Response({"error": "Announcement title and content are required."}, status=400)

    row = {
        "group_id": pk,
        "created_by": u.id,
        "title": title,
        "content": content
    }
    res = db.table("ajo_announcements").insert(row).execute()
    log_audit(u.id, "AJO_ANNOUNCEMENT", "ajo_announcements", pk, {"title": title})
    return Response(res.data[0] if res.data else row, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def ajo_group_detail(request, pk):
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)
    group = group_data[0]

    # Verify user is admin or active member
    user_memberships = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).eq("status", "active").execute().data
    is_owner = (str(group.get("user_id")) == str(u.id))
    is_admin = is_owner or any(m.get("role") == "admin" for m in user_memberships)
    is_member = is_owner or bool(user_memberships)

    if not is_member:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    if request.method == "GET":
        contribs = db.table("ajo_contributions").select("*").eq("group_id", pk).execute().data or []
        summary = calculate_ajo_summary(group, contribs)
        summary["is_admin"] = is_admin
        return Response(summary)

    # Modifications and Deletions require admin authority
    if not is_admin:
        return Response({"error": "Only group administrators can modify or delete this Ajo group."}, status=403)

    if request.method == "DELETE":
        db.table("ajo_groups").update({"is_active": False}).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "ajo_group", pk, {"deleted": group})
        return Response({"message": "Ajo group tracking removed."})

    d = request.data
    updates = {}
    if "name" in d:
        name_val = str(d["name"]).strip()[:100]
        if not name_val:
            return Response({"error": "Group name cannot be empty."}, status=400)
        updates["name"] = name_val
    if "contribution_amount" in d:
        amt = to_decimal(d["contribution_amount"])
        if amt <= Decimal("0.00"):
            return Response({"error": "Contribution amount must be positive."}, status=400)
        updates["contribution_amount"] = float(amt)
    if "total_members" in d:
        updates["total_members"] = max(1, int(d["total_members"]))
    if "my_position" in d:
        updates["my_position"] = max(1, int(d["my_position"]))
    if "contributions_paid_count" in d:
        updates["contributions_paid_count"] = max(0, int(d["contributions_paid_count"]))
    if "payout_received" in d:
        updates["payout_received"] = bool(d["payout_received"])
    if "cycle_frequency" in d:
        updates["cycle_frequency"] = str(d["cycle_frequency"]).lower()
    if "expected_payout_date" in d:
        updates["expected_payout_date"] = str(d["expected_payout_date"])[:10]
    if "notes" in d:
        updates["notes"] = str(d["notes"])[:200]

    if not updates:
        return Response({"error": "No update fields provided."}, status=400)

    res = db.table("ajo_groups").update(updates).eq("id", pk).execute()
    updated = res.data[0] if getattr(res, "data", None) else {**group, **updates}
    log_audit(u.id, "UPDATE", "ajo_group", pk, updates)
    summary = calculate_ajo_summary(updated)
    summary["is_admin"] = is_admin
    return Response(summary)


@api_view(["GET", "POST"])
def ajo_contributions(request, pk):
    """
    Records an Ajo contribution (manual paid-ticking).
    Increments contributions_paid_count.
    Contributions are strictly savings_contribution (NOT expense) and never count as expenses!
    Non-members receive 404 Not Found.
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("id", pk).eq("is_active", True).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)
    group = group_data[0]

    user_memberships = db.table("ajo_members").select("*").eq("group_id", pk).eq("user_id", u.id).eq("status", "active").execute().data
    is_owner = (str(group.get("user_id")) == str(u.id))
    is_member = is_owner or bool(user_memberships)

    if not is_member:
        return Response({"error": "Ajo group not found or access denied."}, status=404)

    if request.method == "GET":
        data = db.table("ajo_contributions").select("*").eq("group_id", pk).order("contribution_date", desc=True).execute().data
        return Response(data)

    d = request.data
    amount = to_decimal(d.get("amount") or group.get("contribution_amount", 0))
    dt = str(d.get("contribution_date") or date.today().isoformat())[:10]
    note = str(d.get("note", "")).strip()[:150]

    if amount <= Decimal("0.00"):
        return Response({"error": "Positive contribution amount required."}, status=400)

    row = {
        "group_id": pk,
        "user_id": u.id,
        "amount": float(amount),
        "contribution_date": dt[:10],
        "note": note
    }
    res = db.table("ajo_contributions").insert(row).execute()
    created = res.data[0] if getattr(res, "data", None) else row

    # Increment contributions_paid_count on group
    cur_count = int(group.get("contributions_paid_count", 0))
    new_count = cur_count + 1
    db.table("ajo_groups").update({"contributions_paid_count": new_count}).eq("id", pk).execute()

    # Optional: Log transaction if account_id provided
    account_id = d.get("account_id")
    if account_id:
        # Crucial Invariant: Ajo contributions are savings_contribution (NEVER expense)
        tx_row = {
            "user_id": u.id,
            "account_id": account_id,
            "amount": float(amount),
            "kind": "savings_contribution",
            "type_label": "savings_contribution",
            "category": "Savings & Vault Transfers",
            "description": f"Ajo Contribution: {group.get('name')}",
            "transaction_date": dt[:10],
            "status": "approved",
            "is_deleted": False
        }
        db.table("transactions").insert(tx_row).execute()

    log_audit(u.id, "CONTRIBUTE", "ajo_group", pk, {"amount": float(amount), "date": dt[:10], "new_count": new_count})
    return Response({
        "contribution": created,
        "contributions_paid_count": new_count,
        "message": f"Recorded payment for cycle {new_count}. Total members: {group.get('total_members')}."
    }, status=201)


@api_view(["POST"])
def ajo_record_payout_view(request, pk):
    """
    Records receipt of the Ajo lump-sum payout.
    Marks payout_received = True and optionally records an inflow transaction.
    """
    u = user_for(request)
    db = db_client()

    group_data = db.table("ajo_groups").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not group_data:
        return Response({"error": "Ajo group not found or access denied."}, status=404)
    group = group_data[0]

    d = request.data
    payout_date = str(d.get("payout_received_date") or date.today().isoformat())[:10]
    account_id = d.get("account_id") or group.get("payout_destination_account_id")

    contrib_amt = to_decimal(group.get("contribution_amount", 0))
    members = max(1, int(group.get("total_members", 1)))
    payout_amount = to_decimal(d.get("payout_amount") or (contrib_amt * Decimal(str(members))))

    db.table("ajo_groups").update({
        "payout_received": True,
        "payout_received_date": payout_date,
        "payout_destination_account_id": account_id
    }).eq("user_id", u.id).eq("id", pk).execute()

    if account_id:
        tx_row = {
            "user_id": u.id,
            "account_id": account_id,
            "amount": float(payout_amount),
            "kind": "income",
            "direction": "credit",
            "type_label": "income",
            "category": "Other income",
            "description": f"Ajo Payout Received: {group.get('name')}",
            "transaction_date": payout_date,
            "status": "approved",
            "is_deleted": False
        }
        db.table("transactions").insert(tx_row).execute()

    log_audit(u.id, "PAYOUT_RECEIVED", "ajo_group", pk, {"payout_amount": float(payout_amount), "date": payout_date})
    return Response({
        "message": f"Recorded payout receipt of ₦{payout_amount:,.2f} for {group.get('name')}.",
        "payout_amount": float(payout_amount),
        "payout_received_date": payout_date,
        "account_id": account_id
    }, status=200)


# ========================================================
# EMERGENCY FUND PLANNER (PHASE 5 NIGERIAN-FIRST)
# ========================================================
@api_view(["GET", "POST"])
def emergency_fund(request):
    u = user_for(request)
    db = db_client()

    bills_data = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).eq("is_active", True).execute().data
    tx_data = db.table("transactions").select("*").eq("user_id", u.id).execute().data

    if request.method == "GET":
        data = db.table("emergency_fund_plans").select("*").eq("user_id", u.id).execute().data
        plan_raw = data[0] if data else {
            "target_months": 3,
            "monthly_essential_expense": 0.0,
            "current_saved": 0.0
        }
        res_plan = calculate_emergency_fund_plan(plan_raw, bills_data, tx_data)
        return Response(res_plan)

    d = request.data
    target_months = max(1, min(12, int(d.get("target_months", 3))))
    monthly_ess = to_decimal(d.get("monthly_essential_expense", 0))
    current_saved = to_decimal(d.get("current_saved", d.get("current_amount", 0)))

    if monthly_ess <= Decimal("0.00") and bills_data:
        b_summary = calculate_bills_summary(bills_data)
        monthly_ess = to_decimal(b_summary.get("essential_monthly_commitment", 0))

    target = monthly_ess * Decimal(str(target_months))

    row = {
        "user_id": u.id,
        "target_months": target_months,
        "monthly_essential_expense": float(monthly_ess),
        "target_amount": float(target),
        "current_saved": float(current_saved),
        "current_amount": float(current_saved),
        "updated_at": datetime.now().isoformat()
    }
    res = db.table("emergency_fund_plans").upsert(row, on_conflict="user_id").execute()
    saved = res.data[0] if res.data else row
    enriched = calculate_emergency_fund_plan(saved, bills_data, tx_data)
    log_audit(u.id, "UPDATE", "emergency_fund", u.id, {"target_months": target_months, "target_amount": float(target)})
    return Response(enriched, status=200)


# ========================================================
# FINANCIAL CHALLENGES & STREAKS (PHASE 5 NIGERIAN-FIRST)
# ========================================================
@api_view(["GET", "POST"])
def challenges(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("financial_challenges").select("*").eq("user_id", u.id).execute().data
        return Response(data)

    d = request.data
    ctype = d.get("challenge_type", "30_day")
    title = str(d.get("title", "Savings Challenge")).strip()[:100]
    days = int(d.get("target_days", 30))

    row = {
        "user_id": u.id,
        "challenge_type": ctype,
        "title": title,
        "target_days": days,
        "current_streak": 0,
        "status": "active"
    }
    res = db.table("financial_challenges").insert(row).execute()
    return Response(res.data[0], status=201)


@api_view(["POST"])
def challenge_checkin(request, pk):
    u = user_for(request)
    db = db_client()

    ch = db.table("financial_challenges").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not ch:
        return Response({"error": "Challenge not found."}, status=404)

    today_str = date.today().isoformat()
    # Check if already checked in today
    existing = db.table("challenge_checkins").select("*").eq("challenge_id", pk).eq("checkin_date", today_str).execute().data
    if existing:
        return Response({"message": "Already checked in today!", "current_streak": ch[0]["current_streak"]})

    db.table("challenge_checkins").insert({
        "challenge_id": pk,
        "user_id": u.id,
        "checkin_date": today_str,
        "note": str(request.data.get("note", ""))[:150]
    }).execute()

    new_streak = ch[0]["current_streak"] + 1
    new_status = "completed" if new_streak >= ch[0]["target_days"] else "active"
    db.table("financial_challenges").update({"current_streak": new_streak, "status": new_status}).eq("id", pk).execute()

    return Response({"message": "Check-in successful! Streak increased.", "current_streak": new_streak, "status": new_status})


# ========================================================
# "CAN I AFFORD IT?" CALCULATOR (PHASE 6 NIGERIAN-FIRST)
# ========================================================
@api_view(["POST"])
def affordability_check(request):
    d = request.data
    try:
        res = check_affordability(
            purchase_price=d.get("purchase_price"),
            available_balance=d.get("available_balance", 0),
            expected_income=d.get("expected_income", 0),
            upcoming_essential_expenses=d.get("upcoming_essential_expenses", 0)
        )
        return Response(res)
    except (ValueError, TypeError) as exc:
        return Response({"error": str(exc)}, status=400)


# ========================================================
# LOAN CALCULATOR & DEBT REGISTRY ENDPOINTS (PHASE D1)
# ========================================================
@api_view(["POST"])
def loan_calculate(request):
    d = request.data
    try:
        result = calculate_loan(
            principal=d.get("principal"),
            annual_rate=d.get("annual_rate", 0),
            duration_months=d.get("duration_months"),
            frequency=d.get("frequency", "monthly"),
            method=d.get("method", "reducing")
        )
        return Response(result)
    except (ValueError, TypeError) as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["POST"])
def debt_calculator_compare_view(request):
    """
    Side-by-side comparison: reducing-balance vs flat-rate.
    Calculates true APR and Effective Annual Rate (EAR) for flat rate loans.
    """
    d = request.data
    try:
        principal = d.get("principal")
        rate = d.get("rate") or d.get("annual_rate") or d.get("interest_rate", 0)
        duration_months = d.get("duration_months") or d.get("term", 1)
        rate_basis = d.get("rate_basis", "annual")
        frequency = d.get("frequency", "monthly")
        fees = d.get("fees", 0)

        result = calculate_side_by_side_loan(
            principal=principal,
            rate=rate,
            duration_months=duration_months,
            rate_basis=rate_basis,
            frequency=frequency,
            fees=fees
        )
        return Response(result)
    except (ValueError, TypeError) as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["GET", "POST"])
def debts_view(request):
    """
    Debt & Loan Registry: list active user debts or record a new debt/loan.
    Tracks lender (EaseMoni, Carbon, FairMoney, Bank, informal), rate basis, fees, and balance.
    """
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        debts = db.table("debts").select("*").eq("user_id", u.id).order("created_at", desc=True).execute().data
        total_outstanding = sum(to_decimal(d.get("outstanding_balance", 0)) for d in debts)
        total_monthly_commitment = sum(to_decimal(d.get("minimum_payment", 0)) for d in debts)
        return Response({
            "debts": debts,
            "total_debts_count": len(debts),
            "total_outstanding_balance": float(total_outstanding),
            "total_monthly_commitment": float(total_monthly_commitment)
        })

    d = request.data
    lender = str(d.get("lender", "")).strip()[:100]
    lender_type = str(d.get("lender_type", "bank")).strip().lower()
    principal = to_decimal(d.get("principal", 0))
    rate = to_decimal(d.get("interest_rate") or d.get("rate", 0))
    rate_basis = str(d.get("rate_basis", "annual")).strip().lower()
    duration_months = int(d.get("duration_months") or d.get("term", 12))
    repayment_frequency = str(d.get("repayment_frequency", "monthly")).strip().lower()
    calc_method = str(d.get("calculation_method", "reducing")).strip().lower()
    fees = to_decimal(d.get("fees", 0))
    start_date = str(d.get("start_date") or date.today().isoformat())[:10]
    min_payment = to_decimal(d.get("minimum_payment", 0))
    notes = str(d.get("notes", "")).strip()[:500]

    if not lender:
        return Response({"error": "Lender name is required."}, status=400)
    if principal <= Decimal("0.00"):
        return Response({"error": "Principal must be greater than zero."}, status=400)
    if rate < Decimal("0.00"):
        return Response({"error": "Interest rate cannot be negative."}, status=400)
    if duration_months <= 0:
        return Response({"error": "Duration in months must be at least 1."}, status=400)

    # Compute loan schedule & minimum payment if not specified
    nominal_annual = rate * Decimal("12") if rate_basis == "monthly" else rate
    loan_calc = calculate_loan(principal, nominal_annual, duration_months, frequency=repayment_frequency, method=calc_method)
    if min_payment <= Decimal("0.00"):
        min_payment = to_decimal(loan_calc["periodic_payment"])

    outstanding_bal = to_decimal(d.get("outstanding_balance", principal))

    row = {
        "user_id": u.id,
        "lender": lender,
        "lender_type": lender_type if lender_type in ('bank', 'loan_app', 'bnpl', 'informal', 'cooperative', 'other') else 'bank',
        "principal": float(principal),
        "interest_rate": float(rate),
        "rate_basis": rate_basis if rate_basis in ('annual', 'monthly') else 'annual',
        "duration_months": duration_months,
        "start_date": start_date,
        "repayment_frequency": repayment_frequency if repayment_frequency in ('monthly', 'weekly', 'daily') else 'monthly',
        "fees": float(fees),
        "calculation_method": 'flat' if calc_method in ('flat', 'flat_rate') else 'reducing',
        "outstanding_balance": float(outstanding_bal),
        "minimum_payment": float(min_payment),
        "late_fee": float(to_decimal(d.get("late_fee", 0))),
        "status": "active" if outstanding_bal > Decimal("0.00") else "paid_off",
        "notes": notes
    }
    res = db.table("debts").insert(row).execute()
    created = res.data[0] if getattr(res, "data", None) else row
    log_audit(u.id, "CREATE", "debt", created.get("id"), {"lender": lender, "principal": float(principal)})
    return Response(created, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def debt_detail_view(request, pk):
    """Retrieves debt detail, computes updated schedule, or updates/archives debt."""
    u = user_for(request)
    db = db_client()

    existing = db.table("debts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Debt record not found or access denied."}, status=404)
    debt = existing[0]

    if request.method == "GET":
        # Generate current repayment schedule for the debt
        p = to_decimal(debt.get("outstanding_balance") or debt.get("principal", 0))
        r = to_decimal(debt.get("interest_rate", 0))
        basis = debt.get("rate_basis", "annual")
        nominal = r * Decimal("12") if basis == "monthly" else r
        dur = int(debt.get("duration_months", 12))
        method = debt.get("calculation_method", "reducing")
        freq = debt.get("repayment_frequency", "monthly")

        schedule_data = calculate_loan(p if p > Decimal("0.00") else to_decimal(debt.get("principal", 1)), nominal, dur, frequency=freq, method=method)
        debt["schedule"] = schedule_data["schedule"] if p > Decimal("0.00") else []
        debt["total_interest_remaining"] = schedule_data["total_interest"] if p > Decimal("0.00") else 0.00
        debt["total_repayment_remaining"] = schedule_data["total_payment"] if p > Decimal("0.00") else 0.00
        return Response(debt)

    if request.method == "DELETE":
        db.table("debts").delete().eq("user_id", u.id).eq("id", pk).execute()
        log_audit(u.id, "DELETE", "debt", pk)
        return Response({"message": "Debt record deleted successfully.", "id": pk})

    d = request.data
    updates = {}
    if "lender" in d:
        updates["lender"] = str(d["lender"]).strip()[:100]
    if "outstanding_balance" in d:
        bal = to_decimal(d["outstanding_balance"])
        updates["outstanding_balance"] = float(bal)
        if bal <= Decimal("0.00"):
            updates["status"] = "paid_off"
    if "minimum_payment" in d:
        updates["minimum_payment"] = float(to_decimal(d["minimum_payment"]))
    if "late_fee" in d:
        updates["late_fee"] = float(to_decimal(d["late_fee"]))
    if "status" in d and str(d["status"]).lower() in ('active', 'paid_off', 'defaulted', 'settled'):
        updates["status"] = str(d["status"]).lower()
    if "notes" in d:
        updates["notes"] = str(d["notes"]).strip()[:500]

    if updates:
        res = db.table("debts").update(updates).eq("user_id", u.id).eq("id", pk).execute()
        debt = res.data[0] if getattr(res, "data", None) else {**debt, **updates}
        log_audit(u.id, "UPDATE", "debt", pk, updates)

    return Response(debt)


@api_view(["GET", "POST"])
def debt_repayments_view(request, pk):
    """
    Logs a loan repayment against a debt record.
    Calculates principal vs interest split so only interest counts as financing expense.
    Reduces outstanding_balance, sets paid_off when balance reaches 0.
    """
    u = user_for(request)
    db = db_client()

    existing = db.table("debts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Debt record not found or access denied."}, status=404)
    debt = existing[0]

    if request.method == "GET":
        repayments = db.table("debt_repayments").select("*").eq("user_id", u.id).eq("debt_id", pk).order("repayment_date", desc=True).execute().data
        return Response(repayments)

    d = request.data
    amount = to_decimal(d.get("amount", 0))
    if amount <= Decimal("0.00"):
        return Response({"error": "Repayment amount must be positive."}, status=400)

    cur_bal = to_decimal(debt.get("outstanding_balance", 0))
    rate = to_decimal(debt.get("interest_rate", 0))
    basis = debt.get("rate_basis", "annual")
    monthly_rate = (rate / Decimal("100")) if basis == "monthly" else ((rate / Decimal("100")) / Decimal("12"))

    # Compute interest accrued
    accrued_interest = (cur_bal * monthly_rate).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    interest_portion = min(amount, accrued_interest)
    principal_portion = amount - interest_portion

    new_balance = max(Decimal("0.00"), cur_bal - principal_portion)
    new_status = "paid_off" if new_balance == Decimal("0.00") else "active"

    tx_id = d.get("transaction_id")
    repay_date = str(d.get("repayment_date") or date.today().isoformat())[:10]
    notes = str(d.get("notes", "")).strip()[:500]

    repay_row = {
        "debt_id": pk,
        "user_id": u.id,
        "transaction_id": tx_id,
        "amount": float(amount),
        "principal_paid": float(principal_portion),
        "interest_paid": float(interest_portion),
        "repayment_date": repay_date,
        "notes": notes
    }
    repay_res = db.table("debt_repayments").insert(repay_row).execute()
    created_repay = repay_res.data[0] if getattr(repay_res, "data", None) else repay_row

    # Update debt balance and status
    db.table("debts").update({
        "outstanding_balance": float(new_balance),
        "status": new_status
    }).eq("user_id", u.id).eq("id", pk).execute()

    log_audit(u.id, "REPAYMENT", "debt", pk, {
        "amount": float(amount),
        "principal_paid": float(principal_portion),
        "interest_paid": float(interest_portion),
        "new_balance": float(new_balance)
    })

    return Response({
        "repayment": created_repay,
        "principal_paid": float(principal_portion),
        "interest_paid": float(interest_portion),
        "new_outstanding_balance": float(new_balance),
        "status": new_status
    }, status=201)


@api_view(["POST"])
def debt_payoff_strategies_view(request):
    """
    Compares Debt Snowball vs Debt Avalanche across all active debts.
    Returns payoff dates, months to debt-free, and total interest saved.
    """
    u = user_for(request)
    db = db_client()

    extra = request.data.get("extra_monthly_payment", 0)
    debts = request.data.get("debts")
    if not debts:
        # Load user's active debts from database
        debts = db.table("debts").select("*").eq("user_id", u.id).eq("status", "active").execute().data

    result = calculate_snowball_vs_avalanche(debts, extra_monthly_payment=extra)
    return Response(result)


@api_view(["POST"])
def debt_simulate_extra_payment_view(request, pk):
    """
    Simulates impact of adding extra monthly or lump sum payments on a single debt.
    """
    u = user_for(request)
    db = db_client()

    existing = db.table("debts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Debt record not found or access denied."}, status=404)
    debt = existing[0]

    d = request.data
    extra_monthly = d.get("extra_monthly_payment", 0)
    one_time = d.get("one_time_payment", 0)

    p = to_decimal(debt.get("outstanding_balance") or debt.get("principal", 0))
    r = to_decimal(debt.get("interest_rate", 0))
    basis = debt.get("rate_basis", "annual")
    annual = r * Decimal("12") if basis == "monthly" else r
    dur = int(debt.get("duration_months", 12))
    method = debt.get("calculation_method", "reducing")

    sim = simulate_extra_debt_payment(
        principal=p,
        annual_rate=annual,
        duration_months=dur,
        method=method,
        extra_monthly=extra_monthly,
        one_time=one_time
    )
    return Response(sim)


@api_view(["GET"])
def debt_schedule_export_csv_view(request, pk):
    """Exports loan repayment schedule as downloadable CSV."""
    import csv
    from django.http import HttpResponse

    u = user_for(request)
    db = db_client()

    existing = db.table("debts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Debt record not found or access denied."}, status=404)
    debt = existing[0]

    p = to_decimal(debt.get("principal", 0))
    r = to_decimal(debt.get("interest_rate", 0))
    basis = debt.get("rate_basis", "annual")
    annual = r * Decimal("12") if basis == "monthly" else r
    dur = int(debt.get("duration_months", 12))
    method = debt.get("calculation_method", "reducing")

    calc = calculate_loan(p, annual, dur, method=method)
    schedule = calc["schedule"]

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="debt_schedule_{debt.get("lender")[:15]}.csv"'

    writer = csv.writer(response)
    writer.writerow(["Period", "Starting Balance (NGN)", "Payment (NGN)", "Principal (NGN)", "Interest (NGN)", "Ending Balance (NGN)"])
    for row in schedule:
        writer.writerow([row["period"], f"{row['starting_balance']:.2f}", f"{row['payment']:.2f}", f"{row['principal']:.2f}", f"{row['interest']:.2f}", f"{row['ending_balance']:.2f}"])

    return response


@api_view(["GET", "POST"])
def loan_scenarios(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        scenarios = db.table("loan_scenarios").select("*").eq("user_id", u.id).order("created_at", desc=True).execute().data
        return Response(scenarios)

    d = request.data
    name = str(d.get("name", "My Loan Scenario")).strip()[:100]
    if not name:
        name = "My Loan Scenario"

    try:
        calc = calculate_loan(
            principal=d.get("principal"),
            annual_rate=d.get("annual_rate", 0),
            duration_months=d.get("duration_months"),
            frequency=d.get("frequency", "monthly"),
            method=d.get("method", "reducing")
        )
    except (ValueError, TypeError) as exc:
        return Response({"error": str(exc)}, status=400)

    row = {
        "user_id": u.id,
        "name": name,
        "principal": calc["principal"],
        "annual_rate": calc["annual_rate"],
        "duration_months": calc["duration_months"],
        "frequency": calc["frequency"],
        "method": calc["method"],
        "periodic_payment": calc["periodic_payment"],
        "total_interest": calc["total_interest"],
        "total_payment": calc["total_payment"]
    }
    res = db.table("loan_scenarios").insert(row).execute()
    scen_id = res.data[0]["id"] if res.data else None
    log_audit(u.id, "CREATE", "loan_scenario", scen_id, {"name": name, "principal": calc["principal"]})
    return Response(res.data[0], status=201)


@api_view(["GET", "DELETE"])
def loan_scenario_detail(request, pk):
    u = user_for(request)
    db = db_client()
    existing = db.table("loan_scenarios").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Loan scenario not found or access denied."}, status=404)

    if request.method == "GET":
        return Response(existing[0])

    db.table("loan_scenarios").delete().eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "DELETE", "loan_scenario", pk, {"deleted": existing[0]})
    return Response({"message": "Loan scenario deleted."})


# ========================================================
# NAIJAPOCKET INTELLIGENCE (HEALTH SCORE & INSIGHTS - PHASE 7)
# ========================================================
@api_view(["GET"])
def intelligence_health_score(request):
    u = user_for(request)
    db = db_client()

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    bud_list = db.table("budgets").select("*").eq("user_id", u.id).execute().data
    goal_list = db.table("savings_goals").select("*").eq("user_id", u.id).execute().data
    bill_list = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).execute().data

    score_data = calculate_financial_health_score(tx_list, bud_list, goal_list, bills=bill_list)
    return Response(score_data)


@api_view(["GET"])
def intelligence_insights(request):
    u = user_for(request)
    db = db_client()

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    bud_list = db.table("budgets").select("*").eq("user_id", u.id).execute().data
    goal_list = db.table("savings_goals").select("*").eq("user_id", u.id).execute().data
    bill_list = db.table("bills_and_subscriptions").select("*").eq("user_id", u.id).execute().data

    insights = generate_rule_based_insights(tx_list, budgets=bud_list, goals=goal_list, bills=bill_list)
    forecast = calculate_irregular_income_forecast(tx_list)

    real_tx = [t for t in tx_list if t.get('kind') in ('income', 'expense')]
    biz_inc = sum(to_decimal(t.get('amount', 0)) for t in real_tx if t.get('scope') == 'business' and t.get('kind') == 'income')
    biz_exp = sum(to_decimal(t.get('amount', 0)) for t in real_tx if t.get('scope') == 'business' and t.get('kind') == 'expense')
    biz_profit = biz_inc - biz_exp

    return Response({
        "insights": insights,
        "irregular_income_forecast": forecast,
        "business_performance": {
            "business_revenue": float(biz_inc),
            "operating_expenses": float(biz_exp),
            "net_business_profit": float(biz_profit)
        },
        "business_profit": float(biz_profit)
    })


@api_view(["GET"])
def education_lessons(request):
    """
    Backwards-compatible endpoint for mobile app / legacy clients.
    Returns all 8 launch guides formatted in the familiar lesson structure.
    """
    cat = request.query_params.get("category")
    diff = request.query_params.get("difficulty")
    query = request.query_params.get("q", "").lower().strip()

    u = None
    try:
        u = user_for(request)
    except Exception:
        u = None

    progress_map = get_user_progress_map(u.id) if u else {}

    results = []
    for g in LAUNCH_GUIDES:
        if cat and cat.lower() != "all" and g.get("category", "").lower() != cat.lower():
            continue
        if diff and diff.lower() != "all" and g.get("difficulty", "").lower() != diff.lower():
            continue
        if query:
            searchable = f"{g['title']} {g['summary']} {g['takeaway']} {' '.join(g.get('tags', []))}".lower()
            if query not in searchable:
                continue

        p = progress_map.get(g["slug"], {})
        results.append({
            "id": g["id"],
            "slug": g["slug"],
            "title": g["title"],
            "category": g["category"],
            "read_time": g["reading_time"],
            "reading_time_minutes": g["reading_time_minutes"],
            "difficulty": g["difficulty"],
            "tags": g["tags"],
            "summary": g["summary"],
            "takeaway": g["takeaway"],
            "content": g["content"],
            "last_reviewed_date": g["last_reviewed_date"],
            "calculator": g.get("calculator"),
            "citations": g.get("citations", []),
            "disclaimer": STANDARD_DISCLAIMER,
            "is_completed": p.get("is_completed", False),
            "is_bookmarked": p.get("is_bookmarked", False),
            "progress_pct": p.get("progress_pct", 0),
            "last_read_at": p.get("last_read_at")
        })

    return Response(results)


@api_view(["GET"])
def education_guides_list_view(request):
    """
    Phase C1: List content-managed financial education guides adapted to Nigeria.
    Supports filtering by category, difficulty, and keyword search.
    Attaches per-user bookmark and progress states when authenticated.
    """
    cat = request.query_params.get("category")
    diff = request.query_params.get("difficulty")
    query = request.query_params.get("q", "").lower().strip()

    u = None
    try:
        u = user_for(request)
    except Exception:
        u = None

    progress_map = get_user_progress_map(u.id) if u else {}

    guides = []
    for g in LAUNCH_GUIDES:
        if cat and cat.lower() != "all" and g.get("category", "").lower() != cat.lower():
            continue
        if diff and diff.lower() != "all" and g.get("difficulty", "").lower() != diff.lower():
            continue
        if query:
            searchable = f"{g['title']} {g['summary']} {g['takeaway']} {' '.join(g.get('tags', []))}".lower()
            if query not in searchable:
                continue

        p = progress_map.get(g["slug"], {})
        guides.append({
            "id": g["id"],
            "slug": g["slug"],
            "title": g["title"],
            "summary": g["summary"],
            "takeaway": g["takeaway"],
            "reading_time": g["reading_time"],
            "reading_time_minutes": g["reading_time_minutes"],
            "difficulty": g["difficulty"],
            "category": g["category"],
            "tags": g["tags"],
            "last_reviewed_date": g["last_reviewed_date"],
            "has_calculator": bool(g.get("calculator")),
            "calculator_type": g.get("calculator", {}).get("type") if g.get("calculator") else None,
            "citations_count": len(g.get("citations", [])),
            "is_completed": p.get("is_completed", False),
            "is_bookmarked": p.get("is_bookmarked", False),
            "progress_pct": p.get("progress_pct", 0),
            "last_read_at": p.get("last_read_at")
        })

    return Response({
        "count": len(guides),
        "results": guides,
        "categories": ["saving-money", "budgeting", "debt-management", "banking-security", "foreign-exchange"],
        "difficulties": ["beginner", "intermediate", "advanced"],
        "disclaimer": STANDARD_DISCLAIMER
    })


@api_view(["GET"])
def education_guide_detail_view(request, slug):
    """
    Phase C1: Retrieve a full financial education guide with content, citations,
    calculator specification, and per-user progress.
    """
    guide = GUIDES_BY_SLUG.get(slug)
    if not guide:
        return Response({"error": f"Education guide '{slug}' not found."}, status=404)

    u = None
    try:
        u = user_for(request)
    except Exception:
        u = None

    progress_map = get_user_progress_map(u.id) if u else {}
    p = progress_map.get(slug, {})

    payload = dict(guide)
    payload["is_completed"] = p.get("is_completed", False)
    payload["is_bookmarked"] = p.get("is_bookmarked", False)
    payload["progress_pct"] = p.get("progress_pct", 0)
    payload["last_read_at"] = p.get("last_read_at")
    payload["disclaimer"] = STANDARD_DISCLAIMER
    return Response(payload)


@api_view(["POST"])
def education_guide_bookmark_view(request, slug):
    """
    Phase C1: Toggle bookmark status for a guide.
    """
    u = user_for(request)
    try:
        row = toggle_user_bookmark(u.id, slug)
        return Response({
            "guide_slug": slug,
            "is_bookmarked": row.get("is_bookmarked", False),
            "message": "Bookmark updated successfully."
        })
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["POST"])
def education_guide_progress_view(request, slug):
    """
    Phase C1: Update reading progress percentage and completion status for a guide.
    """
    u = user_for(request)
    progress_pct = request.data.get("progress_pct", 0)
    is_completed = request.data.get("is_completed")

    try:
        row = update_user_progress(u.id, slug, progress_pct, is_completed)
        return Response({
            "guide_slug": slug,
            "progress_pct": row.get("progress_pct", 0),
            "is_completed": row.get("is_completed", False),
            "last_read_at": row.get("last_read_at"),
            "message": "Reading progress updated successfully."
        })
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["POST"])
def education_calculator_evaluate_view(request):
    """
    Phase C1: Evaluate interactive calculators inside education guides.
    Calculators: emergency_fund, adapted_budget, loan_comparison, fx_spread.
    """
    d = request.data or {}
    calc_type = d.get("calculator_type") or d.get("type")
    inputs = d.get("inputs") or d

    u = None
    try:
        u = user_for(request)
    except Exception:
        u = None

    try:
        result = evaluate_guide_calculator(calc_type, inputs, user_id=u.id if u else None)
        return Response(result)
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)


# ========================================================
# POCKET COACH ASSISTANT (CONSENT FIRST - POST-PHASE 10)
# ========================================================
@api_view(["GET", "POST", "DELETE"])
def pocket_coach_consent(request):
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("ai_consents").select("*").eq("user_id", u.id).execute().data
        has_consent = bool(data[0]["has_consented"]) if data else False
        return Response({"has_consented": has_consent})

    if request.method == "DELETE":
        db.table("ai_consents").upsert({"user_id": u.id, "has_consented": False, "updated_at": datetime.now().isoformat()}).execute()
        return Response({"has_consented": False, "message": "Consent revoked."})

    # POST: grant consent
    db.table("ai_consents").upsert({"user_id": u.id, "has_consented": True, "consented_at": datetime.now().isoformat()}).execute()
    return Response({"has_consented": True, "message": "Consent granted."})


@api_view(["POST"])
def pocket_coach(request):
    u = user_for(request)
    db = db_client()

    consent_data = db.table("ai_consents").select("*").eq("user_id", u.id).execute().data
    has_consent = bool(consent_data[0]["has_consented"]) if consent_data else False

    question = str(request.data.get("question", "")).strip()
    if not question:
        return Response({"error": "Provide a question for Pocket Coach."}, status=400)

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    bud_list = db.table("budgets").select("*").eq("user_id", u.id).execute().data
    goal_list = db.table("savings_goals").select("*").eq("user_id", u.id).execute().data

    answer = generate_pocket_coach_answer(
        user_id=u.id,
        question=question,
        transactions=tx_list,
        budgets=bud_list,
        goals=goal_list,
        has_consent=has_consent
    )
    return Response(answer)


# ========================================================
# REPORTS & ANALYTICS (PHASE 7 - TRANSFERS EXCLUDED)
# ========================================================
@api_view(["GET"])
def reports_summary(request):
    u = user_for(request)
    db = db_client()

    start_date = request.query_params.get("start_date")
    end_date = request.query_params.get("end_date")

    query = db.table("transactions").select("*").eq("user_id", u.id)
    if start_date:
        query = query.gte("transaction_date", start_date)
    if end_date:
        query = query.lte("transaction_date", end_date)

    tx_list = query.execute().data
    acc_list = db.table("accounts").select("*").eq("user_id", u.id).execute().data
    bud_list = db.table("budgets").select("*").eq("user_id", u.id).execute().data

    # Read through unified shared calculation service
    summary = calculate_financial_summary(tx_list, acc_list, budgets=bud_list)

    cat_breakdown = {}
    monthly_trend = {}
    total_transfers = Decimal("0.00")

    for t in tx_list:
        amt = to_decimal(t.get("amount", 0))
        t_date = str(t.get("transaction_date", ""))[:7]
        cat = t.get("category", "Uncategorized")
        kind = t.get("kind", "expense")
        status = t.get("status", "approved")

        if status in ("pending_review", "excluded"):
            continue

        if kind in ("transfer", "savings_contribution"):
            total_transfers += amt
            continue

        if kind == "income":
            if t_date not in monthly_trend:
                monthly_trend[t_date] = {"income": Decimal("0.00"), "expense": Decimal("0.00")}
            monthly_trend[t_date]["income"] += amt
        elif kind == "expense":
            cat_breakdown[cat] = cat_breakdown.get(cat, Decimal("0.00")) + amt
            if t_date not in monthly_trend:
                monthly_trend[t_date] = {"income": Decimal("0.00"), "expense": Decimal("0.00")}
            monthly_trend[t_date]["expense"] += amt

    savings_rate = Decimal("0.00")
    if summary["total_income"] > 0:
        savings_rate = max(
            Decimal("0.00"),
            ((to_decimal(summary["net_cashflow"]) / to_decimal(summary["total_income"])) * Decimal("100")).quantize(Decimal("0.1"))
        )

    tot_exp = to_decimal(summary["total_expense"])
    sorted_cats = sorted(
        [{"category": c, "amount": float(a), "percentage": float((a / tot_exp * Decimal("100")).quantize(Decimal("0.1"))) if tot_exp > 0 else 0}
         for c, a in cat_breakdown.items()],
        key=lambda x: x["amount"],
        reverse=True
    )

    trend_list = [
        {"month": m, "income": float(data["income"]), "expense": float(data["expense"]), "net": float(data["income"] - data["expense"])}
        for m, data in sorted(monthly_trend.items())
    ]

    forecast = calculate_irregular_income_forecast(tx_list)

    return Response({
        "total_income": summary["total_income"],
        "total_expense": summary["total_expense"],
        "gross_expense": summary["gross_expense"],
        "total_refund": summary["total_refund"],
        "total_transfers": float(total_transfers),
        "net_cash_flow": summary["net_cashflow"],
        "available_balance": summary["available_balance"],
        "savings_rate_percent": float(savings_rate),
        "category_breakdown": sorted_cats,
        "monthly_trend": trend_list,
        "irregular_income_forecast": forecast,
        "transaction_count": len(tx_list),
        "data_health": summary["data_health"],
        "source_breakdown": summary["source_breakdown"],
        "account_balances": summary["account_balances"],
        "budget_summary": summary.get("budget_summary")
    })


def reports_export(request):
    if request.method != "GET":
        return HttpResponse("Method Not Allowed", status=405)
    u = user_for(request)
    db = db_client()

    start_date = request.GET.get("start_date")
    end_date = request.GET.get("end_date")
    fmt = str(request.GET.get("format", "csv")).lower()

    query = db.table("transactions").select("*").eq("user_id", u.id).order("transaction_date", desc=True)
    if start_date:
        query = query.gte("transaction_date", start_date)
    if end_date:
        query = query.lte("transaction_date", end_date)

    tx_list = query.execute().data
    date_str = date.today().isoformat()

    if fmt == "pdf":
        date_label = f"{start_date or 'Start'} to {end_date or 'Present'}" if (start_date or end_date) else "All Recorded History"
        user_email = getattr(u, "email", None) or "Valued Member"
        pdf_content = generate_transactions_pdf(tx_list, user_name=user_email, date_range_label=date_label)
        filename = f"naijapocket_report_{date_str}.pdf"
        response = HttpResponse(pdf_content, content_type="application/pdf")
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        return response

    csv_content = generate_transactions_csv(tx_list)
    filename = f"naijapocket_transactions_{date_str}.csv"
    response = HttpResponse(csv_content, content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


# ========================================================
# PHASE 3B: TRACKING ACCOUNTS & CASH RECORDING (CORE DATA MODULE)
# ========================================================
@api_view(["GET", "POST"])
def accounts_view(request):
    """
    List or create user-owned tracking accounts (manual records only - no bank connections).
    Calculates live current balance using the shared calculation service.
    """
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        acc_list = db.table("accounts").select("*").eq("user_id", u.id).order("created_at").execute().data
        tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
        summary = calculate_financial_summary(tx_list, acc_list)

        # Merge calculated balance into each account row
        res = []
        for acc in acc_list:
            acc_id = str(acc["id"])
            calc_data = summary["account_balances"].get(acc_id, {})
            res.append({
                **acc,
                "current_balance": calc_data.get("current_balance", float(acc.get("opening_balance", 0)))
            })
        return Response(res)

    # POST: create new tracking account
    d = request.data
    name = str(d.get("name", "")).strip()[:100]
    acc_type = str(d.get("type", "bank")).lower()
    opening_bal = to_decimal(d.get("opening_balance", 0))

    valid_types = (
        'bank', 'commercial_bank', 'cash', 'cash_wallet', 'savings',
        'savings_vault', 'vault', 'wallet', 'mobile_wallet', 'business_cash', 'other'
    )
    if not name or acc_type not in valid_types:
        return Response({"error": f"Valid account name and type ({', '.join(valid_types)}) required."}, status=400)

    institution = str(d.get("institution", "")).strip()[:100] or None
    account_number = str(d.get("account_number", "")).strip()
    account_number_masked = mask_account_identifier(account_number) if account_number else (str(d.get("account_number_masked", "")).strip() or None)
    as_of_date = str(d.get("as_of_date", datetime.now(zoneinfo.ZoneInfo("Africa/Lagos")).date().isoformat()))[:10]

    row = {
        "user_id": u.id,
        "name": name,
        "type": acc_type,
        "institution": institution,
        "account_number_masked": account_number_masked,
        "currency": d.get("currency", "NGN")[:3].upper() if d.get("currency") else "NGN",
        "opening_balance": float(opening_bal),
        "as_of_date": as_of_date,
        "is_archived": False
    }
    created = db.table("accounts").insert(row).execute().data[0]
    log_audit(u.id, "CREATE", "account", created["id"], {"name": name, "type": acc_type, "institution": institution})
    return Response(created, status=201)


@api_view(["GET", "PUT", "PATCH", "DELETE"])
def account_detail_view(request, pk):
    u = user_for(request)
    db = db_client()

    existing = db.table("accounts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Account not found or access denied."}, status=404)
    acc = existing[0]

    if request.method == "GET":
        user_accounts = db.table("accounts").select("*").eq("user_id", u.id).execute().data
        tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
        summary = calculate_financial_summary(tx_list, user_accounts)
        bal = summary["account_balances"].get(str(pk), {}).get("current_balance", float(acc["opening_balance"]))
        return Response({**acc, "current_balance": bal})

    if request.method in ("PUT", "PATCH"):
        d = request.data
        updates = {}
        if "name" in d and str(d["name"]).strip():
            updates["name"] = str(d["name"]).strip()[:100]
        if "institution" in d:
            updates["institution"] = str(d["institution"]).strip()[:100] or None
        if "account_number" in d:
            updates["account_number_masked"] = mask_account_identifier(d["account_number"])
        elif "account_number_masked" in d:
            updates["account_number_masked"] = str(d["account_number_masked"]).strip() or None
        if "as_of_date" in d:
            updates["as_of_date"] = str(d["as_of_date"])[:10]
        if "type" in d and str(d["type"]).lower() in (
            'bank', 'commercial_bank', 'cash', 'cash_wallet', 'savings',
            'savings_vault', 'vault', 'wallet', 'mobile_wallet', 'business_cash', 'other'
        ):
            updates["type"] = str(d["type"]).lower()
        if "opening_balance" in d:
            updates["opening_balance"] = float(to_decimal(d["opening_balance"]))
        if "is_archived" in d:
            updates["is_archived"] = bool(d["is_archived"])

        if updates:
            res = db.table("accounts").update(updates).eq("user_id", u.id).eq("id", pk).execute()
            acc = res.data[0]
            log_audit(u.id, "UPDATE", "account", pk, updates)
        return Response(acc)

    # DELETE: archive account rather than destroying historical ledger integrity
    db.table("accounts").update({"is_archived": True}).eq("user_id", u.id).eq("id", pk).execute()
    log_audit(u.id, "ARCHIVE", "account", pk)
    return Response({"message": "Account archived successfully.", "id": pk, "is_archived": True})


@api_view(["POST"])
def account_reconcile_view(request, pk):
    """
    Compares statement balance entered by user against recorded ledger balance.
    Optionally generates a clearly labelled system_adjustment transaction.
    """
    u = user_for(request)
    db = db_client()

    existing = db.table("accounts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Account not found or access denied."}, status=404)
    acc = existing[0]

    d = request.data
    statement_balance = to_decimal(d.get("statement_balance"))
    statement_date = str(d.get("statement_date", date.today().isoformat()))[:10]
    create_adj = bool(d.get("create_adjustment", False))

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    result = reconcile_account(acc, statement_balance, statement_date, tx_list)

    if create_adj and result["difference"] != 0.0:
        diff_dec = to_decimal(result["difference"])
        adj_row = {
            "user_id": u.id,
            "account_id": pk,
            "kind": "adjustment",
            "scope": "personal",
            "source": "system_adjustment",
            "amount": float(abs(diff_dec)),
            "category": "Adjustments",
            "description": f"Statement Reconciliation Adjustment ({statement_date})",
            "is_essential": False,
            "is_reconciled": True,
            "transaction_date": statement_date
        }
        db.table("transactions").insert(adj_row).execute()
        log_audit(u.id, "CREATE", "reconciliation_adjustment", pk, {"difference": float(diff_dec)})
        result["adjustment_created"] = True
    else:
        result["adjustment_created"] = False

    return Response(result)


@api_view(["GET"])
def account_integrity_view(request, pk):
    """
    Verifies running balance progression against opening balance and committed transactions,
    detecting any balance drift (Phase M1 Periodic Integrity Check).
    """
    u = user_for(request)
    db = db_client()

    existing = db.table("accounts").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not existing:
        return Response({"error": "Account not found or access denied."}, status=404)
    acc = existing[0]

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data or []
    summary = calculate_financial_summary(tx_list, [acc])
    calc_bal = summary["account_balances"].get(str(pk), {}).get("current_balance", float(acc.get("opening_balance", 0)))

    # Step-by-step credits and debits check
    total_credits = Decimal("0.00")
    total_debits = Decimal("0.00")
    committed_count = 0

    for t in tx_list:
        if not is_transaction_committed(t):
            continue
        amt = to_decimal(t.get("amount", 0))
        kind = t.get("kind")
        acc_id = str(t.get("account_id"))
        dest_acc_id = str(t.get("destination_account_id")) if t.get("destination_account_id") else None

        if kind in ("transfer", "savings_contribution"):
            if dest_acc_id == str(pk):
                total_credits += amt
                committed_count += 1
            elif acc_id == str(pk):
                dirn = t.get("direction")
                if dirn == "credit":
                    total_credits += amt
                else:
                    total_debits += amt
                committed_count += 1
        elif acc_id == str(pk):
            committed_count += 1
            if kind in ("income", "refund"):
                total_credits += amt
            elif kind in ("expense", "bank_charge", "loan_repayment"):
                total_debits += amt
            elif kind == "adjustment":
                if amt >= Decimal("0.00"):
                    total_credits += amt
                else:
                    total_debits += abs(amt)

    op_bal = to_decimal(acc.get("opening_balance", 0))
    expected_bal = op_bal + total_credits - total_debits
    drift = to_decimal(calc_bal) - expected_bal

    return Response({
        "account_id": pk,
        "account_name": acc.get("name"),
        "account_type": acc.get("type"),
        "institution": acc.get("institution"),
        "account_number_masked": acc.get("account_number_masked"),
        "opening_balance": float(op_bal),
        "total_credits": float(total_credits),
        "total_debits": float(total_debits),
        "current_balance": float(calc_bal),
        "calculated_balance": float(expected_bal),
        "drift_detected": abs(drift) > Decimal("0.00"),
        "drift_amount": float(drift),
        "integrity_status": "intact" if abs(drift) == Decimal("0.00") else "drift_detected",
        "committed_transaction_count": committed_count
    })


@api_view(["POST"])
def cash_recording_view(request):
    """
    Dedicated quick cash entry screen handling:
    cash_received (income), cash_spent (expense), deposited_to_bank (transfer),
    withdrawn_from_bank (transfer), moved_between_accounts (transfer), cash_kept (balance note).
    """
    u = user_for(request)
    db = db_client()
    d = request.data

    action = d.get("action")
    amount = to_decimal(d.get("amount", 0))
    cash_account_id = d.get("cash_account_id")
    bank_account_id = d.get("bank_account_id")
    category = str(d.get("category", "")).strip() or "Cash"
    description = str(d.get("description", "")).strip() or "Cash Entry"
    tx_date = str(d.get("transaction_date", date.today().isoformat()))[:10]

    valid_actions = ('cash_received', 'cash_spent', 'deposited_to_bank', 'withdrawn_from_bank', 'moved_between_accounts', 'cash_kept')
    if action not in valid_actions:
        return Response({"error": f"Action must be one of: {', '.join(valid_actions)}."}, status=400)

    if action == 'cash_kept':
        if amount < Decimal("0.00"):
            return Response({"error": "Cash balance cannot be negative."}, status=400)
    else:
        if amount <= Decimal("0.00"):
            return Response({"error": "Amount must be greater than zero."}, status=400)

    # Validate account selection
    if action in ('cash_spent', 'cash_received', 'cash_kept'):
        if not cash_account_id:
            return Response({"error": "Cash account is required."}, status=400)
    elif action in ('deposited_to_bank', 'withdrawn_from_bank', 'moved_between_accounts'):
        if not cash_account_id or not bank_account_id:
            return Response({"error": "Both accounts are required for this transfer."}, status=400)
        if cash_account_id == bank_account_id:
            return Response({"error": "Source and destination accounts must be different."}, status=400)

    if action == 'cash_kept':
        # "Cash kept" is a balance note on a cash account and is not income.
        if cash_account_id:
            try:
                db.table("accounts").update({"opening_balance": float(amount)}).eq("user_id", u.id).eq("id", cash_account_id).execute()
            except Exception:
                pass
        return Response({"message": "Cash balance note recorded.", "cash_balance": float(amount), "account_id": cash_account_id})

    if action == 'cash_received':
        row = {
            "user_id": u.id,
            "account_id": cash_account_id,
            "kind": "income",
            "scope": "personal",
            "source": "cash",
            "amount": float(amount),
            "category": category if category != "Cash" else "Other income",
            "description": description,
            "transaction_date": tx_date
        }
    elif action == 'cash_spent':
        row = {
            "user_id": u.id,
            "account_id": cash_account_id,
            "kind": "expense",
            "scope": "personal",
            "source": "cash",
            "amount": float(amount),
            "category": category if category != "Cash" else "Other expenses",
            "description": description,
            "transaction_date": tx_date
        }
    elif action in ('deposited_to_bank', 'withdrawn_from_bank', 'moved_between_accounts'):
        if action == 'withdrawn_from_bank':
            src_acc, dst_acc = bank_account_id, cash_account_id
            desc = description or "ATM cash withdrawal to wallet"
        elif action == 'deposited_to_bank':
            src_acc, dst_acc = cash_account_id, bank_account_id
            desc = description or "Cash deposit to bank account"
        else:
            src_acc, dst_acc = cash_account_id, bank_account_id
            desc = description or "Internal transfer between own accounts"

        transfer_group_id = str(uuid.uuid4())
        leg1 = {
            "user_id": u.id,
            "account_id": src_acc,
            "destination_account_id": dst_acc,
            "transfer_group_id": transfer_group_id,
            "transfer_paired": True,
            "direction": "debit",
            "type_label": "internal transfer",
            "kind": "transfer",
            "scope": "personal",
            "source": "cash",
            "amount": float(amount),
            "category": "Transfers",
            "description": desc,
            "transaction_date": tx_date,
            "status": "approved",
            "is_deleted": False
        }
        leg2 = {
            "user_id": u.id,
            "account_id": dst_acc,
            "destination_account_id": src_acc,
            "transfer_group_id": transfer_group_id,
            "transfer_paired": True,
            "direction": "credit",
            "type_label": "internal transfer",
            "kind": "transfer",
            "scope": "personal",
            "source": "cash",
            "amount": float(amount),
            "category": "Transfers",
            "description": desc,
            "transaction_date": tx_date,
            "status": "approved",
            "is_deleted": False
        }
        res1 = db.table("transactions").insert(leg1).execute()
        res2 = db.table("transactions").insert(leg2).execute()
        created = res1.data[0] if getattr(res1, "data", None) else leg1
        log_audit(u.id, "TRANSFER", "cash_transaction", transfer_group_id, {"action": action, "amount": float(amount)})
        return Response(created, status=201)

    res = db.table("transactions").insert(row).execute()
    created = res.data[0]
    log_audit(u.id, "CREATE", "cash_transaction", created["id"], {"action": action, "amount": float(amount)})
    return Response(created, status=201)


# ========================================================
# GUIDED FINANCIAL ONBOARDING (PHASE 2 / 3B)
# ========================================================
@api_view(["GET", "POST"])
def financial_onboarding_view(request):
    """
    Guided financial onboarding at first sign-in (skippable, finishable later in settings).
    Captures income source, frequency, range, goals, and creates tracking accounts.
    """
    u = user_for(request)
    db = db_client()

    if request.method == "GET":
        data = db.table("financial_onboarding").select("*").eq("user_id", u.id).execute().data
        if data:
            return Response(data[0])
        return Response({"is_completed": False})

    d = request.data
    updates = {
        "user_id": u.id,
        "main_income_source": d.get("main_income_source"),
        "income_frequency": d.get("income_frequency"),
        "income_range": d.get("income_range"),
        "regular_expenses": d.get("regular_expenses", []),
        "financial_goals": d.get("financial_goals", []),
        "created_account_names": d.get("created_account_names", []),
        "statement_import_interest": bool(d.get("statement_import_interest", False)),
        "is_completed": bool(d.get("is_completed", True)),
        "updated_at": datetime.now().isoformat()
    }

    # Upsert onboarding answers
    res = db.table("financial_onboarding").upsert(updates).execute()

    # Automatically create user's tracking accounts if specified in onboarding
    account_names = d.get("created_account_names", [])
    if isinstance(account_names, list):
        for acc_name in account_names:
            name_str = str(acc_name).strip()[:100]
            if name_str:
                acc_type = 'bank'
                if any(w in name_str.lower() for w in ['cash', 'wallet', 'pocket']):
                    acc_type = 'cash'
                elif any(w in name_str.lower() for w in ['saving', 'piggy', 'cowry']):
                    acc_type = 'savings'
                db.table("accounts").insert({
                    "user_id": u.id,
                    "name": name_str,
                    "type": acc_type,
                    "opening_balance": 0.00
                }).execute()

    log_audit(u.id, "UPDATE", "financial_onboarding")
    return Response(res.data[0] if res.data else updates)


# ========================================================
# PHASE 9B: BANK STATEMENT IMPORT (PDF & CSV)
# ========================================================
@api_view(["POST"])
def statement_upload_view(request):
    """
    Upload a PDF or CSV bank statement file, extract tabular transaction records,
    detect duplicates via deterministic fingerprints, and create a review batch.
    Never connects directly to any bank.
    """
    u = user_for(request)
    db = db_client()

    upload_file = request.FILES.get("file")
    if not upload_file:
        return Response({"error": "Please provide a valid file upload ('file')."}, status=400)

    if upload_file.size == 0:
        return Response({"error": "The uploaded file is empty."}, status=400)

    account_id = request.data.get("account_id") or None
    filename = upload_file.name
    ext = os.path.splitext(filename)[1].lower()

    supported_exts = ('.csv', '.pdf', '.xlsx', '.xls', '.ofx', '.qfx', '.qbo', '.mt940', '.sta', '.940', '.xml', '.txt')
    if ext not in supported_exts:
        return Response({"error": "Unsupported file format. Please upload CSV, PDF, Excel (.xlsx/.xls), OFX/QFX, SWIFT MT940, or ISO 20022 CAMT.053 statement."}, status=400)

    # Size limit: 10 MB
    if upload_file.size > 10 * 1024 * 1024:
        return Response({"error": "File size exceeds 10MB limit."}, status=400)

    file_bytes = upload_file.read()

    # Optional batch replacement option (Phase F1):
    # If replace_batch_id is provided, rollback previous batch and its transactions first
    replace_batch_id = request.data.get("replace_batch_id") or request.query_params.get("replace_batch_id")
    if replace_batch_id:
        try:
            db.table("transactions").delete().eq("user_id", u.id).eq("import_batch_id", replace_batch_id).execute()
            db.table("statement_import_rows").delete().eq("user_id", u.id).eq("batch_id", replace_batch_id).execute()
            db.table("import_batches").delete().eq("user_id", u.id).eq("id", replace_batch_id).execute()
            log_audit(u.id, "REPLACE", "statement_batch", replace_batch_id)
        except Exception:
            pass

    # Duplicate detection compares only against approved, non-deleted transactions from active batches
    existing_fps = {}
    try:
        existing_fp_rows = db.table("transactions").select("fingerprint, import_batch_id").eq("user_id", u.id).not_.is_("fingerprint", "null").execute().data
        active_batches = {
            b["id"]: b
            for b in db.table("import_batches").select("id, filename").eq("user_id", u.id).neq("status", "cancelled").execute().data
        }
        for r in (existing_fp_rows or []):
            fp = r.get("fingerprint")
            bid = r.get("import_batch_id")
            if fp:
                if bid and bid not in active_batches:
                    continue
                batch_info = active_batches.get(bid, {})
                existing_fps[fp] = {
                    "batch_id": bid,
                    "filename": batch_info.get("filename", "")
                }
    except Exception:
        existing_fps = {}

    col_map_raw = request.data.get("column_map")
    column_map = None
    if col_map_raw:
        if isinstance(col_map_raw, str):
            try:
                column_map = json.loads(col_map_raw)
            except Exception:
                column_map = None
        elif isinstance(col_map_raw, dict):
            column_map = col_map_raw

    user_rules = []
    try:
        user_rules = db.table("user_category_rules").select("*").eq("user_id", u.id).execute().data or []
    except Exception:
        user_rules = []

    try:
        parsed_rows = parse_universal_statement(
            file_bytes,
            filename=filename,
            account_id=account_id,
            existing_fingerprints=existing_fps,
            column_map=column_map,
            user_rules=user_rules
        )
    except ScannedPDFError as exc:
        return Response({"error": str(exc), "scanned_pdf": True}, status=400)
    except ColumnMappingRequiredError as exc:
        return Response({
            "error": str(exc),
            "requires_column_mapping": True,
            "headers": exc.detected_headers
        }, status=400)
    except PasswordProtectedPDFError as exc:
        return Response({"error": str(exc), "is_password_protected": True}, status=400)
    except StatementParseError as exc:
        return Response({"error": str(exc)}, status=400)
    except Exception as exc:
        return Response({"error": f"Failed to parse statement: {str(exc)}"}, status=400)

    if not parsed_rows:
        return Response({"error": "No valid transaction rows found in the uploaded file."}, status=400)

    # Sniff institution & currency from statement content
    inst_detected = None
    currency_detected = "NGN"
    try:
        sample_text = ""
        if ext in ('.csv', '.xml', '.txt', '.ofx', '.qfx', '.qbo', '.mt940', '.sta', '.940'):
            sample_text = file_bytes[:4096].decode('utf-8', errors='replace')
        elif ext == '.pdf':
            sample_text = " ".join([r.get("raw_text", "") for r in parsed_rows[:15]])
        else:
            sample_text = " ".join([r.get("description", "") for r in parsed_rows[:15]])

        inst_detected = detect_institution_name(sample_text)
        currency_detected = detect_statement_currency(sample_text)
    except Exception:
        pass

    # Financial reconciliation calculation (Per-Account & Combined)
    stated_opening = request.data.get("stated_opening") or request.data.get("opening_balance")
    stated_closing = request.data.get("stated_closing") or request.data.get("closing_balance")

    reconciliation = reconcile_multi_account_statement(
        parsed_rows,
        default_opening=stated_opening,
        default_closing=stated_closing,
        currency=currency_detected
    )

    # Create import batch
    batch_id = str(uuid.uuid4())
    dup_count = sum(1 for r in parsed_rows if r['is_duplicate'])
    batch_row = {
        "id": batch_id,
        "user_id": u.id,
        "account_id": account_id if (account_id and len(str(account_id)) == 36) else None,
        "filename": filename[:150],
        "status": "pending_review",
        "total_rows": len(parsed_rows),
        "imported_rows": 0,
        "duplicate_rows": dup_count,
        "skipped_rows": 0
    }

    # Insert staging rows
    staging_rows = []
    for r in parsed_rows:
        staging_rows.append({
            "id": f"stg-{uuid.uuid4()}",
            "batch_id": batch_id,
            "user_id": u.id,
            "transaction_date": r["transaction_date"],
            "transaction_time": r.get("transaction_time"),
            "description": r["description"][:240],
            "amount": r["amount"],
            "debit": r.get("debit"),
            "credit": r.get("credit"),
            "balance": r.get("balance"),
            "direction": r.get("direction"),
            "type_label": r.get("type_label") or r.get("suggested_kind"),
            "suggested_kind": r["suggested_kind"],
            "suggested_category": r["suggested_category"],
            "classification_confidence": r.get("classification_confidence", "medium"),
            "classification_reason": r.get("classification_reason", ""),
            "fingerprint": r["fingerprint"],
            "source_reference": r.get("source_reference"),
            "sequence_number": r.get("sequence_number"),
            "account_section": r.get("account_section"),
            "counterparty": r.get("counterparty"),
            "transfer_group_id": r.get("transfer_group_id"),
            "transfer_paired": r.get("transfer_paired", False),
            "possibly_own_account": r.get("possibly_own_account", False),
            "review_reason": r.get("review_reason"),
            "balance_verified": r.get("balance_verified", True),
            "verification_status": r.get("verification_status", "verified"),
            "verification_error": r.get("verification_error"),
            "expected_balance": r.get("expected_balance"),
            "actual_balance": r.get("actual_balance"),
            "is_duplicate": r["is_duplicate"],
            "duplicate_reason": r.get("duplicate_reason", ""),
            "duplicate_batch_id": r.get("duplicate_batch_id"),
            "duplicate_batch_name": r.get("duplicate_batch_name"),
            "duplicate_action": r.get("duplicate_action", "needs_resolution" if r["is_duplicate"] else None),
            "status": "excluded" if r["is_duplicate"] else r.get("status", "pending"),
            "raw_text": r.get("raw_text", "")[:300]
        })

    try:
        batch_res = db.table("import_batches").insert(batch_row).execute().data
        if batch_res:
            batch_id = batch_res[0]["id"]
            batch_row["id"] = batch_id
        for i in range(0, len(staging_rows), 50):
            db.table("statement_import_rows").insert(staging_rows[i:i+50]).execute()
        log_audit(u.id, "UPLOAD", "statement_batch", batch_id, {"filename": filename, "rows": len(parsed_rows)})
    except Exception:
        pass

    return Response({
        "batch_id": batch_id,
        "batch": batch_row,
        "rows": staging_rows,
        "reconciliation": reconciliation,
        "multi_account_reconciliation": reconciliation,
        "detected_accounts": reconciliation.get("detected_accounts", []),
        "combined_summary": reconciliation.get("combined_summary", {}),
        "institution_detected": inst_detected,
        "currency_detected": currency_detected,
        "summary": {
            "total_extracted": len(parsed_rows),
            "duplicates_flagged": dup_count,
            "ready_for_review": len(parsed_rows) - dup_count,
            "high_confidence_count": sum(1 for r in parsed_rows if r.get('classification_confidence') == 'high'),
            "medium_confidence_count": sum(1 for r in parsed_rows if r.get('classification_confidence') == 'medium'),
            "low_confidence_count": sum(1 for r in parsed_rows if r.get('classification_confidence') == 'low')
        }
    }, status=201)


@api_view(["GET"])
@permission_classes([AllowAny])
def statement_supported_formats_view(request):
    """
    Returns the honest matrix of supported banking institutions and statement formats (Phase F8).
    """
    matrix = get_supported_formats_matrix()
    return Response({
        "supported_formats": matrix,
        "total_formats": len(matrix),
        "supported_count": sum(1 for f in matrix if f.get("status") == "Supported"),
        "unverified_count": sum(1 for f in matrix if f.get("status") == "Unverified"),
        "unsupported_count": sum(1 for f in matrix if f.get("status") == "Unsupported")
    })


@api_view(["GET", "DELETE"])
def statement_batch_detail_view(request, pk):
    u = user_for(request)
    db = db_client()

    batch_res = db.table("import_batches").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not batch_res:
        return Response({"error": "Statement batch not found or access denied."}, status=404)
    batch = batch_res[0]

    if request.method == "GET":
        rows = db.table("statement_import_rows").select("*").eq("user_id", u.id).eq("batch_id", pk).order("transaction_date").execute().data
        return Response({"batch": batch, "rows": rows})

    # DELETE: delete batch and optionally rollback transactions
    delete_txs = str(request.query_params.get("delete_transactions", "false")).lower() in ("true", "1") or bool(request.data.get("delete_transactions")) if hasattr(request, "data") else False
    deleted_count = 0
    if delete_txs:
        del_res = db.table("transactions").delete().eq("user_id", u.id).eq("import_batch_id", pk).execute()
        deleted_count = len(getattr(del_res, "data", []) or [])

    db.table("statement_import_rows").delete().eq("user_id", u.id).eq("batch_id", pk).execute()
    db.table("import_batches").delete().eq("user_id", u.id).eq("id", pk).execute()
    if hasattr(statement_batch_approve_view, "_approved_batches"):
        statement_batch_approve_view._approved_batches.discard(pk)
    log_audit(u.id, "DELETE", "statement_batch", pk, {"deleted_transactions": delete_txs, "count": deleted_count})
    return Response({
        "message": "Statement batch deleted successfully.",
        "deleted_batch_id": pk,
        "deleted_transactions": delete_txs,
        "deleted_transactions_count": deleted_count
    })


@api_view(["GET"])
def statement_batches_list_view(request):
    """
    List statement import batches for the authenticated user (Phase F7 Import History Dashboard).
    Returns list of batches with filename, account, date range, counts, status, and reconciliation status.
    """
    u = user_for(request)
    db = db_client()
    batches = db.table("import_batches").select("*").eq("user_id", u.id).order("created_at", desc=True).execute().data or []
    return Response({"batches": batches})


@api_view(["POST"])
def statement_batch_rollback_view(request, pk):
    """
    Rolls back an approved statement batch (Phase F7).
    Deletes transactions created by this batch, updates batch status to 'rolled_back',
    and restores prior financial totals.
    """
    u = user_for(request)
    db = db_client()
    batch_res = db.table("import_batches").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not batch_res:
        return Response({"error": "Statement batch not found or access denied."}, status=404)

    del_res = db.table("transactions").delete().eq("user_id", u.id).eq("import_batch_id", pk).execute()
    deleted_count = len(getattr(del_res, "data", []) or [])

    db.table("import_batches").update({"status": "rolled_back"}).eq("id", pk).execute()
    if hasattr(statement_batch_approve_view, "_approved_batches"):
        statement_batch_approve_view._approved_batches.discard(pk)

    log_audit(u.id, "ROLLBACK", "statement_batch", pk, {"deleted_transactions_count": deleted_count})
    return Response({
        "message": f"Statement batch {pk} rolled back successfully. {deleted_count} transactions removed.",
        "batch_id": pk,
        "status": "rolled_back",
        "deleted_transactions_count": deleted_count
    })


@api_view(["POST"])
def statement_batch_replace_view(request, pk):
    """
    Replace an existing import batch. Deletes the previous transactions created by this batch,
    clears its staging rows, and removes the old batch so a fresh re-import of the statement
    can proceed cleanly without duplicate conflicts.
    """
    u = user_for(request)
    db = db_client()

    batch_res = db.table("import_batches").select("*").eq("user_id", u.id).eq("id", pk).execute().data
    if not batch_res:
        return Response({"error": "Statement batch not found or access denied."}, status=404)

    db.table("transactions").delete().eq("user_id", u.id).eq("import_batch_id", pk).execute()
    db.table("statement_import_rows").delete().eq("user_id", u.id).eq("batch_id", pk).execute()
    db.table("import_batches").delete().eq("user_id", u.id).eq("id", pk).execute()
    if hasattr(statement_batch_approve_view, "_approved_batches"):
        statement_batch_approve_view._approved_batches.discard(pk)

    log_audit(u.id, "REPLACE", "statement_batch", pk, {"replaced_batch_id": pk})
    return Response({
        "message": f"Previous batch {pk} and all associated transactions removed for clean replacement.",
        "replaced_batch_id": pk
    })


@api_view(["POST"])
def statement_batch_approve_view(request, pk):
    """
    Approve reviewed rows into permanent transactions with source='statement_import'.
    Only approved, non-excluded rows are imported.
    Prevents duplicate batch approvals.
    """
    u = user_for(request)
    db = db_client()

    if getattr(statement_batch_approve_view, "_approved_batches", None) is None:
        statement_batch_approve_view._approved_batches = set()
    if pk in statement_batch_approve_view._approved_batches:
        return Response({"error": "This statement batch has already been imported and approved."}, status=400)

    batch_res = db.table("import_batches").select("*").eq("id", pk).execute().data
    if batch_res:
        if str(batch_res[0].get("user_id")) != str(u.id):
            return Response({"error": "Statement batch not found or access denied."}, status=404)
        batch = batch_res[0]
    else:
        if not (str(pk).startswith(("batch-", "staging-", "temp-")) and request.data.get("rows")):
            return Response({"error": "Statement batch not found or access denied."}, status=404)
        batch = {"account_id": None, "id": pk}

    if batch.get("status") == "completed":
        return Response({"error": "This statement batch has already been imported and approved."}, status=400)
    if batch.get("status") == "cancelled":
        return Response({"error": "This statement batch was cancelled."}, status=400)

    # Check unacknowledged reconciliation discrepancy blocking
    acknowledge = request.data.get("acknowledge_reconciliation_discrepancy", False)
    staging_rows_db = db.table("statement_import_rows").select("*").eq("user_id", u.id).eq("batch_id", pk).execute().data or []
    has_unverified = any(r.get("verification_status") == "unverified" or r.get("balance_verified") is False for r in staging_rows_db)
    if has_unverified and not acknowledge:
        return Response({
            "error": "Reconciliation discrepancy exists across one or more statement accounts. You must acknowledge the discrepancy before importing.",
            "code": "UNACKNOWLEDGED_DISCREPANCY"
        }, status=400)

    statement_batch_approve_view._approved_batches.add(pk)

    # Resolve per-account mappings
    account_mappings = request.data.get("account_mappings") or {}
    resolved_accounts = {}
    for sec_name, target in account_mappings.items():
        if isinstance(target, dict) and target.get("name"):
            new_acc_id = str(uuid.uuid4())
            try:
                db.table("accounts").insert({
                    "id": new_acc_id,
                    "user_id": u.id,
                    "name": target.get("name")[:100],
                    "type": target.get("type", "checking"),
                    "currency": target.get("currency", "NGN"),
                    "balance": 0.0
                }).execute()
                resolved_accounts[sec_name] = new_acc_id
            except Exception:
                pass
        elif isinstance(target, str) and len(target) == 36:
            resolved_accounts[sec_name] = target
        elif target == "create_new":
            new_acc_id = str(uuid.uuid4())
            try:
                db.table("accounts").insert({
                    "id": new_acc_id,
                    "user_id": u.id,
                    "name": sec_name[:100],
                    "type": "savings" if "savings" in sec_name.lower() else "checking",
                    "currency": "NGN",
                    "balance": 0.0
                }).execute()
                resolved_accounts[sec_name] = new_acc_id
            except Exception:
                pass

    # Read rows to approve from request payload or existing approved staging rows
    approved_items = request.data.get("rows")
    if not approved_items:
        # Default to all non-excluded rows in the staging table
        approved_items = [r for r in staging_rows_db if r.get("status") in ("pending", "approved", "verified")]

    tx_to_insert = []
    for item in approved_items:
        action = item.get("duplicate_action") or item.get("duplicate_resolution")
        if item.get("status") == "excluded" or action == "skip":
            continue

        amt = to_decimal(item.get("amount", 0))
        if amt <= Decimal("0.00"):
            continue

        fp = item.get("fingerprint")
        if action == "replace" and fp:
            try:
                db.table("transactions").delete().eq("user_id", u.id).eq("fingerprint", fp).execute()
            except Exception:
                pass

        sec = item.get("account_section")
        assigned_acc = resolved_accounts.get(sec) or batch.get("account_id")

        tx_to_insert.append({
            "user_id": u.id,
            "account_id": assigned_acc,
            "kind": item.get("kind") or item.get("suggested_kind", "expense"),
            "direction": item.get("direction"),
            "type_label": item.get("type_label") or item.get("suggested_kind"),
            "scope": item.get("scope", "personal"),
            "source": "statement_import",
            "amount": float(amt),
            "category": item.get("category") or item.get("suggested_category", "Other expenses"),
            "description": item.get("description", "Statement Import")[:240],
            "import_batch_id": pk,
            "fingerprint": fp,
            "source_reference": item.get("source_reference"),
            "transfer_group_id": item.get("transfer_group_id"),
            "status": "approved",
            "transaction_date": str(item.get("transaction_date", date.today().isoformat()))[:10]
        })

        # Phase F6: Remember user's category corrections for future imports
        cat = item.get("category") or item.get("suggested_category")
        desc = item.get("description")
        knd = item.get("kind") or item.get("suggested_kind", "expense")
        lbl = item.get("type_label")
        if cat and desc and cat != "Needs review":
            save_user_category_rule(u.id, desc, cat, kind=knd, type_label=lbl)

    if tx_to_insert:
        for i in range(0, len(tx_to_insert), 50):
            db.table("transactions").insert(tx_to_insert[i:i+50]).execute()

    # Update batch status
    db.table("import_batches").update({
        "status": "completed",
        "imported_rows": len(tx_to_insert),
        "skipped_rows": batch.get("total_rows", 0) - len(tx_to_insert)
    }).eq("id", pk).execute()

    log_audit(u.id, "APPROVE", "statement_batch", pk, {"imported_count": len(tx_to_insert)})
    return Response({
        "message": f"Successfully imported {len(tx_to_insert)} approved transactions.",
        "imported_count": len(tx_to_insert),
        "batch_id": pk
    })


@api_view(["POST"])
def statement_batch_cancel_view(request, pk):
    """
    Cancel a pending statement batch import, discard staging rows, and update status to 'cancelled'.
    """
    u = user_for(request)
    db = db_client()

    batch_res = db.table("import_batches").select("*").eq("id", pk).execute().data
    if batch_res:
        if str(batch_res[0].get("user_id")) != str(u.id):
            return Response({"error": "Statement batch not found or access denied."}, status=404)
        db.table("import_batches").update({"status": "cancelled"}).eq("user_id", u.id).eq("id", pk).execute()
        db.table("statement_import_rows").delete().eq("user_id", u.id).eq("batch_id", pk).execute()
    else:
        if not str(pk).startswith(("batch-", "staging-", "temp-")):
            return Response({"error": "Statement batch not found or access denied."}, status=404)

    log_audit(u.id, "CANCEL", "statement_batch", pk)
    return Response({"message": "Statement batch import cancelled.", "batch_id": pk})


@api_view(["POST"])
def statement_ai_advisor_view(request):
    """
    Analyzes bank statement transactions using Google Gemini AI (Gemini 2.5 Pro).
    Provides structured financial diagnosis, detects spending leaks & alert charges,
    recommends smart Nigerian investments (MMFs, T-Bills), and includes safety disclaimers.
    """
    u = user_for(request)
    db = db_client()
    d = request.data or {}

    batch_id = d.get("batch_id")
    raw_txs = d.get("transactions")
    question = d.get("question")
    account_name = d.get("account_name")
    client_api_key = d.get("gemini_api_key")

    tx_to_analyze = []

    if raw_txs and isinstance(raw_txs, list) and len(raw_txs) > 0:
        tx_to_analyze = raw_txs
    elif batch_id:
        rows = db.table("statement_import_rows").select("*").eq("user_id", u.id).eq("batch_id", batch_id).execute().data
        if rows:
            tx_to_analyze = rows
        else:
            approved = db.table("transactions").select("*").eq("user_id", u.id).eq("import_batch_id", batch_id).execute().data
            if approved:
                tx_to_analyze = approved

    if not tx_to_analyze:
        recent = db.table("transactions").select("*").eq("user_id", u.id).order("transaction_date", desc=True).limit(50).execute().data
        tx_to_analyze = recent or []

    if not tx_to_analyze:
        return Response({
            "error": "No statement transactions found to analyze. Please upload a bank statement first."
        }, status=400)

    advisory = generate_gemini_statement_advisory(
        transactions=tx_to_analyze,
        account_name=account_name,
        user_question=question,
        custom_api_key=client_api_key
    )
    return Response(advisory)


# ========================================================
# DASHBOARD DATA-HEALTH INDICATORS (PHASE 2 / 3B)
# ========================================================
@api_view(["GET"])
def data_health_view(request):
    """
    Returns data-completeness and data-health indicators from the shared calculation service:
    last recorded transaction date, recent records, backlog awaiting review, duplicates.
    """
    u = user_for(request)
    db = db_client()

    tx_list = db.table("transactions").select("*").eq("user_id", u.id).execute().data
    acc_list = db.table("accounts").select("*").eq("user_id", u.id).execute().data

    summary = calculate_financial_summary(tx_list, acc_list)
    return Response({
        "data_health": summary["data_health"],
        "source_breakdown": summary["source_breakdown"],
        "available_balance": summary["available_balance"],
        "total_income": summary["total_income"],
        "total_expense": summary["total_expense"],
        "net_cashflow": summary["net_cashflow"],
        "storage_status": get_storage_status()
    })


@api_view(["GET"])
def storage_status_view(request):
    """Transparently reports active persistence backend: Supabase Cloud vs SQLite fallback."""
    return Response(get_storage_status())


# ========================================================
# PHASE 8: NOTIFICATION ENGINE & PREFERENCES (BREVO)
# ========================================================
@api_view(["GET", "PATCH"])
def notification_preferences_view(request):
    u = user_for(request)
    db = db_client()
    if request.method == "GET":
        prefs = get_user_notification_preferences(u.id, custom_db=db)
        return Response(prefs)
    elif request.method == "PATCH":
        updates = request.data or {}
        new_prefs = update_user_notification_preferences(u.id, updates, custom_db=db)
        log_audit(u.id, "UPDATE_NOTIFICATION_PREFERENCES", "user_settings", u.id, updates)
        return Response(new_prefs)


@api_view(["GET"])
def notifications_list_view(request):
    u = user_for(request)
    db = db_client()
    try:
        res = db.table("notifications").select("*").eq("user_id", str(u.id)).order("created_at", desc=True).limit(50).execute()
        rows = getattr(res, "data", []) or []
        unread_count = sum(1 for r in rows if not r.get("is_read"))
        return Response({
            "notifications": rows,
            "unread_count": unread_count,
            "total_count": len(rows)
        })
    except Exception as exc:
        return Response({"notifications": [], "unread_count": 0, "total_count": 0, "error": str(exc)})


@api_view(["POST"])
def notification_mark_read_view(request, pk):
    u = user_for(request)
    db = db_client()
    try:
        db.table("notifications").update({"is_read": True}).eq("id", str(pk)).eq("user_id", str(u.id)).execute()
        return Response({"status": "marked_read", "id": pk})
    except Exception as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["POST"])
def notification_mark_all_read_view(request):
    u = user_for(request)
    db = db_client()
    try:
        res = db.table("notifications").select("id").eq("user_id", str(u.id)).eq("is_read", False).execute()
        rows = getattr(res, "data", []) or []
        for r in rows:
            db.table("notifications").update({"is_read": True}).eq("id", str(r["id"])).execute()
        return Response({"status": "marked_all_read", "count": len(rows)})
    except Exception as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["GET"])
def notification_logs_view(request):
    u = user_for(request)
    db = db_client()
    try:
        res = db.table("notification_delivery_logs").select("*").eq("user_id", str(u.id)).order("created_at", desc=True).limit(50).execute()
        rows = getattr(res, "data", []) or []
        return Response({"logs": rows, "count": len(rows)})
    except Exception as exc:
        return Response({"logs": [], "count": 0, "error": str(exc)})


@api_view(["POST"])
def notification_dispatch_view(request):
    u = user_for(request)
    db = db_client()
    email_type = request.data.get("email_type", "welcome")
    context = request.data.get("context") or {}
    dedupe_key = request.data.get("dedupe_key")

    result = send_notification_email(
        user=u,
        email_type=email_type,
        context=context,
        dedupe_key=dedupe_key,
        custom_db=db
    )
    return Response(result)


# ========================================================
# EMAIL & FILE STORAGE INTEGRATIONS
# ========================================================
@api_view(["POST"])
def test_email(request):
    u = user_for(request)
    try:
        result = brevo_send(
            u.email,
            "Welcome to NaijaPocket",
            "<h2>Welcome to NaijaPocket</h2><p>Your Money. Your Control. Your Future.</p>"
        )
        return Response({"message": "Email sent", "result": result})
    except Exception as exc:
        return Response({"error": str(exc)}, status=503)


# ========================================================
# PHASE 9A: CLOUDFLARE R2 FILE STORAGE & RECEIPTS
# ========================================================
@api_view(["POST"])
def files_presign_upload_view(request):
    """
    Validates file parameters (extension, size <= 10MB, mime type)
    and generates a secure 300-second presigned upload URL.
    Saves metadata into user_files.
    """
    u = user_for(request)
    db = db_client()

    filename = str(request.data.get("filename", "")).strip()
    content_type = str(request.data.get("content_type", "")).strip()
    file_type = str(request.data.get("file_type", "receipt")).strip()
    try:
        file_size = int(request.data.get("file_size", 0))
    except (ValueError, TypeError):
        return Response({"error": "Valid file_size (in bytes) is required."}, status=400)

    try:
        presign_data = generate_presigned_upload_url(
            user_id=u.id,
            filename=filename,
            declared_mime=content_type,
            file_size=file_size,
            file_type=file_type
        )
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)
    except Exception as exc:
        return Response({"error": str(exc)}, status=503)

    file_record = {
        "id": presign_data["file_id"],
        "user_id": str(u.id),
        "file_name": os.path.basename(filename)[:100],
        "file_type": file_type,
        "mime_type": presign_data["mime_type"],
        "file_size": file_size,
        "storage_key": presign_data["storage_key"],
        "is_deleted": False,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    try:
        db.table("user_files").insert(file_record).execute()
        log_audit(u.id, "PRESIGN_UPLOAD", "user_files", presign_data["file_id"], {"file_name": filename})
    except Exception as exc:
        print(f"[USER FILES METADATA ERROR] {exc}")

    return Response(presign_data, status=201)


@api_view(["GET"])
def files_list_view(request):
    """
    Lists uploaded files for the authenticated user (strict user isolation).
    Supports optional ?file_type=receipt|profile_image|document.
    """
    u = user_for(request)
    db = db_client()
    file_type = request.query_params.get("file_type")

    try:
        q = db.table("user_files").select("*").eq("user_id", str(u.id)).eq("is_deleted", False)
        if file_type:
            q = q.eq("file_type", str(file_type))
        res = q.order("created_at", desc=True).execute()
        rows = getattr(res, "data", []) or []
        return Response({"files": rows, "count": len(rows)})
    except Exception as exc:
        return Response({"files": [], "count": 0, "error": str(exc)})


@api_view(["GET"])
def file_download_view(request, pk):
    """
    Generates a secure 300-second presigned download URL for a file.
    Verifies strict ownership (cross-user access blocked with 404).
    """
    u = user_for(request)
    db = db_client()

    try:
        res = db.table("user_files").select("*").eq("id", str(pk)).eq("is_deleted", False).execute()
        rows = getattr(res, "data", []) or []
        if not rows:
            return Response({"error": "File not found or access denied."}, status=404)
        file_record = rows[0]
        if str(file_record.get("user_id")) != str(u.id):
            return Response({"error": "File not found or access denied."}, status=404)

        download_data = generate_presigned_download_url(u.id, file_record)
        log_audit(u.id, "DOWNLOAD_FILE", "user_files", pk)
        return Response(download_data)
    except PermissionError as exc:
        return Response({"error": str(exc)}, status=403)
    except Exception as exc:
        return Response({"error": str(exc)}, status=503)


@api_view(["DELETE"])
def file_delete_view(request, pk):
    """
    Deletes a file record and unlinks it from any attached transaction.
    Verifies ownership.
    """
    u = user_for(request)
    db = db_client()

    try:
        res = db.table("user_files").select("*").eq("id", str(pk)).eq("is_deleted", False).execute()
        rows = getattr(res, "data", []) or []
        if not rows:
            return Response({"error": "File not found or access denied."}, status=404)
        file_record = rows[0]
        if str(file_record.get("user_id")) != str(u.id):
            return Response({"error": "File not found or access denied."}, status=404)

        db.table("user_files").update({"is_deleted": True}).eq("id", str(pk)).execute()

        if file_record.get("transaction_id"):
            db.table("transactions").update({"receipt_url": None, "receipt_file_id": None}).eq("id", str(file_record["transaction_id"])).execute()

        log_audit(u.id, "DELETE_FILE", "user_files", pk)
        return Response({"message": "File deleted successfully.", "file_id": pk})
    except Exception as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["POST"])
def transaction_attach_receipt_view(request, pk):
    """
    Attaches a receipt file to a transaction.
    Both transaction and file must belong to authenticated user.
    """
    u = user_for(request)
    db = db_client()
    file_id = request.data.get("file_id")
    if not file_id:
        return Response({"error": "file_id is required."}, status=400)

    tx_res = db.table("transactions").select("*").eq("id", str(pk)).eq("user_id", str(u.id)).execute()
    tx_rows = getattr(tx_res, "data", []) or []
    if not tx_rows:
        return Response({"error": "Transaction not found or access denied."}, status=404)

    f_res = db.table("user_files").select("*").eq("id", str(file_id)).eq("user_id", str(u.id)).eq("is_deleted", False).execute()
    f_rows = getattr(f_res, "data", []) or []
    if not f_rows:
        return Response({"error": "Receipt file not found or access denied."}, status=404)

    file_row = f_rows[0]
    db.table("user_files").update({"transaction_id": str(pk)}).eq("id", str(file_id)).execute()
    db.table("transactions").update({
        "receipt_file_id": str(file_id),
        "receipt_url": file_row.get("storage_key")
    }).eq("id", str(pk)).execute()

    log_audit(u.id, "ATTACH_RECEIPT", "transactions", pk, {"file_id": file_id})
    return Response({
        "message": "Receipt attached to transaction successfully.",
        "transaction_id": pk,
        "file_id": file_id
    })


@api_view(["POST"])
def file_direct_upload_view(request):
    """
    Direct multipart file upload with strict magic-bytes validation.
    Used for local fallback uploads and test verification.
    """
    u = user_for(request)
    db = db_client()

    upload_file = request.FILES.get("file")
    if not upload_file:
        return Response({"error": "No file uploaded. Key 'file' is required."}, status=400)

    file_type = str(request.data.get("file_type", "receipt")).strip()
    file_bytes = upload_file.read()

    try:
        mime_type = validate_file_upload(
            filename=upload_file.name,
            file_size=upload_file.size,
            file_bytes=file_bytes,
            declared_mime=upload_file.content_type
        )
    except ValueError as exc:
        return Response({"error": str(exc)}, status=400)

    file_id = str(uuid.uuid4())
    safe_name = os.path.basename(upload_file.name)[:100]
    storage_key = f"users/{u.id}/{file_type}s/{file_id}-{safe_name}"

    file_record = {
        "id": file_id,
        "user_id": str(u.id),
        "file_name": safe_name,
        "file_type": file_type,
        "mime_type": mime_type,
        "file_size": upload_file.size,
        "storage_key": storage_key,
        "is_deleted": False,
        "created_at": datetime.now(timezone.utc).isoformat()
    }
    try:
        db.table("user_files").insert(file_record).execute()
        log_audit(u.id, "DIRECT_UPLOAD", "user_files", file_id, {"file_name": safe_name})
    except Exception as exc:
        print(f"[DIRECT UPLOAD DB ERROR] {exc}")

    return Response({
        "message": "File uploaded and validated successfully.",
        "file": file_record
    }, status=201)

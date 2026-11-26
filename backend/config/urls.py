from django.urls import path, re_path, include
from django.http import FileResponse, Http404
from django.conf import settings
from api import views

WEB_DIR = settings.BASE_DIR.parent / "web"

def serve_web_root(request):
    index_file = WEB_DIR / "index.html"
    if index_file.exists():
        return FileResponse(open(index_file, "rb"), content_type="text/html")
    raise Http404("Web frontend not found")

def serve_web_asset(request, path):
    file_path = WEB_DIR / path
    if file_path.exists() and file_path.is_file():
        content_type = "text/html"
        if path.endswith(".css"):
            content_type = "text/css"
        elif path.endswith(".js"):
            content_type = "application/javascript"
        elif path.endswith(".json"):
            content_type = "application/json"
        elif path.endswith(".png"):
            content_type = "image/png"
        elif path.endswith(".svg"):
            content_type = "image/svg+xml"
        return FileResponse(open(file_path, "rb"), content_type=content_type)
    return serve_web_root(request)

urlpatterns = [
    # Phase 7B: API Management, Public Blog & Market Intelligence
    path("api/", include("integrations.urls")),

    # Live Authentication (Direct & Supabase Auto-Confirmed)
    path("api/auth/register/", views.auth_register_view),
    path("api/auth/login/", views.auth_login_view),
    path("api/auth/session/", views.auth_session_view),

    # Health & Current User Profile
    path("api/health/", views.health),
    path("api/me/", views.me),
    path("api/profiles/me/", views.financial_profiles),

    # Phase 2: Financial Profiles & Guided Onboarding
    path("api/profile/financial-profiles/", views.financial_profiles),
    path("api/onboarding/", views.financial_onboarding_view),
    path("api/data-health/", views.data_health_view),
    path("api/storage-status/", views.storage_status_view),

    # Phase 3B & M1: Tracking Accounts, Cash Recording & Reconciliation (Core Module)
    path("api/accounts/", views.accounts_view),
    path("api/accounts/<str:pk>/", views.account_detail_view),
    path("api/accounts/<str:pk>/reconcile/", views.account_reconcile_view),
    path("api/accounts/<str:pk>/integrity/", views.account_integrity_view),
    path("api/cash/", views.cash_recording_view),

    # Phase 3: Categories & Income Sources
    path("api/categories/", views.categories),
    path("api/income-sources/", views.income_sources),
    path("api/income-sources/<str:pk>/", views.income_source_detail),

    # Phase 3 & M1: Transactions (with personal/business scope, transfers, restore & merge)
    path("api/transactions/", views.transactions),
    path("api/transactions/merge-candidates/", views.transaction_merge_candidates_view),
    path("api/transactions/merge/", views.transaction_merge_view),
    path("api/transactions/<str:pk>/", views.transaction_detail),
    path("api/transactions/<str:pk>/restore/", views.transaction_restore_view),

    # Phase B1: Budgets, Envelopes & Spending Alerts
    path("api/budgets/recommendations/", views.budget_recommendations_view),
    path("api/budgets/summary/", views.budget_summary_view),
    path("api/budgets/copy-previous/", views.budget_copy_previous_view),
    path("api/budgets/check-alerts/", views.budget_check_alerts_view),
    path("api/budgets/alerts/", views.budget_alerts_list_view),
    path("api/budgets/settings/", views.budget_settings_view),
    path("api/budgets/", views.budgets),
    path("api/budgets/<str:pk>/", views.budget_detail),
    path("api/bills/summary/", views.bills_summary_view),
    path("api/bills/", views.bills),
    path("api/bills/<str:pk>/", views.bill_detail),

    # Phase 5 & Phase AJ1/AJ2: Savings Goals, Connected Ajo/Esusu Groups & Privacy
    path("api/savings-goals/", views.savings_goals),
    path("api/savings-goals/<str:pk>/", views.savings_goal_detail),
    path("api/savings-goals/<str:pk>/contributions/", views.savings_goal_contributions),
    path("api/savings-goals/<str:goal_id>/contributions/<str:contrib_id>/", views.savings_goal_contribution_detail),
    path("api/ajo/join-invite/", views.ajo_join_invite_view),
    path("api/ajo/<str:pk>/invites/", views.ajo_create_invite_view),
    path("api/ajo/<str:pk>/request-join/", views.ajo_request_join_view),
    path("api/ajo/<str:pk>/members/", views.ajo_group_members_view),
    path("api/ajo/<str:pk>/announcements/", views.ajo_group_announcements_view),
    path("api/ajo/<str:pk>/contributions/", views.ajo_contributions),
    path("api/ajo/<str:pk>/record-payout/", views.ajo_record_payout_view),
    path("api/ajo/<str:pk>/", views.ajo_group_detail),
    path("api/ajo/", views.ajo_groups),
    path("api/emergency-fund/", views.emergency_fund),
    path("api/challenges/", views.challenges),
    path("api/challenges/<str:pk>/checkin/", views.challenge_checkin),

    # Phase D1: Debt & Loan Registry & Side-by-Side Calculator
    path("api/debts/calculator/compare/", views.debt_calculator_compare_view),
    path("api/debts/payoff-strategies/", views.debt_payoff_strategies_view),
    path("api/debts/<str:pk>/repayments/", views.debt_repayments_view),
    path("api/debts/<str:pk>/simulate-extra-payment/", views.debt_simulate_extra_payment_view),
    path("api/debts/<str:pk>/schedule/csv/", views.debt_schedule_export_csv_view),
    path("api/debts/<str:pk>/", views.debt_detail_view),
    path("api/debts/", views.debts_view),

    # Phase 6: Loan Calculator & "Can I Afford It?" Simulation
    path("api/affordability-check/", views.affordability_check),
    path("api/loan-calculator/compare/", views.debt_calculator_compare_view),
    path("api/loan-calculator/calculate/", views.loan_calculate),
    path("api/loan-calculator/scenarios/", views.loan_scenarios),
    path("api/loan-calculator/scenarios/<str:pk>/", views.loan_scenario_detail),
    path("api/loan-scenarios/", views.loan_scenarios),
    path("api/loan-scenarios/<str:pk>/", views.loan_scenario_detail),

    # Phase 7 & Phase C1: Reports, Intelligence, Health Score & Financial Education Library
    path("api/reports/summary/", views.reports_summary),
    path("api/reports/export/", views.reports_export),
    path("api/intelligence/health-score/", views.intelligence_health_score),
    path("api/intelligence/insights/", views.intelligence_insights),
    path("api/education/guides/<slug:slug>/bookmark/", views.education_guide_bookmark_view),
    path("api/education/guides/<slug:slug>/progress/", views.education_guide_progress_view),
    path("api/education/guides/<slug:slug>/", views.education_guide_detail_view),
    path("api/education/guides/", views.education_guides_list_view),
    path("api/education/calculator/evaluate/", views.education_calculator_evaluate_view),
    path("api/education/lessons/", views.education_lessons),
    path("api/education/", views.education_lessons),

    # Progressive Phase: Pocket Coach (Consent-first AI Assistant)
    path("api/pocket-coach/consent/", views.pocket_coach_consent),
    path("api/pocket-coach/", views.pocket_coach),

    # Phase 9B / Phase F7 / Phase F8: Bank Statement Import & Batches
    path("api/statements/upload/", views.statement_upload_view),
    path("api/statements/supported-formats/", views.statement_supported_formats_view),
    path("api/statements/ai-advisor/", views.statement_ai_advisor_view),
    path("api/statements/batches/", views.statement_batches_list_view),
    path("api/statements/batches/<str:pk>/", views.statement_batch_detail_view),
    path("api/statements/batches/<str:pk>/replace/", views.statement_batch_replace_view),
    path("api/statements/batches/<str:pk>/rollback/", views.statement_batch_rollback_view),
    path("api/statements/batches/<str:pk>/approve/", views.statement_batch_approve_view),
    path("api/statements/batches/<str:pk>/cancel/", views.statement_batch_cancel_view),

    # Phase 8: Email Notifications with Brevo & User Preferences
    path("api/notifications/preferences/", views.notification_preferences_view),
    path("api/notifications/logs/", views.notification_logs_view),
    path("api/notifications/mark-all-read/", views.notification_mark_all_read_view),
    path("api/notifications/dispatch/", views.notification_dispatch_view),
    path("api/notifications/<str:pk>/read/", views.notification_mark_read_view),
    path("api/notifications/", views.notifications_list_view),

    # Phase 9A: Cloudflare R2 File Storage & Receipts
    path("api/files/presign-upload/", views.files_presign_upload_view),
    path("api/files/presign/", views.files_presign_upload_view),
    path("api/files/upload-direct/", views.file_direct_upload_view),
    path("api/files/upload/", views.file_direct_upload_view),
    path("api/files/<str:pk>/download/", views.file_download_view),
    path("api/files/<str:pk>/", views.file_delete_view),
    path("api/files/", views.files_list_view),
    path("api/transactions/<str:pk>/attach-receipt/", views.transaction_attach_receipt_view),

    # Email test
    path("api/email/test/", views.test_email),

    # Frontend Single Page App (Serve directly through Django port 8000)
    path("", serve_web_root),
    re_path(r"^(?P<path>styles\.css|app\.js|config\.js|.*\.png|.*\.svg|.*\.ico)$", serve_web_asset),
]

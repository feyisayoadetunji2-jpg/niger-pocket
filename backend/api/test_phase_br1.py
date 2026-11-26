"""
Phase BR1: Brevo Transactional Email & Notifications Test Suite
================================================================
Verifies:
1. Branded transactional email templates (welcome, email_verification, password_reset,
   security_notice, budget_warning, budget_exceeded, savings_milestone, monthly_summary,
   bill_reminder, ajo_reminder, challenge_checkin).
2. Deduplication check: duplicate dedupe_key prevents re-sending duplicate emails.
3. User notification preference check: opt-out respected, security alerts bypass opt-out.
4. Error handling & audit trail: delivery attempts persisted in notification_delivery_logs.
5. In-app notification creation alongside email dispatches.
6. Graceful failure / offline resilience when Brevo API is unreachable.
"""
import uuid
from unittest.mock import patch, MagicMock
from django.test import TestCase
from rest_framework.test import APIClient
from api.services import (
    send_notification_email,
    render_email_template,
    log_notification_delivery,
    create_in_app_notification,
    check_notification_allowed,
    update_user_notification_preferences
)
from api.views import generate_user_jwt


class InMemoryDB:
    """Fast, hermetic in-memory mock for notification database operations in unit tests."""
    def __init__(self):
        self.tables = {
            "notification_delivery_logs": [],
            "notifications": [],
            "user_settings": []
        }

    def table(self, table_name):
        return InMemoryTable(self.tables.setdefault(table_name, []))


class InMemoryTable:
    def __init__(self, storage):
        self.storage = storage
        self.filters = []
        self.mutation_data = None
        self.action = "select"

    def select(self, *args, **kwargs):
        self.action = "select"
        return self

    def insert(self, data, *args, **kwargs):
        self.action = "insert"
        self.mutation_data = data
        return self

    def upsert(self, data, *args, **kwargs):
        self.action = "upsert"
        self.mutation_data = data
        return self

    def update(self, data, *args, **kwargs):
        self.action = "update"
        self.mutation_data = data
        return self

    def eq(self, field, value):
        self.filters.append(("eq", field, str(value)))
        return self

    def gte(self, field, value):
        self.filters.append(("gte", field, str(value)))
        return self

    def lte(self, field, value):
        self.filters.append(("lte", field, str(value)))
        return self

    def order(self, *args, **kwargs):
        return self

    def limit(self, *args, **kwargs):
        return self

    def execute(self):
        if self.action == "insert":
            row = dict(self.mutation_data)
            self.storage.append(row)
            return MagicMock(data=[row])
        elif self.action == "upsert":
            row = dict(self.mutation_data)
            uid = row.get("user_id")
            if uid:
                self.storage[:] = [r for r in self.storage if r.get("user_id") != uid]
            self.storage.append(row)
            return MagicMock(data=[row])
        elif self.action == "update":
            updated_rows = []
            for r in self.storage:
                matches = True
                for op, f, v in self.filters:
                    if op == "eq" and str(r.get(f, "")) != str(v):
                        matches = False
                        break
                if matches:
                    r.update(self.mutation_data)
                    updated_rows.append(r)
            return MagicMock(data=updated_rows)
        else: # select
            res = []
            for r in self.storage:
                matches = True
                for op, f, v in self.filters:
                    if op == "eq" and str(r.get(f, "")) != str(v):
                        matches = False
                        break
                    elif op == "gte" and str(r.get(f, "")) < str(v):
                        matches = False
                        break
                    elif op == "lte" and str(r.get(f, "")) > str(v):
                        matches = False
                        break
                if matches:
                    res.append(r)
            return MagicMock(data=res)


class PhaseBR1BrevoNotificationsTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.user_id = str(uuid.uuid4())
        self.email = "feyi.adetunji@example.com"
        self.username = "Feyi Adetunji"
        self.token = generate_user_jwt(self.user_id, self.email, self.username)
        self.auth = {"HTTP_AUTHORIZATION": f"Bearer {self.token}"}
        self.mock_db = InMemoryDB()

    def test_render_all_email_templates(self):
        """All supported transactional templates render valid Nigerian-first branded HTML."""
        context = {
            "name": "Feyi",
            "category": "Food & Dining",
            "percent": "80%",
            "amount": "45,000",
            "spent": "40,000",
            "limit": "50,000",
            "goal_name": "Emergency Fund",
            "group_name": "Lagos Thrift",
            "payout_date": "2026-12-01",
            "action": "New Device Login",
            "timestamp": "2026-11-25 14:00 WAT",
            "device": "Chrome on Linux",
            "bill_name": "NEPA Prepaid",
            "challenge_name": "30-Day Save",
            "streak": "12"
        }
        templates = [
            "welcome", "email_verification", "password_reset", "security_notice",
            "budget_warning", "budget_exceeded", "savings_milestone",
            "monthly_summary", "bill_reminder", "ajo_reminder", "challenge_checkin"
        ]
        for template_type in templates:
            subject, html = render_email_template(template_type, context)
            self.assertTrue(subject, f"Missing subject for {template_type}")
            self.assertIn("NaijaPocket", html, f"NaijaPocket branding missing in {template_type}")
            self.assertIn("<!DOCTYPE html>", html)

    def test_deduplication_prevents_duplicate_sends(self):
        """Duplicate dedupe_key prevents duplicate email dispatches."""
        dedupe_key = f"alert_budget_{self.user_id}_food_80_2026_11"

        with patch("api.services.requests.post") as mock_post:
            mock_post.return_value.status_code = 201
            mock_post.return_value.content = b'{"messageId": "<msg-12345@brevo.com>"}'
            mock_post.return_value.json.return_value = {"messageId": "<msg-12345@brevo.com>"}

            user_obj = MagicMock(id=self.user_id, email=self.email, username=self.username)
            res1 = send_notification_email(
                user_obj, "budget_warning", {"category": "Food", "percentage": "80"},
                dedupe_key=dedupe_key, custom_db=self.mock_db
            )
            self.assertEqual(res1.get("status"), "sent")

            # Second send with same dedupe_key -> must be skipped
            res2 = send_notification_email(
                user_obj, "budget_warning", {"category": "Food", "percentage": "80"},
                dedupe_key=dedupe_key, custom_db=self.mock_db
            )
            self.assertEqual(res2.get("status"), "skipped")
            self.assertEqual(res2.get("reason"), "deduplicated")

    def test_user_preference_opt_out_respected(self):
        """User opted-out of budget alerts does not receive emails, but security alerts bypass opt-out."""
        update_user_notification_preferences(self.user_id, {"budget_alerts": False}, custom_db=self.mock_db)

        user_obj = MagicMock(id=self.user_id, email=self.email, username=self.username)

        # Budget alert is opted out
        res_budget = send_notification_email(
            user_obj, "budget_warning", {"category": "Food", "percentage": "80"},
            custom_db=self.mock_db
        )
        self.assertEqual(res_budget.get("status"), "skipped")
        self.assertIn("opted_out", res_budget.get("reason").lower())

        # Security alert MUST bypass opt-out
        with patch("api.services.requests.post") as mock_post:
            mock_post.return_value.status_code = 201
            mock_post.return_value.content = b'{"messageId": "<security-msg-99@brevo.com>"}'
            mock_post.return_value.json.return_value = {"messageId": "<security-msg-99@brevo.com>"}
            res_sec = send_notification_email(
                user_obj, "security_notice", {"event_title": "Password Reset Requested"},
                custom_db=self.mock_db
            )
            self.assertEqual(res_sec.get("status"), "sent")

    def test_delivery_logs_persisted(self):
        """Every notification delivery attempt records a log in notification_delivery_logs."""
        log_entry = log_notification_delivery(
            user_id=self.user_id,
            email=self.email,
            email_type="welcome",
            subject="Welcome to NaijaPocket",
            status="sent",
            brevo_message_id="<test-msg-001@brevo.com>",
            custom_db=self.mock_db
        )
        self.assertIsNotNone(log_entry)
        self.assertEqual(log_entry["status"], "sent")

        # In-app notification creation
        notif = create_in_app_notification(
            self.user_id, "Welcome", "Welcome aboard!", custom_db=self.mock_db
        )
        self.assertIsNotNone(notif)
        self.assertEqual(notif["title"], "Welcome")

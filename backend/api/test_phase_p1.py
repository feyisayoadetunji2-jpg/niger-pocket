"""
Phase P1 Test Suite: Password UX, Validation, Consent, and Rate Limiting
Verifies:
1. Password strength enforcement (min 8 chars, letters and numbers).
2. Missing or falsy terms_consent rejection.
3. Consent record persistence in user_consents table with timestamp and version.
4. Password storage using secure hash (make_password).
5. Non-leaky login error messages (generic 401 for non-existent users, bad passwords, and invalid emails).
6. Successful login with correct credentials.
7. Throttling on auth endpoints (returns 429 on excessive requests).
8. Absence of confirm_password requirement in API contract.
9. Static analysis of web frontend files for accessibility attributes, show/hide toggles, and touch targets.
"""

import os
import json
import uuid
from pathlib import Path
from django.test import TestCase, override_settings
from django.core.cache import cache
from rest_framework.test import APIClient
from rest_framework import status
from django.contrib.auth.hashers import check_password
from api.services import db_client


class PhaseP1PasswordUXTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.db = db_client()
        cache.clear()

    def test_signup_password_strength_min_length(self):
        """Reject passwords shorter than 8 characters."""
        res = self.client.post("/api/auth/register/", {
            "email": "short_pwd@test.com",
            "password": "Pass1",
            "full_name": "Short Pwd",
            "terms_consent": True
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("at least 8 characters", res.data.get("error", ""))

    def test_signup_password_strength_letters_and_numbers(self):
        """Reject passwords containing only letters or only numbers."""
        # Only letters
        res_letters = self.client.post("/api/auth/register/", {
            "email": "letters_only@test.com",
            "password": "OnlyLettersHere",
            "full_name": "Letters Only",
            "terms_consent": True
        }, format="json")
        self.assertEqual(res_letters.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("both letters and numbers", res_letters.data.get("error", ""))

        # Only digits
        res_digits = self.client.post("/api/auth/register/", {
            "email": "digits_only@test.com",
            "password": "123456789012",
            "full_name": "Digits Only",
            "terms_consent": True
        }, format="json")
        self.assertEqual(res_digits.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("both letters and numbers", res_digits.data.get("error", ""))

    def test_signup_terms_consent_required(self):
        """Reject registration without terms and privacy consent."""
        res_no_consent = self.client.post("/api/auth/register/", {
            "email": "no_consent@test.com",
            "password": "SecurePassword123",
            "full_name": "No Consent",
            "terms_consent": False
        }, format="json")
        self.assertEqual(res_no_consent.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("consent is required", res_no_consent.data.get("error", "").lower())

    def test_signup_consent_persistence_and_password_hash(self):
        """Verify successful registration persists consent record and hashes password securely."""
        email = f"user_{uuid.uuid4().hex[:8]}@test.com"
        password = "ValidSecret123"
        res = self.client.post("/api/auth/register/", {
            "email": email,
            "password": password,
            "full_name": "Consent User",
            "terms_consent": True,
            "policy_version": "2026.1"
        }, format="json")
        self.assertEqual(res.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", res.data)
        user_id = res.data["user"]["id"]

        # 1. Verify consent record in user_consents table
        consent_query = self.db.table("user_consents").select("*").eq("email", email).execute()
        consents = consent_query.data if hasattr(consent_query, "data") else []
        self.assertGreaterEqual(len(consents), 1)
        consent_rec = consents[0]
        self.assertTrue(consent_rec.get("terms_consent"))
        self.assertEqual(consent_rec.get("policy_version"), "2026.1")
        self.assertIn("consented_at", consent_rec)

        # 2. Verify password is saved as hash and never in plaintext
        user_query = self.db.table("auth_users").select("*").eq("email", email).execute()
        users = user_query.data if hasattr(user_query, "data") else []
        self.assertGreaterEqual(len(users), 1)
        user_rec = users[0]
        pwd_hash = user_rec.get("password_hash")
        self.assertIsNotNone(pwd_hash)
        self.assertNotEqual(pwd_hash, password)
        self.assertTrue(check_password(password, pwd_hash))

    def test_non_leaky_login_errors(self):
        """Login failures must return generic 401 'Invalid email or password.' identically."""
        generic_msg = "Invalid email or password."

        # Case 1: Non-existent user
        res1 = self.client.post("/api/auth/login/", {
            "email": "does_not_exist@example.com",
            "password": "SomePassword123"
        }, format="json")
        self.assertEqual(res1.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res1.data.get("error"), generic_msg)

        # Case 2: Register user, then supply wrong password
        email = f"auth_test_{uuid.uuid4().hex[:8]}@test.com"
        correct_pwd = "CorrectPassword123"
        self.client.post("/api/auth/register/", {
            "email": email,
            "password": correct_pwd,
            "terms_consent": True
        }, format="json")

        res2 = self.client.post("/api/auth/login/", {
            "email": email,
            "password": "WrongPassword456"
        }, format="json")
        self.assertEqual(res2.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res2.data.get("error"), generic_msg)

        # Case 3: Invalid email syntax
        res3 = self.client.post("/api/auth/login/", {
            "email": "notanemail",
            "password": "Password123"
        }, format="json")
        self.assertEqual(res3.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res3.data.get("error"), generic_msg)

        # Case 4: Missing password
        res4 = self.client.post("/api/auth/login/", {
            "email": email,
            "password": ""
        }, format="json")
        self.assertEqual(res4.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(res4.data.get("error"), generic_msg)

    def test_successful_login_with_correct_credentials(self):
        """User can log in successfully with correct credentials."""
        email = f"login_ok_{uuid.uuid4().hex[:8]}@test.com"
        pwd = "ValidPass123"
        reg_res = self.client.post("/api/auth/register/", {
            "email": email,
            "password": pwd,
            "full_name": "Login Ok",
            "terms_consent": True
        }, format="json")
        self.assertEqual(reg_res.status_code, status.HTTP_201_CREATED)

        login_res = self.client.post("/api/auth/login/", {
            "email": email,
            "password": pwd
        }, format="json")
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        self.assertIn("token", login_res.data)
        self.assertEqual(login_res.data["user"]["email"], email)

    def test_auth_rate_limiting(self):
        """Auth endpoints return 429 when throttled."""
        from rest_framework.throttling import SimpleRateThrottle
        # The throttle rate is 10/minute
        rate_hit = False
        for i in range(15):
            res = self.client.post("/api/auth/login/", {
                "email": f"throttle_probe_{i}@test.com",
                "password": "Password123"
            }, format="json")
            if res.status_code == status.HTTP_429_TOO_MANY_REQUESTS:
                rate_hit = True
                break
        self.assertTrue(rate_hit, "Expected 429 Too Many Requests after exceeding rate limit")

    def test_frontend_markup_and_accessibility(self):
        """Verify web/index.html and web/styles.css satisfy P1 requirements."""
        web_dir = Path(__file__).resolve().parent.parent.parent / "web"
        index_html = (web_dir / "index.html").read_text()
        styles_css = (web_dir / "styles.css").read_text()
        app_js = (web_dir / "app.js").read_text()

        # 1. Show/hide toggle button with aria attributes
        self.assertIn('class="pw-toggle"', index_html)
        self.assertIn('aria-label="Show password"', index_html)
        self.assertIn('aria-pressed="false"', index_html)
        self.assertIn('data-target="password"', index_html)
        self.assertIn('data-target="confirmPassword"', index_html)

        # 2. Confirm password field with aria-live match container
        self.assertIn('id="confirmPassword"', index_html)
        self.assertIn('id="passwordMatchMsg"', index_html)
        self.assertIn('aria-live="polite"', index_html)

        # 3. Strength guidance message
        self.assertIn('id="passwordStrengthMsg"', index_html)

        # 4. Consent checkbox
        self.assertIn('id="termsConsent"', index_html)
        self.assertIn('NDPA compliant', index_html)

        # 5. Touch target 44x44px in styles.css
        self.assertIn('min-width: 44px', styles_css)
        self.assertIn('min-height: 44px', styles_css)

        # 6. Re-hide on pagehide in app.js
        self.assertIn("window.addEventListener('pagehide', rehidePasswords)", app_js)

        # 7. Confirm password never sent to backend
        self.assertIn("// Note: confirmPassword is strictly excluded from payload", app_js)
        self.assertNotIn("confirm_password:", app_js)
        self.assertNotIn("confirmPassword:", app_js)

# PHASE REPORT: PHASE R0 — DEMO, BYPASS & HARDCODED DATA REMOVAL
**Date:** 2026-11-25
**Status:** Verified
**Authority:** NAIJAPOCKET_BUILD_PHASES_PROMPT_v5.md (Rules 0.6, 0.11, Blueprint Section 2, 11)

---

### Plain-Language Summary
In Phase R0, we conducted a complete sweep of the codebase to permanently remove all demo accounts, "Explorer Mode", mock tokens, and hardcoded figures. The application now requires every user to be a real, authenticated Supabase user. Unauthenticated visitors are strictly redirected to sign in or create an account, with no bypass backdoor. We also cleaned up all test suites to use dynamically generated user tokens instead of hardcoded bypass strings.

---

### Acceptance Criteria Results
- **Demo / Explorer Mode Removed:** PASS. Removed `demo-bypass-token`, `demo-token`, and `explorer-token` handling in `backend/api/views.py`. Any attempt to use them returns HTTP 401/403.
- **Config & Settings Stripped:** PASS. Removed `EXPLORER_MODE_ENABLED` from `backend/config/settings.py` and `backend/.env.example`.
- **Frontend Bypass Elements Removed:** PASS. Removed `enterBypassMode()`, `demoPill`, `floatingBypassBtn`, and fallback headers in `web/app.js`.
- **Hardcoded News Wire Removed:** PASS. Deleted `CURATED_NIGERIAN_STORIES` in `backend/integrations/news_service.py`. If external news providers are unreachable, the feed returns honest empty lists with `status: unavailable`, never invented news.
- **Hardcoded Calculator Fallbacks Removed:** PASS. Removed the `₦150,000.00/mo` fallback spending in `backend/api/education_service.py`. When transactions are missing, the system explicitly asks for manual input.
- **Unauthenticated Rejection Tested:** PASS. Verified across 17 private endpoints in `backend/api/test_phase_x1.py`.
- **Test Suite Modernization:** PASS. Updated all legacy tests in `backend/api/tests.py` and `backend/api/test_universal_statement_importer.py` to authenticate via real `generate_user_jwt()` tokens.

---

### Files Changed
- `backend/api/views.py`: Enforced strict rejection of demo bypass tokens.
- `backend/config/settings.py`: Removed explorer mode settings.
- `backend/.env.example`: Removed explorer mode environment variable.
- `backend/integrations/news_service.py`: Purged curated static news stories.
- `backend/api/education_service.py`: Replaced ₦150,000 fallback with honest "not enough recorded data".
- `web/app.js`: Removed all bypass UI states, functions, and demo headers.
- `backend/api/test_phase_x1.py`: Added comprehensive unauthenticated rejection matrix.
- `backend/api/tests.py`: Updated test fixtures to use dynamic user JWTs.
- `backend/api/test_universal_statement_importer.py`: Updated test fixtures to use dynamic user JWTs.

---

### Verification Proof
- `api.test_phase_x1` (24 / 24 passed)
- `integrations.tests_phase_n1` (11 / 11 passed)
- `api.test_phase_c1` (10 / 10 passed)
- `api.tests` (118 / 118 passed)
- `api.test_universal_statement_importer` (20 / 20 passed)

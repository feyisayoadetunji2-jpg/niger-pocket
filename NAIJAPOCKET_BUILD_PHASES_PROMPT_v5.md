# NAIJAPOCKET — MASTER BUILD PHASES PROMPT (v5)

**This file replaces every earlier build prompt (v1–v4).** Read Sections 0–2 completely before touching any code.

You are the lead engineer on **NaijaPocket**. You have two documents:

1. **The NaijaPocket Blueprint** — the **product definition and source of truth**: what NaijaPocket is, what it must never do, what each feature means.
2. **This document** — the **build authority**: the order of work, the evidence needed to call anything done, and detailed requirements per phase.

If they conflict, the **Golden Rule** wins, then the Blueprint's product intent, then this document's technical detail. If something is ambiguous or conflicting, **stop and ask the owner**; never silently choose.

**The owner is not a developer.** Every phase report must start with a short plain-language summary a non-technical person can understand (what changed, what works, what doesn't, what was actually tested), followed by the technical detail.

---

## 0. NON-NEGOTIABLE RULES

### 0.1 Product purpose and scope discipline
NaijaPocket is a Nigerian-first Personal Finance Management, Financial Intelligence and Financial Education platform with three pillars: Personal Finance Management; Financial Intelligence; Financial Education and Pocket Coach. It connects the user's money, behaviour, the economy, and their decisions. It is **not** just an expense tracker.

**Do not add features simply to make the project look bigger.** Build and verify the real features in the Blueprint. If you want to propose something not in the Blueprint, list it under "Proposed, not built" and wait for the owner. If the repo already contains a feature that is not in the Blueprint (for example debt/loan tools, financial health score, challenges, commodities displays), **do not delete it and do not expand it**: report it in the audit and let the owner decide. Do not destroy existing working functionality.

### 0.2 The Golden Rule (must never change)
NaijaPocket is NOT a bank, wallet, lender or payment platform. It must never: hold users' money; accept deposits; process payments; transfer money; connect directly to bank accounts; implement open banking; request bank login credentials; scrape banking apps; automatically retrieve bank transactions.

Users provide data only by: (1) manual transaction entry, (2) cash transaction recording, (3) **one-off** bank statement uploads, (4) user-approved records. Imported transactions are extracted, displayed, reviewed and **approved by the user** before becoming records. **Never auto-approve. Never invent missing transaction information.** Scanned PDFs are clearly **rejected** unless OCR is deliberately implemented and tested.

**Ajo/Esusu is a contribution and group-management tracking system. It never collects, stores, transfers or distributes group money.** A contribution marked "recorded" is a tracking record, not proof NaijaPocket processed a payment; interface wording must reflect that.

### 0.3 No demo, no bypass, no fake or hardcoded financial data
Prohibited anywhere in production code (frontend, backend, config, migrations, seeds, scripts):
- demo login, Explorer Mode, any authentication bypass or bypass token or debug flag that skips auth;
- fake users, sample transactions, fake dashboard balances, hardcoded savings progress, fake Ajo members or contributions, fabricated economic data, mock API responses shown as real, hardcoded fallback financial values, placeholder results presented as live data.

Test fixtures live **only in test directories**, are never importable by the running app, and no seed script may insert fake data into staging or production. A new user sees a real empty state ("No accounts yet"), never sample data.

Legitimate fixed application rules are allowed (security policies, validation rules, supported categories, configuration defaults, static educational text and app-help content). They must never be presented as live external data or as a user's records.

**If an API key is missing, report that the provider is not configured. If an API is unavailable, report the failure. Never silently substitute invented values.**

### 0.4 Real data everywhere
- All user-specific data comes from Supabase PostgreSQL through authenticated, authorised requests: dashboard, savings goals, Ajo groups and contributions, budgets, reports.
- Every dashboard figure must come from the authenticated user's **approved** records and be labelled as recorded. Staged, excluded or rolled-back rows never affect any figure (one shared query layer, tested).
- The system distinguishes manual records, imported-and-approved records, cash records, estimates and projections. Estimates and projections are never stored as transactions and are always labelled. When records are incomplete, the dashboard and Pocket Coach say so.
- Pages update without a manual reload: refetch after every write, and Supabase Realtime where specified (Ajo). For external data, see Phase FI1 refresh rules.

### 0.5 Money correctness
Python `Decimal` and PostgreSQL `NUMERIC(18,2)`; **never binary floating point** (backend, frontend, tests). API money values are strings. Currency explicit on every monetary record (default `NGN`); no cross-currency sums without a recorded conversion (rate, source, timestamp). Rounding rules documented per calculation.

### 0.6 Security and privacy
- Supabase Auth; **backend JWT verification on every authenticated endpoint**; **Row Level Security on every user-owned table**, each with passing cross-user tests; ownership checks in Django too; never trust a `user_id` from a request body.
- Server-side secrets only. The Supabase service-role key, Gemini key, provider keys and Brevo key never appear in frontend code. (The Supabase anon/public key is designed to be public and may be used by the frontend, **only** together with RLS and the user's own JWT.) The service-role key is never used in ordinary user request paths; if a narrowly scoped service (e.g. storage signing) truly requires it, isolate it in one reviewed module, document why, and never let it read user data tables.
- Input validation, API rate limiting, audit logging, secure session handling, permission-based access.
- Never log raw statement contents, full account numbers, tokens or JWTs; mask account numbers (`****1234`).
- **Ajo privacy rule (confirmed, non-negotiable):** Ajo group records and personal finance records have **separate** access permissions. Being an Ajo admin never grants access to any member's private income, expenses, budgets, savings goals, personal accounts, statements, files or Pocket Coach history. Enforced in **both Django and Supabase RLS**, never only in the interface.
- NDPA 2023 posture: explicit consent, data export, deletion of personal data.

### 0.7 Technology stack (do not change without explicit permission)
Frontend: HTML, CSS, JavaScript ES6 (no React or other framework). Backend: Python, Django, Django REST Framework. Database/Auth: Supabase PostgreSQL, Supabase Auth, RLS. Real-time: **Supabase Realtime**. File storage: **Supabase Storage — not Cloudflare R2.** Email: Brevo. AI: Google Gemini 2.5 Pro (`gemini-2.5-pro`), configurable on the server, subject to verified API availability. Money: Python Decimal.

**Cloudflare R2 is no longer part of this project.** No new code may use R2. Find all existing R2 code/config/env variables, plan their migration to Supabase Storage (including any existing stored files), and remove R2 only after the migration is verified and the owner is informed.

### 0.8 Evidence rule (code existing ≠ feature working)
- A feature is **not complete** because code exists or because a test written around a synthetic example passes. Test realistic situations, failures, permissions and real integrations.
- For anything parsed from a document, tests are derived from the **original source document**, never from the system's own output. Build golden files by independently reading the real source and record how.
- Include **negative/mutation tests** (corrupt a balance, flip a direction, delete/duplicate a row, swap accounts, attempt cross-user or non-member access) and prove detection or denial.
- Synthetic fixtures may supplement but are never sole evidence of support for a bank format; unverified formats are labelled "Unverified."
- State what was **actually executed** versus **only reasoned about**.
- Status labels, used honestly: **Verified** (evidence per this rule), **Implemented – unverified**, **Broken**, **Missing**. Never write "Complete" for code that has only passed its own tests.

### 0.9 Engineering standards
- Timestamps in UTC; user-facing dates and **month boundaries in Africa/Lagos (WAT, UTC+1)**.
- Migrations reversible and rehearsed; no destructive migration without backup and rollback; never delete user data without telling the owner.
- Every endpoint: serializer validation, permission class, pagination where lists grow, tests.
- Frontend: clean, modular, responsive from 360px, keyboard accessible, visible focus, labelled inputs, loading/empty/error states, no lost form data on failure, usable on mid-range Android and slow networks.
- **Design:** Smart, Nigerian, Simple, Trustworthy, Modern, Professional. Colours as CSS variables: Primary Indigo `#3730A3`, Secondary Indigo `#4F46E5`, Light Indigo `#E0E7FF`, Warm White `#FAF9F6`, White `#FFFFFF`, Main text `#1F2937`, Muted text `#818394` (check contrast; limit to non-essential text if it fails), Success `#15966B`. Public landing page with public navigation, clear Sign In and Create Account, **no private financial information**; after login, a private sidebar.
- Work in manageable stages on a branch per phase; commit before and after; run the full regression suite before and after every phase.

### 0.10 Required workflow for EVERY phase
1. **Discover:** read the actual repo; do not assume file names, tables or routes. Do not build duplicates of features that already exist.
2. **Plan:** list files and schema changes before editing.
3. **Implement** in small steps.
4. **Test** per Rule 0.8, on real Supabase (staging) and real integrations where the phase involves them.
5. **Regression:** re-run all earlier suites.
6. **Phase report:** plain-language summary first; then acceptance criteria pass/fail with evidence; executed-vs-reasoned statement; files changed; migrations with rollback; tests added and results; manual verification steps and results; known gaps; "Proposed, not built."

---

## 1. PHASE ORDER

This follows the owner's Recommended Implementation Order. A phase does not start until the previous one has its report reviewed.

| # | Phase | Blueprint order item |
|---|---|---|
| 1 | **A0** — Audit the existing project (read-only first) | 1 |
| 2 | **R0** — Remove demo login, bypasses, fake and hardcoded data | 2, 3 |
| 3 | **AU1** — Verify authentication & security (includes password UX) | 4 |
| 4 | **DB0** — Verify the real database & user-specific records | 5 |
| 5 | **M1** — Income & expense management, accounts, cash | 6 |
| 6 | **IM1** — Statement importer: V0 evidence audit, F7 review/staging, F8 multi-bank | 7 |
| 7 | **SG1** — Flexible savings goals | 8 |
| 8 | **AJ1** — Shared Ajo/Esusu system | 9 |
| 9 | **AJ2** — Supabase Realtime for Ajo | 10 |
| 10 | **BR1** — Budgets, reports and other financial tools | 11 |
| 11 | **FI1** — Financial intelligence APIs & API management | 12 |
| 12 | **ED1** — Financial education centre | 13 |
| 13 | **PC1** — Pocket Coach: Gemini integration | 14 |
| 14 | **PC2** — Pocket Coach: financial data tools, app guidance, navigation, troubleshooting | 15 |
| 15 | **SS1** — Supabase Storage integration & R2 retirement | 16 |
| 16 | **EM1** — Email (Brevo) | (stack item) |
| 17 | **E2E** — Full end-to-end testing | 17 |
| 18 | **PROD** — Production readiness | 18 |

**Storage note:** the first phase that needs to persist an uploaded file (likely IM1) must use the Supabase Storage service (private bucket, ownership policies, signed URLs), built just-in-time and hardened in SS1. Do not write new R2 code. If A0 shows R2 is deeply embedded in working flows, raise it with the owner before proceeding.

---

## PHASE A0 — Audit the Existing Project

**Goal:** Learn what is working, broken and missing before changing anything. **This phase is read-only except for running tests.**

1. Map the repo: structure, apps, models, migrations, URLs, services, frontend pages, tests, env variables, dependencies.
2. Produce a table of **every Blueprint feature** (Sections 3–9: dashboard, tracking accounts, income/expense, importer, savings goals, Ajo, financial intelligence + API management, education centre, Pocket Coach incl. navigation and troubleshooting, storage, security, design, testing coverage) with status **Verified / Implemented – unverified / Broken / Missing**, the evidence, and the files involved.
3. Report separately:
   - Demo/bypass/Explorer code, tokens, flags and UI (exact files and lines).
   - Hardcoded/fake/mock financial data and fallback figures (e.g. curated news items, fixed spending estimates, sample rates).
   - **Cloudflare R2 usage** (code, env variables, stored files, dependencies).
   - Features present but not in the Blueprint (debt/loan tools, health score, challenges, commodities, previous/current rate comparisons, etc.).
   - Existing Ajo implementation (is it per-user isolated or shared?).
   - Stack deviations, exposed secrets, tables without RLS, tables without owners, dead code.
   - Whether any fake data exists in the live database (report; **do not delete**).
4. Run the existing test suites and report results honestly, noting for each whether it tests real behaviour or fixtures built around expected output.

**Acceptance:** The report is delivered and reviewed by the owner. No code has changed.

---

## PHASE R0 — Remove Demo, Bypasses & Fake Data

1. Remove all demo login / Explorer Mode / bypass-token code in backend, frontend, settings and `.env.example` (for example a hardcoded `demo-bypass-token` branch, an `EXPLORER_MODE_ENABLED`-style flag, `enterBypassMode()`-style functions, demo UI pills). An unauthenticated request gets 401; a visitor is redirected to sign-in with **no fallback identity**.
2. Remove fake/hardcoded financial data and fallback figures from production paths (curated news, default spending estimates, sample rates, mock arrays). Where data is missing the UI says so ("Not enough recorded data", "Unavailable", "Provider not configured").
3. Check for demo rows in the database; report and ask before deleting.
4. Tests: every API route and every page except the public landing and auth pages rejects unauthenticated access; a repo-wide scan for `demo`, `bypass`, `mock`, `sample`, `fake`, `dummy`, `placeholder`, hardcoded rates and static financial JSON finds nothing reachable from production code.

**Acceptance:** scan clean; auth tests green; owner informed of anything left because removal needs a decision.

---

## PHASE AU1 — Authentication & Security Verification (includes password UX)

Run on **real Supabase staging**, with real accounts.

1. **Auth flows:** real registration, email verification, login, logout, session handling, password recovery, protected routes.
2. **Password UX:** show/hide toggle on every password field (accessible: `aria-label`, `aria-pressed`, keyboard operable); confirm-password on signup, reset, change with live match feedback (not colour alone); length-first guidance (min 8); no paste blocking; correct `autocomplete`; non-leaky errors (do not reveal whether an email exists); throttling/lockout; Terms/Privacy consent stored with timestamp and version.
3. **JWT:** expired, tampered, wrong-audience, missing tokens are rejected.
4. **RLS matrix:** for **every** user-owned table with two real users A and B, A cannot SELECT/INSERT/UPDATE/DELETE B's rows; anon gets nothing; confirm RLS is **enabled** (catalog query), not just that policies exist.
5. **IDOR tests** on every endpoint that takes an ID.
6. Secrets scan of frontend and git history (rotate anything exposed); CORS, secure headers, rate limiting baseline; audit logging in place.

**Acceptance:** a written pass/fail matrix per table and endpoint, executed against staging. Any failure blocks the next phase. This matrix is **re-run and extended** after AJ1, SG1 and SS1 add tables.

---

## PHASE DB0 — Verify the Real Database & User-Specific Records

1. Document the schema (tables, owners, relationships, constraints, indexes); every user-owned table has an owner column, RLS, and sensible constraints (non-negative where required, valid currencies, foreign keys).
2. Verify money columns are `NUMERIC` and no code path uses floats.
3. Verify persistence: data created on one device appears on another; failed or offline writes do not corrupt or duplicate; migrations apply and roll back cleanly on a copy of realistic data.
4. Confirm every dashboard/list endpoint reads real records scoped to the authenticated user.

---

## PHASE M1 — Income & Expense Management

Per Blueprint §3.
1. **Tracking accounts** (bank, digital wallet, cash, savings, business, custom): manual records, **not connected accounts**; identity never inferred from institution name alone; opening balance + as-of date; archive.
2. **Transactions:** add income, add expense, record cash transactions, edit, delete (soft delete with history), search, filter, categorise, history, **recurring transactions**; regular and irregular income supported. Each record carries its provenance (manual / imported-and-approved / cash).
3. **Own-account transfers** are paired legs in one group and are never income or expense; cash withdrawals pair bank → cash.
4. Categories are user-extensible; unknown categories are "Uncategorised", never silently defaulted.
5. Dashboard (from approved records only): total income, total expenses, remaining recorded balance, savings progress, budget performance, recent transactions, monthly overview, spending breakdown, financial alerts; incompleteness notices when records are sparse.
6. Tests: create/update/delete, user ownership, Decimal accuracy, a randomised 10k-transaction ledger check to the kobo, transfers excluded from income/expense, Lagos month boundaries.

---

## PHASE IM1 — Statement Importer (V0 → F7 → F8)

The importer must be **universal** across Nigerian banks and formats (PDF, CSV, Excel), with the same accuracy rules everywhere. Prior claims (F1–F6) are **unverified** until V0 passes.

### V0 — Independent evidence audit
1. The owner supplies **real statements** in a local, git-ignored folder (never committed, never pasted into chat). Tests needing them skip when absent, but the gate is not passed until run locally.
2. Build golden files by independently reading each real statement (manual plus a second extraction method): date/time, narration, debit, credit, `balance_after`, account/stream. Document the method.
3. Compare importer output field by field; report every mismatch; do not edit the golden file to fit the importer.
4. Recompute the balance chain (`previous_balance − debit + credit = balance_after`) independently; confirm opening/closing balances match the printed figures.
5. **Transfer-pair audit:** list every resolved pair with both legs, accounts, timestamps, amounts, reason, confidence. A pair requires both legs in accounts **owned by the same user**, equal amounts, opposite directions, within a documented window, consistent narration. Weaker matches are "probable — needs user confirmation". Also report missed pairs.
6. **Classification audit:** no blind defaults; explicit Nigerian type tags (loan repayment, interest income, bank charge, internal transfer, etc.).
7. **Account-merge audit:** streams keyed by account identity, never institution name alone (e.g. a wallet and its savings vault stay separate).
8. Mutation tests; re-import (duplicate-file fingerprint); overlapping periods; rollback restores totals.
9. Grade each earlier claim **Confirmed / Partially confirmed / Not confirmed**. F7 does not proceed until resolved or accepted by the owner.

### F7 — Review screen & staging
1. Imported rows are **staged** and affect nothing until the user commits.
2. Review screen per batch, per-account sections; fields: date/time, narration, debit/credit, balance, classification + source, direction; flags (⚠ chain break, 🔁 paired, ❓ unclassified, ⧉ possible duplicate, "probable pair – confirm").
3. User can **edit, exclude or approve** records; filters; search; bulk actions; "remember this rule" with a preview of how many other rows it will affect.
4. **Reconciliation panel per account:** opening → credits → debits → closing; computed vs statement closing must differ by exactly ₦0.00, else a blocking error showing the offending rows. Counts of extracted/included/excluded/duplicates/pairs/unclassified.
5. Commit gate blocks on errors; unclassified rows commit only with explicit acknowledgement as "Needs review". **Nothing is ever auto-approved. Missing information is never invented.**
6. Atomic commit and rollback restoring totals exactly; import history with status and duplicate-file warnings.

### F8 — Multi-bank regression
1. Per-bank adapter interface with signature detection and column mapping; handle date/number formats, `₦`, separators, parentheses negatives, DR/CR, multi-line narrations, repeated headers/footers, page breaks.
2. **Fail loudly:** unrecognised layout → clear "unsupported format", nothing imported. **Scanned PDFs rejected.** Password-protected PDFs detected and the user asked for the password. Invalid files handled with clear messages.
3. Scenarios: several accounts per bank; several banks together; overlapping periods; reversals, failed transactions, charges, stamp duty, interest; large statements within time and memory budgets; PDF, CSV and Excel.
4. A **supported-formats matrix** generated from tests and shown in-app: Verified / Partial / Unsupported / **Unverified** with last-verified date.

---

## PHASE SG1 — Flexible Savings Goals

**Users create any goal they want. Do not restrict them to a predefined list.**

1. **Create** with: name, description, target amount, currency, optional target date, starting amount, optional contribution frequency, optional preferred contribution amount, optional image (Supabase Storage), optional category (free-form with suggestions, never mandatory), priority, notes.
2. **Manage:** unlimited goals subject to a configurable, documented reasonable limit; edit; delete or **archive**; status (active / paused / completed); view progress across all goals.
3. **Contributions are an append-only history:** record contributions; record withdrawals or adjustments **with a reason and a visible history**; never silently overwrite or delete a past entry (corrections are new entries or soft-voids with audit).
4. Progress, remaining amount, contribution history, completion indicators; optional on-track/behind view when a target date exists; reminders (in-app, and email through EM1).
5. Savings goals are **tracking tools**; wording must never imply NaijaPocket received or transferred money.
6. Goals in different currencies show progress in their own currency; no cross-currency totals without a recorded conversion.
7. Decimal-accurate. RLS: only the owner can see or change a goal; add to the AU1 matrix.
8. Tests: custom goals of many kinds, multiple goals, contributions/withdrawals/adjustments and resulting balances, archiving, progress maths (including already-exceeded and zero-target edge cases), ownership.

---

## PHASE AJ1 — Shared Ajo / Esusu System

Ajo is a **shared group feature**: members of the same group see the same group information and updates, from one shared database structure. Per-user isolated Ajo records are not acceptable.

### 1. Roles and authority
- **Group creator / administrator:** main authority. May: create and configure the group; approve or reject membership requests; invite members; remove members; set contribution amounts and schedules; update group rules; manage contribution records; record and manage payout schedules; publish announcements; send reminders; correct records with an audit trail; pause or close the group; **assign additional administrators where the group allows it**.
- **Members:** view relevant group information per the group's privacy rules; cannot change administrative settings; cannot escalate privilege.
- **Personal data stays private.** Admin status gives **no** access to any member's personal finance data (see Rule 0.6). Group data and personal data are in separate tables with separate policies; no foreign key, view, function, join, or policy may expose personal tables through group membership or admin role.
- Which users may create groups: default any verified user (owner to confirm).

### 2. Data model (confirm names against the repo)
`ajo_groups` (name, description, optional image path, contribution amount, currency, frequency, start date, optional end date, max members, membership rules, payout arrangement, privacy settings, status active/paused/closed, owner); `ajo_members` (group, `user_id`, role, status requested/invited/active/removed/left, payout position, joined date); `ajo_join_requests`; `ajo_invitations` (**hashed** single-use or limited-use code/link token, expiry, revocable, max uses); `ajo_schedule` (cycles, due dates, payout member); `ajo_contributions` (member, cycle, amount, recorded date, status, recorded-by, confirmed-by); `ajo_payouts`; `ajo_announcements`; `ajo_audit_log` (who, what, when, before/after, reason). Managed (non-registered) members may be supported only if the owner approves.

### 3. Joining
Invitation links or codes (expiring, revocable, usage-limited, stored hashed); admin-approved membership requests; member removal by authorised admins; member list and membership status; group rules and announcements. **Maximum members enforced in the database, safe under concurrent joins.** Non-members cannot see that a private group exists (respond not-found, not forbidden). Invited or requesting users see only minimal information (group name, admin display name) until approved.

### 4. What members can see
Group information; member list; contribution schedule; contribution history; recorded contributions; outstanding contributions; payout schedule and history; announcements; group activity; important admin changes. Whether members see **other members' individual contribution status** follows the group's **privacy setting**. The Blueprint expects members to be able to see who has contributed and who is outstanding "according to the group's privacy rules", so default to visible within the group, and allow the admin to restrict to "own status only" (owner to confirm the default).

### 5. Accountability
Maintain contribution records, member outstanding amounts, payout records, dates, recorded-by information, modification history and administrative actions. **Corrections never erase history:** use adjustment/reversal entries or soft-void with reason; keep the original. Sensitive admin actions (membership changes, role changes, schedule/amount changes, corrections, closures) are written to the audit log. Records are **never hard-deleted** in group tables (this also matters for Realtime, see AJ2).

### 6. Personal-record link (optional, user-initiated)
A member may choose "Add to my own records" for a contribution. That creates a separate personal record (`savings_contribution`) that only that user can see; nothing syncs automatically in either direction; the admin can never see the personal side.

### 7. Reminders
Admins can send contribution reminders (in-app; email via EM1), rate-limited, delivered only to that group's members, containing group information only.

### 8. Enforcement
RLS on every Ajo table keyed on **active membership** (`ajo_members.user_id = auth.uid()` and status active) with write rules keyed on the admin role for that group; narrow helper functions (e.g. `is_group_member`, `is_group_admin`) with fixed `search_path`, tested for recursion problems. Django permission classes mirror the rules. Service-role key not used in request paths.

### 9. Required tests (real Supabase, two or more real users, via API **and** direct RLS-level queries)
- Admin cannot read a member's accounts, transactions, budgets, goals, debts, import batches, files, Coach messages or notifications.
- Non-member gets nothing and not-found for every group endpoint (IDOR tests on all of them); a member of group X cannot access group Y.
- Members cannot change settings, roles, schedules or others' records; role-escalation attempts fail; removed and left members lose access immediately.
- Expired, revoked, over-used, forged codes fail; codes are stored hashed.
- Admin approvals/rejections, member removal, additional-admin assignment, pause/close, max-member limit (including concurrent joins).
- Contribution records, schedules, payout records, corrections preserve history; audit log entries exist for each sensitive action.
- Ajo records never change anyone's personal balances, budgets or reports unless that user explicitly adds a personal record.
- Admin ownership transfer; an admin cannot leave without transferring or closing the group.
- User account deletion: personal data purged; the group's historical records stay internally consistent (show "Former member" or equivalent; confirm with Nigerian counsel under NDPA).

### 10. Owner decisions for AJ1
(1) Default member-to-member visibility of contribution status; (2) whether members can self-report a payment for admin confirmation (default: admin records, member sees); (3) who may create groups; (4) multiple admins allowed by default or per group (default: per group setting); (5) managed non-registered members; (6) former-member display and NDPA handling.

---

## PHASE AJ2 — Supabase Realtime for Ajo

**Do not rely on users refreshing the page.** Use Supabase Realtime for appropriate group events:
- schedule updated → members see it;
- contribution recorded → group information updates;
- new member approved → member list updates;
- announcement published → members receive it;
- payout schedule changed → authorised members see it;
- membership removal/status change, group paused/closed.

Requirements:
1. **Secure subscriptions:** the frontend connects using the signed-in user's own session so database permissions apply; users receive updates **only for groups they are authorised to access**. Do not broadcast group data on public channels. If you use Broadcast channels, they must be private with authorisation policies.
2. **Check current Supabase Realtime documentation** and record the verified behaviour in the report. In particular, verify how RLS applies to each event type; Postgres Changes has had limitations with DELETE events not being filtered by RLS. **Therefore group records are soft-deleted or status-changed (UPDATE), never hard-deleted**, and event payloads must not leak data a viewer may not see.
3. **Revocation:** when a member is removed or leaves, their live subscription must stop delivering that group's updates. Test and document how this is guaranteed (e.g. forced unsubscribe plus token/permission refresh), and what the maximum delay is.
4. Reconnection, missed-event catch-up (refetch on reconnect), and de-duplication of events; no flicker or duplicated rows; clear "reconnecting" indicator.
5. Tests with real users in separate browsers: member A sees admin's change without reload; non-member receives nothing; removed member stops receiving; payloads contain no personal-finance data; behaviour under network loss.

---

## PHASE BR1 — Budgets, Reports & Other Financial Tools

1. **Budgets:** per-category budgets; budget amount, actual recorded spending, remaining, percentage spent, overspending warnings, budget history; Lagos month boundaries (custom start day optional). Spending counts only approved `expense` records (never transfers or staged rows). Threshold alerts fire **once per period** (idempotent).
2. **Reports:** built from real approved records; each report states its date range and record sources; totals reconcile to the dashboard (tested); export where supported.
3. **Other financial tools:** verify and keep working any tools already present that are connected to real records (for example debt/loan tracking and calculators, emergency fund planner, "Can I Afford It?" calculator, bills tracker). They must use real records and state their assumptions, label estimates and projections, and show "not enough recorded data" instead of guessing. **Do not build new tools beyond the Blueprint without the owner's approval.** If debts are tracked (Pocket Coach must be able to answer "How much do I owe?"), calculations use Decimal, show reducing-balance vs flat-rate honestly, and are covered by hand-calculated examples.

---

## PHASE FI1 — Financial Intelligence & API Management

**Scope (Blueprint §6):** Nigerian economic indicators; inflation; food inflation; monetary policy information; exchange-rate information; relevant economic reports; financial and economic news; cryptocurrency information where supported; educational explanations of economic changes.

**Out of scope as priorities:** previous-rate/current-rate comparison features and commodities intelligence. Do not build or extend them. If they already exist, report them and let the owner decide whether to keep, hide or remove them.

### Every external data result shows
- **Source.**
- **Date or reporting period** (and publication date for indicators; economic data is not necessarily updated daily).
- **Last updated time** where available.
- **A status: live, delayed, cached, or unavailable.**
  - *Live:* retrieved from the provider within the data type's freshness window.
  - *Delayed:* retrieved successfully, but the provider publishes with a known lag or the value is older than the expected window.
  - *Cached:* a previously retrieved value served because a fresh retrieval failed or was skipped; show when it was fetched.
  - *Unavailable:* no usable value.
  Document these definitions in the report and have the owner confirm them. **Never describe delayed or cached information as live.**
- If a provider fails, show a clear message and identify any older cached data. **Never return fabricated information.** If an API key is missing, say the provider is not configured.
- If both official and unofficial/parallel exchange rates are shown, label them separately and never present an unofficial estimate as official. Parallel-market data is shown only if a legitimate provider is configured.

### Central API management system
Multiple providers; secure server-side API keys; provider configuration; request validation; rate limiting; caching; error handling; **provider fallback**; data freshness checks; source attribution; **API health monitoring** (an internal status view/endpoint with provider state, last success, last failure, cache age). Add per-provider circuit breakers, timeouts, retries with jitter and stampede protection. The frontend never calls providers directly.

### News
Retrieve relevant financial/economic news from configured providers; organise by domain; headline, summary, publication date, source, link to the original; **no duplicate stories**; clearly flag outdated items; short excerpts only (no full-article republishing). **The domain list must come from the approved project specification or the existing implementation; do not invent it.** If the owner's current list is not in the repo, ask. **No hardcoded or "curated" fallback stories.** XSS-safe rendering; external links with `rel="noopener noreferrer"`.

### Refresh behaviour (owner requirement: data must keep updating)
Scheduled backend jobs refresh each data type at its own interval (set from each provider's real terms and limits; propose defaults and confirm), with jitter, overlap protection and failure isolation. The frontend refreshes live widgets by polling the backend cache (pausing when the tab is hidden, refreshing when visible or when the network returns, backing off on errors) and shows "Updated <time> · <source> · <status>". Monthly/quarterly indicators update only when the source publishes; check on schedule, update immediately when a new release appears, and never fake movement.

### Acceptance
- Real provider connections demonstrated (not mocks); each provider's terms, limits and display licensing checked and recorded.
- Tests: provider timeout, rate limit (429), malformed payload, missing key, all providers down, fallback activation, cache expiry, status transitions; a UI test that cached/delayed/unavailable data is never rendered as live.
- Timestamped evidence of scheduled refresh over a multi-hour window on staging; no provider key anywhere in frontend code or responses.

---

## PHASE ED1 — Financial Education Centre

Accessible Nigerian-focused education with Nigerian examples, **organised, searchable and easy to understand**. Topics: budgeting; saving; inflation; exchange rates; interest rates; debt management; emergency funds; financial discipline; irregular income management; business finance; understanding loans; avoiding financial scams; making better financial decisions.

1. Content-managed (not hardcoded in templates), with title, summary, topic, reading time, last-reviewed date, search and topic filtering; optional progress/bookmarks.
2. Education content is static educational material and **must never be presented as live external data**. Any specific rate, regulation or statistic in a guide is dated and cited, or omitted.
3. Calculators or examples inside guides use clearly labelled illustrative numbers or the user's own recorded data, never silent hardcoded "benchmarks" presented as the user's.
4. Standard disclaimer: educational information, not financial advice.

---

## PHASE PC1 — Pocket Coach: Gemini Integration

1. **Verify model access before building.** From the Django backend, using the configured key, make a real minimal call to `gemini-2.5-pro` (and/or list models) to prove the Google account can use it. Record the result (without logging the key). If not available, **stop and report to the owner**; do not silently switch models.
2. The model identifier lives in server configuration (e.g. an env setting), not in code. The key lives only in `backend/.env`. Never expose it in frontend JavaScript.
3. **Secure architecture:** Gemini never receives unrestricted database access. Django exposes a small set of authenticated, permission-checked tools (PC2). The AI produces explanations and suggestions; Django performs and validates authorised operations.
4. **Failure handling:** timeout, quota, key missing, model unavailable, safety block, malformed output. On failure the user sees a clear "Pocket Coach is unavailable right now" message. If a limited non-AI help mode exists (for example app-navigation help from the route registry), it is **labelled as such** and never presented as an AI answer.
5. Per-user rate limits, cost controls, request/response size limits, timeouts, conversation storage with user ownership (RLS), audit/monitoring logs of tool use (not full financial content).
6. Privacy: send only the minimum data the question needs; explicit consent for AI features; record what categories of data are sent; check current Gemini API data-use terms and report them.
7. Prompt-injection hygiene: transaction narrations, news text, file contents and provider data are untrusted data, never instructions.
8. Guardrails: no guaranteed returns; no specific securities or crypto buy/sell calls; no tax or legal certainty; refer to licensed professionals where appropriate; refuse anything that violates the Golden Rule.

---

## PHASE PC2 — Pocket Coach: Data Tools, App Guidance, Navigation, Troubleshooting

### A. Understanding personal records
Pocket Coach must handle a wide range of natural-language questions, not only a fixed list. Examples it must handle well: spending and earnings this month; where money goes; spending more than earning; which expenses increased; how to reduce expenses; how much to save; "Can I afford this purchase?"; why a budget is exceeded; savings goal contributions and progress; how much the user owes; habits to improve; managing irregular income; what is affecting financial progress. It answers by calling **authorised backend tools** (read-only), for example: income/expense summary for a period, category breakdown and trends, budget status, goal progress, debts summary, recorded-data completeness, permitted Ajo information. Each tool takes the user from the authenticated session (**never** from a model-supplied user id), validates inputs, checks ownership, returns minimal structured data, and is logged.

### B. Separating information (critical)
Every answer clearly distinguishes: **(1) actual user financial records, (2) external economic information (with source and date/period and status), (3) estimated values, (4) AI-generated observations and suggestions.** All arithmetic is done by Django in Decimal and supplied to the model; the model never calculates money, and a post-check rejects any reply containing a figure not supplied by a tool (falling back to a plain safe message). The Coach **must identify incomplete records** and must not pretend the data is complete. It must not claim inflation (or anything external) is the definite cause of a user's pattern without evidence; use hedged language such as "may be one factor". Target behaviour: *"Your recorded food spending has increased while your recorded income has remained relatively stable. External economic information also indicates rising food inflation. This may be one factor contributing to your increased food expenses."* External data is used only with its status; cached/delayed/unavailable data is described as such.

### C. Explaining external information
Inflation, food inflation, exchange rates, interest rates, economic developments, financial news: explain what these could mean for the user without presenting speculation as fact.

### D. Understanding the application
It must know how NaijaPocket works and answer: where to add income; how to record an expense; how to import a statement; how to create a budget; where reports are; how to create a savings goal; how to join or create an Ajo group; how to see Ajo contributions; how to update the account; how to upload a file; why the dashboard is empty; why a statement upload fails; why savings progress isn't updating; why a feature isn't accessible. Source its app knowledge from a maintained, versioned **app-help knowledge base** that matches the real application (tests verify that every route and screen it mentions exists).

### E. Navigation
Use an **approved route registry** and secure navigation actions only. Flow: understand the request → explain where to find the feature → offer to open the screen → navigate via an approved route. It must not invent routes, bypass authentication, or bypass access controls. A user without access to a feature is told why, not routed around it.

### F. Troubleshooting
Identify the relevant feature; explain common causes; check **available application status information** (for example provider status, upload limits, import result messages the user can see); guide through safe steps; direct to the right screen; say when administrator or technical support is needed. **It must never pretend to have inspected a system error or database record it has not actually retrieved through a tool.**

### G. Sensitive actions
Initially Pocket Coach is **read-only plus navigation**. Any capability that creates, edits or deletes financial records requires the owner's approval first, and then an explicit confirmation step showing exactly what will change, an audit-log entry, and the same permission checks as the normal screens. It never alters financial information without an authorised operation and confirmation.

### H. Ajo and privacy
The Coach may only use data the current user is allowed to see. For Ajo it uses only group information that user may view. It never receives another member's personal records, and an Ajo admin using Pocket Coach gets no access to members' personal data.

### Acceptance
Real Gemini integration tests; tool-permission tests (cross-user and non-member attempts fail); tests proving label separation, hedged causation, incomplete-data honesty, number post-check, no invented routes, confirmation on any write capability, failure handling, and prompt-injection resistance (e.g. a transaction narration containing instructions is ignored); a reviewed set of at least 25 realistic Nigerian scenarios.

---

## PHASE SS1 — Supabase Storage & R2 Retirement

**Use Supabase Storage for all files. Do not use Cloudflare R2.**

1. Supported files: bank statements, financial documents, receipts, savings goal images, profile images, other permitted files (and Ajo group images).
2. **Private buckets** for sensitive documents. Storage policies keyed to ownership (e.g. `{user_id}/…` path prefix tied to `auth.uid()`); group images are readable only by authorised members.
3. File **type and size validation** server-side, including content-signature checks (not only the extension); reject oversized, spoofed or unsupported files; protect against zip-bomb-style files.
4. Secure upload and download; **short-lived signed URLs**; the backend verifies the authenticated user owns the file (or is an authorised group member for group images) before granting access. Prefer signing with the **user's own session** so storage policies still apply; if the service-role key is unavoidable, isolate it in one reviewed module and document why.
5. File deletion controls; deleting a record deletes or schedules deletion of its files; account deletion purges the user's files; orphan cleanup job.
6. **Retention policy** for raw statements (e.g. delete after successful import by default, user-configurable); owner to confirm the default.
7. **R2 retirement:** migrate any existing stored files (with a verified checksum match and a rollback path), then remove R2 code, dependencies and env variables. Report what was migrated before removing anything.
8. Tests on real Supabase Storage: real uploads; cross-user access denied; expired signed URL fails; non-member denied group image; invalid files rejected; deletion works; no public listing of private buckets. Extend the AU1 matrix to Storage.

---

## PHASE EM1 — Email (Brevo)

Verification and password-reset emails (confirm whether Supabase Auth or Brevo sends them; both flows must work end to end); notifications and reminders (budget alerts, goal reminders, Ajo reminders and invitations); preference settings and one-click unsubscribe for non-critical mail; idempotent sends; retry queue with failure logging; bounce/complaint handling; sender-domain authentication (SPF, DKIM, DMARC). Emails contain no raw account numbers; Ajo emails contain group information only. Never block a request on email. Test with real Brevo sends.

---

## PHASE E2E — Full End-to-End Testing (staging, fresh real users)

Register → verify email → log in → create tracking accounts → record income, expenses and cash → import real statements (multiple banks), review/edit/exclude/approve, reconcile, commit → dashboard matches records → create several custom savings goals with contributions → create a budget → **create an Ajo group, invite a second user, request-and-approve a third, record contributions and a payout schedule, publish an announcement; confirm real-time updates in separate browsers; confirm the admin cannot see any member's personal finances through UI, API or direct queries** → view live financial intelligence (verify source/status labels; block a provider and see cached/unavailable behaviour) → read education content → use Pocket Coach with real Gemini for records questions, external-information questions, app-guidance and navigation, and a troubleshooting question → upload and download files via Supabase Storage → change password and recover password → sign out and in on another device → second user can see none of the first user's private data. Record timings and friction; fix blockers; re-run the entire AU1 security matrix including Ajo and Storage.

---

## PHASE PROD — Production Readiness

Environment variables verified against `.env.example` (names only); no secrets in git history (rotate if ever exposed); no demo/mock/hardcoded data (final scan); staging mirrors production; migrations rehearsed with a rollback plan; backups with a **tested restore**; monitoring, error tracking and provider/API health alerts; accessibility check (WCAG 2.1 AA on core flows) and low-end-Android performance on slow networks; NDPA readiness (consent records, data export, account and data deletion including Storage, privacy policy and terms matching actual data flows including AI and Ajo); legal copy reviewed with Nigerian counsel ("not financial advice", AI disclosure, Ajo records disclaimer); a supported-formats matrix published honestly; support channel; beta plan with metrics (import success rate, reconciliation-to-₦0 rate, review time per import, weekly retention).

---

## OPEN QUESTIONS (surface; never guess)

1. The approved list of news domains (if it exists, where?).
2. Which real bank statements the owner can supply for IM1.
3. Which provider accounts and API keys exist (FX, inflation, news, crypto) and their plan limits; the owner's definitions for live / delayed / cached.
4. Whether the Google account can access `gemini-2.5-pro` (PC1 verifies).
5. Default retention of raw uploaded statements; whether profile and goal images should always be private.
6. Who sends auth emails (Supabase vs Brevo).
7. The AJ1 owner decisions listed above.
8. Whether existing features outside the Blueprint (debt tools, health score, challenges, commodities, previous/current rate comparisons) should be kept, hidden or removed.
9. Whether R2 currently holds real user files that must be migrated.
10. Whether any demo or fake data exists in the live database.

If any requirement conflicts with the Golden Rule, the Golden Rule wins. If a requirement is ambiguous, ask or document the assumption in the phase report. **The objective is to build a real, secure, reliable NaijaPocket that users can actually register for, use and test with live data.**

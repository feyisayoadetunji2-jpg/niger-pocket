# NaijaPocket Architecture & Technical Specification

## 1. System Overview & Product Vision
**NaijaPocket** is a Nigerian-first personal finance management, financial education, financial news, and financial intelligence platform built for individuals, salary earners, students, freelancers, traders, and small business owners.

NaijaPocket brings together three pillars:
1. **Personal Finance Management (PFM):** User-owned records tracking income, expenses, cash wallets, budgets, savings goals, loan amortization schedules, and one-off bank statement imports with human-in-the-loop review.
2. **Financial Intelligence:** Curated external economic context including real-time foreign exchange (parallel and official benchmarks), macroeconomic statistics (inflation, GDP, policy rates), live financial market news wire, equity indices, and cryptocurrency benchmarks.
3. **Financial Education:** Structured financial literacy modules, categorized educational articles, interactive debt calculators, and transparent health score metrics.

### Core Philosophy & Guardrails
- **Independent Record-Keeping Only:** NaijaPocket does not connect to bank accounts via open-banking protocols (Plaid, Yodlee, Mono, Stitch are permanently disabled). It does not hold, move, deposit, or invest user funds (payment processors like Paystack and Stripe are disabled for core finance).
- **Strict Data Distinction:** User financial records (`[Recorded Fact]`), macroeconomic statistics (`[External Economic Context]`), and educational simulations (`[Estimate]`) are never conflated.
- **Resilient Silent Degradation:** Missing or failing external API providers never crash the application or block personal finance logging.
- **Zero Secret Leakage:** All API keys and secrets reside strictly in server-side environment variables (`backend/.env`). The client application (`web/`) only communicates with the Django API backend and Supabase Auth.

---

## 2. System Architecture & Component Diagram

```
+---------------------------------------------------------------------------------------+
|                                    Client Layer                                       |
|  +----------------------------------------------+  +-------------------------------+  |
|  |     Public Web Portal (Landing / Blog / Edu) |  | Authenticated Private App     |  |
|  |  - Public Header Navigation Menu             |  |  - Left Sidebar (10 Views)    |  |
|  |  - Live Financial News Wire & Blog Reader    |  |  - Ticker & Market Dashboard  |  |
|  |  - Financial Education Showcase              |  |  - Statement Import Staging   |  |
|  +----------------------------------------------+  +-------------------------------+  |
+---------------------------------------------------------------------------------------+
                                          |
                      HTTPS / Supabase JWT Bearer Authorization
                                          v
+---------------------------------------------------------------------------------------+
|                                  Django REST API                                      |
|  +------------------------------------------+  +-----------------------------------+  |
|  |           Core API (api/)                |  |    Integrations (integrations/)   |  |
|  |  - Token Verification (Supabase Auth)    |  |  - Centralized Provider Registry  |  |
|  |  - Transactions, Budgets, Goals, Loans   |  |  - Forex, Macro, News, Crypto     |  |
|  |  - Statement Parser & Deduplication      |  |  - Circuit Breakers & TTL Cache   |  |
|  |  - Financial Health Engine (0-100)       |  |  - Stale-While-Error Cache Fallback| |
|  +------------------------------------------+  +-----------------------------------+  |
+---------------------------------------------------------------------------------------+
                      |                                          |
                      v                                          v
+---------------------------------------------+  +--------------------------------------+
|             Supabase Platform               |  |     External Financial Providers     |
|  - PostgreSQL Database (RLS per user_id)    |  |  - Forex: ExchangeRate-API, Frankf.  |
|  - Supabase Auth (JWT issuance & sessions)  |  |  - Macro: World Bank, IMF, FRED      |
|  - Cloudflare R2 (Private Presigned S3)     |  |  - News: MarketAux, Finnhub, NewsAPI |
|  - Brevo (Transactional Email Dispatch)     |  |  - Crypto: CoinGecko, Binance        |
+---------------------------------------------+  +--------------------------------------+
```

---

## 3. Technology Stack

| Layer | Technologies | Key Responsibilities |
| :--- | :--- | :--- |
| **Frontend** | Vanilla HTML5, CSS3, JavaScript (ES6+) | Single-Page Application (SPA) architecture, responsive public portal, private authenticated shell, zero client build step required. |
| **Backend API** | Python 3.12, Django 5.2, Django REST Framework (DRF) | High-precision decimal arithmetic, JWT token verification, statement parsing, financial analytics, external provider orchestration. |
| **Database & Auth**| Supabase PostgreSQL, Supabase Auth | Multi-tenant schema with Row Level Security (RLS) policies scoped strictly to `auth.uid() = user_id`. |
| **Object Storage** | Cloudflare R2 (S3-compatible) | Secure, private storage for transaction attachments and statement files accessed solely via short-lived presigned URLs. |
| **Email Service** | Brevo (Sendinblue) API | Transactional notification delivery, digest distribution, and verification emails. |
| **Financial Providers**| 16 External REST Providers | Live forex rates, macroeconomic time-series, equity quotes, cryptocurrency benchmarks, and financial news. |

---

## 4. UI/UX & Navigation Structure

### Public Visitor Flow
- **Clean Public Header:** Top navigation links (`Home`, `Features`, `Blog & News`, `Financial Education`, `About`) with instant call-to-action buttons (`Log In`, `Get Started`, and `Demo Bypass`).
- **Education Showcase:** Highlights practical lessons on emergency funds, debt snowball/avalanche, 50/30/20 budgeting, and inflation hedging.
- **Public Financial Blog & Live News Wire:**
  - 11 categorized content domains: Saving, Budgeting, Debt & Loans, Investing & Wealth, Macroeconomics & Policy, Forex & Currency, Banking & Payments, Business & MSME, Crypto & Digital Assets, Scams & Security, Financial Tools & Reviews.
  - Live filter tabs: `All`, `⚡ Live Market News`, `Featured`, `Latest`, `Trending`.
  - Live ticker wire displaying incoming external market dispatches.
  - Interactive Article Modal Reader with one-click social sharing (WhatsApp, X/Twitter, Copy Link with toast notification).

### Authenticated Workspace Flow
- **Navigation Rebalancing:** The horizontal circular tab row (`#dashTabs`) has been completely excised to maximize vertical working space.
- **Unified Left Sidebar:** Permanent, accessible left sidebar providing 10 dedicated navigation views:
  1. `overview`: Snapshot of net worth, monthly cash flow, financial health score, and live economic ticker strip.
  2. `transactions`: Income and expense ledger, cash-recording drawer, receipt attachments, and filter controls.
  3. `budgets`: Category allocation tracking with percentage thresholds and overspending warnings.
  4. `goals`: Target milestones, target dates, and progress tracking.
  5. `loans`: Debt register, loan calculator (reducing-balance vs. flat-rate), and repayment schedule generator.
  6. `reports`: Monthly analytics, income vs. expense breakdowns, and category charts.
  7. `education`: Complete financial literacy curriculum with interactive modules.
  8. `market`: Real-time market intelligence dashboard (parallel/official FX, macro indicators, crypto rates, equity indices, freshness badges).
  9. `blog`: In-app access to financial articles and market news.
  10. `coach`: Pocket Coach AI assistant with explicit distinction between personal financial records and macroeconomic context.

---

## 5. Centralized Integrations Management Layer (`backend/integrations/`)

All third-party data requests are mediated by `backend/integrations/registry.py`. No external API is ever called directly from frontend code or application views.

```
backend/integrations/
├── __init__.py
├── registry.py             # Central provider registry, cache coalescing, circuit breakers
├── views.py                # Public & authenticated intelligence API endpoints
├── urls.py                 # API routing for intelligence and admin integration controls
├── tests.py                # Comprehensive mock and integration test suite
└── management/
    └── commands/
        └── refresh_financial_data.py   # Scheduled background dataset refresh CLI
```

### Architectural Principles of the Integration Layer:
1. **Isolated Compatibility Groups:** Providers are segregated by data domain. A failing forex provider will fall back to another forex provider (e.g. `ExchangeRate-API` -> `Frankfurter`), never to an equity or crypto provider.
2. **Circuit Breaker Pattern:** Repeated upstream failures (default: 3 consecutive errors) trip a breaker that temporarily halts outgoing HTTP requests to that provider for `COOLDOWN_PERIOD` (300 seconds), preventing rate exhaustion and thread blocking.
3. **Stale-While-Error Caching:** When an upstream API is unreachable or rate-limited, the system automatically returns the last known cached record flagged with `is_stale: true`, timestamped with the original fetch time.
4. **Configurable TTL Strategy:**
   - Forex Rates: 3,600s (1 hour)
   - Macro Indicators: 86,400s (24 hours)
   - Financial News: 1,800s (30 minutes)
   - Equities / Indices: 900s (15 minutes)
   - Cryptocurrency Quotes: 900s (15 minutes)
5. **Dynamic Administrative Toggles:** Operators can enable or disable individual providers at runtime via `POST /api/admin/integrations/toggle/` without restarting the server.
6. **Background Pre-caching Command:** `python manage.py refresh_financial_data` can be scheduled via system cron or worker to keep caches hot without user-facing latency.

---

## 6. Financial Data Security, Ingestion & Deduplication

### Bank Statement Import (Phase 9B)
- **Zero Direct Bank Connection:** NaijaPocket does not ask for or store bank internet banking credentials or tokens.
- **Supported Formats:** Synthetic CSV and standard text-based PDF statements from major Nigerian deposit money banks.
- **Scanned PDF Rejection:** Scanned image-only PDFs are proactively detected and rejected with an instructive error guiding the user to export a digital statement.
- **Cryptographic Deduplication:** Every imported transaction receives a SHA-256 fingerprint derived from `(date, description, amount, user_id)`. Duplicates are flagged during import preview.
- **Staging & Approval Queue:** Statement rows are staged in memory/temporary table for user verification and category assignment before committing to the primary transaction ledger.

### Data Privacy & RLS
- All financial records (`transactions`, `budgets`, `goals`, `loans`, `statement_imports`) enforce PostgreSQL Row Level Security (RLS) guaranteeing that `auth.uid() = user_id`.
- The Django backend verifies the Supabase JWT on every private request, injecting the validated user UUID into all query filters.

---

## 7. Pocket Coach Architecture

The **Pocket Coach** (`#view-coach`) acts as a context-aware financial assistant.
- **User Consent Required:** Users must explicitly opt-in to AI advisory features; consent can be revoked at any time.
- **Context Segregation:**
  - When analyzing personal spending, records are passed as anonymized, aggregated totals (never raw banking identifiers). Responses are marked `[Recorded Fact]` or `[Personal Record]`.
  - When referencing inflation, exchange rates, or market volatility, metrics are tagged `[External Economic Context]`.
  - Projections and savings recommendations are tagged `[Estimate]` or `[Suggestion]`.
- **Zero Third-Party Training:** Raw personal finance statements are never shared with public foundational model training sets.

---

## 8. Directory Structure

```
niger-pocket/
├── backend/
│   ├── api/                    # Core PFM API (views, services, statement parser, tests)
│   ├── config/                 # Django settings, WSGI/ASGI, base URLs
│   ├── integrations/           # Centralized API registry, intelligence views, refresh command
│   ├── manage.py
│   ├── requirements.txt
│   └── .env.example
├── docs/
│   ├── ARCHITECTURE.md         # This technical specification
│   └── API_PROVIDER_AUDIT.md   # Provider audit and credentials status
├── mobile/                     # React Native / Expo client codebase
├── supabase/
│   ├── schema.sql              # Supabase PostgreSQL tables, RLS policies, indexes
│   └── seed.sql                # Default initial categories, starter education, demo data
├── web/
│   ├── index.html              # Single-page web application & public portal
│   ├── app.js                  # Modular client application logic & event handlers
│   ├── styles.css              # Custom responsive stylesheet (Design system tokens)
│   └── config.js               # Supabase public credentials configuration
├── run_app.sh                  # Application launcher script
└── README.md                   # Operational guide & setup instructions
```

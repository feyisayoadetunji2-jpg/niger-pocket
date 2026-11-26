# NaijaPocket
**Your Money. Your Control. Your Future.**

A Nigerian-first personal finance management, financial education, financial news, and market intelligence platform. Built for salary earners, freelancers, traders, and small business owners to track income, expenses, budgets, savings goals, cash transactions, and bank statements without holding or moving customer funds.

---

## Key Features

- **Personal Finance Management:** Income & expense tracking, cash wallet logs, budget alerts, savings targets, and reducing-balance/flat-rate loan calculators.
- **Statement Import & Staging (No Open-Banking):** One-off synthetic CSV and digital PDF bank statement importer with SHA-256 duplicate detection and a human-in-the-loop review queue.
- **Centralized API Integration Layer:** Resilient external financial intelligence registry managing Forex (USD/NGN, EUR/NGN, GBP/NGN), Macro indicators (Inflation, GDP, MPR), Equities, Cryptocurrencies, and Financial News.
- **Public Financial Blog & Live News Wire:** 11 distinct financial categories, filter tabs (All, Live Market News, Featured, Latest, Trending), full-text search, paginated reading, and modal reader with social sharing (WhatsApp, X/Twitter, Copy Link).
- **Public Financial Education Showcase:** Practical literacy guides on emergency funds, debt snowball vs. avalanche, 50/30/20 budgeting, and inflation hedging.
- **Streamlined Navigation:** Excised redundant top tab bars; unified left sidebar with 10 dedicated workspace routes and a responsive public visitor navigation menu.
- **Pocket Coach AI Assistant:** Contextual financial coach that strictly differentiates user records (`[Recorded Fact]`) from external economic conditions (`[External Economic Context]`).
- **Resilient Background Refresh:** Automated 10-minute frontend intelligence poll and a Django background CLI command (`python manage.py refresh_financial_data`) with circuit breakers and stale-while-error fallback.

---

## Technology Stack

- **Frontend:** Vanilla HTML5, CSS3, JavaScript (ES6+), Supabase JS Client (No build step required)
- **Backend:** Python 3.12, Django 5.2, Django REST Framework (DRF)
- **Database & Auth:** Supabase PostgreSQL with Row Level Security (RLS) & Supabase Auth (JWT)
- **Storage:** Cloudflare R2 (S3-compatible presigned uploads for receipts and statements)
- **Email:** Brevo (Sendinblue) Transactional API
- **External Providers:** ExchangeRate-API, Frankfurter, World Bank, IMF, FRED, MarketAux, Finnhub, NewsAPI, CoinGecko, Binance, FMP, Polygon

---

## Getting Started

### Prerequisites
- Python 3.12+
- Node.js 18+ (optional, for mobile Expo development)
- A free [Supabase](https://supabase.com) account

### 1. Database Setup (Supabase)
1. Create a new Supabase project.
2. In the Supabase SQL Editor, run `supabase/schema.sql` to initialize tables, RLS policies, and triggers.
3. Run `supabase/seed.sql` to populate default categories, financial literacy guides, and demo data.
4. Enable Email/Password authentication in your Supabase Auth settings.
5. Retrieve your project **API URL**, **Anon Key**, and **Service Role Key** from *Project Settings -> API*.

### 2. Backend Setup
```bash
cd backend

# Create and activate virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Configure environment
cp .env.example .env
# Edit .env with your Supabase credentials and external API keys

# Apply migrations
python manage.py migrate

# Start backend server on port 8000
python manage.py runserver 8000
```
Verify the backend is healthy:
```bash
curl http://127.0.0.1:8000/api/health/
```

### 3. Frontend Web Setup
1. Open `web/config.js` and set your Supabase credentials:
   ```javascript
   window.ENV = {
     SUPABASE_URL: "https://your-project.supabase.co",
     SUPABASE_ANON_KEY: "your-anon-key",
     API_BASE_URL: "http://127.0.0.1:8000/api",
   };
   ```
2. Start a local static HTTP server from the project root:
   ```bash
   python3 -m http.server 5500 --directory web
   ```
3. Open your browser at `http://127.0.0.1:5500`.

### 4. Quick Launch Script
Alternatively, run both services together with the provided launcher script:
```bash
chmod +x run_app.sh
./run_app.sh
```

---

## Environment Variables Configuration

Place all secrets in `backend/.env`. Never commit this file to version control.

### Required Variables
| Variable | Description |
| :--- | :--- |
| `SECRET_KEY` | Django cryptographic secret key |
| `DEBUG` | Set to `True` for development, `False` for production |
| `ALLOWED_HOSTS` | Comma-separated list of allowed hostnames (e.g. `127.0.0.1,localhost`) |
| `CORS_ALLOWED_ORIGINS` | Comma-separated list of frontend origins (e.g. `http://127.0.0.1:5500`) |
| `SUPABASE_URL` | Your Supabase project URL |
| `SUPABASE_KEY` | Your Supabase anon or service-role key |

### Optional External Provider Variables
| Variable | Category | Description | Fallback Provider |
| :--- | :--- | :--- | :--- |
| `EXCHANGERATE_API_KEY` | Forex | Live USD/NGN, EUR/NGN, GBP/NGN rates | Frankfurter (No key required) |
| `MARKETAUX_API_TOKEN` | News | Financial news articles & market wire | Finnhub / NewsAPI / Starter Wire |
| `FINNHUB_API_KEY` | News / Stocks | Live financial news and stock metrics | MarketAux / NewsAPI |
| `NEWS_API_KEY` | News | Global financial journalism feed | MarketAux / Finnhub |
| `FRED_API_KEY` | Macro | Macroeconomic indicator series | World Bank / IMF (No key required) |
| `FMP_API_KEY` | Equities | Stock quotes and company profiles | Educational Market Benchmark |
| `POLYGON_API_KEY` | Equities | US equities and market indices | Educational Market Benchmark |
| `BREVO_API_KEY` | Email | Transactional notifications and digests | Console logging |
| `R2_ACCESS_KEY_ID` | Storage | Cloudflare R2 object storage access key | Local filesystem mock |
| `R2_SECRET_ACCESS_KEY` | Storage | Cloudflare R2 secret key | Local filesystem mock |
| `R2_BUCKET_NAME` | Storage | Cloudflare R2 bucket name | `naijapocket-uploads` |

*Note: CoinGecko and Binance public endpoints do not require API keys for standard cryptocurrency price quotes.*

---

## Testing & Quality Assurance

### Run Backend Unit & Integration Tests
```bash
cd backend
source .venv/bin/activate
python manage.py test api integrations
```
This runs 39 automated tests covering:
- Supabase JWT authentication and user-scoped data isolation
- Transaction, budget, goal, and loan calculations (Decimal precision)
- Statement import deduplication (SHA-256) and scanned-PDF rejection
- Provider registry resilience, circuit breakers, and stale-while-error cache
- Public financial blog categories, crypto benchmarks, and provider toggling

### Background Financial Data Refresh
To refresh cached market data (forex, macro, news, crypto, equities) on a recurring schedule:
```bash
python manage.py refresh_financial_data
```
Or target a specific dataset:
```bash
python manage.py refresh_financial_data --dataset crypto
python manage.py refresh_financial_data --dataset forex
```
You can schedule this command as a cron job (e.g. every 15 minutes) on your server.

---

## Managing Integrations & Adding New Providers

### Inspect Provider Status
Query the runtime status and cache health of all registered providers:
```bash
curl http://127.0.0.1:8000/api/admin/integrations/status/
```

### Toggle a Provider at Runtime
Enable or disable a specific provider without restarting the backend:
```bash
curl -X POST http://127.0.0.1:8000/api/admin/integrations/toggle/ \
  -H "Content-Type: application/json" \
  -d '{"provider_name": "exchangerate-api", "enabled": false}'
```

### Adding a New Provider to `backend/integrations/registry.py`
1. Define the provider metadata in `PROVIDER_METADATA`:
   ```python
   "my-provider": {
       "name": "My Provider Name",
       "domain": "forex",  # forex, macro, news, crypto, equities
       "env_var": "MY_PROVIDER_API_KEY",
       "enabled": True,
       "priority": 2,
       "requires_key": True,
   }
   ```
2. Implement the adapter function with circuit-breaker protection:
   ```python
   def fetch_from_my_provider():
       if not is_circuit_closed("my-provider"):
           return None
       try:
           # Request data from provider
           record_provider_success("my-provider")
           return parsed_data
       except Exception as e:
           record_provider_failure("my-provider", str(e))
           return None
   ```
3. Add the adapter to the appropriate compatibility group fallback chain in `registry.py`.

---

## Security & Architecture Constraints

1. **Independent Records-Only Platform:** No integration with open-banking aggregation protocols (Plaid, Yodlee, Mono) or payment collection gateways (Paystack, Stripe) is permitted for core financial management.
2. **Zero Client Secret Exposure:** API credentials, Brevo keys, and Supabase service-role keys are kept exclusively on the server.
3. **Database Row-Level Security:** Every private table in PostgreSQL requires `auth.uid() = user_id`. The Django API verifies tokens and injects the user's UUID into all database queries.
4. **Scanned PDF Protection:** Statement parsing automatically checks for text layer presence to reject image-only PDFs that would produce false imports.

---

## License & Disclaimer
NaijaPocket is an educational and personal financial record-keeping tool. It does not provide certified investment, tax, or legal advice, nor does it conduct banking or deposit transactions.

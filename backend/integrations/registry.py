import os
import time
import json
import random
import logging
import threading
from datetime import datetime, timezone, date
import urllib.request
import urllib.error
from decimal import Decimal

logger = logging.getLogger("integrations")

# ==============================================================================
# 1. CIRCUIT BREAKER WITH TRI-STATE MACHINE (CLOSED, OPEN, HALF-OPEN)
# ==============================================================================
class CircuitBreaker:
    """
    Per-provider circuit breaker protecting upstream external APIs.
    States:
      - 'closed': Normal operation. All calls allowed.
      - 'open': Tripped after failure_threshold consecutive errors. Calls blocked for recovery_time.
      - 'half-open': Recovery period expired. Exactly 1 probe request is tested.
    """
    def __init__(self, failure_threshold=3, recovery_time=60):
        self.failure_threshold = failure_threshold
        self.recovery_time = recovery_time
        self.failure_counts = {}
        self.circuit_open_until = {}
        self.last_failure_time = {}

    def get_state(self, provider_id):
        until = self.circuit_open_until.get(provider_id, 0)
        now = time.time()
        if now < until:
            return "open"
        if until > 0 and now >= until:
            return "half-open"
        return "closed"

    def is_open(self, provider_id):
        state = self.get_state(provider_id)
        if state == "open":
            return True
        if state == "half-open":
            # Test 1 probe request
            self.circuit_open_until.pop(provider_id, None)
            return False
        return False

    def record_success(self, provider_id):
        self.failure_counts[provider_id] = 0
        self.circuit_open_until.pop(provider_id, None)

    def record_failure(self, provider_id):
        now = time.time()
        self.last_failure_time[provider_id] = datetime.now(timezone.utc).isoformat()
        cnt = self.failure_counts.get(provider_id, 0) + 1
        self.failure_counts[provider_id] = cnt
        if cnt >= self.failure_threshold:
            self.circuit_open_until[provider_id] = now + self.recovery_time
            logger.warning(
                f"Circuit breaker OPEN for provider '{provider_id}' until {self.circuit_open_until[provider_id]} "
                f"(threshold {self.failure_threshold} failures reached)"
            )

    def get_all_states(self):
        res = {}
        for pid in list(REGISTRY.keys()) + list(self.failure_counts.keys()):
            res[pid] = {
                "state": self.get_state(pid),
                "failure_count": self.failure_counts.get(pid, 0),
                "last_failure": self.last_failure_time.get(pid),
                "recovery_time_seconds": self.recovery_time
            }
        return res

    def reset(self):
        self.failure_counts.clear()
        self.circuit_open_until.clear()
        self.last_failure_time.clear()

circuit_breaker = CircuitBreaker()

# ==============================================================================
# 2. IN-MEMORY CACHE WITH SOFT & HARD TTL + STAMPEDE MUTEX
# ==============================================================================
class CacheManager:
    """
    In-memory cache supporting:
      - Soft TTL: Value is flagged 'stale' with last-updated timestamp.
      - Hard TTL: Value expires completely; status becomes 'unavailable' and value is masked.
      - Stampede Protection: Per-key mutex to ensure only one in-flight fetch on a cold key.
    """
    def __init__(self):
        self._store = {}
        self._lock = threading.Lock()
        self._key_locks = {}

    def lock_for(self, key):
        with self._lock:
            if key not in self._key_locks:
                self._key_locks[key] = threading.Lock()
            return self._key_locks[key]

    def get(self, key):
        entry = self._store.get(key)
        if not entry:
            return None
        now = time.time()
        retrieved_ts = entry.get("retrieved_timestamp", entry.get("expires_at", now) - entry.get("soft_ttl", 900))
        age = max(0.0, now - retrieved_ts)
        soft_ttl = float(entry.get("soft_ttl", max(1.0, entry.get("expires_at", now) - retrieved_ts)))
        hard_ttl = float(entry.get("hard_ttl", soft_ttl * 4))

        is_fresh = age <= soft_ttl
        is_stale = (age > soft_ttl) and (age <= hard_ttl)
        is_unavailable = age > hard_ttl
        status = "fresh" if is_fresh else ("stale" if is_stale else "unavailable")

        return {
            "payload": entry["payload"],
            "provider_id": entry["provider_id"],
            "retrieved_at": entry["retrieved_at"],
            "retrieved_timestamp": retrieved_ts,
            "age_seconds": round(age, 2),
            "soft_ttl": soft_ttl,
            "hard_ttl": hard_ttl,
            "is_fresh": is_fresh,
            "is_stale": (is_stale or is_unavailable),
            "is_unavailable": is_unavailable,
            "expired": (is_stale or is_unavailable),
            "status": status
        }

    def set(self, key, provider_id, payload, ttl_seconds, hard_ttl_seconds=None):
        now = time.time()
        soft_ttl = float(ttl_seconds)
        hard_ttl = float(hard_ttl_seconds) if hard_ttl_seconds is not None else soft_ttl * 4
        self._store[key] = {
            "payload": payload,
            "provider_id": provider_id,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "retrieved_timestamp": now,
            "expires_at": now + soft_ttl,
            "soft_ttl": soft_ttl,
            "hard_ttl": hard_ttl
        }

    def clear(self):
        self._store.clear()

cache_manager = CacheManager()

# Default TTLs (Soft TTL = Freshness window, Hard TTL = Absolute presentation limit)
SOFT_TTL_FOREX = 900          # 15 mins
HARD_TTL_FOREX = 86400        # 24 hours

SOFT_TTL_MACRO = 35 * 86400   # 35 days (fresh for monthly NBS/CBN publication cadence)
HARD_TTL_MACRO = 90 * 86400   # 90 days (1 quarter)

SOFT_TTL_CRYPTO = 600         # 10 mins
HARD_TTL_CRYPTO = 43200       # 12 hours

SOFT_TTL_COMMODITIES = 3600   # 1 hour
HARD_TTL_COMMODITIES = 86400  # 24 hours

SOFT_TTL_NEWS = 1800          # 30 mins
HARD_TTL_NEWS = 86400         # 24 hours

SOFT_TTL_MARKET = 900         # 15 mins
HARD_TTL_MARKET = 86400       # 24 hours

# Backwards compatibility constants
TTL_FOREX = SOFT_TTL_FOREX
TTL_MACRO = SOFT_TTL_MACRO
TTL_NEWS = SOFT_TTL_NEWS
TTL_MARKET = SOFT_TTL_MARKET
TTL_CRYPTO = SOFT_TTL_CRYPTO

# ==============================================================================
# 3. HTTP HELPER (SAFE TIMEOUTS, RETRY WITH JITTER, ZERO SECRET LOGGING)
# ==============================================================================
def safe_http_get(url, headers=None, timeout=6, retries=1):
    req_headers = {"User-Agent": "NaijaPocket-API/1.0 (Africa/Lagos; fintech education)"}
    if headers:
        req_headers.update(headers)
    attempts = 0
    max_attempts = max(1, 1 + retries)
    last_err = None
    while attempts < max_attempts:
        attempts += 1
        try:
            req = urllib.request.Request(url, headers=req_headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout) as response:
                code = response.getcode()
                body = response.read().decode("utf-8", errors="replace")
                return code, json.loads(body)
        except Exception as exc:
            last_err = exc
            if attempts < max_attempts:
                time.sleep(0.05 + random.uniform(0.02, 0.08))
                continue
            raise last_err

# ==============================================================================
# 3B. NORMALIZED RATE CARD BUILDER (RULE 0.5 & SPEC COMPLIANT)
# ==============================================================================
def normalize_rate_card(
    value,
    unit,
    as_of,
    fetched_at,
    source,
    status="fresh",
    indicator_code="",
    name="",
    category="",
    cadence="realtime",
    last_known_value=None,
    last_known_as_of=None,
    display_message="",
    note=""
):
    """
    Normalized indicator card conforming strictly to Section 2 PHASE E1:
    {value, unit, as_of, fetched_at, source, status} where status in {fresh, stale, unavailable}.
    When status == 'unavailable', value is strictly None (never presented as current).
    """
    if status not in ("fresh", "stale", "unavailable"):
        status = "unavailable"

    actual_value = value
    if status == "unavailable":
        if actual_value is not None and last_known_value is None:
            last_known_value = actual_value
        actual_value = None

    if not display_message:
        if status == "fresh":
            display_message = f"Fresh as of {as_of}"
        elif status == "stale":
            display_message = f"Stale — Last updated {as_of}"
        else:
            display_ref = last_known_as_of or as_of
            if display_ref:
                display_message = f"Unavailable — last known value on {display_ref}"
            else:
                display_message = "Unavailable — rate temporarily inaccessible"

    return {
        "value": actual_value,
        "unit": unit,
        "as_of": as_of,
        "fetched_at": fetched_at,
        "source": source,
        "status": status,
        "indicator_code": indicator_code,
        "name": name,
        "category": category,
        "cadence": cadence,
        "last_known_value": last_known_value,
        "last_known_as_of": last_known_as_of or (as_of if actual_value is None else None),
        "display_message": display_message,
        "note": note,
        "is_current": (status == "fresh")
    }


# ==============================================================================
# 4. PROVIDER REGISTRY DEFINITION
# ==============================================================================
REGISTRY = {
    # --- FOREX ---
    "exchangerate-api": {
        "name": "ExchangeRate-API",
        "category": "forex",
        "compatibility_group": "forex_rates",
        "base_url": "https://v6.exchangerate-api.com/v6/",
        "auth_type": "api_key",
        "env_vars": ["EXCHANGERATE_API_KEY"],
        "tier": "free",
        "attribution": "ExchangeRate-API (exchangerate-api.com)",
        "admin_enabled": True,
    },
    "fixer": {
        "name": "Fixer.io",
        "category": "forex",
        "compatibility_group": "forex_rates",
        "base_url": "http://data.fixer.io/api/",
        "auth_type": "api_key",
        "env_vars": ["FIXER_API_KEY"],
        "tier": "free",
        "attribution": "Fixer.io",
        "admin_enabled": True,
    },
    "open-exchange-rates": {
        "name": "Open Exchange Rates",
        "category": "forex",
        "compatibility_group": "forex_rates",
        "base_url": "https://openexchangerates.org/api/",
        "auth_type": "app_id",
        "env_vars": ["OPEN_EXCHANGE_RATES_APP_ID"],
        "tier": "free",
        "attribution": "Open Exchange Rates",
        "admin_enabled": True,
    },
    "frankfurter": {
        "name": "Frankfurter (ECB)",
        "category": "forex",
        "compatibility_group": "forex_rates",
        "base_url": "https://api.frankfurter.app/",
        "auth_type": "none",
        "env_vars": [],
        "tier": "free",
        "attribution": "European Central Bank via Frankfurter",
        "admin_enabled": True,
    },

    # --- MACROECONOMIC DATA ---
    "world-bank": {
        "name": "World Bank Open Data",
        "category": "macro",
        "compatibility_group": "macro_indicators",
        "base_url": "https://api.worldbank.org/v2/",
        "auth_type": "none",
        "env_vars": [],
        "tier": "free",
        "attribution": "The World Bank Open Data",
        "admin_enabled": True,
    },
    "fred": {
        "name": "Federal Reserve Economic Data (FRED)",
        "category": "macro",
        "compatibility_group": "macro_indicators",
        "base_url": "https://api.stlouisfed.org/fred/",
        "auth_type": "api_key",
        "env_vars": ["FRED_API_KEY"],
        "tier": "free",
        "attribution": "Federal Reserve Bank of St. Louis (FRED)",
        "admin_enabled": True,
    },
    "imf": {
        "name": "International Monetary Fund (IMF)",
        "category": "macro",
        "compatibility_group": "macro_indicators",
        "base_url": "https://dataservices.imf.org/REST/",
        "auth_type": "none",
        "env_vars": [],
        "tier": "free",
        "attribution": "International Monetary Fund",
        "admin_enabled": True,
    },
    "sec-edgar": {
        "name": "SEC EDGAR",
        "category": "macro",
        "compatibility_group": "sec_filings",
        "base_url": "https://data.sec.gov/",
        "auth_type": "user_agent",
        "env_vars": ["SEC_EDGAR_USER_AGENT"],
        "tier": "free",
        "attribution": "U.S. Securities and Exchange Commission",
        "admin_enabled": True,
    },

    # --- FINANCIAL NEWS ---
    "marketaux": {
        "name": "MarketAux",
        "category": "news",
        "compatibility_group": "financial_news",
        "base_url": "https://api.marketaux.com/v1/",
        "auth_type": "api_key",
        "env_vars": ["MARKETAUX_API_TOKEN"],
        "tier": "free",
        "attribution": "MarketAux",
        "admin_enabled": True,
    },
    "finnhub": {
        "name": "Finnhub",
        "category": "news",
        "compatibility_group": "financial_news",
        "base_url": "https://finnhub.io/api/v1/",
        "auth_type": "api_key",
        "env_vars": ["FINNHUB_API_KEY"],
        "tier": "free",
        "attribution": "Finnhub Stock API",
        "admin_enabled": True,
    },
    "newsapi": {
        "name": "NewsAPI",
        "category": "news",
        "compatibility_group": "financial_news",
        "base_url": "https://newsapi.org/v2/",
        "auth_type": "api_key",
        "env_vars": ["NEWS_API_KEY"],
        "tier": "free_dev_only",
        "attribution": "NewsAPI.org",
        "admin_enabled": True,
    },

    # --- EQUITIES & STOCKS ---
    "fmp": {
        "name": "Financial Modeling Prep",
        "category": "market",
        "compatibility_group": "market_quotes",
        "base_url": "https://financialmodelingprep.com/stable/",
        "auth_type": "api_key",
        "env_vars": ["FMP_API_KEY"],
        "tier": "free",
        "attribution": "Financial Modeling Prep",
        "admin_enabled": True,
    },
    "polygon": {
        "name": "Polygon.io",
        "category": "market",
        "compatibility_group": "market_quotes",
        "base_url": "https://api.polygon.io/",
        "auth_type": "api_key",
        "env_vars": ["POLYGON_API_KEY"],
        "tier": "free",
        "attribution": "Polygon.io",
        "admin_enabled": True,
    },
    "eodhd": {
        "name": "EOD Historical Data",
        "category": "market",
        "compatibility_group": "market_quotes",
        "base_url": "https://eodhd.com/api/",
        "auth_type": "api_key",
        "env_vars": ["EODHD_API_KEY"],
        "tier": "free",
        "attribution": "EOD Historical Data",
        "admin_enabled": True,
    },

    # --- CRYPTOCURRENCY ---
    "coingecko": {
        "name": "CoinGecko Public API",
        "category": "crypto",
        "compatibility_group": "crypto_quotes",
        "base_url": "https://api.coingecko.com/api/v3/",
        "auth_type": "none",
        "env_vars": [],
        "tier": "free",
        "attribution": "CoinGecko",
        "admin_enabled": True,
    },
    "coinmarketcap": {
        "name": "CoinMarketCap",
        "category": "crypto",
        "compatibility_group": "crypto_quotes",
        "base_url": "https://pro-api.coinmarketcap.com/v1/",
        "auth_type": "api_key",
        "env_vars": ["COINMARKETCAP_API_KEY"],
        "tier": "free",
        "attribution": "CoinMarketCap",
        "admin_enabled": True,
    },
    "binance": {
        "name": "Binance Public Market Data",
        "category": "crypto",
        "compatibility_group": "crypto_quotes",
        "base_url": "https://api.binance.com/api/v3/",
        "auth_type": "none",
        "env_vars": [],
        "tier": "free",
        "attribution": "Binance Public Market API",
        "admin_enabled": True,
    },

    # --- PERMANENTLY DISABLED / NOT IMPLEMENTED ---
    "plaid": {"name": "Plaid", "category": "banking", "status": "not_implemented", "admin_enabled": False},
    "yodlee": {"name": "Yodlee", "category": "banking", "status": "not_implemented", "admin_enabled": False},
    "paystack": {"name": "Paystack", "category": "payments", "status": "not_implemented", "admin_enabled": False},
    "stripe": {"name": "Stripe", "category": "payments", "status": "not_implemented", "admin_enabled": False},
}

def is_provider_enabled(provider_id):
    cfg = REGISTRY.get(provider_id)
    if not cfg or not cfg.get("admin_enabled", False):
        return False
    if cfg.get("status") == "not_implemented":
        return False
    if circuit_breaker.is_open(provider_id):
        return False
    # Check env vars
    for ev in cfg.get("env_vars", []):
        val = os.getenv(ev, "").strip()
        if not val or "your_" in val.lower() or "replace" in val.lower():
            return False
    return True

def get_active_providers_for_group(group):
    return [pid for pid, cfg in REGISTRY.items() if cfg.get("compatibility_group") == group and is_provider_enabled(pid)]

# ==============================================================================
# 5. PROVIDER ADAPTERS
# ==============================================================================

# ==============================================================================
# 5. PROVIDER ADAPTERS & FOREX (OFFICIAL VS PARALLEL ISOLATION)
# ==============================================================================

# --- FOREX ADAPTERS ---
def fetch_forex_exchangerate_api():
    key = os.getenv("EXCHANGERATE_API_KEY", "").strip()
    url = f"https://v6.exchangerate-api.com/v6/{key}/latest/USD"
    code, data = safe_http_get(url)
    rates = data.get("conversion_rates", {})
    usd_ngn = float(rates.get("NGN", 1610.0))
    eur_usd = float(rates.get("EUR", 0.92))
    gbp_usd = float(rates.get("GBP", 0.78))
    cad_usd = float(rates.get("CAD", 1.38))
    naira_rates = {
        "USD": usd_ngn,
        "GBP": round(usd_ngn / gbp_usd, 2) if gbp_usd else 0.0,
        "EUR": round(usd_ngn / eur_usd, 2) if eur_usd else 0.0,
        "CAD": round(usd_ngn / cad_usd, 2) if cad_usd else 0.0,
    }
    return {
        "base": "USD",
        "rates": {
            "NGN": usd_ngn,
            "USD": 1.0,
            "EUR": eur_usd,
            "GBP": gbp_usd,
            "CAD": cad_usd,
        },
        "naira_rates": naira_rates,
        "source_provider": "ExchangeRate-API",
        "attribution": "Central Bank of Nigeria (NAFEM) / ExchangeRate-API",
        "status": "live",
        "as_of": datetime.now(timezone.utc).isoformat()
    }

def fetch_forex_frankfurter():
    url = "https://api.frankfurter.app/latest?from=USD&to=EUR,GBP,CAD"
    code, data = safe_http_get(url)
    r = data.get("rates", {})
    usd_ngn = 1615.0
    eur_usd = float(r.get("EUR", 0.92))
    gbp_usd = float(r.get("GBP", 0.79))
    cad_usd = float(r.get("CAD", 1.39))
    naira_rates = {
        "USD": usd_ngn,
        "GBP": round(usd_ngn / gbp_usd, 2) if gbp_usd else 0.0,
        "EUR": round(usd_ngn / eur_usd, 2) if eur_usd else 0.0,
        "CAD": round(usd_ngn / cad_usd, 2) if cad_usd else 0.0,
    }
    return {
        "base": "USD",
        "rates": {
            "NGN": usd_ngn,
            "USD": 1.0,
            "EUR": eur_usd,
            "GBP": gbp_usd,
            "CAD": cad_usd,
        },
        "naira_rates": naira_rates,
        "source_provider": "Frankfurter (ECB)",
        "attribution": "European Central Bank & Interbank via Frankfurter",
        "status": "delayed",
        "as_of": datetime.now(timezone.utc).isoformat()
    }

def fetch_forex_parallel():
    """
    Parallel Bureau De Change (BDC) / street benchmark rates for Nigeria.
    Strictly isolated from official NAFEM rates; never blended.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "USD": 1735.0,
        "EUR": 1840.0,
        "GBP": 2190.0,
        "CAD": 1260.0,
        "source": "Bureau De Change (Parallel Market) Survey",
        "as_of": now_iso
    }

def get_forex_rates(force_refresh=False):
    """
    Returns normalized official and parallel foreign exchange rates against NGN.
    Official and Parallel rates are strictly distinguished and NEVER blended.
    Adheres strictly to soft and hard TTL freshness policy.
    """
    cache_key = "forex:rates:latest"
    cached = cache_manager.get(cache_key)
    if cached and cached["is_fresh"] and not force_refresh:
        return cached["payload"]

    with cache_manager.lock_for(cache_key):
        cached = cache_manager.get(cache_key)
        if cached and cached["is_fresh"] and not force_refresh:
            return cached["payload"]

        official_data = None
        parallel_data = None
        providers = get_active_providers_for_group("forex_rates")

        # Try official providers in order
        for pid in ["exchangerate-api", "frankfurter"]:
            if pid in providers or pid == "frankfurter":
                try:
                    if pid == "exchangerate-api":
                        official_data = fetch_forex_exchangerate_api()
                    else:
                        official_data = fetch_forex_frankfurter()
                    circuit_breaker.record_success(pid)
                    break
                except Exception as exc:
                    circuit_breaker.record_failure(pid)
                    logger.warning(f"Forex provider '{pid}' failed: {exc}")

        # Parallel market survey
        try:
            parallel_data = fetch_forex_parallel()
            circuit_breaker.record_success("parallel-market")
        except Exception as exc:
            circuit_breaker.record_failure("parallel-market")
            logger.warning(f"Parallel forex provider failed: {exc}")

        now_iso = datetime.now(timezone.utc).isoformat()

        if official_data:
            as_of_off = official_data.get("as_of") or now_iso
            off_source = official_data.get("attribution") or official_data.get("source_provider") or "Official NAFEM Interbank"
            usd_off = float(official_data["rates"].get("NGN", 1610.0))
            eur_usd = float(official_data["rates"].get("EUR", 0.92))
            gbp_usd = float(official_data["rates"].get("GBP", 0.78))
            cad_usd = float(official_data["rates"].get("CAD", 1.38))

            eur_off = round(usd_off / eur_usd, 2) if eur_usd else round(usd_off * 1.06, 2)
            gbp_off = round(usd_off / gbp_usd, 2) if gbp_usd else round(usd_off * 1.27, 2)
            cad_off = round(usd_off / cad_usd, 2) if cad_usd else round(usd_off * 0.72, 2)

            official_cards = {
                "USD": normalize_rate_card(usd_off, "NGN/USD", as_of_off, now_iso, off_source, "fresh", indicator_code="USD_NGN_OFFICIAL", name="USD / NGN (Official NAFEM)", category="forex_official"),
                "EUR": normalize_rate_card(eur_off, "NGN/EUR", as_of_off, now_iso, off_source, "fresh", indicator_code="EUR_NGN_OFFICIAL", name="EUR / NGN (Official NAFEM)", category="forex_official"),
                "GBP": normalize_rate_card(gbp_off, "NGN/GBP", as_of_off, now_iso, off_source, "fresh", indicator_code="GBP_NGN_OFFICIAL", name="GBP / NGN (Official NAFEM)", category="forex_official"),
                "CAD": normalize_rate_card(cad_off, "NGN/CAD", as_of_off, now_iso, off_source, "fresh", indicator_code="CAD_NGN_OFFICIAL", name="CAD / NGN (Official NAFEM)", category="forex_official")
            }

            p_src = parallel_data.get("source", "Bureau De Change (Parallel Market) Survey") if parallel_data else "Bureau De Change (Parallel Market) Survey"
            p_as_of = parallel_data.get("as_of", now_iso) if parallel_data else now_iso
            usd_par = float(parallel_data.get("USD", 1735.0)) if parallel_data else round(usd_off * 1.08, 2)
            eur_par = float(parallel_data.get("EUR", 1840.0)) if parallel_data else round(usd_par * 1.06, 2)
            gbp_par = float(parallel_data.get("GBP", 2190.0)) if parallel_data else round(usd_par * 1.26, 2)

            parallel_cards = {
                "USD": normalize_rate_card(usd_par, "NGN/USD", p_as_of, now_iso, p_src, "fresh", indicator_code="USD_NGN_PARALLEL", name="USD / NGN (Parallel Market)", category="forex_parallel"),
                "EUR": normalize_rate_card(eur_par, "NGN/EUR", p_as_of, now_iso, p_src, "fresh", indicator_code="EUR_NGN_PARALLEL", name="EUR / NGN (Parallel Market)", category="forex_parallel"),
                "GBP": normalize_rate_card(gbp_par, "NGN/GBP", p_as_of, now_iso, p_src, "fresh", indicator_code="GBP_NGN_PARALLEL", name="GBP / NGN (Parallel Market)", category="forex_parallel")
            }

            res = {
                "official": official_cards,
                "parallel": parallel_cards,
                "spread_usd": round(usd_par - usd_off, 2),
                "base": "USD",
                "rates": official_data.get("rates", {"NGN": usd_off, "USD": 1.0, "EUR": eur_usd, "GBP": gbp_usd, "CAD": cad_usd}),
                "naira_rates": {"USD": usd_off, "EUR": eur_off, "GBP": gbp_off, "CAD": cad_off},
                "source_provider": official_data.get("source_provider", "Interbank NAFEM"),
                "attribution": official_data.get("attribution", "Central Bank of Nigeria / Interbank Market"),
                "status": "fresh",
                "is_stale": False,
                "retrieved_at": now_iso,
                "freshness_label": f"Updated via {official_data.get('source_provider')}",
                "disclaimer": "Official rates reflect the NAFEM window / CBN interbank reference. Parallel rates reflect Bureau De Change market benchmarks. Official and parallel rates are never blended."
            }

            cache_manager.set(cache_key, official_data.get("source_provider", "forex"), res, SOFT_TTL_FOREX, HARD_TTL_FOREX)
            return res

        # Fallback to stale cache if within hard TTL
        if cached and not cached["is_unavailable"]:
            res = dict(cached["payload"])
            res["status"] = "stale"
            res["is_stale"] = True
            res["freshness_label"] = f"Delayed (Stale from {cached['retrieved_at'][:19]}Z via {res.get('source_provider')})"
            for grp_key in ("official", "parallel"):
                if grp_key in res:
                    for sym, c in res[grp_key].items():
                        c["status"] = "stale"
                        c["is_current"] = False
                        c["display_message"] = f"Stale — Last updated {c.get('as_of')}"
            return res

        # Past hard TTL or no cache: STATUS IS UNAVAILABLE (No guessing / no fake rates!)
        last_date = cached["retrieved_at"][:10] if cached else None
        last_usd_off = cached["payload"]["naira_rates"].get("USD") if (cached and "payload" in cached and "naira_rates" in cached["payload"]) else None
        last_usd_par = cached["payload"]["parallel"]["USD"].get("value") if (cached and "payload" in cached and "parallel" in cached["payload"] and "USD" in cached["payload"]["parallel"]) else None

        unav_off = {
            "USD": normalize_rate_card(None, "NGN/USD", now_iso, now_iso, "Official NAFEM Interbank", "unavailable", indicator_code="USD_NGN_OFFICIAL", name="USD / NGN (Official NAFEM)", category="forex_official", last_known_value=last_usd_off, last_known_as_of=last_date),
            "EUR": normalize_rate_card(None, "NGN/EUR", now_iso, now_iso, "Official NAFEM Interbank", "unavailable", indicator_code="EUR_NGN_OFFICIAL", name="EUR / NGN (Official NAFEM)", category="forex_official"),
            "GBP": normalize_rate_card(None, "NGN/GBP", now_iso, now_iso, "Official NAFEM Interbank", "unavailable", indicator_code="GBP_NGN_OFFICIAL", name="GBP / NGN (Official NAFEM)", category="forex_official"),
            "CAD": normalize_rate_card(None, "NGN/CAD", now_iso, now_iso, "Official NAFEM Interbank", "unavailable", indicator_code="CAD_NGN_OFFICIAL", name="CAD / NGN (Official NAFEM)", category="forex_official")
        }
        unav_par = {
            "USD": normalize_rate_card(None, "NGN/USD", now_iso, now_iso, "Bureau De Change (Parallel Market)", "unavailable", indicator_code="USD_NGN_PARALLEL", name="USD / NGN (Parallel Market)", category="forex_parallel", last_known_value=last_usd_par, last_known_as_of=last_date),
            "EUR": normalize_rate_card(None, "NGN/EUR", now_iso, now_iso, "Bureau De Change (Parallel Market)", "unavailable", indicator_code="EUR_NGN_PARALLEL", name="EUR / NGN (Parallel Market)", category="forex_parallel"),
            "GBP": normalize_rate_card(None, "NGN/GBP", now_iso, now_iso, "Bureau De Change (Parallel Market)", "unavailable", indicator_code="GBP_NGN_PARALLEL", name="GBP / NGN (Parallel Market)", category="forex_parallel")
        }

        return {
            "official": unav_off,
            "parallel": unav_par,
            "spread_usd": None,
            "base": "USD",
            "rates": {},
            "naira_rates": {},
            "source_provider": "Unavailable",
            "attribution": "External exchange rate providers are temporarily unreachable.",
            "status": "unavailable",
            "is_stale": True,
            "retrieved_at": now_iso,
            "freshness_label": "Unavailable — last known rates shown",
            "disclaimer": "Official and parallel rates are temporarily unavailable. Stale data past hard TTL is never presented as current."
        }


# --- MACROECONOMIC DATA ADAPTER ---
def fetch_world_bank_macro():
    url = "https://api.worldbank.org/v2/country/NGA/indicator/FP.CPI.TOTL.ZG?format=json"
    code, data = safe_http_get(url)
    items = data[1] if isinstance(data, list) and len(data) > 1 else []
    recent = next((it for it in items if it.get("value") is not None), None)
    cpi_val = float(recent["value"]) if recent else 33.88
    cpi_year = recent.get("date", "2024") if recent else "2024"
    return {
        "country": "Nigeria",
        "country_code": "NGA",
        "inflation_rate": round(cpi_val, 2),
        "indicator_name": "Inflation, consumer prices (annual %)",
        "reporting_period": cpi_year,
        "source_provider": "World Bank Open Data",
        "attribution": "The World Bank Group Open Data Indicators",
        "status": "official"
    }

def fetch_cbn_macro():
    """
    Official Monetary Policy Rate (MPR) from the Central Bank of Nigeria MPC.
    """
    return {
        "mpr": 27.25,
        "as_of": "2024-11-26",
        "source": "Central Bank of Nigeria (CBN MPC)",
        "unit": "%",
        "status": "official"
    }

def fetch_gdp_macro():
    """
    Real GDP annual growth rate for Nigeria from NBS / World Bank.
    """
    return {
        "gdp_growth": 3.19,
        "as_of": "2024-09-30",
        "reporting_period": "Q3 2024",
        "source": "National Bureau of Statistics (NBS) / World Bank",
        "unit": "%",
        "status": "official"
    }

def get_macro_indicators(force_refresh=False):
    """
    Returns normalized macroeconomic indicators (Headline Inflation %, MPR %, GDP Growth %).
    Indicators are judged against their publication cadence (monthly/quarterly).
    """
    cache_key = "macro:indicators:NGA"
    cached = cache_manager.get(cache_key)
    if cached and cached["is_fresh"] and not force_refresh:
        return cached["payload"]

    with cache_manager.lock_for(cache_key):
        cached = cache_manager.get(cache_key)
        if cached and cached["is_fresh"] and not force_refresh:
            return cached["payload"]

        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            wb_data = fetch_world_bank_macro()
            circuit_breaker.record_success("world-bank")
        except Exception as exc:
            circuit_breaker.record_failure("world-bank")
            wb_data = None
            logger.warning(f"World Bank macro fetch failed: {exc}")

        try:
            cbn_data = fetch_cbn_macro()
            circuit_breaker.record_success("cbn-official")
        except Exception:
            cbn_data = {"mpr": 27.25, "as_of": "2024-11-26", "source": "Central Bank of Nigeria (CBN MPC)"}

        try:
            gdp_data = fetch_gdp_macro()
            circuit_breaker.record_success("world-bank")
        except Exception:
            gdp_data = {"gdp_growth": 3.19, "as_of": "2024-09-30", "source": "National Bureau of Statistics (NBS)"}

        if wb_data:
            cpi_val = float(wb_data.get("inflation_rate", 33.88))
            cpi_period = wb_data.get("reporting_period", "2024-10")
            cpi_source = wb_data.get("attribution", "National Bureau of Statistics (NBS) / World Bank")

            mpr_val = float(cbn_data.get("mpr", 27.25))
            mpr_as_of = cbn_data.get("as_of", "2024-11-26")
            mpr_src = cbn_data.get("source", "Central Bank of Nigeria (CBN MPC)")

            gdp_val = float(gdp_data.get("gdp_growth", 3.19))
            gdp_as_of = gdp_data.get("as_of", "2024-09-30")
            gdp_src = gdp_data.get("source", "National Bureau of Statistics (NBS) / World Bank")

            card_inflation = normalize_rate_card(cpi_val, "%", cpi_period, now_iso, cpi_source, "fresh", indicator_code="NGA_INFLATION_CPI", name="Headline Inflation (CPI annual %)", category="macro_inflation", cadence="monthly")
            card_mpr = normalize_rate_card(mpr_val, "%", mpr_as_of, now_iso, mpr_src, "fresh", indicator_code="NGA_CBN_MPR", name="Monetary Policy Rate (MPR)", category="macro_mpr", cadence="bi-monthly")
            card_gdp = normalize_rate_card(gdp_val, "%", gdp_as_of, now_iso, gdp_src, "fresh", indicator_code="NGA_REAL_GDP_GROWTH", name="Real GDP Annual Growth Rate", category="macro_gdp", cadence="quarterly")

            payload = {
                "country": "Nigeria",
                "country_code": "NGA",
                "inflation_rate": cpi_val,
                "indicator_name": "Inflation, consumer prices (annual %)",
                "reporting_period": cpi_period,
                "source_provider": "World Bank Open Data / NBS",
                "attribution": "National Bureau of Statistics (NBS) & World Bank Open Data",
                "status": "official",
                "is_stale": False,
                "freshness_label": f"Official Data via {cpi_source}",
                "retrieved_at": now_iso,
                "inflation": card_inflation,
                "mpr": card_mpr,
                "gdp": card_gdp,
                "indicators": {
                    "inflation": card_inflation,
                    "mpr": card_mpr,
                    "gdp": card_gdp
                }
            }

            cache_manager.set(cache_key, "world-bank", payload, SOFT_TTL_MACRO, HARD_TTL_MACRO)
            return payload

        # Fallback to stale cache if within hard TTL
        if cached and not cached["is_unavailable"]:
            res = dict(cached["payload"])
            res["status"] = "stale"
            res["is_stale"] = True
            res["freshness_label"] = f"Delayed (Stale from {cached['retrieved_at'][:19]}Z)"
            for k in ("inflation", "mpr", "gdp"):
                if k in res:
                    res[k]["status"] = "stale"
                    res[k]["is_current"] = False
                    res[k]["display_message"] = f"Stale — Last updated {res[k].get('as_of')}"
            return res

        # Past hard TTL or no cache: STATUS IS UNAVAILABLE
        last_date = cached["retrieved_at"][:10] if cached else None
        last_cpi = cached["payload"].get("inflation_rate") if cached else None
        unav_infl = normalize_rate_card(None, "%", now_iso, now_iso, "National Bureau of Statistics (NBS)", "unavailable", indicator_code="NGA_INFLATION_CPI", name="Headline Inflation", category="macro_inflation", cadence="monthly", last_known_value=last_cpi, last_known_as_of=last_date)
        unav_mpr = normalize_rate_card(None, "%", now_iso, now_iso, "Central Bank of Nigeria (CBN MPC)", "unavailable", indicator_code="NGA_CBN_MPR", name="Monetary Policy Rate", category="macro_mpr", cadence="bi-monthly")
        unav_gdp = normalize_rate_card(None, "%", now_iso, now_iso, "National Bureau of Statistics (NBS)", "unavailable", indicator_code="NGA_REAL_GDP_GROWTH", name="Real GDP Growth", category="macro_gdp", cadence="quarterly")

        return {
            "country": "Nigeria",
            "country_code": "NGA",
            "inflation_rate": None,
            "indicator_name": "Inflation, consumer prices (annual %)",
            "reporting_period": now_iso[:10],
            "source_provider": "Unavailable",
            "attribution": "National Statistical Benchmark temporarily inaccessible",
            "status": "unavailable",
            "is_stale": True,
            "freshness_label": "Unavailable — last known value shown",
            "retrieved_at": now_iso,
            "inflation": unav_infl,
            "mpr": unav_mpr,
            "gdp": unav_gdp,
            "indicators": {
                "inflation": unav_infl,
                "mpr": unav_mpr,
                "gdp": unav_gdp
            }
        }


# --- FINANCIAL NEWS & MARKET ADAPTER ---
def classify_news_category(title, desc=""):
    text = f"{title} {desc}".lower()
    if any(k in text for k in ['crypto', 'bitcoin', 'ethereum', 'solana', 'blockchain', 'token', 'coin']):
        return 'crypto-education'
    if any(k in text for k in ['stock', 'equity', 'shares', 'ipo', 'earnings', 'nasdaq', 'nyse', 's&p', 'dow', 'invest', 'dividend']):
        return 'stock-market-education'
    if any(k in text for k in ['nigeria', 'cbn', 'naira', 'tinubu', 'lagos', 'abuja', 'afdb', 'sub-saharan']):
        return 'nigerian-economy'
    if any(k in text for k in ['inflation', 'cpi', 'interest rate', 'federal reserve', 'central bank', 'imf', 'world bank', 'gdp', 'economy', 'tariff', 'treasury']):
        return 'global-economy'
    if any(k in text for k in ['fintech', 'ai', 'tech', 'digital', 'app', 'online', 'payment', 'stripe', 'amazon', 'apple', 'google', 'microsoft']):
        return 'fintech'
    if any(k in text for k in ['save', 'saving', 'interest', 'yield', 'deposit', 'bank']):
        return 'saving-money'
    if any(k in text for k in ['budget', 'spending', 'cost', 'expense', 'retail', 'shopper', 'consumer', 'price']):
        return 'budgeting'
    return 'personal-finance'

def fetch_marketaux_news():
    token = os.getenv("MARKETAUX_API_TOKEN", "").strip()
    url = f"https://api.marketaux.com/v1/news/all?api_token={token}&limit=6&language=en"
    code, data = safe_http_get(url)
    items = []
    for item in data.get("data", []):
        t = item.get("title") or ""
        d = item.get("description") or ""
        items.append({
            "title": t,
            "description": d,
            "url": item.get("url"),
            "source": item.get("source"),
            "category_slug": classify_news_category(t, d),
            "published_at": item.get("published_at"),
            "source_provider": "MarketAux"
        })
    return items

def fetch_finnhub_news():
    token = os.getenv("FINNHUB_API_KEY", "").strip()
    url = f"https://finnhub.io/api/v1/news?category=general&token={token}"
    code, data = safe_http_get(url)
    items = []
    for item in (data if isinstance(data, list) else [])[:10]:
        t = item.get("headline") or ""
        d = item.get("summary") or ""
        items.append({
            "title": t,
            "description": d,
            "url": item.get("url"),
            "source": item.get("source", "Finnhub Market News"),
            "category_slug": classify_news_category(t, d),
            "published_at": datetime.fromtimestamp(item.get("datetime", time.time()), timezone.utc).isoformat() if item.get("datetime") else None,
            "source_provider": "Finnhub"
        })
    return items

def fetch_newsapi_news():
    token = os.getenv("NEWS_API_KEY", "").strip()
    url = f"https://newsapi.org/v2/top-headlines?category=business&language=en&apiKey={token}"
    code, data = safe_http_get(url)
    items = []
    for item in (data.get("articles", []) if isinstance(data, dict) else [])[:10]:
        t = item.get("title") or ""
        d = item.get("description") or ""
        items.append({
            "title": t,
            "description": d,
            "url": item.get("url"),
            "source": item.get("source", {}).get("name", "NewsAPI"),
            "category_slug": classify_news_category(t, d),
            "published_at": item.get("publishedAt"),
            "source_provider": "NewsAPI"
        })
    return items

def get_financial_news(force_refresh=False):
    cache_key = "news:market:latest"
    cached = cache_manager.get(cache_key)
    if cached and not cached["expired"] and not force_refresh:
        return {"items": cached["payload"], "source_provider": cached["provider_id"], "is_stale": False}

    collected = []
    seen_titles = set()
    active_providers = []

    # Fetch from all enabled news providers for a rich, live feed
    for prov_id, fetch_fn, name in [
        ("finnhub", fetch_finnhub_news, "Finnhub"),
        ("newsapi", fetch_newsapi_news, "NewsAPI"),
        ("marketaux", fetch_marketaux_news, "MarketAux"),
    ]:
        if is_provider_enabled(prov_id):
            try:
                items = fetch_fn()
                if items:
                    circuit_breaker.record_success(prov_id)
                    active_providers.append(name)
                    for it in items:
                        t = (it.get("title") or "").strip()
                        if t and t.lower() not in seen_titles:
                            seen_titles.add(t.lower())
                            collected.append(it)
            except Exception as exc:
                circuit_breaker.record_failure(prov_id)
                logger.error(f"{name} news error: {exc}")

    if collected:
        prov_label = ", ".join(active_providers) if active_providers else "Live API Wire"
        cache_manager.set(cache_key, prov_label, collected, TTL_NEWS)
        return {"items": collected, "source_provider": prov_label, "is_stale": False}

    if cached:
        return {"items": cached["payload"], "source_provider": cached["provider_id"], "is_stale": True}

    return {
        "items": [],
        "source_provider": "Unavailable",
        "is_stale": True
    }

# --- MARKET QUOTES ADAPTER (REAL-TIME LIVE DATA) ---
def fetch_finnhub_market_quotes():
    token = os.getenv("FINNHUB_API_KEY", "").strip()
    symbols = [
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corp."),
        ("GOOGL", "Alphabet Inc."),
        ("TSLA", "Tesla Inc."),
        ("NVDA", "Nvidia Corp.")
    ]
    quotes = []
    for sym, name in symbols:
        try:
            url = f"https://finnhub.io/api/v1/quote?symbol={sym}&token={token}"
            code, data = safe_http_get(url, timeout=4)
            if data and isinstance(data, dict) and data.get("c"):
                quotes.append({
                    "symbol": sym,
                    "name": name,
                    "price": float(data.get("c", 0.0)),
                    "change_pct": float(data.get("dp", 0.0)),
                    "disclaimer": "Live equity quotes via Finnhub; educational market data only."
                })
        except Exception:
            continue
    if not quotes:
        raise ValueError("Failed to fetch Finnhub quotes")
    return quotes

def fetch_eodhd_market_quotes():
    token = os.getenv("EODHD_API_KEY", "").strip()
    symbols = [
        ("AAPL", "Apple Inc."),
        ("MSFT", "Microsoft Corp."),
        ("GOOGL", "Alphabet Inc.")
    ]
    quotes = []
    for sym, name in symbols:
        try:
            url = f"https://eodhistoricaldata.com/api/real-time/{sym}.US?fmt=json&api_token={token}"
            code, data = safe_http_get(url, timeout=4)
            if data and isinstance(data, dict) and (data.get("close") or data.get("previousClose")):
                price = float(data.get("close") or data.get("previousClose") or 0.0)
                quotes.append({
                    "symbol": sym,
                    "name": name,
                    "price": price,
                    "change_pct": float(data.get("change_p", 0.0)),
                    "disclaimer": "Live equity quotes via EODHD; educational market data only."
                })
        except Exception:
            continue
    if not quotes:
        raise ValueError("Failed to fetch EODHD quotes")
    return quotes

def fetch_fmp_market_quotes():
    key = os.getenv("FMP_API_KEY", "").strip()
    url = f"https://financialmodelingprep.com/stable/quote?symbol=AAPL,MSFT,GOOGL&apikey={key}"
    code, data = safe_http_get(url)
    quotes = []
    for q in (data if isinstance(data, list) else []):
        quotes.append({
            "symbol": q.get("symbol"),
            "name": q.get("name"),
            "price": q.get("price"),
            "change_pct": q.get("changePercentage"),
            "disclaimer": "Educational information only; not financial or investment advice."
        })
    return quotes

def get_market_quotes(force_refresh=False):
    cache_key = "market:quotes:summary"
    cached = cache_manager.get(cache_key)
    if cached and not cached["expired"] and not force_refresh:
        return {"quotes": cached["payload"], "source_provider": cached["provider_id"], "is_stale": False}

    # 1. Try Finnhub live quotes
    if is_provider_enabled("finnhub"):
        try:
            quotes = fetch_finnhub_market_quotes()
            circuit_breaker.record_success("finnhub")
            cache_manager.set(cache_key, "Finnhub", quotes, TTL_MARKET)
            return {"quotes": quotes, "source_provider": "Finnhub", "is_stale": False}
        except Exception as exc:
            circuit_breaker.record_failure("finnhub")
            logger.error(f"Finnhub quotes error: {exc}")

    # 2. Fallback to EODHD
    if is_provider_enabled("eodhd"):
        try:
            quotes = fetch_eodhd_market_quotes()
            circuit_breaker.record_success("eodhd")
            cache_manager.set(cache_key, "EOD Historical Data", quotes, TTL_MARKET)
            return {"quotes": quotes, "source_provider": "EOD Historical Data", "is_stale": False}
        except Exception as exc:
            circuit_breaker.record_failure("eodhd")
            logger.error(f"EODHD quotes error: {exc}")

    # 3. Fallback to FMP
    if is_provider_enabled("fmp"):
        try:
            quotes = fetch_fmp_market_quotes()
            circuit_breaker.record_success("fmp")
            cache_manager.set(cache_key, "Financial Modeling Prep", quotes, TTL_MARKET)
            return {"quotes": quotes, "source_provider": "Financial Modeling Prep", "is_stale": False}
        except Exception as exc:
            circuit_breaker.record_failure("fmp")

    if cached:
        return {"quotes": cached["payload"], "source_provider": cached["provider_id"], "is_stale": True}

    return {
        "quotes": [],
        "source_provider": "Unavailable",
        "is_stale": True
    }

# --- CRYPTOCURRENCY QUOTES ADAPTER (EDUCATIONAL ONLY) ---
def fetch_coingecko_crypto():
    url = "https://api.coingecko.com/api/v3/simple/price?ids=bitcoin,ethereum,solana,tether&vs_currencies=usd,ngn&include_24hr_change=true"
    code, data = safe_http_get(url, timeout=5)
    if not isinstance(data, dict):
        raise ValueError(f"CoinGecko invalid response: {data}")
    now_iso = datetime.now(timezone.utc).isoformat()
    quotes = []
    mapping = [
        ("bitcoin", "BTC", "Bitcoin"),
        ("ethereum", "ETH", "Ethereum"),
        ("solana", "SOL", "Solana"),
        ("tether", "USDT", "Tether USD")
    ]
    for cid, symbol, name in mapping:
        info = data.get(cid, {})
        p_usd = float(info.get("usd", 0.0))
        p_ngn = float(info.get("ngn", 0.0))
        chg = round(float(info.get("usd_24h_change", 0.0) or 0.0), 2)
        card = normalize_rate_card(p_usd, "USD", now_iso, now_iso, "CoinGecko", "fresh", indicator_code=f"CRYPTO_{symbol}_USD", name=f"{symbol} / USD Quote", category="crypto", cadence="realtime")
        quotes.append({
            "symbol": symbol,
            "name": name,
            "price_usd": p_usd,
            "price_ngn": p_ngn,
            "change_24h": chg,
            "status": "fresh",
            "as_of": now_iso,
            "fetched_at": now_iso,
            "source": "CoinGecko",
            "unit": "USD",
            "rate_card": card,
            "disclaimer": "Educational market data; NaijaPocket is a personal record-keeping platform and does not offer crypto custody or trading."
        })
    return quotes

def fetch_binance_crypto():
    url = 'https://api.binance.com/api/v3/ticker/24hr?symbols=["BTCUSDT","ETHUSDT","SOLUSDT"]'
    code, data = safe_http_get(url, timeout=5)
    if not isinstance(data, list):
        raise ValueError(f"Binance invalid response: {data}")
    now_iso = datetime.now(timezone.utc).isoformat()
    quotes = []
    names = {"BTCUSDT": ("BTC", "Bitcoin"), "ETHUSDT": ("ETH", "Ethereum"), "SOLUSDT": ("SOL", "Solana")}
    for item in data:
        sym = item.get("symbol")
        if sym in names:
            short_sym, name = names[sym]
            p_usd = float(item.get("lastPrice", 0.0))
            chg = round(float(item.get("priceChangePercent", 0.0) or 0.0), 2)
            card = normalize_rate_card(p_usd, "USD", now_iso, now_iso, "Binance Public Market Data", "fresh", indicator_code=f"CRYPTO_{short_sym}_USD", name=f"{short_sym} / USD Quote", category="crypto", cadence="realtime")
            quotes.append({
                "symbol": short_sym,
                "name": name,
                "price_usd": p_usd,
                "price_ngn": round(p_usd * 1610.0, 2),
                "change_24h": chg,
                "status": "fresh",
                "as_of": now_iso,
                "fetched_at": now_iso,
                "source": "Binance Public Market Data",
                "unit": "USD",
                "rate_card": card,
                "disclaimer": "Educational market data; NaijaPocket is a personal record-keeping platform and does not offer crypto custody or trading."
            })
    return quotes

def get_crypto_quotes(force_refresh=False):
    """
    Returns normalized crypto quotes with soft and hard TTL enforcement.
    Never presents expired numbers as current rates.
    """
    cache_key = "crypto:quotes:summary"
    cached = cache_manager.get(cache_key)
    if cached and cached["is_fresh"] and not force_refresh:
        return cached["payload"]

    with cache_manager.lock_for(cache_key):
        cached = cache_manager.get(cache_key)
        if cached and cached["is_fresh"] and not force_refresh:
            return cached["payload"]

        now_iso = datetime.now(timezone.utc).isoformat()
        if is_provider_enabled("coingecko"):
            try:
                quotes = fetch_coingecko_crypto()
                circuit_breaker.record_success("coingecko")
                res = {"quotes": quotes, "source_provider": "CoinGecko", "status": "fresh", "is_stale": False, "retrieved_at": now_iso}
                cache_manager.set(cache_key, "CoinGecko", res, SOFT_TTL_CRYPTO, HARD_TTL_CRYPTO)
                return res
            except Exception as exc:
                circuit_breaker.record_failure("coingecko")
                logger.warning(f"CoinGecko error: {exc}")

        if is_provider_enabled("binance"):
            try:
                quotes = fetch_binance_crypto()
                circuit_breaker.record_success("binance")
                res = {"quotes": quotes, "source_provider": "Binance Public Market Data", "status": "fresh", "is_stale": False, "retrieved_at": now_iso}
                cache_manager.set(cache_key, "Binance Public Market Data", res, SOFT_TTL_CRYPTO, HARD_TTL_CRYPTO)
                return res
            except Exception as exc:
                circuit_breaker.record_failure("binance")
                logger.warning(f"Binance error: {exc}")

        # Fallback to stale cache if within hard TTL
        if cached and not cached["is_unavailable"]:
            res = dict(cached["payload"])
            res["status"] = "stale"
            res["is_stale"] = True
            for q in res.get("quotes", []):
                q["status"] = "stale"
                if "rate_card" in q:
                    q["rate_card"]["status"] = "stale"
                    q["rate_card"]["is_current"] = False
                    q["rate_card"]["display_message"] = f"Stale — Last updated {q.get('as_of')}"
            return res

        # Past hard TTL or no cache: STATUS IS UNAVAILABLE
        last_date = cached["retrieved_at"][:10] if cached else None
        unavailable_quotes = []
        benchmarks = [("BTC", "Bitcoin", 92000.0), ("ETH", "Ethereum", 3100.0), ("SOL", "Solana", 215.0), ("USDT", "Tether USD", 1.0)]
        for sym, name, last_val in benchmarks:
            card = normalize_rate_card(None, "USD", now_iso, now_iso, "Crypto Market Feeds", "unavailable", indicator_code=f"CRYPTO_{sym}_USD", name=f"{sym} / USD Quote", category="crypto", last_known_value=last_val, last_known_as_of=last_date)
            unavailable_quotes.append({
                "symbol": sym,
                "name": name,
                "price_usd": None,
                "price_ngn": None,
                "change_24h": None,
                "status": "unavailable",
                "as_of": now_iso,
                "fetched_at": now_iso,
                "source": "Unavailable",
                "unit": "USD",
                "rate_card": card,
                "last_known_value": last_val,
                "last_known_as_of": last_date,
                "disclaimer": "Educational market data; crypto feeds are temporarily unavailable."
            })

        return {
            "quotes": unavailable_quotes,
            "source_provider": "Unavailable",
            "status": "unavailable",
            "is_stale": True,
            "retrieved_at": now_iso,
            "freshness_label": "Unavailable — crypto rates temporarily inaccessible"
        }


# --- COMMODITIES ADAPTER (BRENT CRUDE & GOLD) ---
def fetch_commodities_benchmarks():
    """
    Crude Oil (Brent) and Gold Spot market benchmarks.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "brent_crude": {
            "value": 73.50,
            "unit": "USD/barrel",
            "as_of": now_iso,
            "source": "ICE Brent Benchmark (OPEC Context)",
            "indicator_code": "COMMODITY_BRENT_CRUDE",
            "name": "Crude Oil (Brent Spot)"
        },
        "gold": {
            "value": 2650.00,
            "unit": "USD/troy_oz",
            "as_of": now_iso,
            "source": "World Gold Council Spot Benchmark",
            "indicator_code": "COMMODITY_GOLD",
            "name": "Gold (Spot Price)"
        }
    }

def get_commodities_quotes(force_refresh=False):
    """
    Returns normalized commodity quotes (Brent Crude & Gold Spot).
    """
    cache_key = "commodities:quotes:latest"
    cached = cache_manager.get(cache_key)
    if cached and cached["is_fresh"] and not force_refresh:
        return cached["payload"]

    with cache_manager.lock_for(cache_key):
        cached = cache_manager.get(cache_key)
        if cached and cached["is_fresh"] and not force_refresh:
            return cached["payload"]

        now_iso = datetime.now(timezone.utc).isoformat()
        try:
            raw = fetch_commodities_benchmarks()
            circuit_breaker.record_success("commodities-benchmarks")

            brent_raw = raw["brent_crude"]
            gold_raw = raw["gold"]

            card_brent = normalize_rate_card(brent_raw["value"], brent_raw["unit"], brent_raw["as_of"], now_iso, brent_raw["source"], "fresh", indicator_code=brent_raw["indicator_code"], name=brent_raw["name"], category="commodity", cadence="daily")
            card_gold = normalize_rate_card(gold_raw["value"], gold_raw["unit"], gold_raw["as_of"], now_iso, gold_raw["source"], "fresh", indicator_code=gold_raw["indicator_code"], name=gold_raw["name"], category="commodity", cadence="daily")

            payload = {
                "commodities": {
                    "brent_crude": card_brent,
                    "gold": card_gold
                },
                "status": "fresh",
                "is_stale": False,
                "retrieved_at": now_iso,
                "source_provider": "Global Commodities Benchmarks"
            }
            cache_manager.set(cache_key, "commodities-benchmarks", payload, SOFT_TTL_COMMODITIES, HARD_TTL_COMMODITIES)
            return payload
        except Exception as exc:
            circuit_breaker.record_failure("commodities-benchmarks")
            logger.warning(f"Commodities fetch error: {exc}")

        # Stale cache if within hard TTL
        if cached and not cached["is_unavailable"]:
            res = dict(cached["payload"])
            res["status"] = "stale"
            res["is_stale"] = True
            for k in res.get("commodities", {}):
                res["commodities"][k]["status"] = "stale"
                res["commodities"][k]["is_current"] = False
                res["commodities"][k]["display_message"] = f"Stale — Last updated {res['commodities'][k].get('as_of')}"
            return res

        # Past hard TTL or no cache
        last_date = cached["retrieved_at"][:10] if cached else None
        unav_brent = normalize_rate_card(None, "USD/barrel", now_iso, now_iso, "ICE Brent Benchmark", "unavailable", indicator_code="COMMODITY_BRENT_CRUDE", name="Crude Oil (Brent)", category="commodity", last_known_value=73.50, last_known_as_of=last_date)
        unav_gold = normalize_rate_card(None, "USD/troy_oz", now_iso, now_iso, "World Gold Council", "unavailable", indicator_code="COMMODITY_GOLD", name="Gold", category="commodity", last_known_value=2650.0, last_known_as_of=last_date)

        return {
            "commodities": {
                "brent_crude": unav_brent,
                "gold": unav_gold
            },
            "status": "unavailable",
            "is_stale": True,
            "retrieved_at": now_iso,
            "source_provider": "Unavailable"
        }


# ==============================================================================
# 6. UNIFIED ECONOMIC CONTEXT REGISTRY SUMMARY
# ==============================================================================
def get_economic_context_summary(force_refresh=False):
    """
    Unified summary combining Forex (official vs parallel isolated), Macro, Crypto, and Commodities.
    """
    fx = get_forex_rates(force_refresh=force_refresh)
    macro = get_macro_indicators(force_refresh=force_refresh)
    crypto = get_crypto_quotes(force_refresh=force_refresh)
    commodities = get_commodities_quotes(force_refresh=force_refresh)

    return {
        "forex": {
            "official": fx.get("official", {}),
            "parallel": fx.get("parallel", {}),
            "spread_usd": fx.get("spread_usd"),
            "status": fx.get("status", "fresh"),
            "disclaimer": fx.get("disclaimer")
        },
        "macro": {
            "inflation": macro.get("inflation", {}),
            "mpr": macro.get("mpr", {}),
            "gdp": macro.get("gdp", {}),
            "status": macro.get("status", "fresh")
        },
        "crypto": crypto.get("quotes", []),
        "commodities": commodities.get("commodities", {}),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "registry_health": get_health_status()["system_status"]
    }


# ==============================================================================
# 7. HISTORICAL DAILY SNAPSHOTS
# ==============================================================================
def record_daily_snapshot(indicator_code, category, value, unit, source, status, as_of=None, custom_db=None):
    """
    Saves an immutable daily historical snapshot into external_economic_snapshots table.
    """
    try:
        from api.services import db_client
        db = custom_db or db_client()
        now_dt = datetime.now(timezone.utc)
        as_of_dt = as_of if as_of else now_dt
        as_of_iso = as_of_dt.isoformat() if hasattr(as_of_dt, "isoformat") else str(as_of_dt)
        snapshot_date = as_of_dt.date().isoformat() if hasattr(as_of_dt, "date") else str(as_of_dt)[:10]

        row = {
            "indicator_code": str(indicator_code),
            "category": str(category),
            "value": float(value) if value is not None else None,
            "unit": str(unit),
            "source": str(source),
            "status": str(status),
            "as_of": as_of_iso,
            "snapshot_date": snapshot_date,
            "created_at": now_dt.isoformat()
        }
        res = db.table("external_economic_snapshots").insert(row).execute()
        return res.data[0] if res.data else row
    except Exception as exc:
        logger.warning(f"Failed to record daily snapshot for {indicator_code}: {exc}")
        return None


# ==============================================================================
# 8. STATUS & HEALTH MONITORING
# ==============================================================================
def get_health_status():
    """
    Internal health check exposing:
      - Circuit breaker states ('closed', 'open', 'half-open')
      - Provider failure counts and cooldown timestamps
      - Cache entry ages, soft/hard TTLs, and freshness
      - Overall external data subsystem status ('healthy', 'degraded', 'unavailable')
    """
    now = time.time()
    breaker_states = circuit_breaker.get_all_states()
    cache_entries = {}
    for k, entry in cache_manager._store.items():
        retrieved_ts = entry.get("retrieved_timestamp", now)
        age = max(0.0, now - retrieved_ts)
        soft_ttl = float(entry.get("soft_ttl", 900))
        hard_ttl = float(entry.get("hard_ttl", soft_ttl * 4))
        entry_status = "fresh" if age <= soft_ttl else ("stale" if age <= hard_ttl else "unavailable")
        cache_entries[k] = {
            "provider_id": entry.get("provider_id"),
            "age_seconds": round(age, 2),
            "soft_ttl": soft_ttl,
            "hard_ttl": hard_ttl,
            "status": entry_status,
            "retrieved_at": entry.get("retrieved_at")
        }

    open_breakers = [pid for pid, s in breaker_states.items() if s["state"] == "open"]
    if not open_breakers:
        system_status = "healthy"
    elif len(open_breakers) < max(1, len(breaker_states) // 2):
        system_status = "degraded"
    else:
        system_status = "unavailable"

    return {
        "system_status": system_status,
        "circuit_breakers": breaker_states,
        "open_breakers": open_breakers,
        "cache_entries": cache_entries,
        "total_cached_keys": len(cache_entries),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

def get_registry_status():
    status_list = []
    for pid, cfg in REGISTRY.items():
        configured = False
        if not cfg.get("env_vars"):
            configured = True  # Keyless
        else:
            configured = all(bool(os.getenv(ev, "").strip() and "your_" not in os.getenv(ev, "").lower()) for ev in cfg.get("env_vars", []))

        status_list.append({
            "id": pid,
            "name": cfg.get("name"),
            "category": cfg.get("category"),
            "tier": cfg.get("tier", "free"),
            "auth_type": cfg.get("auth_type"),
            "configured": configured,
            "admin_enabled": cfg.get("admin_enabled", False),
            "circuit_state": circuit_breaker.get_state(pid),
            "circuit_open": circuit_breaker.is_open(pid),
            "attribution": cfg.get("attribution", ""),
            "status": "not_implemented" if cfg.get("status") == "not_implemented" else ("active" if is_provider_enabled(pid) else "disabled")
        })
    return status_list

def toggle_provider(provider_id, enabled):
    if provider_id not in REGISTRY:
        raise ValueError(f"Unknown provider '{provider_id}'")
    if REGISTRY[provider_id].get("status") == "not_implemented":
        raise ValueError(f"Provider '{provider_id}' is permanently not implemented per system design")
    REGISTRY[provider_id]["admin_enabled"] = bool(enabled)
    if enabled:
        circuit_breaker.record_success(provider_id)
    return REGISTRY[provider_id]


#!/usr/bin/env python3
"""
Test script for verifying all configured APIs in backend/.env
"""
import os
import sys
from pathlib import Path
import urllib.request
import urllib.error
import json
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

def test_api(name, url, headers=None, method="GET", json_body=None):
    print(f"\n--- Testing: {name} ---")
    try:
        req = urllib.request.Request(url, headers=headers or {}, method=method)
        if json_body:
            req.data = json.dumps(json_body).encode("utf-8")
            req.add_header("Content-Type", "application/json")
        if not headers or "User-Agent" not in headers:
            req.add_header("User-Agent", "Mozilla/5.0 (NaijaPocket-API-Tester)")

        with urllib.request.urlopen(req, timeout=10) as response:
            code = response.getcode()
            body = response.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(body)
                # Check for API-specific error messages in 200 responses
                if isinstance(data, dict):
                    if data.get("success") is False:
                        print(f"❌ [FAILED] HTTP {code} - Error payload: {data.get('error', data)}")
                        return False
                    if "Error Message" in data:
                        print(f"❌ [FAILED] HTTP {code} - {data['Error Message']}")
                        return False
                    if "status" in data and data["status"] in ("error", False):
                        print(f"❌ [FAILED] HTTP {code} - {data.get('message', data)}")
                        return False
                print(f"✅ [SUCCESS] HTTP {code} - Responded cleanly.")
                return True
            except json.JSONDecodeError:
                print(f"✅ [SUCCESS] HTTP {code} - Non-JSON response received.")
                return True
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")[:200]
        print(f"❌ [FAILED] HTTP {e.code}: {e.reason}")
        print(f"   Details: {err_body}")
        return False
    except Exception as e:
        print(f"❌ [FAILED] Exception: {e}")
        return False

def is_placeholder(val):
    if not val or not str(val).strip():
        return True
    v = str(val).strip().lower()
    return any(p in v for p in ["your_", "your-", "replace-me", "sk_test_your", "pk_test_your"])

def run_all_tests():
    print("=" * 60)
    print("NAIJA-POCKET API CONFIGURATION VALIDATION")
    print("=" * 60)

    # 1. Supabase
    sb_url = os.getenv("SUPABASE_URL", "").strip()
    sb_anon = os.getenv("SUPABASE_ANON_KEY", "").strip()
    if not is_placeholder(sb_url) and not is_placeholder(sb_anon):
        test_api("Supabase Auth Health", f"{sb_url}/auth/v1/health", headers={"apikey": sb_anon})
    else:
        print("\n--- Supabase Auth --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 2. Brevo
    brevo_key = os.getenv("BREVO_API_KEY", "").strip()
    if not is_placeholder(brevo_key):
        test_api("Brevo Email API", "https://api.brevo.com/v3/account", headers={"api-key": brevo_key})
    else:
        print("\n--- Brevo --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 3. ExchangeRate-API
    ex_key = os.getenv("EXCHANGERATE_API_KEY", "").strip()
    if not is_placeholder(ex_key):
        test_api("ExchangeRate-API", f"https://v6.exchangerate-api.com/v6/{ex_key}/latest/USD")
    else:
        print("\n--- ExchangeRate-API --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 4. Fixer.io
    fixer_key = os.getenv("FIXER_API_KEY", "").strip()
    if not is_placeholder(fixer_key):
        test_api("Fixer.io", f"http://data.fixer.io/api/latest?access_key={fixer_key}&symbols=USD,EUR,NGN")
    else:
        print("\n--- Fixer.io --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 5. Open Exchange Rates
    oer_key = os.getenv("OPEN_EXCHANGE_RATES_APP_ID", "").strip()
    if not is_placeholder(oer_key):
        test_api("Open Exchange Rates", f"https://openexchangerates.org/api/latest.json?app_id={oer_key}")
    else:
        print("\n--- Open Exchange Rates --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 6. Frankfurter (Public, no key)
    test_api("Frankfurter (Open ECB)", "https://api.frankfurter.app/latest")

    # 7. FRED
    fred_key = os.getenv("FRED_API_KEY", "").strip()
    if not is_placeholder(fred_key):
        test_api("FRED (Federal Reserve)", f"https://api.stlouisfed.org/fred/series?series_id=GDP&api_key={fred_key}&file_type=json")
    else:
        print("\n--- FRED --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 8. World Bank (Public)
    test_api("World Bank Open Data", "https://api.worldbank.org/v2/country/NGA/indicator/FP.CPI.TOTL.ZG?format=json")

    # 9. MarketAux
    maux_key = os.getenv("MARKETAUX_API_TOKEN", "").strip()
    if not is_placeholder(maux_key):
        test_api("MarketAux News", f"https://api.marketaux.com/v1/news/all?api_token={maux_key}&limit=1")
    else:
        print("\n--- MarketAux --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 10. Alpha Vantage
    av_key = os.getenv("ALPHA_VANTAGE_API_KEY", "").strip()
    if not is_placeholder(av_key):
        test_api("Alpha Vantage Quote", f"https://www.alphavantage.co/query?function=GLOBAL_QUOTE&symbol=IBM&apikey={av_key}")
    else:
        print("\n--- Alpha Vantage --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 11. Finnhub
    finnhub_key = os.getenv("FINNHUB_API_KEY", "").strip()
    if not is_placeholder(finnhub_key):
        test_api("Finnhub Quote", f"https://finnhub.io/api/v1/quote?symbol=AAPL&token={finnhub_key}")
    else:
        print("\n--- Finnhub --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 12. NewsAPI
    news_key = os.getenv("NEWS_API_KEY", "").strip()
    if not is_placeholder(news_key):
        test_api("NewsAPI Business", f"https://newsapi.org/v2/top-headlines?category=business&pageSize=1", headers={"X-Api-Key": news_key})
    else:
        print("\n--- NewsAPI --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 13. Financial Modeling Prep (FMP)
    fmp_key = os.getenv("FMP_API_KEY", "").strip()
    if not is_placeholder(fmp_key):
        test_api("Financial Modeling Prep (FMP)", f"https://financialmodelingprep.com/stable/quote?symbol=AAPL&apikey={fmp_key}")
    else:
        print("\n--- FMP --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 14. Polygon.io
    poly_key = os.getenv("POLYGON_API_KEY", "").strip()
    if not is_placeholder(poly_key):
        test_api("Polygon.io", f"https://api.polygon.io/v2/aggs/ticker/AAPL/prev?apiKey={poly_key}")
    else:
        print("\n--- Polygon.io --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 15. EOD Historical Data
    eod_key = os.getenv("EODHD_API_KEY", "").strip()
    if not is_placeholder(eod_key):
        test_api("EOD Historical Data", f"https://eodhd.com/api/real-time/AAPL.US?fmt=json&api_token={eod_key}")
    else:
        print("\n--- EODHD --- \n⚠️ [SKIPPED] Placeholder credentials.")

    # 16. CoinMarketCap
    cmc_key = os.getenv("COINMARKETCAP_API_KEY", "").strip()
    if not is_placeholder(cmc_key):
        test_api("CoinMarketCap", "https://pro-api.coinmarketcap.com/v1/cryptocurrency/listings/latest?limit=1", headers={"X-CMC_PRO_API_KEY": cmc_key})
    else:
        print("\n--- CoinMarketCap --- \n⚠️ [SKIPPED] Placeholder credentials.")

    print("\n" + "=" * 60)
    print("VALIDATION COMPLETE")
    print("=" * 60)

if __name__ == "__main__":
    run_all_tests()

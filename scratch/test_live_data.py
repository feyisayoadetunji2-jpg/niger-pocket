import os
import sys

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
sys.path.insert(0, os.path.abspath('backend'))

import django
django.setup()

from integrations.registry import (
    get_financial_news,
    get_forex_rates,
    get_macro_indicators,
    get_crypto_quotes,
    get_market_quotes
)

print('=== FINANCIAL NEWS ===')
try:
    news = get_financial_news(force_refresh=True)
    print(f"Source: {news.get('source_provider')} | Stale: {news.get('is_stale')} | Count: {len(news.get('items', []))}")
    for it in news.get('items', [])[:3]:
        print(f" - Title: {it.get('title')}")
        print(f"   Source: {it.get('source')} | URL: {it.get('url')}")
except Exception as e:
    print(f"Error fetching news: {e}")

print('\n=== FOREX RATES ===')
try:
    fx = get_forex_rates(force_refresh=True)
    print(f"Source: {fx.get('source_provider')} | Stale: {fx.get('is_stale')}")
    print(f"Rates: {fx.get('rates')}")
except Exception as e:
    print(f"Error fetching forex: {e}")

print('\n=== CRYPTO QUOTES ===')
try:
    crypto = get_crypto_quotes(force_refresh=True)
    print(f"Source: {crypto.get('source_provider')} | Stale: {crypto.get('is_stale')}")
    for q in crypto.get('quotes', [])[:4]:
        print(f" - {q.get('symbol')}: ${q.get('price_usd')} (~₦{q.get('price_ngn')}) [{q.get('change_24h')}%]")
except Exception as e:
    print(f"Error fetching crypto: {e}")

print('\n=== MACRO INDICATORS ===')
try:
    macro = get_macro_indicators(force_refresh=True)
    print(f"Source: {macro.get('source_provider')} | Inflation: {macro.get('inflation_rate')}% ({macro.get('reporting_period')})")
except Exception as e:
    print(f"Error fetching macro: {e}")

print('\n=== MARKET QUOTES ===')
try:
    market = get_market_quotes(force_refresh=True)
    print(f"Source: {market.get('source_provider')} | Stale: {market.get('is_stale')}")
    for q in market.get('quotes', [])[:3]:
        print(f" - {q.get('symbol')}: ${q.get('price')}")
except Exception as e:
    print(f"Error fetching market: {e}")

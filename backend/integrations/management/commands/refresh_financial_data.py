import sys
import logging
from django.core.management.base import BaseCommand
from integrations.registry import (
    get_forex_rates,
    get_macro_indicators,
    get_financial_news,
    get_market_quotes,
    get_crypto_quotes,
    get_registry_status
)
from api.services import db_client

logger = logging.getLogger("integrations")

class Command(BaseCommand):
    help = "Periodically refreshes live/cached financial data (forex, macro, news, crypto, equities) from enabled providers."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dataset",
            type=str,
            default="all",
            help="Specific dataset to refresh: all, forex, macro, news, crypto, market",
        )

    def handle(self, *args, **options):
        dataset = options.get("dataset", "all").lower()
        self.stdout.write(self.style.NOTICE(f"Starting financial data refresh for dataset: {dataset}"))

        results = {}

        if dataset in ("all", "forex"):
            try:
                res = get_forex_rates(force_refresh=True)
                results["forex"] = {"status": "ok", "provider": res.get("source_provider"), "stale": res.get("is_stale")}
                self.stdout.write(self.style.SUCCESS(f"✓ Forex refreshed via {res.get('source_provider')} (Stale: {res.get('is_stale')})"))
            except Exception as e:
                results["forex"] = {"status": "error", "error": str(e)}
                self.stdout.write(self.style.ERROR(f"✗ Forex refresh failed: {e}"))

        if dataset in ("all", "macro"):
            try:
                res = get_macro_indicators(force_refresh=True)
                results["macro"] = {"status": "ok", "provider": res.get("source_provider"), "stale": res.get("is_stale")}
                self.stdout.write(self.style.SUCCESS(f"✓ Macro refreshed via {res.get('source_provider')} (Inflation: {res.get('inflation_rate')}%)"))
            except Exception as e:
                results["macro"] = {"status": "error", "error": str(e)}
                self.stdout.write(self.style.ERROR(f"✗ Macro refresh failed: {e}"))

        if dataset in ("all", "news"):
            try:
                res = get_financial_news(force_refresh=True)
                results["news"] = {"status": "ok", "provider": res.get("source_provider"), "count": len(res.get("items", []))}
                self.stdout.write(self.style.SUCCESS(f"✓ News refreshed via {res.get('source_provider')} ({len(res.get('items', []))} items)"))
            except Exception as e:
                results["news"] = {"status": "error", "error": str(e)}
                self.stdout.write(self.style.ERROR(f"✗ News refresh failed: {e}"))

        if dataset in ("all", "crypto"):
            try:
                res = get_crypto_quotes(force_refresh=True)
                results["crypto"] = {"status": "ok", "provider": res.get("source_provider"), "count": len(res.get("quotes", []))}
                self.stdout.write(self.style.SUCCESS(f"✓ Crypto refreshed via {res.get('source_provider')} ({len(res.get('quotes', []))} quotes)"))
            except Exception as e:
                results["crypto"] = {"status": "error", "error": str(e)}
                self.stdout.write(self.style.ERROR(f"✗ Crypto refresh failed: {e}"))

        if dataset in ("all", "market"):
            try:
                res = get_market_quotes(force_refresh=True)
                results["market"] = {"status": "ok", "provider": res.get("source_provider"), "count": len(res.get("quotes", []))}
                self.stdout.write(self.style.SUCCESS(f"✓ Equities refreshed via {res.get('source_provider')}"))
            except Exception as e:
                results["market"] = {"status": "error", "error": str(e)}
                self.stdout.write(self.style.ERROR(f"✗ Equities refresh failed: {e}"))

        self.stdout.write(self.style.SUCCESS("All requested financial data refreshes completed."))

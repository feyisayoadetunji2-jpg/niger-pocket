import os
import re
import time
import html
import hashlib
import logging
from datetime import datetime, timezone, timedelta
from api.services import db_client
from .registry import (
    cache_manager,
    circuit_breaker,
    is_provider_enabled,
    fetch_finnhub_news,
    fetch_newsapi_news,
    fetch_marketaux_news
)

logger = logging.getLogger("integrations.news")

# ==============================================================================
# 1. CANONICAL 11 FINANCIAL DOMAINS (SINGLE SOURCE OF TRUTH)
# ==============================================================================
CANONICAL_NEWS_DOMAINS = [
    {
        "slug": "forex-currency",
        "name": "Forex & Currency",
        "description": "Naira exchange rates, NAFEM window, parallel market dynamics, and global FX pairs.",
        "keywords": ["forex", "naira", "dollar", "fx", "currency", "exchange rate", "devaluation", "nafem", "bdc", "abokifx"]
    },
    {
        "slug": "macroeconomics",
        "name": "Macroeconomics & Economy",
        "description": "National economic trends, inflation (CPI), GDP, national debt, and government fiscal policy.",
        "keywords": ["economy", "inflation", "cpi", "gdp", "debt", "budget", "fiscal", "tax", "tinubu", "revenue", "imf", "world bank", "macro"]
    },
    {
        "slug": "debt-loans",
        "name": "Debt & Loans",
        "description": "Credit facilities, interest rates, loan app regulations, reducing balance, and borrowing traps.",
        "keywords": ["loan", "debt", "interest rate", "borrow", "credit", "lending", "fccpc", "default", "repayment", "loan app"]
    },
    {
        "slug": "msme-business",
        "name": "MSME & Business Finance",
        "description": "Small business growth, cash flow management, commercial banking, trade, and inventory hedging.",
        "keywords": ["msme", "business", "sme", "enterprise", "trader", "commerce", "inventory", "profit", "merchant", "wholesale"]
    },
    {
        "slug": "crypto-education",
        "name": "Cryptocurrency & Digital Assets",
        "description": "Objective education on digital tokens, blockchain technology, volatility, and custody risks.",
        "keywords": ["crypto", "bitcoin", "ethereum", "solana", "blockchain", "token", "stablecoin", "usdt", "sec nigeria", "binance"]
    },
    {
        "slug": "saving-money",
        "name": "Saving & Ajo/Esusu",
        "description": "High-yield vaults, rotational group thrift (Ajo/Esusu), emergency buffers, and liquidity.",
        "keywords": ["save", "savings", "ajo", "esusu", "thrift", "adashe", "vault", "interest", "deposit", "emergency fund"]
    },
    {
        "slug": "budgeting",
        "name": "Budgeting & Cost of Living",
        "description": "Everyday expense tracking, fuel & generator costs, market food prices, and inflation-adapted budgets.",
        "keywords": ["budget", "spending", "expense", "food", "fuel", "generator", "transport", "cost of living", "retail", "price surge"]
    },
    {
        "slug": "investment-education",
        "name": "Investment Education",
        "description": "Fundamental money principles, risk management, asset allocation, and scam avoidance.",
        "keywords": ["invest", "investment", "wealth", "portfolio", "assets", "passive income", "ponzi", "scam", "treasury bill"]
    },
    {
        "slug": "stock-market-education",
        "name": "Equities & Nigerian Exchange (NGX)",
        "description": "Stock market investing, NGX performance, dividends, earnings reports, and capital growth.",
        "keywords": ["stock", "shares", "ngx", "equity", "dividend", "earnings", "ipo", "market cap", "nasdaq", "nyse", "all-share index"]
    },
    {
        "slug": "fintech",
        "name": "Financial Technology",
        "description": "Digital banking, mobile money, POS agents, instant payment rails, and fintech regulation.",
        "keywords": ["fintech", "payment", "digital bank", "pos", "opay", "palmpay", "moniepoint", "switch", "nibss", "interswitch"]
    },
    {
        "slug": "personal-finance",
        "name": "Personal Finance & Daily Habits",
        "description": "Everyday money habits, financial literacy, mindset, and family financial planning.",
        "keywords": ["finance", "money", "salary", "income", "habits", "discipline", "literacy", "lifestyle", "allowance", "cash flow"]
    }
]

DOMAIN_LOOKUP = {d["slug"]: d for d in CANONICAL_NEWS_DOMAINS}

# Backward compatibility category aliases
CATEGORY_ALIASES = {
    "nigerian-economy": "macroeconomics",
    "global-economy": "macroeconomics",
    "money-management-tips": "personal-finance",
    "financial-education": "investment-education",
}

# ==============================================================================
# 2. CONFIGURATION, TTL, & LIVE WINDOW
# ==============================================================================
LIVE_WINDOW_HOURS = 24
FEED_CACHE_TTL_SECONDS = 1800  # 30 mins
MAX_EXCERPT_LENGTH = 280

# Spam / Scam Blocklist triggers
SCAM_TRIGGERS = [
    "guaranteed return",
    "100% profit",
    "double your money",
    "ponzi",
    "send btc to",
    "whatsapp group for signals",
    "investment scheme",
    "crypto giveaway",
    "get rich quick",
    "risk-free high yield",
    "forex signal pump",
    "deposit to earn daily",
    "binary options"
]

BLOCKED_DOMAINS = [
    "scamfinance.com",
    "cryptopumpalerts.net",
    "getrichquicknigeria.org"
]

# ==============================================================================
# 3. UTILITIES: DEDUPLICATION HASH, CLASSIFICATION, SANITIZATION
# ==============================================================================
def compute_dedupe_hash(title, url=""):
    """
    Computes a deterministic SHA-256 deduplication hash based on the normalized headline
    and URL host/path. Ensures stories reported across multiple wires are unified.
    """
    clean_title = re.sub(r'[^a-z0-9]', '', (title or "").lower())
    clean_url = re.sub(r'^https?://(www\.)?', '', (url or "").lower()).split('?')[0].strip('/')
    raw = f"{clean_title}|{clean_url[:60]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def is_spam_or_blocked(title, excerpt="", url=""):
    """Checks whether an item contains scam keywords or originates from a blocked domain."""
    text = f"{title} {excerpt}".lower()
    for trigger in SCAM_TRIGGERS:
        if trigger in text:
            return True
    url_lower = (url or "").lower()
    for b_domain in BLOCKED_DOMAINS:
        if b_domain in url_lower:
            return True
    return False


def is_nigeria_relevant(title, excerpt=""):
    """Identifies content directly pertinent to the Nigerian macroeconomic/fintech environment."""
    text = f"{title} {excerpt}".lower()
    nga_keywords = [
        "nigeria", "naira", "cbn", "lagos", "abuja", "tinubu", "ngx", "sec nigeria",
        "opay", "palmpay", "moniepoint", "fuel", "fccpc", "interswitch", "nibss",
        "dangote", "sub-saharan", "west africa"
    ]
    return any(k in text for k in nga_keywords)


def classify_canonical_domain(title, excerpt=""):
    """Classifies a news story into one of the canonical 11 financial domains."""
    text = f"{title} {excerpt}".lower()
    for dom in CANONICAL_NEWS_DOMAINS:
        for kw in dom["keywords"]:
            if kw in text:
                return dom["slug"]
    return "personal-finance"


def calculate_trending_score(view_count, published_at):
    """
    Transparent, documented Trending formula:
      trending_score = (view_count + 2.0) / ((age_in_hours + 2.0) ^ 1.35)
    Balances viral popularity with time decay to prevent ancient articles from dominating.
    """
    now = datetime.now(timezone.utc)
    try:
        dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
        age_hours = max(0.1, (now - dt).total_seconds() / 3600.0)
    except Exception:
        age_hours = 24.0
    score = (float(view_count) + 2.0) / (pow((age_hours + 2.0), 1.35))
    return round(score, 4)


def sanitize_news_item(item):
    """
    Ensures:
      - XSS safety: Escapes HTML tags.
      - Copyright safety: Truncates excerpt to max 280 chars with link out.
      - External link safety: Adds rel='noopener noreferrer'.
    """
    raw_title = item.get("title") or ""
    raw_desc = item.get("description") or item.get("summary") or ""
    raw_source = item.get("source") or item.get("author") or "Market Wire"
    raw_url = item.get("url") or "#"

    clean_title = html.escape(raw_title.strip())
    clean_desc = html.escape(raw_desc.strip())
    if len(clean_desc) > MAX_EXCERPT_LENGTH:
        clean_desc = clean_desc[:MAX_EXCERPT_LENGTH].rsplit(' ', 1)[0] + "..."

    clean_source = html.escape(raw_source.strip())
    c_slug = item.get("category_slug") or classify_canonical_domain(raw_title, raw_desc)
    c_slug = CATEGORY_ALIASES.get(c_slug, c_slug)
    if c_slug not in DOMAIN_LOOKUP:
        c_slug = "personal-finance"

    now_iso = datetime.now(timezone.utc).isoformat()
    pub_at = item.get("published_at") or now_iso
    views = int(item.get("view_count", 0))

    dedupe_hash = item.get("dedupe_hash") or compute_dedupe_hash(raw_title, raw_url)
    nigeria_rel = item.get("is_nigeria_relevant", is_nigeria_relevant(raw_title, raw_desc))
    trending_score = calculate_trending_score(views, pub_at)

    return {
        "id": item.get("id") or f"news-{dedupe_hash[:12]}",
        "title": clean_title,
        "short_excerpt": clean_desc,
        "source": clean_source,
        "url": raw_url,
        "link_attributes": "rel=\"noopener noreferrer\" target=\"_blank\"",
        "published_at": pub_at,
        "category_slug": c_slug,
        "category_name": DOMAIN_LOOKUP[c_slug]["name"],
        "tags": item.get("tags") or [c_slug],
        "dedupe_hash": dedupe_hash,
        "view_count": views,
        "featured": bool(item.get("featured", False)),
        "is_nigeria_relevant": bool(nigeria_rel),
        "trending_score": trending_score,
        "licence_note": f"Headline and excerpt displayed under transformative reporting principles. Read full original coverage at {clean_source}."
    }


# ==============================================================================
# 5. INGESTION ENGINE WITH SOURCE FAILURE ISOLATION
# ==============================================================================
class NewsIngestionService:
    def __init__(self):
        self.cache_key = "news:market:wire:v2"

    def fetch_live_wire_items(self):
        """
        Fetches news from all configured external providers with circuit breaker isolation.
        If a provider errors, other active providers continue uninterrupted.
        """
        collected = []
        seen_hashes = set()
        active_providers = []

        providers = [
            ("finnhub", fetch_finnhub_news, "Finnhub"),
            ("newsapi", fetch_newsapi_news, "NewsAPI"),
            ("marketaux", fetch_marketaux_news, "MarketAux"),
        ]

        for pid, fetch_fn, name in providers:
            if is_provider_enabled(pid):
                try:
                    raw_items = fetch_fn()
                    if raw_items:
                        circuit_breaker.record_success(pid)
                        active_providers.append(name)
                        for item in raw_items:
                            t = item.get("title") or ""
                            desc = item.get("description") or ""
                            u = item.get("url") or ""
                            # Spam & blocklist filtering
                            if is_spam_or_blocked(t, desc, u):
                                continue
                            h = compute_dedupe_hash(t, u)
                            if h not in seen_hashes:
                                seen_hashes.add(h)
                                item["dedupe_hash"] = h
                                collected.append(sanitize_news_item(item))
                except Exception as exc:
                    circuit_breaker.record_failure(pid)
                    logger.warning(f"Provider {name} news ingestion error: {exc}")

        return collected, active_providers

    def get_feed(self, force_refresh=False):
        """
        Returns cached feed if fresh; fetches upstream with failure isolation when needed.
        Attaches last successful refresh timestamp and stale banner if providers fail.
        """
        cached = cache_manager.get(self.cache_key)
        now_iso = datetime.now(timezone.utc).isoformat()

        if cached and cached["is_fresh"] and not force_refresh:
            res = dict(cached["payload"])
            res["is_stale"] = False
            res["stale_banner"] = None
            return res

        with cache_manager.lock_for(self.cache_key):
            cached = cache_manager.get(self.cache_key)
            if cached and cached["is_fresh"] and not force_refresh:
                res = dict(cached["payload"])
                res["is_stale"] = False
                res["stale_banner"] = None
                return res

            items, active_providers = self.fetch_live_wire_items()

            # If active external providers succeeded, cache fresh feed
            if active_providers:
                prov_str = ", ".join(active_providers)
                payload = {
                    "items": items,
                    "total_count": len(items),
                    "active_providers": active_providers,
                    "last_successful_refresh_at": now_iso,
                    "is_stale": False,
                    "stale_banner": None
                }
                cache_manager.set(self.cache_key, prov_str, payload, FEED_CACHE_TTL_SECONDS)
                return payload

            # Fallback to stale cache if upstream is completely down
            if cached:
                res = dict(cached["payload"])
                res["is_stale"] = True
                res["stale_banner"] = "⚡ Market news wire is currently serving cached coverage. Upstream providers are experiencing delays."
                return res

            # If no fresh upstream and no cached feed exists: honest unavailable response (Rule 0.11)
            return {
                "items": [],
                "total_count": 0,
                "active_providers": [],
                "last_successful_refresh_at": None,
                "is_stale": True,
                "status": "unavailable",
                "stale_banner": "⚡ Live provider feeds are currently unreachable. No cached stories available."
            }


news_service = NewsIngestionService()

# ==============================================================================
# 6. FILTERING, SEARCH, SORTING & PAGINATION
# ==============================================================================
def get_filtered_news_feed(
    tab="all",
    category="",
    search="",
    interests="",
    page=1,
    limit=10,
    force_refresh=False
):
    """
    Applies filters, tabs, search, and transparent ranking to news wire items.
    Tabs:
      - 'live': Published within LIVE_WINDOW_HOURS (last 24h).
      - 'featured': Flagged featured or top Nigeria macro alerts.
      - 'latest': Published chronologically desc.
      - 'trending': Sorted by transparent trending gravity score.
      - 'all': Rich feed sorted by trending score and relevance.
    """
    feed = news_service.get_feed(force_refresh=force_refresh)
    items = list(feed.get("items", []))

    now = datetime.now(timezone.utc)
    cutoff_live = now - timedelta(hours=LIVE_WINDOW_HOURS)

    # 1. Category / Domain filter
    cat_slug = (category or "").strip().lower()
    cat_slug = CATEGORY_ALIASES.get(cat_slug, cat_slug)
    if cat_slug:
        items = [it for it in items if it.get("category_slug") == cat_slug]

    # 2. Search query filter
    search_query = (search or "").strip().lower()
    if search_query:
        items = [
            it for it in items
            if search_query in it.get("title", "").lower()
            or search_query in it.get("short_excerpt", "").lower()
            or search_query in it.get("source", "").lower()
        ]

    # 3. Privacy-respecting personalization by user-chosen interests
    interest_list = [s.strip().lower() for s in (interests or "").split(",") if s.strip()]
    if interest_list:
        # Boost matched interests to top without removing others
        items = sorted(
            items,
            key=lambda x: (x.get("category_slug") in interest_list, x.get("is_nigeria_relevant", False)),
            reverse=True
        )

    # 4. Tab filtering & Sorting
    tab = (tab or "all").strip().lower()
    has_interests = bool(interest_list)

    if tab == "live":
        # Published within LIVE_WINDOW_HOURS
        live_items = []
        for it in items:
            try:
                dt = datetime.fromisoformat(it["published_at"].replace("Z", "+00:00"))
                if dt >= cutoff_live:
                    live_items.append(it)
            except Exception:
                live_items.append(it)
        items = sorted(
            live_items,
            key=lambda x: (
                x.get("category_slug") in interest_list if has_interests else False,
                str(x.get("published_at") or "")
            ),
            reverse=True
        )

    elif tab == "featured":
        items = [it for it in items if it.get("featured") or it.get("is_nigeria_relevant")]
        items = sorted(
            items,
            key=lambda x: (
                x.get("category_slug") in interest_list if has_interests else False,
                x.get("featured", False),
                x.get("view_count", 0)
            ),
            reverse=True
        )

    elif tab == "latest":
        items = sorted(
            items,
            key=lambda x: (
                x.get("category_slug") in interest_list if has_interests else False,
                str(x.get("published_at") or "")
            ),
            reverse=True
        )

    elif tab == "trending":
        items = sorted(
            items,
            key=lambda x: (
                x.get("category_slug") in interest_list if has_interests else False,
                float(x.get("trending_score", 0.0))
            ),
            reverse=True
        )

    else:
        # 'all' tab: blend user interests, Nigeria relevance, and trending score
        items = sorted(
            items,
            key=lambda x: (
                x.get("category_slug") in interest_list if has_interests else False,
                x.get("is_nigeria_relevant", False),
                float(x.get("trending_score", 0.0))
            ),
            reverse=True
        )

    # 5. Pagination
    page = max(1, int(page))
    limit = min(50, max(1, int(limit)))
    total = len(items)
    start = (page - 1) * limit
    paginated = items[start:start + limit]

    return {
        "articles": paginated,
        "page": page,
        "limit": limit,
        "total": total,
        "total_pages": max(1, (total + limit - 1) // limit),
        "tab": tab,
        "category": cat_slug or None,
        "search": search_query or None,
        "is_stale": feed.get("is_stale", False),
        "stale_banner": feed.get("stale_banner"),
        "last_successful_refresh_at": feed.get("last_successful_refresh_at"),
        "live_window_hours": LIVE_WINDOW_HOURS,
        "trending_formula": "score = (views + 2.0) / ((age_hours + 2.0) ^ 1.35)",
        "domains": [
            {"slug": d["slug"], "name": d["name"], "count": len([i for i in feed.get("items", []) if i.get("category_slug") == d["slug"]])}
            for d in CANONICAL_NEWS_DOMAINS
        ]
    }

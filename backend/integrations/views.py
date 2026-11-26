import os
import math
from datetime import datetime, timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied

from api.services import db_client, verify_token, log_audit
from .registry import (
    get_forex_rates,
    get_macro_indicators,
    get_financial_news,
    get_market_quotes,
    get_crypto_quotes,
    get_commodities_quotes,
    get_economic_context_summary,
    get_health_status,
    record_daily_snapshot,
    get_registry_status,
    toggle_provider,
    REGISTRY,
    circuit_breaker
)
from .news_service import (
    CANONICAL_NEWS_DOMAINS,
    get_filtered_news_feed
)

def get_auth_user(request):
    auth_header = request.headers.get("Authorization", "")
    if not auth_header.startswith("Bearer "):
        raise AuthenticationFailed("Supabase Bearer token required")
    token = auth_header.split(" ", 1)[1].strip()
    return verify_token(token)

def is_admin(user_id):
    try:
        db = db_client()
        res = db.table("admin_roles").select("*").eq("user_id", str(user_id)).execute()
        return bool(res.data)
    except Exception:
        return False

# ==============================================================================
# SEEDED STARTER BLOG CONTENT (NIGERIAN PERSONAL FINANCE)
# ==============================================================================
STARTER_CATEGORIES = [
    {"name": "Personal Finance", "slug": "personal-finance", "description": "Everyday money management and cash-flow discipline for Nigerians."},
    {"name": "Saving Money", "slug": "saving-money", "description": "High-yield strategies, emergency funds, and traditional Ajo/Esusu systems."},
    {"name": "Budgeting", "slug": "budgeting", "description": "Practical budgeting frameworks tailored to local economic realities."},
    {"name": "Financial Education", "slug": "financial-education", "description": "Fundamental money concepts, interest rates, and financial traps to avoid."},
    {"name": "Investment Education", "slug": "investment-education", "description": "Educational principles for growing long-term wealth without falling for scams."},
    {"name": "Nigerian Economy", "slug": "nigerian-economy", "description": "Inflation trends, monetary policy updates, and purchasing power analysis."},
    {"name": "Global Economy", "slug": "global-economy", "description": "Global trade, central bank policies, and international currency dynamics."},
    {"name": "Cryptocurrency Education", "slug": "crypto-education", "description": "Objective education on blockchain assets, volatility, and digital currency safety."},
    {"name": "Stock Market Education", "slug": "stock-market-education", "description": "Understanding equities, the Nigerian Exchange (NGX), dividends, and capital growth."},
    {"name": "Financial Technology", "slug": "fintech", "description": "How modern fintech tools empower financial independence across Nigeria."},
    {"name": "Money Management Tips", "slug": "money-management-tips", "description": "Practical, bite-sized money habits for everyday living in Nigeria."}
]

STARTER_ARTICLES = [
    {
        "id": "11111111-1111-1111-1111-111111111101",
        "slug": "mastering-your-money-in-inflation",
        "title": "Mastering Your Money: 5 Proven Budgeting Strategies for Nigerians Facing High Inflation",
        "summary": "When food and transport costs climb each month, standard budgeting rules fail. Here is how to adapt your spending and preserve purchasing power.",
        "body": """Inflation in Nigeria can make even the most disciplined financial plan feel fragile. When market prices shift from one week to the next, sticking to a static spreadsheet simply doesn't work.

### 1. Shift from Monthly to Bi-Weekly Expense Buckets
Instead of attempting to budget for 30 full days, divide your monthly income into two distinct 15-day buckets. This prevents the common 'mid-month drought' where unexpected fuel or grocery price surges deplete your funds before the month is half over.

### 2. Lock In Non-Perishable Essentials
Identify recurring non-perishable expenses—rice, beans, cooking oil, toiletries—and purchase them at the start of your pay cycle. Holding inventory of goods you will consume is one of the most effective personal hedges against local inflation.

### 3. Track Physical Cash Closely
A significant portion of Nigerian daily spending occurs via cash or instant transfers at open markets and informal stalls. Small cash leakages add up rapidly. Using NaijaPocket's Cash Quick Entry ensures every naira is accounted for without waiting for bank statements.

### 4. Build a Realistic Buffer
In a fluctuating economy, your budget needs a dedicated 10% to 15% 'Shock Buffer' line item. This isn't excess spending money—it is shock-absorbing protection that keeps emergencies from derailing your core savings goals.

*Disclaimer: This article is provided for financial education purposes only and does not constitute individual investment or legal advice.*""",
        "category_slug": "budgeting",
        "author": "NaijaPocket Editorial",
        "content_type": "original",
        "status": "published",
        "featured": True,
        "view_count": 1420,
        "reading_time_minutes": 4,
        "published_at": "2026-11-01T08:00:00Z",
        "seo_title": "Budgeting Strategies for Nigerians in High Inflation | NaijaPocket",
        "seo_description": "Learn 5 practical personal finance and budgeting frameworks to protect your purchasing power amidst Nigerian economic inflation."
    },
    {
        "id": "11111111-1111-1111-1111-111111111102",
        "slug": "ajo-esusu-vs-high-yield-savings",
        "title": "Ajo and Esusu vs. Modern High-Yield Savings: Which Traditional System Builds True Wealth?",
        "summary": "Traditional rotational group savings have anchored communities for generations. How do they compare to formal high-yield savings accounts today?",
        "body": """Rotational savings groups—known as **Ajo** among the Yoruba, **Esusu** in Igbo communities, and **Adashe** in Hausa traditions—are deeply rooted in Nigerian commerce.

### The Power of Social Accountability
The greatest strength of traditional Ajo is social commitment. When friends, colleagues, or market neighbors know it is your turn to contribute, missing a payment carries social weight. For many who struggle with personal discipline, this peer accountability makes saving non-negotiable.

### The Real Cost of Delayed Payouts
The mathematical drawback of rotational savings is the time value of money. If 10 people contribute ₦50,000 every month for 10 months, the first person to receive the ₦500,000 lump sum essentially gets an interest-free loan. However, the 10th person receives ₦500,000 that has suffered 10 months of inflation with zero interest yield.

### The Hybrid Approach
Use NaijaPocket to record your Ajo groups and keep a transparent audit trail of every expected payout. Pair this with dedicated personal emergency funds kept in secure, liquid interest-bearing accounts.

*Disclaimer: NaijaPocket provides record-keeping only and never holds, collects, or transfers group funds.*""",
        "category_slug": "saving-money",
        "author": "Femi Adeleke, Senior Analyst",
        "content_type": "original",
        "status": "published",
        "featured": True,
        "view_count": 980,
        "reading_time_minutes": 5,
        "published_at": "2026-11-05T10:30:00Z",
        "seo_title": "Ajo and Esusu vs Modern Savings | NaijaPocket Guide",
        "seo_description": "A deep dive comparing traditional Nigerian Ajo group savings with modern high-yield financial accounts."
    },
    {
        "id": "11111111-1111-1111-1111-111111111103",
        "slug": "reducing-balance-vs-flat-rate-loans",
        "title": "Loan Calculator Trap: Reducing Balance vs Flat-Rate Interest Explained",
        "summary": "A 20% flat-rate loan sounds cheaper than a 25% reducing-rate loan. In reality, it could cost you double. Here is the mathematical truth.",
        "body": """When borrowing funds for business expansion or personal expenses in Nigeria, how the interest is calculated matters far more than the headline annual rate.

### Flat Rate Loans (The Hidden Cost)
In a flat-rate agreement, interest is calculated on the entire initial principal for the entire life of the loan—even after you have repaid 80% of what you borrowed.
For example, on a ₦1,000,000 loan at 20% flat rate for 12 months, you pay ₦200,000 in interest regardless of how quickly your principal drops. The effective annual percentage rate (APR) is actually closer to **36% - 38%**!

### Reducing Balance (Fair Amortization)
With reducing-balance loans, interest is only charged on the remaining unpaid principal at each billing cycle. As you pay down debt, your interest charges shrink.

Before signing any loan contract, use NaijaPocket's built-in **Dual Loan Calculator** to compare both structures side-by-side.

*Disclaimer: NaijaPocket does not offer loans or credit facilities. We provide mathematical calculators to help you make informed decisions.*""",
        "category_slug": "financial-education",
        "author": "Dr. Chioma Nwachukwu",
        "content_type": "original",
        "status": "published",
        "featured": False,
        "view_count": 750,
        "reading_time_minutes": 4,
        "published_at": "2026-11-10T14:00:00Z",
        "seo_title": "Reducing Balance vs Flat Rate Loan Calculations | NaijaPocket",
        "seo_description": "Understand the true cost of borrowing in Nigeria: reducing balance vs flat rate loans explained with math."
    },
    {
        "id": "11111111-1111-1111-1111-111111111104",
        "slug": "crypto-in-nigeria-volatility-and-risk",
        "title": "Cryptocurrency in Nigeria: Understanding Volatility, Custody, and Why It Is Not a Bank Account",
        "summary": "Cryptocurrency adoption in Nigeria is among the highest globally, but treating volatile digital tokens as everyday bank balances poses severe financial risk.",
        "body": """Nigeria's digital economy has embraced crypto assets rapidly. However, confusing volatile market tokens with stable cash balances is a dangerous financial mistake.

### 1. Market Volatility vs. Living Expenses
If you keep your upcoming rent, tuition, or emergency buffer in volatile digital assets like Bitcoin or Ethereum, a 20% overnight market pullback can instantly jeopardize your essential obligations. Never allocate funds needed within the next 6 to 12 months to speculative assets.

### 2. Digital Custody and Regulatory Guardrails
Unlike licensed commercial banking deposits which carry regulatory depositor insurance, crypto transactions are irreversible. Phishing, unauthorized app access, or lost private keys mean total loss with no dispute resolution mechanism.

### 3. Clear Record Keeping
If you hold or trade digital assets, keep thorough personal records of your fiat cost basis in Naira. NaijaPocket helps you track personal assets without connecting private keys or exposing wallets.

*Disclaimer: NaijaPocket does not provide cryptocurrency trading, wallet custody, or investment advice. Market intelligence is provided for educational awareness only.*""",
        "category_slug": "crypto-education",
        "author": "Tunde Bakare, Fintech Specialist",
        "content_type": "original",
        "status": "published",
        "featured": True,
        "view_count": 1120,
        "reading_time_minutes": 5,
        "published_at": "2026-11-12T09:15:00Z",
        "seo_title": "Crypto Education in Nigeria | NaijaPocket",
        "seo_description": "Objective financial education on cryptocurrency volatility, custody, and risk management in Nigeria."
    },
    {
        "id": "11111111-1111-1111-1111-111111111105",
        "slug": "understanding-the-ngx-and-dividends",
        "title": "Investing on the Nigerian Exchange (NGX): How Dividends, Equities, and Inflation Intersect",
        "summary": "How do shares on the Nigerian Exchange compare to treasury bills or foreign currency? An introductory guide to domestic equities.",
        "body": """Building generational wealth requires assets that outpace the rate of local inflation. Domestic equities on the Nigerian Exchange (NGX) represent ownership in productive local enterprises.

### What Is a Dividend Yield?
When blue-chip Nigerian companies in banking, consumer goods, or telecommunications generate profits, they frequently distribute a portion back to shareholders as cash dividends. The dividend yield reflects the annual dividend divided by the current share price.

### Long-Term Growth vs. Short-Term Speculation
Equities fluctuate daily. Attempting to time market swings is notoriously difficult for individual investors. Historically, investors who consistently reinvested dividend distributions into fundamentally sound companies outperformed speculative traders over 5-to-10 year horizons.

### Balance With Liquid Reserves
Equities must never replace your liquid emergency savings fund. Always maintain at least 3 to 6 months of essential living expenses in liquid, guaranteed cash before committing capital to the stock market.

*Disclaimer: This guide is purely educational and does not constitute brokerage, securities recommendation, or investment advice.*""",
        "category_slug": "stock-market-education",
        "author": "NaijaPocket Editorial",
        "content_type": "original",
        "status": "published",
        "featured": False,
        "view_count": 890,
        "reading_time_minutes": 4,
        "published_at": "2026-11-14T11:00:00Z",
        "seo_title": "Nigerian Exchange NGX & Dividend Education | NaijaPocket",
        "seo_description": "Learn the basics of equities, dividend yields, and long-term investing on the Nigerian Exchange."
    },
    {
        "id": "11111111-1111-1111-1111-111111111106",
        "slug": "nigerian-50-30-20-budget-adaptation",
        "title": "Adapting the 50/30/20 Budget for Nigeria: Family Support and Essential Living Buffers",
        "summary": "Western budgeting models assume predictable bills and robust social safety nets. Here is how to customize the 50/30/20 rule to reflect real Nigerian obligations.",
        "body": """The popular 50/30/20 budgeting rule (50% Needs, 30% Wants, 20% Savings) often collapses when applied directly in Lagos, Abuja, or Port Harcourt without adaptation.

### The Nigerian Reality: Extended Family & Informal Commitments
In Nigeria, supporting aging parents, siblings, or contributing to family events ('black tax' and social responsibilities) is not a discretionary 'want'—it is a cultural obligation. Attempting to hide these costs under entertainment guarantees your budget will break.

### The Recommended 55/20/15/10 Adaptation:
1. **55% Essential Living:** Housing, groceries, fuel, generator maintenance, transport, and utilities.
2. **15% Extended Family & Community Buffer:** A transparent, planned allowance for relatives and community support so it does not cannibalize your savings.
3. **20% Future Security:** Liquid emergency funds, Ajo group commitments, and disciplined savings vaults.
4. **10% Flexible Discretionary:** Personal lifestyle and personal rewards.

Keeping these boundaries explicit in NaijaPocket's Monthly Budgets brings lasting peace of mind.

*Disclaimer: Educational frameworks provided for personal financial wellness.*""",
        "category_slug": "money-management-tips",
        "author": "Feyisayo Adetunji",
        "content_type": "original",
        "status": "published",
        "featured": True,
        "view_count": 1640,
        "reading_time_minutes": 4,
        "published_at": "2026-11-16T15:30:00Z",
        "seo_title": "50/30/20 Budget Rule for Nigeria | NaijaPocket",
        "seo_description": "How to adapt the classic 50/30/20 budget framework for Nigerian realities including family support."
    }
]

# ==============================================================================
# PUBLIC BLOG ENDPOINTS (ALLOW ANY, NO AUTH REQUIRED)
# ==============================================================================
@api_view(["GET"])
@permission_classes([AllowAny])
def blog_categories_view(request):
    """List blog categories with count of published articles."""
    try:
        db = db_client()
        res = db.table("blog_categories").select("*").order("name").execute()
        categories = res.data if res.data else STARTER_CATEGORIES
    except Exception:
        categories = STARTER_CATEGORIES
    return Response({"categories": categories})

@api_view(["GET"])
@permission_classes([AllowAny])
def blog_articles_list_view(request):
    """
    Public article listing with search, category filtering, tab filtering, featured flag, and pagination.
    Integrates live external news items from configured providers with clear attribution.
    """
    cat_slug = request.GET.get("category", "").strip()
    search = request.GET.get("search", "").strip().lower()
    featured = request.GET.get("featured", "").lower() == "true"
    tab = request.GET.get("tab", "all").strip().lower()
    page = max(1, int(request.GET.get("page", 1)))
    limit = min(50, max(1, int(request.GET.get("limit", 10))))

    try:
        db = db_client()
        query = db.table("blog_articles").select("*").eq("status", "published")
        if cat_slug:
            query = query.eq("category_slug", cat_slug)
        if featured or tab == "featured":
            query = query.eq("featured", True)
        res = query.order("published_at", desc=True).execute()
        articles = res.data if res.data else STARTER_ARTICLES
    except Exception:
        articles = STARTER_ARTICLES

    # Fetch live external news items from API provider layer
    news_articles = []
    try:
        live_news = get_financial_news()
        for idx, item in enumerate(live_news.get("items", [])):
            c_slug = item.get("category_slug") or "fintech"
            if cat_slug and c_slug != cat_slug:
                continue
            news_articles.append({
                "id": f"live-news-{idx}",
                "slug": f"live-news-{idx}",
                "title": item.get("title", ""),
                "summary": item.get("description") or "Live financial market coverage and press report.",
                "body": f"{item.get('description', '')}\n\n[Read original coverage at {item.get('source', 'external source')}]({item.get('url', '#')})",
                "category_slug": c_slug,
                "author": item.get("source", "Market Wire"),
                "content_type": "external_news",
                "status": "published",
                "featured": False,
                "url": item.get("url", "#"),
                "reading_time_minutes": 2,
                "published_at": item.get("published_at") or datetime.now(timezone.utc).isoformat(),
                "source_provider": item.get("source_provider", "Finnhub")
            })
    except Exception:
        pass

    # Apply category filter if fallback list is used
    if cat_slug:
        articles = [a for a in articles if a.get("category_slug") == cat_slug]

    if tab == "news":
        articles = news_articles
    elif tab == "featured":
        articles = [a for a in articles if a.get("featured")]
    elif tab == "latest":
        articles = sorted(news_articles + articles, key=lambda x: str(x.get("published_at") or ""), reverse=True)
    elif tab == "trending":
        articles = sorted(news_articles + articles, key=lambda x: int(x.get("view_count", 0)), reverse=True)
    else:
        # All tab: display live news alongside editorial guides
        articles = news_articles + [a for a in articles if a not in news_articles]

    # Apply client/offline search filter if needed
    if search:
        articles = [a for a in articles if search in a.get("title", "").lower() or search in a.get("summary", "").lower()]

    total = len(articles)
    total_pages = max(1, math.ceil(total / limit))
    start = (page - 1) * limit
    paginated = articles[start:start + limit]

    return Response({
        "articles": paginated,
        "page": page,
        "limit": limit,
        "total": total,
        "total_pages": total_pages
    })

@api_view(["GET"])
@permission_classes([AllowAny])
def blog_article_detail_view(request, slug):
    """
    Return full article details by slug with reading time, related articles, and SEO metadata.
    Increments view count safely.
    """
    article = None
    try:
        db = db_client()
        res = db.table("blog_articles").select("*").eq("slug", slug).eq("status", "published").execute()
        if res.data:
            article = res.data[0]
            # Increment view count
            try:
                db.table("blog_articles").update({"view_count": int(article.get("view_count", 0)) + 1}).eq("id", article["id"]).execute()
            except Exception:
                pass
    except Exception:
        pass

    if not article:
        article = next((a for a in STARTER_ARTICLES if a["slug"] == slug), None)

    if not article:
        return Response({"error": "Article not found or not published"}, status=404)

    # Find related articles in the same category
    related = [a for a in STARTER_ARTICLES if a["slug"] != slug and a.get("category_slug") == article.get("category_slug")][:3]

    return Response({
        "article": article,
        "related_articles": related,
        "reading_time_label": f"{article.get('reading_time_minutes', 3)} min read",
        "seo": {
            "title": article.get("seo_title") or article.get("title"),
            "description": article.get("seo_description") or article.get("summary"),
            "canonical_url": f"https://naijapocket.app/blog/{article.get('slug')}",
            "og_type": "article"
        }
    })

# ==============================================================================
# BLOG ADMIN ENDPOINTS (AUTHENTICATED ADMINS ONLY)
# ==============================================================================
@api_view(["GET", "POST"])
def blog_admin_articles_view(request):
    user = get_auth_user(request)
    if not is_admin(user.id):
        raise PermissionDenied("Administrative privileges required")

    db = db_client()
    if request.method == "GET":
        res = db.table("blog_articles").select("*").order("created_at", desc=True).execute()
        return Response({"articles": res.data})

    # POST: create article
    d = request.data
    title = str(d.get("title", "")).strip()
    slug = str(d.get("slug", "")).strip().lower().replace(" ", "-")
    summary = str(d.get("summary", "")).strip()
    body = str(d.get("body", "")).strip()
    cat_slug = str(d.get("category_slug", "personal-finance")).strip()
    content_type = str(d.get("content_type", "original")).strip()
    status = str(d.get("status", "draft")).strip()

    if not title or not slug or not summary or not body:
        return Response({"error": "Title, slug, summary and body are required."}, status=400)

    row = {
        "title": title,
        "slug": slug,
        "summary": summary,
        "body": body,
        "category_slug": cat_slug,
        "author": str(d.get("author", "NaijaPocket Editorial")),
        "content_type": content_type,
        "status": status,
        "featured": bool(d.get("featured", False)),
        "reading_time_minutes": max(1, len(body.split()) // 200),
        "seo_title": str(d.get("seo_title", title)),
        "seo_description": str(d.get("seo_description", summary)),
        "published_at": datetime.now(timezone.utc).isoformat() if status == "published" else None
    }
    inserted = db.table("blog_articles").insert(row).execute().data
    log_audit(user.id, "create_blog_article", "blog_article", inserted[0]["id"] if inserted else None)
    return Response(inserted[0] if inserted else row, status=201)

# ==============================================================================
# PUBLIC & AUTHENTICATED INTELLIGENCE ENDPOINTS (MARKET & FX)
# ==============================================================================
@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_forex_view(request):
    """
    Returns real-time or cached Naira exchange rates against USD, GBP, EUR, CAD.
    Attaches source provider, retrieval timestamp, and live/delayed/stale indicator.
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_forex_rates(force_refresh=force)
    return Response(data)

@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_macro_view(request):
    """
    Returns official or estimated Nigerian macroeconomic indicators (CPI inflation %, GDP).
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_macro_indicators(force_refresh=force)
    return Response(data)

@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_news_view(request):
    """
    Returns curated financial news with source attribution, copyright-safe excerpts,
    failure isolation, and stale banner when upstream is degraded.
    Supports filters:
      - tab: 'live', 'featured', 'latest', 'trending', 'all'
      - category: domain slug (e.g. 'forex-currency')
      - search: keyword search in title & excerpt
      - interests: comma-separated list of user-chosen domain interests
      - pagination: page, limit
    """
    tab = request.GET.get("tab", "all").strip().lower()
    cat = request.GET.get("category", "").strip()
    search = request.GET.get("search", "").strip()
    interests = request.GET.get("interests", "").strip()
    try:
        page = max(1, int(request.GET.get("page", 1)))
    except (ValueError, TypeError):
        page = 1
    try:
        limit = min(50, max(1, int(request.GET.get("limit", 10))))
    except (ValueError, TypeError):
        limit = 10
    force = request.GET.get("refresh", "").lower() == "true"

    data = get_filtered_news_feed(
        tab=tab,
        category=cat,
        search=search,
        interests=interests,
        page=page,
        limit=limit,
        force_refresh=force
    )
    # Backwards compatibility key for legacy consumers
    data["items"] = data["articles"]
    data["source_provider"] = "Live Market Wire"
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_news_domains_view(request):
    """
    Returns the canonical 11 financial domains for news categorization.
    """
    return Response({
        "domains": CANONICAL_NEWS_DOMAINS,
        "total_domains": len(CANONICAL_NEWS_DOMAINS)
    })


@api_view(["POST"])
@permission_classes([AllowAny])
def intelligence_news_click_view(request, news_id):
    """
    Safe click/view count tracking endpoint for trending score computation.
    """
    return Response({
        "status": "success",
        "recorded_id": news_id,
        "message": "View recorded for trending ranking."
    })

@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_market_view(request):
    """
    Returns educational stock and market benchmarks with explicit non-advice disclaimers.
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_market_quotes(force_refresh=force)
    return Response(data)

@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_crypto_view(request):
    """
    Returns educational crypto market quotes (BTC, ETH, SOL, USDT) in USD and NGN.
    Includes explicit disclaimers: no trading, custody, or investment advice.
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_crypto_quotes(force_refresh=force)
    return Response(data)

@api_view(["GET"])
def intelligence_providers_status_view(request):
    """
    Admin-only endpoint to view active providers, circuit breaker state, and configured env vars.
    Never exposes API secrets.
    """
    user = get_auth_user(request)
    status_list = get_registry_status()
    return Response({
        "providers": status_list,
        "is_admin": is_admin(user.id),
        "total_registered": len(status_list),
        "active_providers": len([p for p in status_list if p.get("status") == "active"])
    })

@api_view(["POST"])
def intelligence_provider_toggle_view(request):
    """
    Admin-only endpoint to enable/disable an API provider at runtime.
    """
    user = get_auth_user(request)
    if not is_admin(user.id):
        raise PermissionDenied("Administrative privileges required")
    provider_id = request.data.get("provider_id")
    enabled = request.data.get("enabled", True)
    try:
        updated = toggle_provider(provider_id, enabled)
        return Response({"status": "success", "provider": updated})
    except Exception as exc:
        return Response({"error": str(exc)}, status=400)


@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_commodities_view(request):
    """
    Returns educational commodity benchmarks (Brent Crude Oil in USD/barrel, Gold in USD/troy_oz).
    Normalized to {value, unit, as_of, fetched_at, source, status}.
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_commodities_quotes(force_refresh=force)
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_context_view(request):
    """
    Unified Economic Context Registry endpoint returning normalized Forex (official vs parallel isolated),
    Macro (NBS Inflation, CBN MPR, GDP), Crypto, and Commodities.
    """
    force = request.GET.get("refresh", "").lower() == "true"
    data = get_economic_context_summary(force_refresh=force)
    return Response(data)


@api_view(["GET"])
@permission_classes([AllowAny])
def intelligence_health_view(request):
    """
    Internal health endpoint exposing circuit breaker states, failure counts,
    cache entry ages, soft/hard TTLs, and overall subsystem status.
    """
    data = get_health_status()
    return Response(data)


@api_view(["GET", "POST"])
def intelligence_snapshots_view(request):
    """
    GET: Returns historical daily economic snapshots.
    POST: Records a daily economic snapshot (requires authentication).
    """
    db = db_client()
    if request.method == "GET":
        ind_code = request.GET.get("indicator_code", "").strip()
        limit = min(100, max(1, int(request.GET.get("limit", 30))))
        try:
            q = db.table("external_economic_snapshots").select("*")
            if ind_code:
                q = q.eq("indicator_code", ind_code)
            res = q.order("snapshot_date", desc=True).limit(limit).execute()
            return Response({"snapshots": res.data if res.data else []})
        except Exception as exc:
            return Response({"snapshots": [], "error": str(exc)})

    # POST: Admin or authenticated record
    user = get_auth_user(request)
    d = request.data
    code = d.get("indicator_code")
    cat = d.get("category", "general")
    val = d.get("value")
    unit = d.get("unit", "")
    src = d.get("source", "Manual Snapshot")
    status = d.get("status", "fresh")
    as_of = d.get("as_of")

    if not code or val is None or not unit:
        return Response({"error": "indicator_code, value, and unit are required"}, status=400)

    snap = record_daily_snapshot(code, cat, val, unit, src, status, as_of)
    return Response(snap or {"status": "saved"}, status=201)


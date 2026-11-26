from django.urls import path
from . import views

urlpatterns = [
    # Public Blog
    path("blog/categories/", views.blog_categories_view),
    path("blog/articles/", views.blog_articles_list_view),
    path("blog/articles/<slug:slug>/", views.blog_article_detail_view),
    path("blog/admin/articles/", views.blog_admin_articles_view),

    # Intelligence & Market Data
    path("intelligence/forex/", views.intelligence_forex_view),
    path("intelligence/macro/", views.intelligence_macro_view),
    path("intelligence/news/", views.intelligence_news_view),
    path("intelligence/news/domains/", views.intelligence_news_domains_view),
    path("intelligence/news/<str:news_id>/click/", views.intelligence_news_click_view),
    path("intelligence/market/", views.intelligence_market_view),
    path("intelligence/crypto/", views.intelligence_crypto_view),
    path("intelligence/commodities/", views.intelligence_commodities_view),
    path("intelligence/context/", views.intelligence_context_view),
    path("intelligence/health/", views.intelligence_health_view),
    path("intelligence/snapshots/", views.intelligence_snapshots_view),
    path("intelligence/providers/status/", views.intelligence_providers_status_view),
    path("admin/integrations/status/", views.intelligence_providers_status_view),
    path("admin/integrations/toggle/", views.intelligence_provider_toggle_view),
]

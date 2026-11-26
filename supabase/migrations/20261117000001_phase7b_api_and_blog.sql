-- ==============================================================================
-- Migration: 20261117000001_phase7b_api_and_blog.sql
-- Description: Phase 7B - Centralised API Management, Cache, News & Public Blog
-- ==============================================================================

-- 1. API Providers Registry State
create table if not exists public.api_providers (
    id text primary key,
    name text not null,
    category text not null,
    is_enabled boolean default true,
    is_circuit_open boolean default false,
    failure_count integer default 0,
    last_failure_at timestamptz,
    updated_at timestamptz default now()
);

-- 2. API Request Logs (no credentials or raw payloads)
create table if not exists public.api_request_logs (
    id uuid default gen_random_uuid() primary key,
    provider_id text not null,
    endpoint_name text not null,
    status_code integer,
    latency_ms integer,
    quota_remaining text,
    error_class text,
    created_at timestamptz default now()
);

-- 3. Cached Financial Data
create table if not exists public.cached_financial_data (
    cache_key text primary key,
    provider_id text not null,
    payload jsonb not null,
    retrieved_at timestamptz default now(),
    expires_at timestamptz not null,
    is_stale boolean default false
);

-- 4. External News Items
create table if not exists public.external_news_items (
    id uuid default gen_random_uuid() primary key,
    headline text not null,
    source_name text not null,
    url text not null,
    published_at timestamptz not null,
    provider_id text not null,
    summary text,
    licence_flag text default 'attribution_required',
    created_at timestamptz default now()
);

-- 5. Admin Roles (Admin permissions must never come from profile fields)
create table if not exists public.admin_roles (
    user_id uuid primary key,
    role text default 'admin',
    granted_at timestamptz default now()
);

-- 6. Blog Categories
create table if not exists public.blog_categories (
    id uuid default gen_random_uuid() primary key,
    name text not null unique,
    slug text not null unique,
    description text,
    created_at timestamptz default now()
);

-- 7. Blog Articles
create table if not exists public.blog_articles (
    id uuid default gen_random_uuid() primary key,
    slug text not null unique,
    title text not null,
    summary text not null,
    body text not null,
    category_slug text references public.blog_categories(slug) on delete set null,
    author text default 'NaijaPocket Editorial',
    content_type text not null default 'original' check (content_type in ('original', 'ai_explainer', 'external_news', 'api_data')),
    status text not null default 'published' check (status in ('draft', 'published', 'archived')),
    featured boolean default false,
    view_count integer default 0,
    reading_time_minutes integer default 3,
    seo_title text,
    seo_description text,
    published_at timestamptz default now(),
    created_at timestamptz default now(),
    updated_at timestamptz default now()
);

-- Indexes
create index if not exists idx_blog_articles_slug on public.blog_articles(slug);
create index if not exists idx_blog_articles_category on public.blog_articles(category_slug);
create index if not exists idx_blog_articles_status on public.blog_articles(status);
create index if not exists idx_blog_articles_published on public.blog_articles(published_at desc);
create index if not exists idx_cached_financial_expires on public.cached_financial_data(expires_at);
create index if not exists idx_api_request_logs_created on public.api_request_logs(created_at desc);

-- Row Level Security
alter table public.api_providers enable row level security;
alter table public.api_request_logs enable row level security;
alter table public.cached_financial_data enable row level security;
alter table public.external_news_items enable row level security;
alter table public.admin_roles enable row level security;
alter table public.blog_categories enable row level security;
alter table public.blog_articles enable row level security;

-- Policies:
-- Service role bypasses RLS for system operations.
-- Public read for blog_categories:
create policy "Public can read blog categories"
    on public.blog_categories for select
    using (true);

-- Public read for published blog_articles:
create policy "Public can read published blog articles"
    on public.blog_articles for select
    using (status = 'published');

-- Admins can manage articles & categories
create policy "Admins can manage blog categories"
    on public.blog_categories for all
    using (exists (select 1 from public.admin_roles where user_id = auth.uid()));

create policy "Admins can manage blog articles"
    on public.blog_articles for all
    using (exists (select 1 from public.admin_roles where user_id = auth.uid()));

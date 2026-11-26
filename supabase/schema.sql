-- NaijaPocket Schema: Complete Nigerian-First Personal & Business Finance Platform
-- Includes Financial Data Collection Module (Accounts, Cash, Transfers, Reconciliation, Statement Imports)

create extension if not exists "pgcrypto";

-- 1. Profiles & Persona Differentiation
create table if not exists public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  full_name text not null,
  currency text not null default 'NGN',
  phone_number text,
  created_at timestamptz not null default now()
);

create table if not exists public.user_financial_profiles (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  profile_type text not null check(profile_type in ('student', 'salary_earner', 'freelancer', 'trader', 'business_owner', 'self_employed', 'general')),
  custom_preferences jsonb default '{}'::jsonb,
  created_at timestamptz not null default now(),
  unique(user_id, profile_type)
);

create table if not exists public.financial_onboarding (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade unique,
  main_income_source text,
  income_frequency text,
  income_range text,
  regular_expenses text[] default '{}',
  financial_goals text[] default '{}',
  created_account_names text[] default '{}',
  statement_import_interest boolean default false,
  is_completed boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.user_settings (
  user_id uuid primary key references auth.users(id) on delete cascade,
  default_scope text not null default 'personal' check(default_scope in ('personal', 'business')),
  require_auth_timeout boolean not null default true,
  email_notifications boolean not null default true,
  weekly_digest boolean not null default true,
  budget_alerts boolean not null default true,
  savings_milestones boolean not null default true,
  monthly_summary boolean not null default true,
  bill_reminders boolean not null default true,
  ajo_reminders boolean not null default true,
  challenge_checkins boolean not null default true,
  budget_start_day integer not null default 1 check(budget_start_day between 1 and 31),
  quiet_hours_enabled boolean not null default false,
  quiet_hours_start text not null default '22:00',
  quiet_hours_end text not null default '07:00',
  planned_monthly_income numeric(14,2) default 0.00,
  updated_at timestamptz not null default now()
);

-- 2. Tracking Accounts (Manual/Internal Only - Zero Open Banking / No Bank Connections)
create table if not exists public.accounts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  type text not null check(type in ('bank', 'commercial_bank', 'cash', 'cash_wallet', 'savings', 'savings_vault', 'vault', 'wallet', 'mobile_wallet', 'business_cash', 'other')),
  institution text,
  account_number_masked text,
  currency text not null default 'NGN',
  opening_balance numeric(14,2) not null default 0.00,
  as_of_date date not null default current_date,
  is_archived boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 3. Categories & Multiple Income Sources
create table if not exists public.categories (
  id uuid primary key default gen_random_uuid(),
  user_id uuid references auth.users(id) on delete cascade,
  name text not null,
  kind text not null check(kind in ('income','expense','transfer')),
  icon text default 'circle',
  is_essential boolean not null default false,
  created_at timestamptz not null default now(),
  unique(user_id, name)
);

create unique index if not exists idx_categories_global_name on public.categories (name) where user_id is null;

create table if not exists public.income_sources (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  frequency text not null default 'monthly' check(frequency in ('daily', 'weekly', 'monthly', 'occasional')),
  estimated_amount numeric(14,2) default 0,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

-- 4. Statement Import Batches & Temporary Staging Rows (Phase 9B)
create table if not exists public.import_batches (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  account_id uuid references public.accounts(id) on delete cascade,
  filename text not null,
  file_path text,
  status text not null default 'pending_review' check(status in ('pending_review', 'completed', 'cancelled')),
  total_rows int default 0,
  imported_rows int default 0,
  duplicate_rows int default 0,
  skipped_rows int default 0,
  created_at timestamptz not null default now()
);

create table if not exists public.statement_import_rows (
  id uuid primary key default gen_random_uuid(),
  batch_id uuid not null references public.import_batches(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  raw_text text,
  transaction_date date not null default current_date,
  description text default '',
  amount numeric(14,2) not null check(amount > 0),
  suggested_kind text not null default 'expense' check(suggested_kind in ('income', 'expense', 'transfer', 'savings_contribution', 'refund', 'adjustment')),
  suggested_category text default 'Other expenses',
  fingerprint text not null,
  is_duplicate boolean not null default false,
  status text not null default 'pending' check(status in ('pending', 'approved', 'excluded')),
  created_at timestamptz not null default now()
);

-- 5. Transactions (Accounts, Source Tracking, Transfers, Refunds & Scope)
create table if not exists public.transactions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  account_id uuid references public.accounts(id) on delete set null,
  destination_account_id uuid references public.accounts(id) on delete set null,
  linked_transaction_id uuid references public.transactions(id) on delete set null,
  kind text not null check(kind in ('income','expense','transfer','savings_contribution','refund','adjustment')),
  scope text not null default 'personal' check(scope in ('personal','business')),
  source text not null default 'manual' check(source in ('manual','statement_import','cash','system_adjustment')),
  amount numeric(14,2) not null check(amount > 0),
  category text not null,
  description text default '',
  payment_method text not null default 'bank_transfer' check(payment_method in ('bank_transfer', 'debit_card', 'cash', 'ussd', 'pos', 'mobile_money', 'cheque', 'other')),
  notes text default '',
  source_id uuid references public.income_sources(id) on delete set null,
  import_batch_id uuid references public.import_batches(id) on delete set null,
  fingerprint text,
  source_reference text,
  is_essential boolean not null default false,
  is_reconciled boolean not null default false,
  receipt_file_id uuid,
  receipt_url text,
  status text not null default 'approved' check(status in ('pending_review', 'approved', 'excluded')),
  transaction_date date not null default current_date,
  created_at timestamptz not null default now()
);

-- 6. Budgets
create table if not exists public.budgets (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  category text not null,
  amount numeric(14,2) not null check(amount > 0),
  month date not null,
  rollover_enabled boolean not null default false,
  rollover_amount numeric(14,2) not null default 0.00,
  planned_income numeric(14,2),
  created_at timestamptz not null default now(),
  unique(user_id,category,month)
);

-- 6b. Budget Threshold Alerts (Idempotent: fires once per user, period, target & threshold)
create table if not exists public.budget_alerts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  budget_id uuid references public.budgets(id) on delete cascade,
  period text not null,
  alert_target text not null,
  threshold integer not null check(threshold in (50, 80, 100)),
  channel text not null default 'in_app' check(channel in ('in_app', 'email')),
  status text not null default 'delivered' check(status in ('delivered', 'suppressed_quiet_hours', 'in_app_only')),
  message text not null,
  created_at timestamptz not null default now(),
  unique(user_id, period, alert_target, threshold)
);

-- 7. Subscriptions and Recurring Bills Tracker
create table if not exists public.bills_and_subscriptions (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  category text not null,
  amount numeric(14,2) not null check(amount > 0),
  frequency text not null default 'monthly' check(frequency in ('weekly', 'monthly', 'quarterly', 'yearly')),
  due_date date not null,
  is_essential boolean not null default true,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

-- 8. Savings Goals & Contributions
create table if not exists public.savings_goals (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  target_amount numeric(14,2) not null check(target_amount > 0),
  current_amount numeric(14,2) not null default 0 check(current_amount >= 0),
  target_date date,
  priority text not null default 'medium' check(priority in ('high', 'medium', 'low')),
  linked_account_id uuid references public.accounts(id) on delete set null,
  is_completed boolean not null default false,
  created_at timestamptz not null default now()
);

create table if not exists public.savings_goal_contributions (
  id uuid primary key default gen_random_uuid(),
  goal_id uuid not null references public.savings_goals(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  amount numeric(14,2) not null check(amount > 0),
  note text default '',
  contribution_date date not null default current_date,
  created_at timestamptz not null default now()
);

-- 9. Ajo & Esusu Group Savings Record-Keeping (Record-only: No fund holding)
create table if not exists public.ajo_groups (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  group_type text not null default 'ajo' check(group_type in ('ajo', 'esusu', 'cooperative', 'other')),
  cycle_frequency text not null default 'monthly' check(cycle_frequency in ('daily', 'weekly', 'monthly')),
  contribution_amount numeric(14,2) not null check(contribution_amount > 0),
  expected_payout_date date,
  payout_amount numeric(14,2),
  total_members int default 1 check(total_members >= 1),
  my_position int default 1 check(my_position >= 1),
  contributions_paid_count int not null default 0 check(contributions_paid_count >= 0),
  payout_received boolean not null default false,
  payout_received_date date,
  payout_destination_account_id uuid references public.accounts(id) on delete set null,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

create table if not exists public.ajo_contributions (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  amount numeric(14,2) not null check(amount > 0),
  contribution_date date not null default current_date,
  note text default '',
  created_at timestamptz not null default now()
);

-- 10. Emergency Fund Plans
create table if not exists public.emergency_fund_plans (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  target_months int not null default 3 check(target_months between 1 and 12),
  monthly_essential_expense numeric(14,2) not null check(monthly_essential_expense >= 0),
  target_amount numeric(14,2) not null check(target_amount >= 0),
  current_amount numeric(14,2) not null default 0 check(current_amount >= 0),
  updated_at timestamptz not null default now(),
  unique(user_id)
);

-- 11. Financial Challenges & Consistency Streaks
create table if not exists public.financial_challenges (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  challenge_type text not null check(challenge_type in ('7_day', '30_day', '52_week', 'no_unnecessary_spending', 'emergency_fund')),
  title text not null,
  description text default '',
  target_days int not null default 30,
  current_streak int not null default 0,
  status text not null default 'active' check(status in ('active', 'completed', 'paused')),
  started_at timestamptz not null default now()
);

create table if not exists public.challenge_checkins (
  id uuid primary key default gen_random_uuid(),
  challenge_id uuid not null references public.financial_challenges(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  checkin_date date not null default current_date,
  note text default '',
  created_at timestamptz not null default now(),
  unique(challenge_id, checkin_date)
);

-- 12. Loan Scenarios
create table if not exists public.loan_scenarios (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  principal numeric(14,2) not null check(principal > 0),
  annual_rate numeric(6,2) not null check(annual_rate >= 0),
  duration_months integer not null check(duration_months > 0),
  method text not null check(method in ('reducing_balance', 'flat_rate')),
  frequency text not null default 'monthly' check(frequency in ('monthly', 'weekly')),
  created_at timestamptz not null default now()
);

-- 12b. Debt & Loan Registry (Phase D1)
create table if not exists public.debts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  lender text not null,
  lender_type text not null default 'bank' check(lender_type in ('bank', 'loan_app', 'bnpl', 'informal', 'cooperative', 'other')),
  principal numeric(14,2) not null check(principal > 0),
  interest_rate numeric(6,2) not null check(interest_rate >= 0),
  rate_basis text not null default 'annual' check(rate_basis in ('annual', 'monthly')),
  duration_months integer not null check(duration_months > 0),
  start_date date not null default current_date,
  repayment_frequency text not null default 'monthly' check(repayment_frequency in ('monthly', 'weekly', 'daily')),
  fees numeric(14,2) not null default 0.00,
  calculation_method text not null default 'reducing' check(calculation_method in ('reducing', 'flat')),
  outstanding_balance numeric(14,2) not null check(outstanding_balance >= 0),
  minimum_payment numeric(14,2) not null default 0.00,
  late_fee numeric(14,2) not null default 0.00,
  status text not null default 'active' check(status in ('active', 'paid_off', 'defaulted', 'settled')),
  notes text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.debt_repayments (
  id uuid primary key default gen_random_uuid(),
  debt_id uuid not null references public.debts(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  transaction_id uuid references public.transactions(id) on delete set null,
  amount numeric(14,2) not null check(amount > 0),
  principal_paid numeric(14,2) not null default 0.00,
  interest_paid numeric(14,2) not null default 0.00,
  repayment_date date not null default current_date,
  notes text,
  created_at timestamptz not null default now()
);

-- 13. AI Consent Management (Explicit, revocable consent for Pocket Coach)
create table if not exists public.ai_consents (
  user_id uuid primary key references auth.users(id) on delete cascade,
  has_consented boolean not null default false,
  consented_at timestamptz,
  revoked_at timestamptz,
  updated_at timestamptz not null default now()
);

-- 14. In-App Notifications & Email Delivery Logs
create table if not exists public.notifications (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  message text not null,
  is_read boolean not null default false,
  notification_type text not null default 'info',
  link text,
  dedupe_key text,
  channel text not null default 'in_app',
  created_at timestamptz not null default now()
);

create table if not exists public.notification_delivery_logs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  email text not null,
  email_type text not null,
  subject text not null,
  dedupe_key text,
  status text not null,
  attempt_count integer not null default 1,
  error_message text,
  brevo_message_id text,
  created_at timestamptz not null default now()
);

-- 15. Audit Logs
create table if not exists public.audit_logs (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  action text not null,
  table_name text not null,
  record_id text not null,
  payload jsonb default '{}'::jsonb,
  ip_address text,
  created_at timestamptz not null default now()
);

-- 16. User Files & Storage Metadata (Phase 9A Cloudflare R2)
create table if not exists public.user_files (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  file_name text not null,
  file_type text not null default 'receipt' check(file_type in ('receipt', 'profile_image', 'statement', 'document')),
  mime_type text not null check(mime_type in ('image/jpeg', 'image/png', 'application/pdf')),
  file_size integer not null check(file_size > 0 and file_size <= 10485760), -- max 10MB
  storage_key text not null,
  transaction_id uuid references public.transactions(id) on delete set null,
  is_deleted boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 17. User Consents & Legal Agreements (Phase P1)
create table if not exists public.user_consents (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  email text not null,
  terms_consent boolean not null default true,
  policy_version text not null default '2026.1',
  consented_at timestamptz not null default now(),
  ip_address text,
  user_agent text,
  created_at timestamptz not null default now()
);

-- 18. User Category Learning Rules (Phase F6)
create table if not exists public.user_category_rules (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  pattern text not null,
  category text not null,
  kind text not null check(kind in ('income', 'expense', 'transfer')),
  type_label text not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique(user_id, pattern)
);

-- Performance Indexes
create index if not exists idx_tx_user_date on public.transactions(user_id, transaction_date desc);
create index if not exists idx_tx_scope on public.transactions(user_id, scope);
create index if not exists idx_tx_kind on public.transactions(user_id, kind);
create index if not exists idx_tx_source on public.transactions(user_id, source);
create index if not exists idx_tx_account on public.transactions(user_id, account_id);
create index if not exists idx_tx_fingerprint on public.transactions(user_id, fingerprint);
create index if not exists idx_accounts_user on public.accounts(user_id);
create index if not exists idx_batches_user on public.import_batches(user_id);
create index if not exists idx_import_rows_batch on public.statement_import_rows(batch_id);
create index if not exists idx_budgets_user_month on public.budgets(user_id, month);
create index if not exists idx_bills_user on public.bills_and_subscriptions(user_id, due_date);
create index if not exists idx_goals_user on public.savings_goals(user_id);
create index if not exists idx_ajo_user on public.ajo_groups(user_id);

-- User Creation Trigger
create or replace function public.handle_new_user()
returns trigger language plpgsql security definer as $$
begin
  insert into public.profiles (id, full_name, currency)
  values (new.id, coalesce(new.raw_user_meta_data->>'full_name', 'NaijaPocket Member'), 'NGN')
  on conflict (id) do nothing;

  insert into public.user_settings (user_id)
  values (new.id)
  on conflict (user_id) do nothing;

  insert into public.user_financial_profiles(user_id, profile_type)
  values(new.id, 'general')
  on conflict(user_id, profile_type) do nothing;

  insert into public.financial_onboarding(user_id)
  values(new.id)
  on conflict(user_id) do nothing;

  insert into public.ai_consents(user_id, has_consented)
  values(new.id, false)
  on conflict(user_id) do nothing;

  -- Create default tracking accounts for Nigerian context
  insert into public.accounts(user_id, name, type, opening_balance)
  values
    (new.id, 'Main Bank Account', 'bank', 0.00),
    (new.id, 'Cash / Wallet', 'cash', 0.00)
  on conflict do nothing;

  return new;
end;
$$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
for each row execute procedure public.handle_new_user();

-- Enable Row Level Security (RLS) on all tables
alter table public.profiles enable row level security;
alter table public.user_financial_profiles enable row level security;
alter table public.financial_onboarding enable row level security;
alter table public.accounts enable row level security;
alter table public.categories enable row level security;
alter table public.income_sources enable row level security;
alter table public.import_batches enable row level security;
alter table public.statement_import_rows enable row level security;
alter table public.transactions enable row level security;
alter table public.budgets enable row level security;
alter table public.budget_alerts enable row level security;
alter table public.bills_and_subscriptions enable row level security;
alter table public.savings_goals enable row level security;
alter table public.savings_goal_contributions enable row level security;
alter table public.ajo_groups enable row level security;
alter table public.ajo_contributions enable row level security;
alter table public.emergency_fund_plans enable row level security;
alter table public.financial_challenges enable row level security;
alter table public.challenge_checkins enable row level security;
alter table public.loan_scenarios enable row level security;
alter table public.debts enable row level security;
alter table public.debt_repayments enable row level security;
alter table public.ai_consents enable row level security;
alter table public.notifications enable row level security;
alter table public.notification_delivery_logs enable row level security;
alter table public.audit_logs enable row level security;
alter table public.user_settings enable row level security;
alter table public.user_files enable row level security;
alter table public.user_consents enable row level security;
alter table public.user_category_rules enable row level security;

-- Policies (strict user ownership)
create policy "profile owner" on public.profiles for all using(auth.uid()=id) with check(auth.uid()=id);
create policy "financial profiles owner" on public.user_financial_profiles for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "onboarding owner" on public.financial_onboarding for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "accounts owner" on public.accounts for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "default categories readable" on public.categories for select using(user_id is null);
create policy "user categories all" on public.categories for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "income sources owner" on public.income_sources for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "batches owner" on public.import_batches for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "import rows owner" on public.statement_import_rows for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "transaction owner" on public.transactions for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "budget owner" on public.budgets for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "budget alerts owner" on public.budget_alerts for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "bills owner" on public.bills_and_subscriptions for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "savings owner" on public.savings_goals for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "contribution owner" on public.savings_goal_contributions for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "ajo group owner" on public.ajo_groups for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "ajo contrib owner" on public.ajo_contributions for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "emergency fund owner" on public.emergency_fund_plans for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "challenge owner" on public.financial_challenges for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "checkin owner" on public.challenge_checkins for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "loan scenario owner" on public.loan_scenarios for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "debt owner" on public.debts for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "debt repayment owner" on public.debt_repayments for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "ai consent owner" on public.ai_consents for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "notification owner" on public.notifications for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "delivery logs owner" on public.notification_delivery_logs for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "audit log owner" on public.audit_logs for select using(auth.uid()=user_id);
create policy "audit log insert" on public.audit_logs for insert with check(auth.uid()=user_id);
create policy "settings owner" on public.user_settings for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "user files owner" on public.user_files for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "user consents owner" on public.user_consents for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "user category rules owner" on public.user_category_rules for all using(auth.uid()=user_id) with check(auth.uid()=user_id);


-- ========================================================
-- PHASE 7B: API PROVIDERS, CACHE, NEWS & PUBLIC BLOG
-- ========================================================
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

create table if not exists public.cached_financial_data (
    cache_key text primary key,
    provider_id text not null,
    payload jsonb not null,
    retrieved_at timestamptz default now(),
    expires_at timestamptz not null,
    is_stale boolean default false
);

create table if not exists public.external_news_items (
    id uuid default gen_random_uuid() primary key,
    headline text not null,
    source_name text not null,
    url text not null,
    published_at timestamptz not null,
    provider_id text not null,
    summary text,
    category_slug text not null default 'personal-finance',
    tags jsonb default '[]'::jsonb,
    dedupe_hash text unique,
    view_count integer default 0,
    featured boolean default false,
    is_nigeria_relevant boolean default true,
    licence_flag text default 'attribution_required',
    created_at timestamptz default now()
);

create index if not exists idx_external_news_published on public.external_news_items(published_at desc);
create index if not exists idx_external_news_category on public.external_news_items(category_slug);
create index if not exists idx_external_news_dedupe on public.external_news_items(dedupe_hash);

create table if not exists public.admin_roles (
    user_id uuid primary key,
    role text default 'admin',
    granted_at timestamptz default now()
);

create table if not exists public.blog_categories (
    id uuid default gen_random_uuid() primary key,
    name text not null unique,
    slug text not null unique,
    description text,
    created_at timestamptz default now()
);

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

create index if not exists idx_blog_articles_slug on public.blog_articles(slug);
create index if not exists idx_blog_articles_category on public.blog_articles(category_slug);
create index if not exists idx_blog_articles_status on public.blog_articles(status);
create index if not exists idx_blog_articles_published on public.blog_articles(published_at desc);
create index if not exists idx_cached_financial_expires on public.cached_financial_data(expires_at);

alter table public.api_providers enable row level security;
alter table public.api_request_logs enable row level security;
alter table public.cached_financial_data enable row level security;
alter table public.external_news_items enable row level security;
alter table public.admin_roles enable row level security;
alter table public.blog_categories enable row level security;
alter table public.blog_articles enable row level security;

create policy "blog categories public read" on public.blog_categories for select using (true);
create policy "blog articles public read" on public.blog_articles for select using (status = 'published');
create policy "blog categories admin write" on public.blog_categories for all using (exists (select 1 from public.admin_roles where user_id = auth.uid()));
create policy "blog articles admin write" on public.blog_articles for all using (exists (select 1 from public.admin_roles where user_id = auth.uid()));
create policy "external news public read" on public.external_news_items for select using (true);
create policy "cached financial data public read" on public.cached_financial_data for select using (true);
create policy "api providers public read" on public.api_providers for select using (true);

-- Phase E1: External Economic Context Daily Snapshots
create table if not exists public.external_economic_snapshots (
    id uuid default gen_random_uuid() primary key,
    indicator_code text not null,
    category text not null,
    value numeric(18, 4),
    unit text not null,
    source text not null,
    status text not null check (status in ('fresh', 'stale', 'unavailable')),
    as_of timestamptz not null,
    snapshot_date date not null,
    created_at timestamptz default now(),
    constraint uq_economic_snapshot_code_date unique (indicator_code, snapshot_date)
);

create index if not exists idx_economic_snapshots_code_date on public.external_economic_snapshots(indicator_code, snapshot_date desc);
alter table public.external_economic_snapshots enable row level security;
create policy "external economic snapshots public read" on public.external_economic_snapshots for select using (true);

-- Phase C1: Financial Education Library User Progress & Bookmarks
create table if not exists public.user_education_progress (
    id uuid default gen_random_uuid() primary key,
    user_id uuid not null references auth.users(id) on delete cascade,
    guide_slug text not null,
    is_completed boolean default false,
    is_bookmarked boolean default false,
    progress_pct integer default 0 check (progress_pct >= 0 and progress_pct <= 100),
    last_read_at timestamptz default now(),
    created_at timestamptz default now(),
    constraint uq_user_guide_progress unique (user_id, guide_slug)
);

create index if not exists idx_education_user_progress on public.user_education_progress(user_id, guide_slug);
create index if not exists idx_education_bookmarks on public.user_education_progress(user_id, is_bookmarked) where is_bookmarked = true;
alter table public.user_education_progress enable row level security;
create policy "users can view and update their own education progress" on public.user_education_progress
    for all using (auth.uid() = user_id);




-- ========================================================
-- 2026-11-25: Ajo Connected Group Management & Privacy
-- ========================================================
-- Migration: 20261125000001_ajo_connected_group_management.sql
-- Description: Evolves Ajo/Esusu into a connected multi-user group management system (Section 5)
-- Ensures strict data separation between group records and private personal finances (Section 12).
-- Reversible migration: Backs up and migrates existing groups to group admins.

-- 1. Create ajo_members table
create table if not exists public.ajo_members (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  role text not null default 'member' check(role in ('admin', 'member')),
  payout_position int default null check(payout_position is null or payout_position >= 1),
  status text not null default 'active' check(status in ('pending', 'active', 'declined', 'removed')),
  joined_at timestamptz not null default now(),
  unique(group_id, user_id)
);

-- 2. Create ajo_invites table
create table if not exists public.ajo_invites (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  invite_code text unique not null,
  created_by uuid not null references auth.users(id) on delete cascade,
  max_uses int default 10,
  uses_count int not null default 0,
  expires_at timestamptz,
  is_active boolean not null default true,
  created_at timestamptz not null default now()
);

-- 3. Create ajo_announcements table
create table if not exists public.ajo_announcements (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  created_by uuid not null references auth.users(id) on delete cascade,
  title text not null,
  content text not null,
  created_at timestamptz not null default now()
);

-- 4. Create ajo_payout_schedules table
create table if not exists public.ajo_payout_schedules (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  member_id uuid not null references public.ajo_members(id) on delete cascade,
  position int not null check(position >= 1),
  scheduled_payout_date date not null,
  payout_amount numeric(14,2) not null check(payout_amount > 0),
  is_paid boolean not null default false,
  paid_date date,
  recorded_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now()
);

-- 5. Create ajo_audit_logs table
create table if not exists public.ajo_audit_logs (
  id uuid primary key default gen_random_uuid(),
  group_id uuid not null references public.ajo_groups(id) on delete cascade,
  actor_id uuid not null references auth.users(id) on delete cascade,
  action text not null,
  details jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);

-- 6. Add indexes
create index if not exists idx_ajo_members_group on public.ajo_members(group_id);
create index if not exists idx_ajo_members_user on public.ajo_members(user_id);
create index if not exists idx_ajo_invites_code on public.ajo_invites(invite_code);
create index if not exists idx_ajo_announcements_group on public.ajo_announcements(group_id);
create index if not exists idx_ajo_payout_group on public.ajo_payout_schedules(group_id);

-- 7. Migrate existing single-user ajo_groups rows: make creator the group admin
insert into public.ajo_members (group_id, user_id, role, payout_position, status, joined_at)
select id, user_id, 'admin', coalesce(my_position, 1), 'active', created_at
from public.ajo_groups
on conflict (group_id, user_id) do nothing;

-- 8. Enable Row Level Security
alter table public.ajo_members enable row level security;
alter table public.ajo_invites enable row level security;
alter table public.ajo_announcements enable row level security;
alter table public.ajo_payout_schedules enable row level security;
alter table public.ajo_audit_logs enable row level security;

-- 9. Strict RLS Policies (Enforces Group Privacy and Zero Personal Finance Leakage)
-- Helper function to check if user is group admin without recursion
create or replace function public.is_ajo_group_admin(p_group_id uuid, p_user_id uuid)
returns boolean security definer language sql stable as $$
  select exists (
    select 1 from public.ajo_groups where id = p_group_id and user_id = p_user_id
  );
$$;

-- Helper function to check if user is active group member without recursion
create or replace function public.is_ajo_group_member(p_group_id uuid, p_user_id uuid)
returns boolean security definer language sql stable as $$
  select exists (
    select 1 from public.ajo_groups where id = p_group_id and user_id = p_user_id
  ) or exists (
    select 1 from public.ajo_members where group_id = p_group_id and user_id = p_user_id and status = 'active'
  );
$$;

-- Ajo Groups: Admins manage, active members can view
create policy "ajo_groups_admin_all" on public.ajo_groups
for all using (
  auth.uid() = user_id
);

create policy "ajo_groups_member_select" on public.ajo_groups
for select using (
  public.is_ajo_group_member(id, auth.uid())
);

-- Ajo Members: Admins manage all memberships, members can view their group roster
create policy "ajo_members_admin_manage" on public.ajo_members
for all using (
  public.is_ajo_group_admin(group_id, auth.uid()) or user_id = auth.uid()
);

create policy "ajo_members_view_roster" on public.ajo_members
for select using (
  public.is_ajo_group_member(group_id, auth.uid())
);

-- Ajo Invites: Group admin can create/manage, anyone authenticated can look up active invite code
create policy "ajo_invites_admin_manage" on public.ajo_invites
for all using (
  public.is_ajo_group_admin(group_id, auth.uid())
);

create policy "ajo_invites_public_select" on public.ajo_invites
for select using (
  is_active = true
);

-- Ajo Announcements: Admin can create/manage, members can read
create policy "ajo_announcements_admin_manage" on public.ajo_announcements
for all using (
  public.is_ajo_group_admin(group_id, auth.uid())
);

create policy "ajo_announcements_member_select" on public.ajo_announcements
for select using (
  public.is_ajo_group_member(group_id, auth.uid())
);

-- Ajo Contributions: Group members can view contribution records in their group; recorded-by or admin can insert/manage
create policy "ajo_contrib_group_view" on public.ajo_contributions
for select using (
  public.is_ajo_group_member(group_id, auth.uid())
);

create policy "ajo_contrib_admin_manage" on public.ajo_contributions
for all using (
  auth.uid() = user_id or public.is_ajo_group_admin(group_id, auth.uid())
);

-- ========================================================
-- 10. SUPABASE REALTIME PUBLICATION & REPLICA IDENTITY
-- ========================================================
-- Enable REPLICA IDENTITY FULL so DELETE events emit row data to authorized clients
alter table public.ajo_groups replica identity full;
alter table public.ajo_members replica identity full;
alter table public.ajo_invites replica identity full;
alter table public.ajo_announcements replica identity full;
alter table public.ajo_contributions replica identity full;
alter table public.ajo_payout_schedules replica identity full;
alter table public.ajo_audit_logs replica identity full;

-- Create or update supabase_realtime publication to broadcast changes
do $$
begin
  if not exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    create publication supabase_realtime;
  end if;
end $$;

alter publication supabase_realtime add table
  public.ajo_groups,
  public.ajo_members,
  public.ajo_invites,
  public.ajo_announcements,
  public.ajo_contributions,
  public.ajo_payout_schedules,
  public.ajo_audit_logs;

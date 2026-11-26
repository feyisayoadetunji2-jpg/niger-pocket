-- Migration: Financial Data Collection Module (Accounts, Cash, Transfers, Reconciliation, Statement Imports)

-- 1. Guided Financial Onboarding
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

-- 2. Tracking Accounts (Manual records only - no bank connections)
create table if not exists public.accounts (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  type text not null check(type in ('bank', 'cash', 'savings', 'business_cash', 'other')),
  currency text not null default 'NGN',
  opening_balance numeric(14,2) not null default 0.00,
  is_archived boolean not null default false,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

-- 3. Statement Import Batches & Staging Rows (Phase 9B)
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

-- 4. Extend Transactions Table
alter table public.transactions
  add column if not exists account_id uuid references public.accounts(id) on delete set null,
  add column if not exists destination_account_id uuid references public.accounts(id) on delete set null,
  add column if not exists linked_transaction_id uuid references public.transactions(id) on delete set null,
  add column if not exists source text not null default 'manual',
  add column if not exists fingerprint text,
  add column if not exists import_batch_id uuid references public.import_batches(id) on delete set null,
  add column if not exists source_reference text,
  add column if not exists is_reconciled boolean not null default false,
  add column if not exists status text not null default 'approved';

-- Drop existing check on kind and update with new supported types
alter table public.transactions drop constraint if exists transactions_kind_check;
alter table public.transactions add constraint transactions_kind_check check(kind in ('income','expense','transfer','savings_contribution','refund','adjustment'));

alter table public.transactions drop constraint if exists transactions_source_check;
alter table public.transactions add constraint transactions_source_check check(source in ('manual','statement_import','cash','system_adjustment'));

alter table public.transactions drop constraint if exists transactions_status_check;
alter table public.transactions add constraint transactions_status_check check(status in ('pending_review', 'approved', 'excluded'));

-- 5. Indexes
create index if not exists idx_accounts_user on public.accounts(user_id);
create index if not exists idx_batches_user on public.import_batches(user_id);
create index if not exists idx_import_rows_batch on public.statement_import_rows(batch_id);
create index if not exists idx_tx_source on public.transactions(user_id, source);
create index if not exists idx_tx_account on public.transactions(user_id, account_id);
create index if not exists idx_tx_fingerprint on public.transactions(user_id, fingerprint);

-- 6. Row Level Security
alter table public.financial_onboarding enable row level security;
alter table public.accounts enable row level security;
alter table public.import_batches enable row level security;
alter table public.statement_import_rows enable row level security;

create policy "onboarding owner" on public.financial_onboarding for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "accounts owner" on public.accounts for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "batches owner" on public.import_batches for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "import rows owner" on public.statement_import_rows for all using(auth.uid()=user_id) with check(auth.uid()=user_id);


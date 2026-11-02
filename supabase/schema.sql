create extension if not exists pgcrypto;

create table if not exists public.profiles (
 id uuid primary key references auth.users(id) on delete cascade,
 full_name text default '',
 currency text not null default 'NGN',
 created_at timestamptz not null default now()
);
create table if not exists public.categories (
 id uuid primary key default gen_random_uuid(),
 name text unique not null,
 kind text not null check(kind in ('income','expense')),
 icon text default 'circle'
);
create table if not exists public.transactions (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null references auth.users(id) on delete cascade,
 kind text not null check(kind in ('income','expense')),
 amount numeric(14,2) not null check(amount > 0),
 category text not null,
 description text default '',
 transaction_date date not null default current_date,
 created_at timestamptz not null default now()
);
create table if not exists public.budgets (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null references auth.users(id) on delete cascade,
 category text not null,
 amount numeric(14,2) not null check(amount > 0),
 month date not null,
 unique(user_id,category,month)
);
create table if not exists public.savings_goals (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null references auth.users(id) on delete cascade,
 name text not null,
 target_amount numeric(14,2) not null check(target_amount > 0),
 current_amount numeric(14,2) not null default 0 check(current_amount >= 0),
 target_date date,
 created_at timestamptz not null default now()
);
create table if not exists public.notifications (
 id uuid primary key default gen_random_uuid(),
 user_id uuid not null references auth.users(id) on delete cascade,
 title text not null, body text not null,
 is_read boolean not null default false,
 created_at timestamptz not null default now()
);
create table if not exists public.user_settings (
 user_id uuid primary key references auth.users(id) on delete cascade,
 currency text not null default 'NGN',
 email_monthly_summary boolean not null default true
);

create or replace function public.handle_new_user()
returns trigger language plpgsql security definer set search_path=''
as $$
begin
 insert into public.profiles(id,full_name)
 values(new.id,coalesce(new.raw_user_meta_data->>'full_name',''))
 on conflict(id) do nothing;
 insert into public.user_settings(user_id) values(new.id)
 on conflict(user_id) do nothing;
 return new;
end;
$$;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users
for each row execute procedure public.handle_new_user();

alter table public.profiles enable row level security;
alter table public.categories enable row level security;
alter table public.transactions enable row level security;
alter table public.budgets enable row level security;
alter table public.savings_goals enable row level security;
alter table public.notifications enable row level security;
alter table public.user_settings enable row level security;

create policy "profile owner" on public.profiles for all using(auth.uid()=id) with check(auth.uid()=id);
create policy "categories readable" on public.categories for select using(true);
create policy "transaction owner" on public.transactions for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "budget owner" on public.budgets for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "savings owner" on public.savings_goals for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "notification owner" on public.notifications for all using(auth.uid()=user_id) with check(auth.uid()=user_id);
create policy "settings owner" on public.user_settings for all using(auth.uid()=user_id) with check(auth.uid()=user_id);

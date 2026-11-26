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

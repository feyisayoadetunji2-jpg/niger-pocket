-- Migration: Ajo Security Hardening, SECURITY DEFINER Functions & Email Outbox
-- Date: 2026-11-26

-- 1. Email Outbox Table
CREATE TABLE IF NOT EXISTS public.email_outbox (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id uuid NOT NULL,
  email text NOT NULL,
  email_type text NOT NULL,
  subject text NOT NULL,
  html_content text NOT NULL,
  dedupe_key text,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'sent', 'failed', 'skipped')),
  attempt_count integer NOT NULL DEFAULT 0,
  max_retries integer NOT NULL DEFAULT 3,
  next_retry_at timestamptz DEFAULT now(),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  sent_at timestamptz
);

ALTER TABLE public.email_outbox ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS email_outbox_owner ON public.email_outbox;
CREATE POLICY email_outbox_owner ON public.email_outbox
  FOR SELECT TO authenticated
  USING (auth.uid() = user_id);

GRANT ALL ON public.email_outbox TO authenticated;

-- 2. Ajo Join Requests Table
CREATE TABLE IF NOT EXISTS public.ajo_join_requests (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id uuid NOT NULL REFERENCES public.ajo_groups(id) ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES auth.users(id) ON DELETE CASCADE,
  note text,
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
  reviewed_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (group_id, user_id)
);

ALTER TABLE public.ajo_join_requests ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ajo_join_requests_user ON public.ajo_join_requests;
CREATE POLICY ajo_join_requests_user ON public.ajo_join_requests
  FOR SELECT TO authenticated
  USING (auth.uid() = user_id OR is_ajo_group_admin(group_id, auth.uid()));

DROP POLICY IF EXISTS ajo_join_requests_insert ON public.ajo_join_requests;
CREATE POLICY ajo_join_requests_insert ON public.ajo_join_requests
  FOR INSERT TO authenticated
  WITH CHECK (auth.uid() = user_id);

GRANT ALL ON public.ajo_join_requests TO authenticated;

-- 3. Ajo Activity Feed (Public for group members; raw audit logs are admin only)
CREATE TABLE IF NOT EXISTS public.ajo_activity_feed (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  group_id uuid NOT NULL REFERENCES public.ajo_groups(id) ON DELETE CASCADE,
  actor_id uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  event_type text NOT NULL,
  summary text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.ajo_activity_feed ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS ajo_activity_feed_member_select ON public.ajo_activity_feed;
CREATE POLICY ajo_activity_feed_member_select ON public.ajo_activity_feed
  FOR SELECT TO authenticated
  USING (is_ajo_group_member(group_id, auth.uid()));

GRANT SELECT ON public.ajo_activity_feed TO authenticated;

-- 4. Audit logs are ADMIN ONLY
DROP POLICY IF EXISTS ajo_audit_logs_select ON public.ajo_audit_logs;
CREATE POLICY ajo_audit_logs_select ON public.ajo_audit_logs
  FOR SELECT TO authenticated
  USING (is_ajo_group_admin(group_id, auth.uid()));

-- 5. Contributions void / reversal fields
ALTER TABLE public.ajo_contributions
  ADD COLUMN IF NOT EXISTS is_voided boolean NOT NULL DEFAULT false,
  ADD COLUMN IF NOT EXISTS void_reason text,
  ADD COLUMN IF NOT EXISTS voided_by uuid REFERENCES auth.users(id) ON DELETE SET NULL,
  ADD COLUMN IF NOT EXISTS voided_at timestamptz,
  ADD COLUMN IF NOT EXISTS confirmation_status text NOT NULL DEFAULT 'confirmed' CHECK (confirmation_status IN ('pending_confirmation', 'confirmed', 'rejected'));

-- Drop existing contribution policies
DO $$
DECLARE
  pol record;
BEGIN
  FOR pol IN SELECT policyname FROM pg_policies WHERE tablename = 'ajo_contributions' LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.ajo_contributions', pol.policyname);
  END LOOP;
END
$$;

-- Member select contributions in group
CREATE POLICY ajo_contrib_select ON public.ajo_contributions
  FOR SELECT TO authenticated
  USING (is_ajo_group_member(group_id, auth.uid()));

-- Insert: Admin can record confirmed contributions; members can submit self-report needing confirmation
CREATE POLICY ajo_contrib_insert ON public.ajo_contributions
  FOR INSERT TO authenticated
  WITH CHECK (
    is_ajo_group_admin(group_id, auth.uid()) OR
    (auth.uid() = user_id AND is_ajo_group_member(group_id, auth.uid()) AND confirmation_status = 'pending_confirmation')
  );

-- Update: Admins can confirm or void entries. NO HARD DELETE ALLOWED
CREATE POLICY ajo_contrib_admin_update ON public.ajo_contributions
  FOR UPDATE TO authenticated
  USING (is_ajo_group_admin(group_id, auth.uid()))
  WITH CHECK (is_ajo_group_admin(group_id, auth.uid()));

-- NOTE: No DELETE policy is created on ajo_contributions! Direct DELETE is completely blocked by RLS.

-- 6. Ajo Groups: assigned additional admins can edit settings; owner-only for delete / ownership transfer
DO $$
DECLARE
  pol record;
BEGIN
  FOR pol IN SELECT policyname FROM pg_policies WHERE tablename = 'ajo_groups' LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.ajo_groups', pol.policyname);
  END LOOP;
END
$$;

-- Owner has full control including DELETE
CREATE POLICY ajo_groups_owner_all ON public.ajo_groups
  FOR ALL TO authenticated
  USING (auth.uid() = user_id)
  WITH CHECK (auth.uid() = user_id);

-- Assigned admins can UPDATE group settings
CREATE POLICY ajo_groups_admin_update ON public.ajo_groups
  FOR UPDATE TO authenticated
  USING (is_ajo_group_admin(id, auth.uid()))
  WITH CHECK (is_ajo_group_admin(id, auth.uid()));

-- Members can SELECT group
CREATE POLICY ajo_groups_member_select ON public.ajo_groups
  FOR SELECT TO authenticated
  USING (is_ajo_group_member(id, auth.uid()));

-- 7. Ajo Members: direct INSERT/UPDATE/DELETE blocked for normal members
DO $$
DECLARE
  pol record;
BEGIN
  FOR pol IN SELECT policyname FROM pg_policies WHERE tablename = 'ajo_members' LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON public.ajo_members', pol.policyname);
  END LOOP;
END
$$;

CREATE POLICY ajo_members_select ON public.ajo_members
  FOR SELECT TO authenticated
  USING (is_ajo_group_member(group_id, auth.uid()));

CREATE POLICY ajo_members_admin_manage ON public.ajo_members
  FOR ALL TO authenticated
  USING (is_ajo_group_admin(group_id, auth.uid()))
  WITH CHECK (is_ajo_group_admin(group_id, auth.uid()));

-- 8. SECURITY DEFINER Functions with search_path and auth.uid()

-- 8a. Redeem Invite
CREATE OR REPLACE FUNCTION public.ajo_redeem_invite(
  p_invite_code text,
  p_payout_position integer DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_acting_user uuid := auth.uid();
  v_invite record;
  v_group record;
  v_member_count integer;
  v_existing_member record;
BEGIN
  IF v_acting_user IS NULL THEN
    RETURN jsonb_build_object('success', false, 'error', 'Authentication required');
  END IF;

  SELECT * INTO v_invite FROM public.ajo_invites WHERE invite_code = p_invite_code AND is_active = true;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Invalid or inactive invite code');
  END IF;

  IF v_invite.expires_at IS NOT NULL AND v_invite.expires_at < now() THEN
    RETURN jsonb_build_object('success', false, 'error', 'Invite code has expired');
  END IF;

  IF v_invite.max_uses IS NOT NULL AND v_invite.uses_count >= v_invite.max_uses THEN
    RETURN jsonb_build_object('success', false, 'error', 'Invite code usage limit reached');
  END IF;

  SELECT * INTO v_group FROM public.ajo_groups WHERE id = v_invite.group_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Group not found');
  END IF;

  SELECT * INTO v_existing_member FROM public.ajo_members WHERE group_id = v_group.id AND user_id = v_acting_user;
  IF FOUND THEN
    IF v_existing_member.status = 'active' THEN
      RETURN jsonb_build_object('success', false, 'error', 'User is already an active member');
    ELSE
      UPDATE public.ajo_members
      SET status = 'active', role = 'member', joined_at = now()
      WHERE id = v_existing_member.id;

      UPDATE public.ajo_invites
      SET uses_count = uses_count + 1, is_active = (uses_count + 1 < COALESCE(max_uses, 999999))
      WHERE id = v_invite.id;

      INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
      VALUES (v_group.id, v_acting_user, 'member_joined', 'A member rejoined the group via invite code');

      RETURN jsonb_build_object('success', true, 'group_id', v_group.id, 'reactivated', true);
    END IF;
  END IF;

  SELECT count(*) INTO v_member_count FROM public.ajo_members WHERE group_id = v_group.id AND status = 'active';
  IF v_member_count >= v_group.total_members THEN
    RETURN jsonb_build_object('success', false, 'error', 'Group has reached maximum member capacity');
  END IF;

  INSERT INTO public.ajo_members (group_id, user_id, role, payout_position, status, joined_at)
  VALUES (v_group.id, v_acting_user, 'member', COALESCE(p_payout_position, v_member_count + 1), 'active', now());

  UPDATE public.ajo_invites
  SET uses_count = uses_count + 1, is_active = (uses_count + 1 < COALESCE(max_uses, 999999))
  WHERE id = v_invite.id;

  INSERT INTO public.ajo_audit_logs (group_id, actor_id, action, details)
  VALUES (v_group.id, v_acting_user, 'member_joined', jsonb_build_object('invite_code', p_invite_code, 'user_id', v_acting_user));

  INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
  VALUES (v_group.id, v_acting_user, 'member_joined', 'A new member joined the group via invite code');

  RETURN jsonb_build_object('success', true, 'group_id', v_group.id);
END;
$$;

-- 8b. Submit Join Request
CREATE OR REPLACE FUNCTION public.ajo_submit_join_request(
  p_group_id uuid,
  p_note text DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_acting_user uuid := auth.uid();
  v_group record;
  v_existing_member record;
BEGIN
  IF v_acting_user IS NULL THEN
    RETURN jsonb_build_object('success', false, 'error', 'Authentication required');
  END IF;

  SELECT * INTO v_group FROM public.ajo_groups WHERE id = p_group_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Group not found');
  END IF;

  SELECT * INTO v_existing_member FROM public.ajo_members WHERE group_id = p_group_id AND user_id = v_acting_user AND status = 'active';
  IF FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'User is already an active member');
  END IF;

  INSERT INTO public.ajo_join_requests (group_id, user_id, note, status)
  VALUES (p_group_id, v_acting_user, p_note, 'pending')
  ON CONFLICT (group_id, user_id) DO UPDATE SET status = 'pending', note = EXCLUDED.note, created_at = now();

  INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
  VALUES (p_group_id, v_acting_user, 'join_requested', 'A user submitted a join request to the group');

  RETURN jsonb_build_object('success', true, 'group_id', p_group_id);
END;
$$;

-- 8c. Review Join Request (Admin Only)
CREATE OR REPLACE FUNCTION public.ajo_review_join_request(
  p_request_id uuid,
  p_decision text, -- 'approved' or 'rejected'
  p_payout_position integer DEFAULT NULL
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_acting_admin uuid := auth.uid();
  v_req record;
  v_group record;
  v_member_count integer;
BEGIN
  IF v_acting_admin IS NULL THEN
    RETURN jsonb_build_object('success', false, 'error', 'Authentication required');
  END IF;

  SELECT * INTO v_req FROM public.ajo_join_requests WHERE id = p_request_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Join request not found');
  END IF;

  IF NOT public.is_ajo_group_admin(v_req.group_id, v_acting_admin) THEN
    RETURN jsonb_build_object('success', false, 'error', 'Only group admin can review join requests');
  END IF;

  IF p_decision = 'rejected' THEN
    UPDATE public.ajo_join_requests
    SET status = 'rejected', reviewed_by = v_acting_admin, reviewed_at = now()
    WHERE id = p_request_id;

    RETURN jsonb_build_object('success', true, 'status', 'rejected');
  ELSIF p_decision = 'approved' THEN
    SELECT * INTO v_group FROM public.ajo_groups WHERE id = v_req.group_id;
    SELECT count(*) INTO v_member_count FROM public.ajo_members WHERE group_id = v_group.id AND status = 'active';

    IF v_member_count >= v_group.total_members THEN
      RETURN jsonb_build_object('success', false, 'error', 'Group has reached maximum member capacity');
    END IF;

    -- Add member
    INSERT INTO public.ajo_members (group_id, user_id, role, payout_position, status, joined_at)
    VALUES (v_req.group_id, v_req.user_id, 'member', COALESCE(p_payout_position, v_member_count + 1), 'active', now())
    ON CONFLICT (group_id, user_id) DO UPDATE SET status = 'active', role = 'member';

    UPDATE public.ajo_join_requests
    SET status = 'approved', reviewed_by = v_acting_admin, reviewed_at = now()
    WHERE id = p_request_id;

    INSERT INTO public.ajo_audit_logs (group_id, actor_id, action, details)
    VALUES (v_req.group_id, v_acting_admin, 'join_request_approved', jsonb_build_object('target_user_id', v_req.user_id));

    INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
    VALUES (v_req.group_id, v_acting_admin, 'member_joined', 'An admin approved a pending join request');

    RETURN jsonb_build_object('success', true, 'status', 'approved');
  ELSE
    RETURN jsonb_build_object('success', false, 'error', 'Invalid decision. Must be approved or rejected');
  END IF;
END;
$$;

-- 8d. Remove Member (Admin Only)
CREATE OR REPLACE FUNCTION public.ajo_remove_member(
  p_group_id uuid,
  p_target_user_id uuid,
  p_reason text DEFAULT 'Removed by admin'
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_acting_admin uuid := auth.uid();
BEGIN
  IF v_acting_admin IS NULL THEN
    RETURN jsonb_build_object('success', false, 'error', 'Authentication required');
  END IF;

  IF NOT public.is_ajo_group_admin(p_group_id, v_acting_admin) THEN
    RETURN jsonb_build_object('success', false, 'error', 'Only group admin can remove members');
  END IF;

  IF v_acting_admin = p_target_user_id THEN
    RETURN jsonb_build_object('success', false, 'error', 'Admin cannot remove themselves from group');
  END IF;

  UPDATE public.ajo_members
  SET status = 'removed'
  WHERE group_id = p_group_id AND user_id = p_target_user_id;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Member not found in group');
  END IF;

  INSERT INTO public.ajo_audit_logs (group_id, actor_id, action, details)
  VALUES (p_group_id, v_acting_admin, 'member_removed', jsonb_build_object('target_user_id', p_target_user_id, 'reason', p_reason));

  INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
  VALUES (p_group_id, v_acting_admin, 'member_removed', 'A member was removed from the group');

  RETURN jsonb_build_object('success', true);
END;
$$;

-- 8e. Void Contribution (Admin Only - Reversal instead of Hard Delete)
CREATE OR REPLACE FUNCTION public.ajo_void_contribution(
  p_contribution_id uuid,
  p_reason text
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = public, pg_temp
AS $$
DECLARE
  v_acting_admin uuid := auth.uid();
  v_contrib record;
BEGIN
  IF v_acting_admin IS NULL THEN
    RETURN jsonb_build_object('success', false, 'error', 'Authentication required');
  END IF;

  SELECT * INTO v_contrib FROM public.ajo_contributions WHERE id = p_contribution_id;
  IF NOT FOUND THEN
    RETURN jsonb_build_object('success', false, 'error', 'Contribution not found');
  END IF;

  IF NOT public.is_ajo_group_admin(v_contrib.group_id, v_acting_admin) THEN
    RETURN jsonb_build_object('success', false, 'error', 'Only group admin can void contributions');
  END IF;

  UPDATE public.ajo_contributions
  SET is_voided = true, void_reason = p_reason, voided_by = v_acting_admin, voided_at = now()
  WHERE id = p_contribution_id;

  INSERT INTO public.ajo_audit_logs (group_id, actor_id, action, details)
  VALUES (v_contrib.group_id, v_acting_admin, 'contribution_voided', jsonb_build_object('contribution_id', p_contribution_id, 'reason', p_reason));

  INSERT INTO public.ajo_activity_feed (group_id, actor_id, event_type, summary)
  VALUES (v_contrib.group_id, v_acting_admin, 'contribution_voided', 'A contribution record was voided by admin');

  RETURN jsonb_build_object('success', true);
END;
$$;

REVOKE ALL ON FUNCTION public.ajo_redeem_invite(text, integer) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.ajo_submit_join_request(uuid, text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.ajo_review_join_request(uuid, text, integer) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.ajo_remove_member(uuid, uuid, text) FROM PUBLIC, anon;
REVOKE ALL ON FUNCTION public.ajo_void_contribution(uuid, text) FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.ajo_redeem_invite(text, integer) TO authenticated;
GRANT EXECUTE ON FUNCTION public.ajo_submit_join_request(uuid, text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.ajo_review_join_request(uuid, text, integer) TO authenticated;
GRANT EXECUTE ON FUNCTION public.ajo_remove_member(uuid, uuid, text) TO authenticated;
GRANT EXECUTE ON FUNCTION public.ajo_void_contribution(uuid, text) TO authenticated;

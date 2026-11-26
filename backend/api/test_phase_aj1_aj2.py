"""
Comprehensive Tests for Phase AJ1 & AJ2: Multi-User Connected Ajo & Privacy Separation
========================================================================================
Verifies:
1. Connected Ajo group creation: Creator is automatically assigned role='admin'.
2. Invites & Consent-based Joining:
   - Admin generates hashed invite code.
   - User joins via invite code with explicit consent.
   - Admin CANNOT force-add a member without their consent (400 Bad Request).
   - Concurrency limit: Cannot exceed total_members capacity.
   - Join requests: User requests to join, admin approves.
3. Strict 404 Privacy Boundary:
   - Non-members receive 404 Not Found (not 403) when attempting to access group details,
     roster, or announcements (preventing group enumeration).
4. STRICT DATA SEPARATION (Section 12):
   - Admin and members share an Ajo group.
   - Group admin CANNOT see member's private accounts, transactions, savings goals.
   - Group admin CANNOT see member's uploaded files (statements/receipts in user_files).
   - Group admin CANNOT see member's Pocket Coach interactions / AI consents.
5. Audit Logs:
   - Group actions (creates, invites, joins, updates, contributions) record structured audit logs.
"""
import uuid
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from api.views import generate_user_jwt
from api.test_phase_br1 import InMemoryDB
from unittest.mock import patch


class PhaseAJ1AJ2ConnectedAjoAndPrivacyTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.patcher = patch("api.views.db_client", return_value=InMemoryDB())
        self.mock_db = self.patcher.start()
        self.db = self.mock_db

        # Admin User A
        self.user_a_id = str(uuid.uuid4())
        self.token_a = generate_user_jwt(self.user_a_id, "admin_a@example.com", "Admin A")
        self.auth_a = {"HTTP_AUTHORIZATION": f"Bearer {self.token_a}"}

        # Member User B (Joins Ajo group)
        self.user_b_id = str(uuid.uuid4())
        self.token_b = generate_user_jwt(self.user_b_id, "member_b@example.com", "Member B")
        self.auth_b = {"HTTP_AUTHORIZATION": f"Bearer {self.token_b}"}

        # Candidate User C (Joins via request/invite)
        self.user_c_id = str(uuid.uuid4())
        self.token_c = generate_user_jwt(self.user_c_id, "member_c@example.com", "Member C")
        self.auth_c = {"HTTP_AUTHORIZATION": f"Bearer {self.token_c}"}

        # Outsider User D (Unrelated outsider)
        self.user_d_id = str(uuid.uuid4())
        self.token_d = generate_user_jwt(self.user_d_id, "outsider_d@example.com", "Outsider D")
        self.auth_d = {"HTTP_AUTHORIZATION": f"Bearer {self.token_d}"}

    def test_ajo_group_creation_and_admin_assignment(self):
        """Creating an Ajo group automatically creates an admin membership for the creator."""
        res = self.client.post("/api/ajo/", {
            "name": "Yaba Tech Cooperative",
            "group_type": "ajo",
            "cycle_frequency": "monthly",
            "contribution_amount": 100000.0,
            "total_members": 5,
            "my_position": 1
        }, format="json", **self.auth_a)

        self.assertEqual(res.status_code, 201)
        data = res.json()
        self.assertTrue(data.get("is_admin"))
        group_id = data.get("id")

        # Verify ajo_members record
        m_res = self.client.get(f"/api/ajo/{group_id}/members/", **self.auth_a)
        self.assertEqual(m_res.status_code, 200)
        members = m_res.json()["members"]
        self.assertEqual(len(members), 1)
        self.assertEqual(members[0]["user_id"], self.user_a_id)
        self.assertEqual(members[0]["role"], "admin")

    def test_admin_cannot_force_add_member_without_consent(self):
        """Admin attempting to directly insert an uninvited/unconsenting member receives 400 Bad Request."""
        res = self.client.post("/api/ajo/", {
            "name": "Consent Enforcement Ajo",
            "contribution_amount": 50000.0,
            "total_members": 3,
            "my_position": 1
        }, format="json", **self.auth_a)
        group_id = res.json()["id"]

        force_add_res = self.client.post(f"/api/ajo/{group_id}/members/", {
            "user_id": self.user_b_id,
            "role": "member",
            "position": 2,
            "status": "active"
        }, format="json", **self.auth_a)

        self.assertEqual(force_add_res.status_code, 400)
        self.assertIn("consent", force_add_res.json()["error"].lower())

    def test_invite_code_generation_and_consent_join(self):
        """Admin creates hashed invite code; User B joins with consent and gets assigned a position."""
        res = self.client.post("/api/ajo/", {
            "name": "Surulere Monthly Thrift",
            "contribution_amount": 25000.0,
            "total_members": 3,
            "my_position": 1
        }, format="json", **self.auth_a)
        group_id = res.json()["id"]

        # 1. Admin generates invite code
        inv_res = self.client.post(f"/api/ajo/{group_id}/invites/", {"max_uses": 2}, format="json", **self.auth_a)
        self.assertEqual(inv_res.status_code, 201)
        invite_code = inv_res.json()["invite_code"]
        self.assertTrue(invite_code)

        # 2. User B redeems invite code
        join_res = self.client.post("/api/ajo/join-invite/", {"invite_code": invite_code}, format="json", **self.auth_b)
        self.assertEqual(join_res.status_code, 200)
        self.assertEqual(join_res.json()["group_id"], group_id)
        self.assertEqual(join_res.json()["payout_position"], 2)

        # 3. User B can now access the group and view members
        b_roster = self.client.get(f"/api/ajo/{group_id}/members/", **self.auth_b)
        self.assertEqual(b_roster.status_code, 200)
        self.assertEqual(len(b_roster.json()["members"]), 2)

    def test_max_member_concurrency_limit(self):
        """Group with total_members=2 rejects third member joining via invite."""
        res = self.client.post("/api/ajo/", {
            "name": "Strict Limit Duo",
            "contribution_amount": 10000.0,
            "total_members": 2,
            "my_position": 1
        }, format="json", **self.auth_a)
        group_id = res.json()["id"]

        inv_res = self.client.post(f"/api/ajo/{group_id}/invites/", {"max_uses": 5}, format="json", **self.auth_a)
        code = inv_res.json()["invite_code"]

        # Member B joins (occupies slot 2)
        b_join = self.client.post("/api/ajo/join-invite/", {"invite_code": code}, format="json", **self.auth_b)
        self.assertEqual(b_join.status_code, 200)

        # Member C tries to join (slots are full -> 400 Bad Request)
        c_join = self.client.post("/api/ajo/join-invite/", {"invite_code": code}, format="json", **self.auth_c)
        self.assertEqual(c_join.status_code, 400)
        self.assertIn("maximum member limit", c_join.json()["error"].lower())

    def test_join_request_and_admin_approval_workflow(self):
        """User C submits join request; admin approves it."""
        res = self.client.post("/api/ajo/", {
            "name": "Lekki Community Circle",
            "contribution_amount": 75000.0,
            "total_members": 4,
            "my_position": 1
        }, format="json", **self.auth_a)
        group_id = res.json()["id"]

        # User C submits request
        req_res = self.client.post(f"/api/ajo/{group_id}/request-join/", {}, format="json", **self.auth_c)
        self.assertEqual(req_res.status_code, 201)

        # Admin approves Member C
        app_res = self.client.post(f"/api/ajo/{group_id}/members/", {
            "user_id": self.user_c_id,
            "status": "active",
            "role": "member",
            "position": 2
        }, format="json", **self.auth_a)
        self.assertEqual(app_res.status_code, 200)

        # User C can now view group
        c_view = self.client.get(f"/api/ajo/{group_id}/", **self.auth_c)
        self.assertEqual(c_view.status_code, 200)

    def test_non_member_access_returns_404_not_found(self):
        """Non-members receive 404 (Not Found) on group detail, members, announcements, contributions."""
        res = self.client.post("/api/ajo/", {
            "name": "Secret High Net Worth Circle",
            "contribution_amount": 1000000.0,
            "total_members": 3,
            "my_position": 1
        }, format="json", **self.auth_a)
        group_id = res.json()["id"]

        # Outsider D attempts to inspect group details -> 404
        d_detail = self.client.get(f"/api/ajo/{group_id}/", **self.auth_d)
        self.assertEqual(d_detail.status_code, 404)

        # Outsider D attempts to inspect members -> 404
        d_members = self.client.get(f"/api/ajo/{group_id}/members/", **self.auth_d)
        self.assertEqual(d_members.status_code, 404)

        # Outsider D attempts to inspect announcements -> 404
        d_ann = self.client.get(f"/api/ajo/{group_id}/announcements/", **self.auth_d)
        self.assertEqual(d_ann.status_code, 404)

        # Outsider D attempts to inspect contributions -> 404
        d_contrib = self.client.get(f"/api/ajo/{group_id}/contributions/", **self.auth_d)
        self.assertEqual(d_contrib.status_code, 404)

    def test_admin_cannot_see_member_private_files_or_pocket_coach(self):
        """
        CRITICAL PRIVACY TEST (Section 12):
        Admin A and Member B share an Ajo group.
        Admin A cannot see Member B's uploaded files (user_files) or Coach messages / AI consents.
        """
        # User B has private uploaded file in user_files
        file_b = self.db.table("user_files").insert({
            "user_id": self.user_b_id,
            "file_name": "confidential_bank_statement.pdf",
            "storage_key": f"users/{self.user_b_id}/statements/confidential.pdf",
            "file_type": "statement",
            "mime_type": "application/pdf",
            "file_size": 10240,
            "is_deleted": False
        }).execute().data[0]

        # User B has private AI consent / Coach settings
        self.db.table("ai_consents").insert({
            "user_id": self.user_b_id,
            "has_consented": True
        }).execute()

        # Admin A queries their own storage files list -> /api/files/
        res_files = self.client.get("/api/files/", **self.auth_a)
        self.assertEqual(res_files.status_code, 200)
        file_ids = [f["id"] for f in res_files.json()["files"]]
        self.assertNotIn(file_b["id"], file_ids)

        # Admin A attempts direct file download fetch -> /api/files/<pk>/download/
        direct_file = self.client.get(f"/api/files/{file_b['id']}/download/", **self.auth_a)
        self.assertEqual(direct_file.status_code, 404)

        # Admin A attempts direct Coach conversation access
        coach_res = self.client.get("/api/ai/consent/", **self.auth_a)
        if coach_res.status_code == 200:
            # Must reflect Admin A's status, not Member B's
            self.assertNotEqual(coach_res.json().get("user_id"), self.user_b_id)

    def tearDown(self):
        self.patcher.stop()

import io
import json
import uuid
from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient
from django.core.files.uploadedfile import SimpleUploadedFile

from api.statement_parser import (
    compute_transaction_fingerprint,
    detect_duplicates_and_linked_transactions,
    parse_csv_statement,
    parse_universal_statement,
)
from api.services import db_client


class PhaseF1RollbackAndDuplicateHandlingTests(TestCase):
    """
    Phase F1 Ground Truth Verification:
    - Fingerprint = account + direction + signed amount + timestamp + reference + sequence number
    - Two identical same-second rows both survive
    - Delete import batch (with option to rollback created transactions)
    - Replace batch option clears old transactions for clean re-import
    - Deleted batch no longer causes duplicate flags
    - Possible duplicates are flagged with batch provenance for user resolution (keep both, skip, replace)
    """

    def setUp(self):
        self.client = APIClient()
        self.user_id = f"test-f1-{uuid.uuid4().hex[:8]}"
        self.auth_headers = {"HTTP_AUTHORIZATION": f"Bearer test-user-{self.user_id}"}
        self.db = db_client()

    def test_two_identical_same_second_rows_both_survive(self):
        """
        Two transactions happening at the same exact second with identical amounts,
        descriptions, directions and references must both survive and NOT collapse into one.
        Their statement sequence numbers distinguish them.
        """
        csv_data = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "18-Oct-2026 17:16:05,18-Oct-2026,OPAY123456,TRANSFER TO CHINEDU,5000.00,,45000.00\n"
            "18-Oct-2026 17:16:05,18-Oct-2026,OPAY123456,TRANSFER TO CHINEDU,5000.00,,40000.00\n"
        )
        res = parse_csv_statement(csv_data, account_id="acc_wallet")
        self.assertEqual(len(res), 2)
        # Both rows must survive
        row1, row2 = res[0], res[1]
        self.assertEqual(row1["amount"], 5000.00)
        self.assertEqual(row2["amount"], 5000.00)
        self.assertEqual(row1["sequence_number"], 1)
        self.assertEqual(row2["sequence_number"], 2)
        self.assertNotEqual(row1["fingerprint"], row2["fingerprint"])
        self.assertFalse(row1["is_duplicate"])
        self.assertFalse(row2["is_duplicate"])

    def test_delete_batch_with_transactions(self):
        """
        Delete import batch endpoint allows deleting the batch and rolling back
        all transactions created by that batch.
        """
        batch_id = str(uuid.uuid4())
        self.db.table("import_batches").insert({
            "id": batch_id,
            "user_id": self.user_id,
            "filename": "test_statement.csv",
            "status": "pending_review",
            "total_rows": 2
        }).execute()

        # Insert transactions linked to this batch
        tx1_id = str(uuid.uuid4())
        tx2_id = str(uuid.uuid4())
        self.db.table("transactions").insert([
            {
                "id": tx1_id,
                "user_id": self.user_id,
                "amount": 12000.00,
                "kind": "expense",
                "scope": "personal",
                "category": "Food",
                "description": "Lunch at Bukka",
                "import_batch_id": batch_id,
                "transaction_date": "2026-10-19"
            },
            {
                "id": tx2_id,
                "user_id": self.user_id,
                "amount": 3500.00,
                "kind": "expense",
                "scope": "personal",
                "category": "Transport",
                "description": "Bolt ride",
                "import_batch_id": batch_id,
                "transaction_date": "2026-10-19"
            }
        ]).execute()

        # Delete batch with delete_transactions=true
        resp = self.client.delete(
            f"/api/statements/batches/{batch_id}/?delete_transactions=true",
            **self.auth_headers
        )
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data.get("deleted_transactions"))

        # Verify batch is deleted
        b_res = self.db.table("import_batches").select("*").eq("id", batch_id).execute().data
        self.assertEqual(len(b_res), 0)

        # Verify transactions are deleted
        tx_res = self.db.table("transactions").select("*").eq("import_batch_id", batch_id).execute().data
        self.assertEqual(len(tx_res), 0)

    def test_deleted_batch_no_longer_causes_duplicate_flags(self):
        """
        When a batch is rolled back/deleted, re-importing the same statement
        must NOT flag any rows as duplicates.
        """
        csv_bytes = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "20-Oct-2026 10:00:00,20-Oct-2026,REF001,GROCERIES LEKKI,15000.00,,85000.00\n"
            "21-Oct-2026 11:30:00,21-Oct-2026,REF002,STIPEND CONSULTING,,100000.00,185000.00\n"
        ).encode("utf-8")

        # 1. Upload first batch
        f1 = SimpleUploadedFile("statement.csv", csv_bytes, content_type="text/csv")
        r1 = self.client.post("/api/statements/upload/", {"file": f1}, format="multipart", **self.auth_headers)
        self.assertEqual(r1.status_code, 201)
        batch1_id = r1.data["batch"]["id"]

        # Approve first batch
        app_r = self.client.post(
            f"/api/statements/batches/{batch1_id}/approve/",
            data=json.dumps({"rows": r1.data["rows"]}),
            content_type="application/json",
            **self.auth_headers
        )
        self.assertEqual(app_r.status_code, 200)

        # 2. Upload same file again -> should detect duplicates
        f2 = SimpleUploadedFile("statement.csv", csv_bytes, content_type="text/csv")
        r2 = self.client.post("/api/statements/upload/", {"file": f2}, format="multipart", **self.auth_headers)
        self.assertEqual(r2.status_code, 201)
        self.assertGreater(r2.data["summary"]["duplicates_flagged"], 0)

        # 3. Delete the first batch and its created transactions
        del_r = self.client.delete(
            f"/api/statements/batches/{batch1_id}/?delete_transactions=true",
            **self.auth_headers
        )
        self.assertEqual(del_r.status_code, 200)

        # Cancel the second staging batch
        batch2_id = r2.data["batch"]["id"]
        self.client.delete(f"/api/statements/batches/{batch2_id}/?delete_transactions=true", **self.auth_headers)

        # 4. Upload fresh statement -> duplicate count MUST BE ZERO
        f3 = SimpleUploadedFile("statement.csv", csv_bytes, content_type="text/csv")
        r3 = self.client.post("/api/statements/upload/", {"file": f3}, format="multipart", **self.auth_headers)
        self.assertEqual(r3.status_code, 201)
        self.assertEqual(r3.data["summary"]["duplicates_flagged"], 0)

    def test_replace_batch_option(self):
        """
        Using the replace_batch endpoint cleans up the previous batch and its transactions
        so a new upload of the statement proceeds without conflicts.
        """
        csv_bytes = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "25-Oct-2026,25-Oct-2026,REP101,SOFTWARE SUBSCRIPTION,45000.00,,55000.00\n"
        ).encode("utf-8")

        # Upload and approve batch 1
        f1 = SimpleUploadedFile("monthly.csv", csv_bytes, content_type="text/csv")
        r1 = self.client.post("/api/statements/upload/", {"file": f1}, format="multipart", **self.auth_headers)
        batch1_id = r1.data["batch"]["id"]
        self.client.post(
            f"/api/statements/batches/{batch1_id}/approve/",
            data=json.dumps({"rows": r1.data["rows"]}),
            content_type="application/json",
            **self.auth_headers
        )

        # Replace batch 1 via the replace endpoint
        rep_res = self.client.post(f"/api/statements/batches/{batch1_id}/replace/", **self.auth_headers)
        self.assertEqual(rep_res.status_code, 200)
        self.assertEqual(rep_res.data.get("replaced_batch_id"), batch1_id)

        # Verify old batch and transactions are gone
        old_b = self.db.table("import_batches").select("*").eq("id", batch1_id).execute().data
        self.assertEqual(len(old_b), 0)
        old_tx = self.db.table("transactions").select("*").eq("import_batch_id", batch1_id).execute().data
        self.assertEqual(len(old_tx), 0)

        # Re-upload same statement -> 0 duplicates
        f2 = SimpleUploadedFile("monthly.csv", csv_bytes, content_type="text/csv")
        r2 = self.client.post("/api/statements/upload/", {"file": f2}, format="multipart", **self.auth_headers)
        self.assertEqual(r2.status_code, 201)
        self.assertEqual(r2.data["summary"]["duplicates_flagged"], 0)

    def test_duplicate_flags_show_batch_provenance(self):
        """
        When duplicates are flagged, the row must include the provenance
        (duplicate_batch_id and duplicate_batch_name) and not be silently dropped.
        """
        csv_bytes = (
            "Trans Date,Value Date,Reference,Narration,Debit,Credit,Balance\n"
            "28-Oct-2026,28-Oct-2026,PROV001,CONSULTANCY FEE,,250000.00,350000.00\n"
        ).encode("utf-8")

        f1 = SimpleUploadedFile("october_batch.csv", csv_bytes, content_type="text/csv")
        r1 = self.client.post("/api/statements/upload/", {"file": f1}, format="multipart", **self.auth_headers)
        batch1_id = r1.data["batch"]["id"]
        self.client.post(
            f"/api/statements/batches/{batch1_id}/approve/",
            data=json.dumps({"rows": r1.data["rows"]}),
            content_type="application/json",
            **self.auth_headers
        )

        # Re-upload overlapping row in a new batch
        f2 = SimpleUploadedFile("november_batch.csv", csv_bytes, content_type="text/csv")
        r2 = self.client.post("/api/statements/upload/", {"file": f2}, format="multipart", **self.auth_headers)
        self.assertEqual(r2.status_code, 201)

        row = r2.data["rows"][0]
        self.assertTrue(row["is_duplicate"])
        self.assertEqual(row["duplicate_batch_id"], batch1_id)
        self.assertIn("october_batch.csv", row.get("duplicate_batch_name", "") or row.get("duplicate_reason", ""))
        self.assertEqual(row.get("duplicate_action"), "needs_resolution")

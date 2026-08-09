"""Tests for the bulk upload (Excel/CSV import) feature."""

import csv
import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from materials.importers import FIELD_NAMES, TEMPLATE_LABELS, TEMPLATE_ROW
from materials.models import ActivityLog, Material
from materials.tests import make_user

User = get_user_model()


def make_csv(rows):
    """Build a CSV string whose headers are the template's friendly labels."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([TEMPLATE_LABELS[name] for name in FIELD_NAMES])
    for row in rows:
        writer.writerow([row.get(name, "") for name in FIELD_NAMES])
    return "\ufeff" + buffer.getvalue()


def upload(client, content, filename="materials.csv"):
    file = SimpleUploadedFile(filename, content.encode("utf-8"), content_type="text/csv")
    return client.post(reverse("dashboard:upload"), {"file": file})


class UploadViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = make_user("creator_u", Profile.CREATOR)
        cls.approver = make_user("approver_u", Profile.APPROVER)

    def test_anonymous_redirected_to_login(self):
        resp = self.client.get(reverse("dashboard:upload"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login", resp["Location"])

    def test_approver_blocked_from_upload(self):
        self.client.force_login(self.approver)
        resp = self.client.get(reverse("dashboard:upload"))
        self.assertEqual(resp.status_code, 403)
        resp = upload(self.client, make_csv([TEMPLATE_ROW]), "materials.csv")
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Material.objects.count(), 0)

    def test_creator_sees_upload_page(self):
        self.client.force_login(self.creator)
        resp = self.client.get(reverse("dashboard:upload"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Upload Materials")
        self.assertContains(resp, "Download Template")

    def test_upload_without_file_shows_error(self):
        self.client.force_login(self.creator)
        resp = self.client.post(reverse("dashboard:upload"), {})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Please choose")

    def test_unsupported_file_type_shows_error(self):
        self.client.force_login(self.creator)
        file = SimpleUploadedFile("materials.txt", b"hello", content_type="text/plain")
        resp = self.client.post(reverse("dashboard:upload"), {"file": file})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Unsupported file type")

    def test_valid_csv_creates_drafts(self):
        self.client.force_login(self.creator)
        rows = [
            dict(TEMPLATE_ROW, description="Uploaded Trim A"),
            dict(TEMPLATE_ROW, description="Uploaded Trim B", material_type="RAW", base_uom="KG"),
        ]
        resp = upload(self.client, make_csv(rows))
        self.assertEqual(resp.status_code, 200)

        result = resp.context["result"]
        self.assertEqual(result.total, 2)
        self.assertEqual(result.created, 2)
        self.assertEqual(result.failed, 0)

        created = Material.objects.filter(creator=self.creator).order_by("description")
        self.assertEqual(created.count(), 2)
        self.assertTrue(created[0].is_draft and created[1].is_draft)
        # Uploaded materials are routed through the state machine: ActivityLog rows exist.
        self.assertEqual(
            ActivityLog.objects.filter(
                actor=self.creator, verb=ActivityLog.Verb.CREATED_DRAFT
            ).count(),
            2,
        )
        self.assertContains(resp, "2 materials uploaded successfully")

    def test_invalid_rows_reported_and_valid_rows_saved(self):
        self.client.force_login(self.creator)
        rows = [
            dict(TEMPLATE_ROW, description="Good Row"),
            dict(TEMPLATE_ROW, description="Bad HSN", hsn_sac="123"),
            dict(TEMPLATE_ROW, description="Bad Weight", gross_weight="-5"),
            dict(TEMPLATE_ROW, description="Missing Required", material_type=""),
        ]
        resp = upload(self.client, make_csv(rows))
        self.assertEqual(resp.status_code, 200)

        result = resp.context["result"]
        self.assertEqual(result.total, 4)
        self.assertEqual(result.created, 1)
        self.assertEqual(result.failed, 3)
        self.assertEqual(Material.objects.filter(creator=self.creator).count(), 1)

        self.assertContains(resp, "3 rows need attention")
        self.assertContains(resp, "Bad HSN")
        # HSN error surfaced as a friendly field label.
        self.assertTrue(any(e["field"] == "HSN/SAC Code" for e in result.errors))

    def test_csv_and_xlsx_template_download(self):
        self.client.force_login(self.creator)
        csv_resp = self.client.get(reverse("dashboard:upload_template") + "?format=csv")
        self.assertEqual(csv_resp.status_code, 200)
        self.assertIn("text/csv", csv_resp["Content-Type"])
        self.assertIn("material_master_template.csv", csv_resp["Content-Disposition"])

        xlsx_resp = self.client.get(reverse("dashboard:upload_template") + "?format=xlsx")
        self.assertEqual(xlsx_resp.status_code, 200)
        self.assertIn("spreadsheetml.sheet", xlsx_resp["Content-Type"])
        self.assertIn("material_master_template.xlsx", xlsx_resp["Content-Disposition"])

    def test_xlsx_upload_parses_and_creates(self):
        from io import BytesIO

        from openpyxl import Workbook

        self.client.force_login(self.creator)
        workbook = Workbook()
        worksheet = workbook.active
        worksheet.append([TEMPLATE_LABELS[name] for name in FIELD_NAMES])
        worksheet.append([TEMPLATE_ROW.get(name, "") for name in FIELD_NAMES])
        worksheet.append(
            [dict(TEMPLATE_ROW, description="XLSX Row 2").get(name, "") for name in FIELD_NAMES]
        )
        buffer = BytesIO()
        workbook.save(buffer)
        file = SimpleUploadedFile(
            "materials.xlsx",
            buffer.getvalue(),
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        resp = self.client.post(reverse("dashboard:upload"), {"file": file})
        self.assertEqual(resp.status_code, 200)
        result = resp.context["result"]
        self.assertEqual(result.total, 2)
        self.assertEqual(result.created, 2)
        self.assertEqual(
            Material.objects.filter(creator=self.creator, description__startswith="XLSX").count(),
            1,
        )

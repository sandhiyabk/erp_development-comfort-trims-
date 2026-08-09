"""Tests for the approvals queue and approve/reject actions."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import Profile
from materials import services
from materials.models import ApprovalAction, Material
from materials.tests import create_material, make_user

User = get_user_model()


class ApprovalsQueueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = make_user("creator_q", Profile.CREATOR)
        cls.approver = make_user("approver_q", Profile.APPROVER)

    def _pending(self, creator=None):
        material = create_material(creator or self.creator, approver=self.approver)
        material.status = Material.Status.PENDING
        material.submitted_at = timezone.now()
        material.save()
        return material

    def test_queue_lists_pending_first_then_recent_active(self):
        pending = self._pending()
        active = create_material(self.creator, approver=self.approver)
        active.status = Material.Status.ACTIVE
        active.submitted_at = timezone.now()
        active.approved_at = timezone.now()
        active.save()
        old_active = create_material(self.creator, approver=self.approver)
        old_active.status = Material.Status.ACTIVE
        old_active.submitted_at = timezone.now() - timedelta(days=30)
        old_active.approved_at = timezone.now() - timedelta(days=28)
        old_active.save()

        self.client.force_login(self.approver)
        resp = self.client.get(reverse("approvals:list"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, pending.material_no)
        self.assertContains(resp, active.material_no)
        # Approvals older than 7 days are dropped from the queue.
        self.assertNotContains(resp, old_active.material_no)
        # Drafts never appear in the queue.
        self.assertNotContains(resp, Material.Status.DRAFT)

    def test_creator_blocked_from_approve_endpoint(self):
        material = self._pending()
        self.client.force_login(self.creator)
        resp = self.client.post(
            reverse("approvals:approve", args=[material.material_no])
        )
        self.assertEqual(resp.status_code, 403)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_approve_success(self):
        material = self._pending()
        self.client.force_login(self.approver)
        resp = self.client.post(
            reverse("approvals:approve", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 204, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.ACTIVE)
        self.assertTrue(
            ApprovalAction.objects.filter(
                material=material, action=ApprovalAction.Action.APPROVED
            ).exists()
        )

    def test_reject_requires_reason(self):
        material = self._pending()
        self.client.force_login(self.approver)
        resp = self.client.post(
            reverse("approvals:reject", args=[material.material_no]), {"reason": ""}
        )
        self.assertIn(resp.status_code, (200, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_reject_with_reason(self):
        material = self._pending()
        self.client.force_login(self.approver)
        resp = self.client.post(
            reverse("approvals:reject", args=[material.material_no]),
            {"reason": "Incorrect HSN/SAC"},
        )
        self.assertIn(resp.status_code, (200, 204, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.REJECTED)
        action = ApprovalAction.objects.get(
            material=material, action=ApprovalAction.Action.REJECTED
        )
        self.assertEqual(action.reason, "Incorrect HSN/SAC")

    def test_cannot_act_on_already_approved_material(self):
        material = self._pending()
        services.approve_material(material, self.approver)
        self.client.force_login(self.approver)
        # Second approval attempt on an ACTIVE material must not crash or change state.
        resp = self.client.post(
            reverse("approvals:approve", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 204, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.ACTIVE)

"""Tests for the Material state machine, permission enforcement and validation."""

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from accounts.models import Profile
from materials import services
from materials.forms import MaterialForm, validate_single_field
from materials.models import ActivityLog, ApprovalAction, Material

User = get_user_model()


def make_user(username, role, **kwargs):
    user = User.objects.create_user(username=username, password="pw12345", **kwargs)
    Profile.objects.create(
        user=user, role=role, display_name=username.title()
    )
    return user


def valid_form_data(**overrides):
    data = {
        "company_id": "COAT",
        "description": "Test Bumper Trim",
        "material_type": "FIN",
        "base_uom": "PCE",
        "old_material_number": "",
        "customer_material_number": "",
        "division": "10",
        "gross_weight": "",
        "net_weight": "",
        "weight_unit": "",
        "volume": "",
        "volume_unit": "",
        "hsn_sac": "8708290000",
        "deletion_flag": "",
        "sales_org": "1000",
        "delivering_plant": "PL01",
        "sales_unit": "",
        "item_category_group": "NORM",
        "account_assignment_group": "01",
        "tax_classification": "1",
        "profit_center": "",
        "mrp_group": "",
        "mrp_type": "PD",
        "mrp_controller": "001",
        "abc_indicator": "",
        "lot_size": "100",
        "procurement_type": "F",
        "special_procurement": "",
        "planned_delivery_days": "",
        "in_house_production_days": "",
        "gr_processing_days": "",
        "safety_stock": "",
        "total_replenishment_lead_time": "",
        "period_indicator": "",
        "currency_code": "INR",
        "value_group": "V01",
        "price_type": "S",
        "price_unit": "",
        "total_value": "",
        "tax_price": "",
        "valuation_category": "",
        "valuation_type": "",
        "material_ledger_active": "on",
    }
    data.update(overrides)
    return data


def create_material(creator, approver=None, **overrides):
    values = {
        "company_id": "COAT",
        "description": "Base Material",
        "material_type": "FIN",
        "base_uom": "PCE",
        "division": "10",
        "hsn_sac": "8708290000",
        "sales_org": "1000",
        "delivering_plant": "PL01",
        "item_category_group": "NORM",
        "account_assignment_group": "01",
        "tax_classification": "1",
        "mrp_type": "PD",
        "mrp_controller": "001",
        "lot_size": 100,
        "procurement_type": "F",
        "currency_code": "INR",
        "value_group": "V01",
        "price_type": "S",
    }
    values.update(overrides)
    material_no = values.pop("material_no", None)
    if material_no is None:
        material_no = services.generate_material_no()
    return Material.objects.create(
        material_no=material_no,
        creator=creator,
        approver=approver,
        **values,
    )


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------
class StateMachineTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = make_user("creator_a", Profile.CREATOR)
        cls.creator_b = make_user("creator_b", Profile.CREATOR)
        cls.approver = make_user("approver_a", Profile.APPROVER)
        cls.approver_b = make_user("approver_b", Profile.APPROVER)

    def _draft(self, creator=None, **kwargs):
        return create_material(creator or self.creator, **kwargs)

    def test_draft_create_sets_owner_and_logs_activity(self):
        form = MaterialForm(data=valid_form_data())
        self.assertTrue(form.is_valid(), form.errors)
        material = services.create_draft_material(self.creator, form)
        self.assertEqual(material.status, Material.Status.DRAFT)
        self.assertEqual(material.creator, self.creator)
        self.assertTrue(
            ActivityLog.objects.filter(
                material=material, verb=ActivityLog.Verb.CREATED_DRAFT
            ).exists()
        )

    def test_draft_cannot_be_created_by_approver(self):
        form = MaterialForm(data=valid_form_data())
        with self.assertRaises(PermissionDenied):
            services.create_draft_material(self.approver, form)

    def test_submit_moves_draft_to_pending_and_routes_approver(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)
        self.assertIsNotNone(material.submitted_at)
        self.assertIn(material.approver, [self.approver, self.approver_b])
        self.assertTrue(
            ApprovalAction.objects.filter(
                material=material, action=ApprovalAction.Action.SUBMITTED
            ).exists()
        )
        self.assertTrue(
            ActivityLog.objects.filter(
                material=material, verb=ActivityLog.Verb.SUBMITTED
            ).exists()
        )

    def test_submit_requires_draft_status(self):
        material = self._draft()
        material.status = Material.Status.REJECTED
        material.save()
        with self.assertRaises(ValidationError):
            services.submit_material(material, self.creator)

    def test_submit_requires_owner(self):
        material = self._draft()
        with self.assertRaises(PermissionDenied):
            services.submit_material(material, self.creator_b)

    def test_submit_requires_creator_role(self):
        material = self._draft()
        with self.assertRaises(PermissionDenied):
            services.submit_material(material, self.approver)

    def test_approve_moves_pending_to_active(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        services.approve_material(material, self.approver)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.ACTIVE)
        self.assertEqual(material.approver, self.approver)
        self.assertIsNotNone(material.approved_at)
        self.assertTrue(
            ApprovalAction.objects.filter(
                material=material, action=ApprovalAction.Action.APPROVED
            ).exists()
        )

    def test_approve_requires_pending(self):
        material = self._draft()
        with self.assertRaises(ValidationError):
            services.approve_material(material, self.approver)

    def test_approve_requires_approver_role(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        with self.assertRaises(PermissionDenied):
            services.approve_material(material, self.creator)

    def test_reject_requires_reason(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        with self.assertRaises(ValidationError):
            services.reject_material(material, self.approver, "   ")
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_reject_moves_pending_to_rejected(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        services.reject_material(material, self.approver, "Missing specs")
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.REJECTED)
        self.assertIsNotNone(material.rejected_at)
        action = ApprovalAction.objects.get(
            material=material, action=ApprovalAction.Action.REJECTED
        )
        self.assertEqual(action.reason, "Missing specs")

    def test_resubmit_moves_rejected_to_pending(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        services.reject_material(material, self.approver, "Fix HSN")
        services.resubmit_material(material, self.creator)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)
        self.assertIsNone(material.rejected_at)
        self.assertTrue(
            ApprovalAction.objects.filter(
                material=material, action=ApprovalAction.Action.RESUBMITTED
            ).exists()
        )

    def test_resubmit_requires_rejected_status(self):
        material = self._draft()
        with self.assertRaises(ValidationError):
            services.resubmit_material(material, self.creator)

    def test_delete_draft_by_owner(self):
        material = self._draft()
        services.delete_draft_material(material, self.creator)
        self.assertFalse(Material.objects.filter(pk=material.pk).exists())
        self.assertTrue(
            ActivityLog.objects.filter(verb=ActivityLog.Verb.DELETED).exists()
        )

    def test_delete_draft_blocked_for_non_owner_and_non_draft(self):
        material = self._draft()
        with self.assertRaises(PermissionDenied):
            services.delete_draft_material(material, self.creator_b)
        material.status = Material.Status.PENDING
        material.save()
        with self.assertRaises(ValidationError):
            services.delete_draft_material(material, self.creator)

    def test_full_lifecycle(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        services.reject_material(material, self.approver, "Reason")
        services.resubmit_material(material, self.creator)
        services.approve_material(material, self.approver)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.ACTIVE)
        self.assertEqual(material.approval_actions.count(), 4)


# ---------------------------------------------------------------------------
# Form validation
# ---------------------------------------------------------------------------
class FormValidationTests(TestCase):
    def test_valid_form(self):
        form = MaterialForm(data=valid_form_data())
        self.assertTrue(form.is_valid(), form.errors)

    def test_hsn_sac_must_be_ten_digits(self):
        for bad in ["123", "87082900001", "870829000a", "12 3456789", ""]:
            form = MaterialForm(data=valid_form_data(hsn_sac=bad))
            self.assertFalse(form.is_valid())
            self.assertIn("hsn_sac", form.errors)
        form = MaterialForm(data=valid_form_data(hsn_sac="8708290000"))
        self.assertTrue(form.is_valid(), form.errors)

    def test_negative_numerics_rejected(self):
        cases = {
            "gross_weight": "-1",
            "net_weight": "-0.5",
            "volume": "-3",
            "price_unit": "-10",
            "total_value": "-100",
            "tax_price": "-20",
        }
        for field, value in cases.items():
            form = MaterialForm(data=valid_form_data(**{field: value}))
            self.assertFalse(form.is_valid(), f"{field} should reject {value}")
            self.assertIn(field, form.errors)

    def test_required_fields(self):
        for required in [
            "description",
            "material_type",
            "base_uom",
            "division",
            "hsn_sac",
            "sales_org",
            "delivering_plant",
            "item_category_group",
            "account_assignment_group",
            "tax_classification",
            "mrp_type",
            "mrp_controller",
            "lot_size",
            "procurement_type",
            "currency_code",
            "value_group",
            "price_type",
        ]:
            data = valid_form_data(**{required: ""})
            form = MaterialForm(data=data)
            self.assertFalse(form.is_valid(), f"{required} should be required")
            self.assertIn(required, form.errors)

    def test_weight_without_unit_flagged(self):
        data = valid_form_data(gross_weight="1.5")
        form = MaterialForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertTrue(form.non_field_errors())

    def test_unit_without_weight_flagged(self):
        data = valid_form_data(weight_unit="KG")
        form = MaterialForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertTrue(form.non_field_errors())

    def test_invalid_choice_rejected(self):
        form = MaterialForm(data=valid_form_data(division="99"))
        self.assertFalse(form.is_valid())
        self.assertIn("division", form.errors)

    def test_single_field_validation_endpoint_logic(self):
        self.assertEqual(validate_single_field("hsn_sac", "8708290000"), [])
        self.assertTrue(
            any("10 numeric digits" in m for m in validate_single_field("hsn_sac", "12"))
        )
        self.assertEqual(validate_single_field("description", "ok"), [])


# ---------------------------------------------------------------------------
# View-level permission enforcement (403s)
# ---------------------------------------------------------------------------
class PermissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.creator = make_user("creator_x", Profile.CREATOR)
        cls.creator_other = make_user("creator_y", Profile.CREATOR)
        cls.approver = make_user("approver_x", Profile.APPROVER)

    def _login(self, user):
        self.client.force_login(user)

    def _draft(self):
        return create_material(self.creator)

    def _pending(self):
        material = self._draft()
        services.submit_material(material, self.creator)
        return material

    def test_anonymous_redirected_to_login(self):
        for url in ["/", "/materials/", "/approvals/", "/reports/"]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/accounts/login", resp["Location"])

    def test_approver_blocked_from_create(self):
        self._login(self.approver)
        resp = self.client.get(reverse("materials:create"))
        self.assertEqual(resp.status_code, 403)
        resp = self.client.post(
            reverse("materials:create"), valid_form_data()
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(Material.objects.count(), 0)

    def test_creator_blocked_from_approvals_queue(self):
        self._login(self.creator)
        resp = self.client.get(reverse("approvals:list"))
        self.assertEqual(resp.status_code, 403)

    def test_approver_cannot_view_draft(self):
        draft = self._draft()
        self._login(self.approver)
        resp = self.client.get(reverse("materials:detail", args=[draft.material_no]))
        self.assertEqual(resp.status_code, 403)
        # ...and drafts are hidden from the approver's list.
        resp = self.client.get(reverse("materials:list"))
        self.assertNotContains(resp, draft.material_no)

    def test_approver_can_view_and_act_on_pending(self):
        material = self._pending()
        self._login(self.approver)
        resp = self.client.get(reverse("materials:detail", args=[material.material_no]))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            reverse("approvals:approve", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 204, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.ACTIVE)

    def test_creator_edit_blocked_on_pending(self):
        material = self._pending()
        self._login(self.creator)
        resp = self.client.get(reverse("materials:edit", args=[material.material_no]))
        self.assertEqual(resp.status_code, 403)

    def test_creator_can_edit_rejected_and_resubmit(self):
        material = self._pending()
        services.reject_material(material, self.approver, "Please fix")
        self._login(self.creator)
        resp = self.client.get(reverse("materials:edit", args=[material.material_no]))
        self.assertEqual(resp.status_code, 200)
        resp = self.client.post(
            reverse("materials:resubmit", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_non_owner_creator_cannot_edit_or_submit(self):
        material = self._draft()
        self._login(self.creator_other)
        resp = self.client.post(
            reverse("materials:submit", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 302, 403))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.DRAFT)

    def test_non_approver_cannot_approve(self):
        material = self._pending()
        self._login(self.creator)
        resp = self.client.post(
            reverse("approvals:approve", args=[material.material_no])
        )
        self.assertEqual(resp.status_code, 403)
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_creator_cannot_delete_own_pending(self):
        material = self._pending()
        self._login(self.creator)
        resp = self.client.post(
            reverse("materials:delete", args=[material.material_no])
        )
        self.assertIn(resp.status_code, (200, 302, 403))
        self.assertTrue(Material.objects.filter(pk=material.pk).exists())

    def test_reject_without_reason_fails_and_keeps_pending(self):
        material = self._pending()
        self._login(self.approver)
        resp = self.client.post(
            reverse("approvals:reject", args=[material.material_no]), {"reason": ""}
        )
        self.assertIn(resp.status_code, (200, 302))
        material.refresh_from_db()
        self.assertEqual(material.status, Material.Status.PENDING)

    def test_field_validate_requires_login_and_returns_errors(self):
        self._login(self.creator)
        resp = self.client.post(
            reverse("materials:field_validate"), {"hsn_sac": "12"}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "10 numeric digits")
        resp = self.client.post(
            reverse("materials:field_validate"), {"description": "valid"}
        )
        self.assertEqual(resp.status_code, 200)

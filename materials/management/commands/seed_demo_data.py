"""Seed the demo environment with users and sample materials."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Profile
from materials.models import ActivityLog, ApprovalAction, Material
from materials.services import generate_material_no

User = get_user_model()

DEFAULT_PASSWORD = "coat@123"

USERS = [
    {"username": "priya", "display_name": "Priya Nathan", "role": Profile.CREATOR},
    {"username": "rekha", "display_name": "Rekha Krishnan", "role": Profile.CREATOR},
    {"username": "arun", "display_name": "Arun Sekar", "role": Profile.APPROVER},
]


def _material_base(creator, approver, material_no, description, **overrides):
    values = {
        "company_id": "COAT",
        "description": description,
        "material_type": "FIN",
        "base_uom": "PCE",
        "old_material_number": "",
        "customer_material_number": "",
        "division": "10",
        "gross_weight": None,
        "net_weight": None,
        "weight_unit": "",
        "volume": None,
        "volume_unit": "",
        "hsn_sac": "8708290000",
        "deletion_flag": False,
        "sales_org": "1000",
        "delivering_plant": "PL01",
        "sales_unit": "",
        "item_category_group": "NORM",
        "account_assignment_group": "01",
        "tax_classification": "1",
        "profit_center": "PC10",
        "mrp_group": "",
        "mrp_type": "PD",
        "mrp_controller": "001",
        "abc_indicator": "",
        "lot_size": 100,
        "procurement_type": "F",
        "special_procurement": "",
        "planned_delivery_days": 5,
        "in_house_production_days": 3,
        "gr_processing_days": 1,
        "safety_stock": 20,
        "total_replenishment_lead_time": 9,
        "period_indicator": "",
        "currency_code": "INR",
        "value_group": "V01",
        "price_type": "S",
        "price_unit": None,
        "total_value": None,
        "tax_price": None,
        "valuation_category": "",
        "valuation_type": "",
        "material_ledger_active": True,
    }
    values.update(overrides)
    return Material.objects.create(
        material_no=material_no,
        creator=creator,
        approver=approver,
        **values,
    )


class Command(BaseCommand):
    help = "Create demo users and sample materials spanning every status."

    def handle(self, *args, **options):
        users = {}
        for spec in USERS:
            user, created = User.objects.get_or_create(
                username=spec["username"],
                defaults={
                    "first_name": spec["display_name"].split()[0],
                    "last_name": spec["display_name"].split()[-1],
                },
            )
            user.set_password(DEFAULT_PASSWORD)
            user.is_staff = False
            user.is_superuser = False
            user.save()
            profile, _ = Profile.objects.get_or_create(
                user=user,
                defaults={"role": spec["role"], "display_name": spec["display_name"]},
            )
            profile.role = spec["role"]
            profile.display_name = spec["display_name"]
            profile.save()
            users[spec["username"]] = user
            self.stdout.write(
                self.style.SUCCESS(f"User {spec['username']} ({spec['role']}) ready — password: {DEFAULT_PASSWORD}")
            )

        priya, rekha, arun = users["priya"], users["rekha"], users["arun"]
        now = timezone.now()
        days_ago = lambda n: now - timedelta(days=n)  # noqa: E731

        def log(material, actor, verb, detail="", when=None):
            ActivityLog.objects.create(
                material=material, actor=actor, verb=verb, detail=detail,
                created_at=when or now,
            )

        def action(material, actor, act, reason="", when=None):
            ApprovalAction.objects.create(
                material=material, actor=actor, action=act, reason=reason,
                created_at=when or now,
            )

        # 1. A draft in progress (no approval history yet).
        draft = _material_base(
            priya, None, "R105001123", "Door Trim Panel RH",
            material_type="FIN", gross_weight=None,
        )
        draft.status = Material.Status.DRAFT
        draft.save()
        log(draft, priya, ActivityLog.Verb.CREATED_DRAFT, f"Created material {draft.material_no}", days_ago(6))

        # 2. A second draft, closer to completion.
        draft2 = _material_base(
            rekha, None, "R105001124", "Headliner Assy - Beige",
            material_type="FIN", hsn_sac="8708290000",
        )
        draft2.status = Material.Status.DRAFT
        draft2.save()
        log(draft2, rekha, ActivityLog.Verb.CREATED_DRAFT, f"Created material {draft2.material_no}", days_ago(2))

        # 3. Pending - submitted, awaiting review.
        pending = _material_base(
            priya, arun, "R105001125", "B-Pillar Trim LH",
            material_type="SEMI",
        )
        pending.status = Material.Status.PENDING
        pending.approver = arun
        pending.submitted_at = days_ago(1)
        pending.save()
        action(pending, priya, ApprovalAction.Action.SUBMITTED, when=days_ago(1))
        log(pending, priya, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(1))

        # 4. Pending - was rejected once, then resubmitted (richer history).
        resub = _material_base(
            rekha, arun, "R105001126", "Cushion Foam Pad",
            material_type="RAW", base_uom="KG",
        )
        resub.status = Material.Status.PENDING
        resub.approver = arun
        resub.submitted_at = days_ago(3)
        resub.rejected_at = None
        resub.save()
        action(resub, rekha, ApprovalAction.Action.SUBMITTED, when=days_ago(5))
        action(resub, arun, ApprovalAction.Action.REJECTED, "Incorrect HSN/SAC code. Please verify.", when=days_ago(4))
        action(resub, rekha, ApprovalAction.Action.RESUBMITTED, when=days_ago(3))
        log(resub, rekha, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(5))
        log(resub, arun, ActivityLog.Verb.REJECTED, "Incorrect HSN/SAC code. Please verify.", days_ago(4))
        log(resub, rekha, ActivityLog.Verb.RESUBMITTED, "Resubmitted for approval", days_ago(3))

        # 5. Active - fully approved.
        active = _material_base(
            priya, arun, "R105001127", "Sunvisor LH",
            material_type="FIN",
        )
        active.status = Material.Status.ACTIVE
        active.approver = arun
        active.submitted_at = days_ago(12)
        active.approved_at = days_ago(10)
        active.save()
        action(active, priya, ApprovalAction.Action.SUBMITTED, when=days_ago(12))
        action(active, arun, ApprovalAction.Action.APPROVED, when=days_ago(10))
        log(active, priya, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(12))
        log(active, arun, ActivityLog.Verb.APPROVED, "Material approved", days_ago(10))

        # 6. Active - approved very recently (stays in the approvals view for 7 days).
        active2 = _material_base(
            rekha, arun, "R105001128", "Map Pocket Insert",
            material_type="FIN",
        )
        active2.status = Material.Status.ACTIVE
        active2.approver = arun
        active2.submitted_at = days_ago(2)
        active2.approved_at = days_ago(1)
        active2.save()
        action(active2, rekha, ApprovalAction.Action.SUBMITTED, when=days_ago(2))
        action(active2, arun, ApprovalAction.Action.APPROVED, when=days_ago(1))
        log(active2, rekha, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(2))
        log(active2, arun, ActivityLog.Verb.APPROVED, "Material approved", days_ago(1))

        # 7. Rejected - returned to the creator for rework.
        rejected = _material_base(
            priya, arun, "R105001129", "Armrest Foam Block",
            material_type="RAW", base_uom="KG",
        )
        rejected.status = Material.Status.REJECTED
        rejected.approver = arun
        rejected.submitted_at = days_ago(4)
        rejected.rejected_at = days_ago(3)
        rejected.save()
        action(rejected, priya, ApprovalAction.Action.SUBMITTED, when=days_ago(4))
        action(rejected, arun, ApprovalAction.Action.REJECTED, "Duplicate of R105001126.", when=days_ago(3))
        log(rejected, priya, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(4))
        log(rejected, arun, ActivityLog.Verb.REJECTED, "Duplicate of R105001126.", days_ago(3))

        # 8. Inactive - previously approved, now superseded.
        inactive = _material_base(
            rekha, arun, "R105001130", "Console Box - Old Gen",
            material_type="FIN",
        )
        inactive.status = Material.Status.INACTIVE
        inactive.approver = arun
        inactive.submitted_at = days_ago(60)
        inactive.approved_at = days_ago(58)
        inactive.save()
        action(inactive, rekha, ApprovalAction.Action.SUBMITTED, when=days_ago(60))
        action(inactive, arun, ApprovalAction.Action.APPROVED, when=days_ago(58))
        log(inactive, rekha, ActivityLog.Verb.SUBMITTED, "Submitted for approval", days_ago(60))
        log(inactive, arun, ActivityLog.Verb.APPROVED, "Material approved", days_ago(58))

        self.stdout.write(self.style.SUCCESS("Demo data seeded successfully."))
        self.stdout.write(
            self.style.WARNING(
                "Log in as priya / rekha (Creator) or arun (Approver), password: "
                f"{DEFAULT_PASSWORD}"
            )
        )

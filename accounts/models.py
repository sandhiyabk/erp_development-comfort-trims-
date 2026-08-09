from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import User  # noqa: F401  (re-exported for convenience)
from django.db import models


class Profile(models.Model):
    CREATOR = "CREATOR"
    APPROVER = "APPROVER"
    ROLE_CHOICES = [
        (CREATOR, "Creator"),
        (APPROVER, "Approver"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(max_length=10, choices=ROLE_CHOICES)
    display_name = models.CharField(max_length=80)

    def __str__(self):
        return f"{self.display_name} ({self.get_role_display()})"

    @property
    def is_creator(self):
        return self.role == self.CREATOR

    @property
    def is_approver(self):
        return self.role == self.APPROVER


def get_profile(user):
    """Safe accessor for a user's profile; returns None when absent."""
    try:
        return user.profile
    except (User.DoesNotExist, AttributeError):
        return None


def get_role(user):
    profile = get_profile(user)
    return profile.role if profile else None


def create_profile(user, role, display_name):
    return Profile.objects.create(user=user, role=role, display_name=display_name)

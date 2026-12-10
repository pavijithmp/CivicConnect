from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models

from issues.categories import IssueCategory


class Jurisdiction(models.Model):
    class JurisdictionType(models.TextChoices):
        MUNICIPALITY = "municipality", "Municipality"
        PANCHAYAT = "panchayat", "Panchayat"
        CORPORATION = "corporation", "Corporation"
        OTHER = "other", "Other"

    name = models.CharField(max_length=150)
    jurisdiction_type = models.CharField(
        max_length=20,
        choices=JurisdictionType.choices,
        db_index=True,
    )
    district = models.CharField(max_length=150, blank=True)
    state = models.CharField(max_length=150, blank=True)
    boundary = models.JSONField(
        blank=True,
        null=True,
        help_text="Optional GeoJSON boundary for future geographic queries.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("state", "district", "name")
        indexes = [
            models.Index(
                fields=("state", "district", "name"),
                name="jurisdiction_location_idx",
            ),
        ]

    def __str__(self):
        location = ", ".join(part for part in (self.district, self.state) if part)
        return f"{self.name} ({location})" if location else self.name


class Department(models.Model):
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True)
    jurisdiction = models.ForeignKey(
        Jurisdiction,
        on_delete=models.PROTECT,
        related_name="departments",
    )
    officials = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        blank=True,
        related_name="departments",
        help_text="Officials authorized to work for this department.",
    )
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("jurisdiction", "name"),
                name="unique_department_per_jurisdiction",
            ),
        ]

    def __str__(self):
        return f"{self.name} — {self.jurisdiction.name}"


class DepartmentRouting(models.Model):
    jurisdiction = models.ForeignKey(
        Jurisdiction,
        on_delete=models.PROTECT,
        related_name="department_routings",
    )
    category = models.CharField(max_length=30, choices=IssueCategory.choices)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="category_routings",
    )
    assigned_official = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="department_routings",
        null=True,
        blank=True,
        help_text="Official assigned reports routed to this department and category.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("jurisdiction", "category"),
                name="unique_department_routing_per_juris_cat",
            ),
        ]

    def clean(self):
        errors = {}
        if (
            self.department_id
            and self.jurisdiction_id
            and self.department.jurisdiction_id != self.jurisdiction_id
        ):
            errors["department"] = "Choose a department in the selected jurisdiction."

        if self.assigned_official_id:
            user_model = get_user_model()
            official = self.assigned_official
            if (
                official.role != user_model.Role.OFFICIAL
                or official.account_status != user_model.AccountStatus.ACTIVE
                or not official.is_active
            ):
                errors["assigned_official"] = "Choose an active government official."
            elif self.department_id and not self.department.officials.filter(
                pk=official.pk
            ).exists():
                errors["assigned_official"] = (
                    "The official must be authorized for this department."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.get_category_display()} → {self.department}"

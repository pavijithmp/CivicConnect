from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from departments.models import Department, Jurisdiction
from issues.categories import IssueCategory


def validate_image_size(image):
    max_size = 5 * 1024 * 1024
    if image.size > max_size:
        raise ValidationError("Image files must be 5 MB or smaller.")


def issue_image_upload_to(instance, filename):
    extension = Path(filename).suffix.lower()
    return f"issues/{uuid4().hex}{extension}"


class Issue(models.Model):
    Category = IssueCategory

    class Severity(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        REPORTED = "reported", "Reported"
        UNDER_REVIEW = "under_review", "Under Review"
        VERIFIED = "verified", "Verified"
        ASSIGNED = "assigned", "Assigned"
        IN_PROGRESS = "in_progress", "In Progress"
        RESOLVED = "resolved", "Resolved"
        REJECTED = "rejected", "Rejected"
        DUPLICATE = "duplicate", "Duplicate"

    title = models.CharField(max_length=200)
    description = models.TextField()
    category = models.CharField(
        max_length=30,
        choices=Category.choices,
        db_index=True,
    )
    severity = models.CharField(
        max_length=10,
        choices=Severity.choices,
        default=Severity.MEDIUM,
        db_index=True,
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.REPORTED,
        db_index=True,
    )
    latitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-90), MaxValueValidator(90)],
    )
    longitude = models.DecimalField(
        max_digits=9,
        decimal_places=6,
        validators=[MinValueValidator(-180), MaxValueValidator(180)],
    )
    reporter = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="reported_issues",
    )
    jurisdiction = models.ForeignKey(
        Jurisdiction,
        on_delete=models.PROTECT,
        related_name="issues",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=("jurisdiction", "status", "created_at"),
                name="issue_juris_status_date_idx",
            ),
            models.Index(
                fields=("latitude", "longitude"),
                name="issue_lat_lon_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(latitude__gte=-90)
                    & Q(latitude__lte=90)
                    & Q(longitude__gte=-180)
                    & Q(longitude__lte=180)
                ),
                name="issue_coordinates_in_range",
            ),
        ]

    def __str__(self):
        return self.title


ISSUE_STATUS_TRANSITIONS = {
    Issue.Status.REPORTED: (
        Issue.Status.UNDER_REVIEW,
        Issue.Status.REJECTED,
        Issue.Status.DUPLICATE,
    ),
    Issue.Status.UNDER_REVIEW: (
        Issue.Status.VERIFIED,
        Issue.Status.REJECTED,
        Issue.Status.DUPLICATE,
    ),
    Issue.Status.VERIFIED: (
        Issue.Status.ASSIGNED,
        Issue.Status.REJECTED,
        Issue.Status.DUPLICATE,
    ),
    Issue.Status.ASSIGNED: (Issue.Status.IN_PROGRESS,),
    Issue.Status.IN_PROGRESS: (Issue.Status.RESOLVED,),
}


def allowed_issue_status_transitions(status):
    return ISSUE_STATUS_TRANSITIONS.get(status, ())


class IssueImage(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="images",
    )
    image = models.ImageField(
        upload_to=issue_image_upload_to,
        validators=[
            FileExtensionValidator(allowed_extensions=("jpg", "jpeg", "png", "webp")),
            validate_image_size,
        ],
    )
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_issue_images",
    )
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("uploaded_at",)

    def __str__(self):
        return f"Image for {self.issue}"


class Assignment(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="assignments",
    )
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        related_name="assignments",
    )
    assigned_official = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issue_assignments",
    )
    assigned_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_assignments",
        null=True,
        blank=True,
    )
    assigned_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-assigned_at",)
        indexes = [
            models.Index(fields=("department", "assigned_at"), name="assignment_dept_date_idx"),
            models.Index(
                fields=("assigned_official", "assigned_at"),
                name="assignment_official_date_idx",
            ),
        ]

    def clean(self):
        errors = {}
        if self.issue_id and self.department_id:
            if self.issue.jurisdiction_id != self.department.jurisdiction_id:
                errors["department"] = "The department must belong to the issue's jurisdiction."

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
        return f"{self.issue} → {self.department}"


class IssueUpdate(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="updates",
    )
    previous_status = models.CharField(
        max_length=20,
        choices=Issue.Status.choices,
        blank=True,
    )
    new_status = models.CharField(max_length=20, choices=Issue.Status.choices)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issue_updates",
    )
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("issue", "created_at"), name="issue_update_timeline_idx"),
        ]

    def __str__(self):
        return f"{self.issue}: {self.get_new_status_display()}"


class Comment(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issue_comments",
    )
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("issue", "created_at"), name="issue_comment_date_idx"),
        ]

    def __str__(self):
        return f"Comment by {self.user} on {self.issue}"


class Vote(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="votes",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="issue_votes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("issue", "user"),
                name="unique_vote_per_user_issue",
            ),
        ]

    def __str__(self):
        return f"Vote by {self.user} for {self.issue}"


class IssueNotification(models.Model):
    issue = models.ForeignKey(
        Issue,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="issue_notifications",
    )
    message = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    read_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(
                fields=("recipient", "read_at", "created_at"),
                name="issue_notif_recipient_read_idx",
            ),
        ]

    def __str__(self):
        return f"Notification for {self.recipient} about {self.issue}"


def notify_issue_reporter(issue):
    return IssueNotification.objects.create(
        issue=issue,
        recipient=issue.reporter,
        message=f'Your report status changed to "{issue.get_status_display()}".',
    )

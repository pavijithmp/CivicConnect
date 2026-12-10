from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from departments.models import Jurisdiction
from issues.models import Issue, IssueNotification


class CivicLoginTests(TestCase):
    def test_superusers_receive_the_administrator_role(self):
        user = User.objects.create_superuser(
            username="platform-admin",
            password="test-password",
            email="admin@example.com",
        )

        self.assertEqual(user.role, User.Role.ADMINISTRATOR)

    def test_active_user_can_sign_in(self):
        user = User.objects.create_user(
            username="active-citizen",
            password="test-password",
        )

        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.username, "password": "test-password"},
        )

        self.assertRedirects(response, reverse("dashboard:home"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)

    def test_disabled_account_status_cannot_sign_in(self):
        user = User.objects.create_user(
            username="disabled-citizen",
            password="test-password",
            account_status=User.AccountStatus.DISABLED,
        )

        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.username, "password": "test-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This account is not active.")

    def test_citizen_can_register_and_view_profile(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "new-citizen",
                "first_name": "New",
                "last_name": "Citizen",
                "email": "new-citizen@example.com",
                "password1": "A-strong-password-482",
                "password2": "A-strong-password-482",
            },
        )

        user = User.objects.get(username="new-citizen")
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertEqual(user.role, User.Role.CITIZEN)
        self.assertEqual(user.account_status, User.AccountStatus.ACTIVE)
        self.assertTrue(response.wsgi_request.user.is_authenticated)


class CitizenReportTrackingTests(TestCase):
    def setUp(self):
        self.citizen = User.objects.create_user(
            username="tracking-citizen",
            password="test-password",
        )
        self.other_citizen = User.objects.create_user(
            username="other-tracking-citizen",
            password="test-password",
        )
        self.jurisdiction = Jurisdiction.objects.create(
            name="Tracking Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )

    def create_issue(self, title, reporter):
        return Issue.objects.create(
            title=title,
            description="A report for profile tracking.",
            category=Issue.Category.OTHER,
            latitude="12.345678",
            longitude="76.543210",
            reporter=reporter,
            jurisdiction=self.jurisdiction,
        )

    def test_profile_lists_all_reports_and_status_notifications(self):
        reports = [
            self.create_issue(f"Tracked report {index}", self.citizen)
            for index in range(11)
        ]
        notification = IssueNotification.objects.create(
            issue=reports[0],
            recipient=self.citizen,
            message='Your report status changed to "In Progress".',
        )
        self.client.force_login(self.citizen)

        response = self.client.get(reverse("accounts:profile"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Tracked report 10")
        self.assertContains(response, "Your report status changed to", html=False)
        self.assertEqual(response.context["reports"].count(), 11)
        self.assertEqual(response.context["unread_notification_count"], 1)

        response = self.client.post(
            reverse("issues:notification-read", args=(notification.pk,)),
        )

        self.assertRedirects(response, reverse("issues:detail", args=(reports[0].pk,)))
        notification.refresh_from_db()
        self.assertIsNotNone(notification.read_at)

    def test_citizen_cannot_mark_another_users_notification_read(self):
        issue = self.create_issue("Private report", self.other_citizen)
        notification = IssueNotification.objects.create(
            issue=issue,
            recipient=self.other_citizen,
            message='Your report status changed to "Under Review".',
        )
        self.client.force_login(self.citizen)

        response = self.client.post(
            reverse("issues:notification-read", args=(notification.pk,)),
        )

        self.assertEqual(response.status_code, 404)
        notification.refresh_from_db()
        self.assertIsNone(notification.read_at)

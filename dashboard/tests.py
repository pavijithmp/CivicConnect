import re

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from departments.models import Department, Jurisdiction
from issues.models import Assignment, Issue, IssueNotification, IssueUpdate


class HomePageTests(TestCase):
    def test_homepage_shows_live_counts_and_recent_reports(self):
        user = User.objects.create_user(username="citizen", password="test-password")
        jurisdiction = Jurisdiction.objects.create(
            name="Sample Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        Issue.objects.create(
            title="Recently reported pothole",
            description="A road repair is needed.",
            category=Issue.Category.ROAD_MAINTENANCE,
            latitude="12.345678",
            longitude="76.543210",
            reporter=user,
            jurisdiction=jurisdiction,
        )

        response = self.client.get(reverse("dashboard:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Recently reported pothole")
        self.assertEqual(response.context["issue_counts"]["total"], 1)
        self.assertEqual(response.context["issue_counts"]["active"], 1)
        self.assertEqual(response.context["issue_counts"]["resolved"], 0)

    def test_homepage_shows_empty_state_without_reports(self):
        response = self.client.get(reverse("dashboard:home"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "No reports yet")
        self.assertEqual(response.context["issue_counts"]["total"], 0)


class OfficialDashboardTests(TestCase):
    def setUp(self):
        self.jurisdiction = Jurisdiction.objects.create(
            name="Official Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        self.department = Department.objects.create(
            name="Roads",
            jurisdiction=self.jurisdiction,
        )
        self.official = User.objects.create_user(
            username="assigned-official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        self.department.officials.add(self.official)
        self.citizen = User.objects.create_user(
            username="dashboard-citizen",
            password="test-password",
            role=User.Role.CITIZEN,
        )
        self.issue = Issue.objects.create(
            title="Pothole assigned to roads",
            description="A large pothole needs repair.",
            category=Issue.Category.ROAD_MAINTENANCE,
            status=Issue.Status.ASSIGNED,
            latitude="12.345678",
            longitude="76.543210",
            reporter=self.citizen,
            jurisdiction=self.jurisdiction,
        )
        Assignment.objects.create(
            issue=self.issue,
            department=self.department,
            assigned_official=self.official,
            assigned_by=self.citizen,
        )

    def test_official_can_view_and_update_assigned_issue(self):
        self.client.force_login(self.official)

        page = self.client.get(reverse("dashboard:official"))
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, self.issue.title)

        response = self.client.post(
            reverse("dashboard:update-status", args=(self.issue.pk,)),
            {"status": Issue.Status.IN_PROGRESS, "description": "Repair crew dispatched."},
        )

        self.assertRedirects(response, reverse("dashboard:official"))
        self.issue.refresh_from_db()
        self.assertEqual(self.issue.status, Issue.Status.IN_PROGRESS)
        update = IssueUpdate.objects.get(issue=self.issue)
        self.assertEqual(update.updated_by, self.official)
        self.assertEqual(update.description, "Repair crew dispatched.")
        self.assertEqual(IssueNotification.objects.filter(issue=self.issue).count(), 1)

    def test_official_dashboard_shows_status_buttons_in_requested_order(self):
        self.client.force_login(self.official)

        response = self.client.get(reverse("dashboard:official"))

        self.assertEqual(response.status_code, 200)
        response_html = response.content.decode()
        button_statuses = re.findall(
            r'name="status"\s+value="([^"]+)"',
            response_html,
        )
        self.assertEqual(
            button_statuses,
            [
                Issue.Status.REPORTED,
                Issue.Status.UNDER_REVIEW,
                Issue.Status.VERIFIED,
                Issue.Status.ASSIGNED,
                Issue.Status.IN_PROGRESS,
                Issue.Status.RESOLVED,
                Issue.Status.REJECTED,
                Issue.Status.DUPLICATE,
            ],
        )

    def test_official_can_set_any_different_valid_status(self):
        self.client.force_login(self.official)

        for status in Issue.Status.values:
            if status == Issue.Status.ASSIGNED:
                continue
            Issue.objects.filter(pk=self.issue.pk).update(status=Issue.Status.ASSIGNED)

            response = self.client.post(
                reverse("dashboard:update-status", args=(self.issue.pk,)),
                {"status": status},
            )

            self.assertRedirects(response, reverse("dashboard:official"))
            self.issue.refresh_from_db()
            self.assertEqual(self.issue.status, status)
        self.assertEqual(IssueNotification.objects.filter(issue=self.issue).count(), 7)

    def test_official_cannot_update_unassigned_issue(self):
        other_issue = Issue.objects.create(
            title="Unassigned report",
            description="This report belongs to another workflow.",
            category=Issue.Category.OTHER,
            latitude="12.000000",
            longitude="76.000000",
            reporter=self.citizen,
            jurisdiction=self.jurisdiction,
        )
        self.client.force_login(self.official)

        response = self.client.post(
            reverse("dashboard:update-status", args=(other_issue.pk,)),
            {"status": Issue.Status.RESOLVED},
        )

        self.assertEqual(response.status_code, 404)

    def test_department_official_sees_department_assigned_issue(self):
        department_issue = Issue.objects.create(
            title="Department-level report",
            description="This report is assigned to the roads department.",
            category=Issue.Category.ROAD_MAINTENANCE,
            status=Issue.Status.ASSIGNED,
            latitude="12.345678",
            longitude="76.543210",
            reporter=self.citizen,
            jurisdiction=self.jurisdiction,
        )
        Assignment.objects.create(
            issue=department_issue,
            department=self.department,
            assigned_by=self.citizen,
        )
        self.client.force_login(self.official)

        page = self.client.get(reverse("dashboard:official"))

        self.assertEqual(page.status_code, 200)
        self.assertContains(page, department_issue.title)

        response = self.client.post(
            reverse("dashboard:update-status", args=(department_issue.pk,)),
            {"status": Issue.Status.IN_PROGRESS, "description": "Work started."},
        )

        self.assertRedirects(response, reverse("dashboard:official"))
        department_issue.refresh_from_db()
        self.assertEqual(department_issue.status, Issue.Status.IN_PROGRESS)

    def test_department_official_does_not_see_issue_assigned_to_another_official(self):
        other_official = User.objects.create_user(
            username="another-official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        self.department.officials.add(other_official)
        assigned_issue = Issue.objects.create(
            title="Individually assigned report",
            description="This report belongs to another employee.",
            category=Issue.Category.ROAD_MAINTENANCE,
            status=Issue.Status.ASSIGNED,
            latitude="12.345678",
            longitude="76.543210",
            reporter=self.citizen,
            jurisdiction=self.jurisdiction,
        )
        Assignment.objects.create(
            issue=assigned_issue,
            department=self.department,
            assigned_official=other_official,
            assigned_by=self.citizen,
        )
        self.client.force_login(self.official)

        response = self.client.get(reverse("dashboard:official"))

        self.assertNotContains(response, assigned_issue.title)


class AdministratorAssignmentTests(TestCase):
    def setUp(self):
        self.jurisdiction = Jurisdiction.objects.create(
            name="Admin Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        self.department = Department.objects.create(
            name="Public Works",
            jurisdiction=self.jurisdiction,
        )
        self.official = User.objects.create_user(
            username="admin-assigned-official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        self.department.officials.add(self.official)
        self.admin = User.objects.create_superuser(
            username="assignment-admin",
            password="test-password",
        )
        self.citizen = User.objects.create_user(
            username="assignment-citizen",
            password="test-password",
        )
        self.issue = Issue.objects.create(
            title="Street needs review",
            description="Please inspect this street.",
            category=Issue.Category.ROAD_MAINTENANCE,
            latitude="12.345678",
            longitude="76.543210",
            reporter=self.citizen,
            jurisdiction=self.jurisdiction,
        )

    def test_admin_can_review_verify_and_assign_report(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("dashboard:assignments")).status_code, 200)

        for status in (Issue.Status.UNDER_REVIEW, Issue.Status.VERIFIED):
            response = self.client.post(
                reverse("dashboard:review-status", args=(self.issue.pk,)),
                {"status": status, "description": f"Reviewed as {status}."},
            )
            self.assertRedirects(response, reverse("dashboard:assignments"))
            self.issue.refresh_from_db()
            self.assertEqual(self.issue.status, status)

        response = self.client.post(
            reverse("dashboard:assign-issue", args=(self.issue.pk,)),
            {
                f"issue-{self.issue.pk}-department": self.department.pk,
                f"issue-{self.issue.pk}-assigned_official": self.official.pk,
            },
        )

        self.assertRedirects(response, reverse("dashboard:assignments"))
        self.issue.refresh_from_db()
        self.assertEqual(self.issue.status, Issue.Status.ASSIGNED)
        assignment = self.issue.assignments.get()
        self.assertEqual(assignment.department, self.department)
        self.assertEqual(assignment.assigned_official, self.official)
        self.assertEqual(assignment.assigned_by, self.admin)
        self.assertEqual(self.issue.updates.count(), 3)
        self.assertEqual(IssueNotification.objects.filter(issue=self.issue).count(), 3)

    def test_admin_cannot_assign_official_from_another_department(self):
        another_department = Department.objects.create(
            name="Sanitation",
            jurisdiction=self.jurisdiction,
        )
        another_official = User.objects.create_user(
            username="other-department-official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        another_department.officials.add(another_official)
        self.issue.status = Issue.Status.VERIFIED
        self.issue.save(update_fields=("status",))
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("dashboard:assign-issue", args=(self.issue.pk,)),
            {
                f"issue-{self.issue.pk}-department": self.department.pk,
                f"issue-{self.issue.pk}-assigned_official": another_official.pk,
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["queued_issues"][0].assignment_form.errors)
        self.assertFalse(self.issue.assignments.exists())
        self.issue.refresh_from_db()
        self.assertEqual(self.issue.status, Issue.Status.VERIFIED)

    def test_citizen_cannot_access_administrator_assignment_workflow(self):
        self.client.force_login(self.citizen)

        response = self.client.get(reverse("dashboard:assignments"))

        self.assertEqual(response.status_code, 403)

    def test_legacy_superuser_can_access_assignment_workflow(self):
        legacy_superuser = User.objects.create_superuser(
            username="legacy-superuser",
            password="test-password",
            role=User.Role.CITIZEN,
        )
        self.client.force_login(legacy_superuser)

        response = self.client.get(reverse("dashboard:assignments"))

        self.assertEqual(response.status_code, 200)

    def test_admin_can_filter_report_register_by_department_and_jurisdiction(self):
        other_jurisdiction = Jurisdiction.objects.create(
            name="Other Admin Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        other_department = Department.objects.create(
            name="Other Roads",
            jurisdiction=other_jurisdiction,
        )
        other_issue = Issue.objects.create(
            title="Report in another jurisdiction",
            description="A separate report for register filtering.",
            category=Issue.Category.ROAD_MAINTENANCE,
            latitude="11.000000",
            longitude="77.000000",
            reporter=self.citizen,
            jurisdiction=other_jurisdiction,
        )
        Assignment.objects.create(
            issue=self.issue,
            department=self.department,
            assigned_by=self.admin,
        )
        Assignment.objects.create(
            issue=other_issue,
            department=other_department,
            assigned_by=self.admin,
        )
        self.client.force_login(self.admin)

        all_reports = self.client.get(reverse("dashboard:assignments"))
        department_reports = self.client.get(
            reverse("dashboard:assignments"),
            {"department": self.department.pk},
        )
        jurisdiction_reports = self.client.get(
            reverse("dashboard:assignments"),
            {"jurisdiction": other_jurisdiction.pk},
        )

        self.assertEqual(all_reports.context["reports_page"].paginator.count, 2)
        self.assertEqual(
            [report.pk for report in department_reports.context["reports_page"]],
            [self.issue.pk],
        )
        self.assertEqual(
            [report.pk for report in jurisdiction_reports.context["reports_page"]],
            [other_issue.pk],
        )

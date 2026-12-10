from io import BytesIO
from tempfile import TemporaryDirectory
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from accounts.models import User
from departments.models import Department, DepartmentRouting, Jurisdiction
from issues.models import Assignment, Comment, Issue, IssueUpdate, Vote


class IssueConstraintTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="citizen",
            password="test-password",
        )
        self.jurisdiction = Jurisdiction.objects.create(
            name="Sample Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        self.issue = Issue.objects.create(
            title="Broken streetlight",
            description="Streetlight is not working.",
            category=Issue.Category.ELECTRICITY,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )

    def test_user_cannot_vote_twice_for_same_issue(self):
        Vote.objects.create(issue=self.issue, user=self.user)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Vote.objects.create(issue=self.issue, user=self.user)

    def test_database_rejects_coordinates_out_of_range(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Issue.objects.create(
                    title="Invalid location",
                    description="Coordinates must be within valid bounds.",
                    category=Issue.Category.OTHER,
                    latitude=Decimal("91"),
                    longitude=Decimal("0"),
                    reporter=self.user,
                    jurisdiction=self.jurisdiction,
                )

    def test_assignment_requires_authorized_official_in_same_jurisdiction(self):
        department = Department.objects.create(
            name="Public Works",
            jurisdiction=self.jurisdiction,
        )
        official = User.objects.create_user(
            username="official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        assignment = Assignment(
            issue=self.issue,
            department=department,
            assigned_official=official,
            assigned_by=self.user,
        )

        with self.assertRaisesMessage(
            ValidationError,
            "The official must be authorized for this department.",
        ):
            assignment.full_clean()

        department.officials.add(official)
        assignment.full_clean()
        assignment.save()
        self.assertEqual(self.issue.assignments.get(), assignment)


class PublicIssueMapTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="map-citizen", password="test-password")
        self.jurisdiction = Jurisdiction.objects.create(
            name="Map Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )
        self.issue = Issue.objects.create(
            title="Streetlight near the park",
            description="The lamp is broken.",
            category=Issue.Category.ELECTRICITY,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )

    def test_map_page_renders_location_controls_and_filters(self):
        response = self.client.get(reverse("issues:map"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Choose a location")
        self.assertContains(response, "Search reports")
        self.assertContains(response, "Interactive map showing public issue reports")

    def test_geojson_filters_reports_and_omits_private_user_data(self):
        Issue.objects.create(
            title="Duplicate streetlight report",
            description="Already reported.",
            category=Issue.Category.ELECTRICITY,
            status=Issue.Status.DUPLICATE,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )

        response = self.client.get(
            reverse("issues:map-data"),
            {
                "bbox": "70,5,80,20",
                "category": Issue.Category.ELECTRICITY,
                "q": "broken",
            },
        )

        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["features"]), 1)
        feature = data["features"][0]
        self.assertEqual(feature["properties"]["title"], self.issue.title)
        self.assertEqual(feature["geometry"]["coordinates"], [76.54321, 12.345678])
        self.assertEqual(
            feature["properties"]["detail_url"],
            reverse("issues:detail", args=(self.issue.pk,)),
        )
        self.assertNotIn("reporter", feature["properties"])
        self.assertNotIn("description", feature["properties"])

    def test_map_data_rejects_invalid_filter_and_bounds(self):
        invalid_category = self.client.get(
            reverse("issues:map-data"),
            {"category": "not-a-category"},
        )
        invalid_bounds = self.client.get(
            reverse("issues:map-data"),
            {"bbox": "not,valid,bounds"},
        )

        self.assertEqual(invalid_category.status_code, 400)
        self.assertEqual(invalid_bounds.status_code, 400)

    def test_map_data_is_read_only(self):
        response = self.client.post(reverse("issues:map-data"))

        self.assertEqual(response.status_code, 405)

    def test_map_data_supports_viewports_crossing_the_date_line(self):
        Issue.objects.create(
            title="Coastal light",
            description="A light near the date line is out.",
            category=Issue.Category.ELECTRICITY,
            latitude=Decimal("0"),
            longitude=Decimal("-175"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )

        response = self.client.get(
            reverse("issues:map-data"),
            {"bbox": "170,-5,-170,5"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["features"]), 1)
        self.assertEqual(response.json()["features"][0]["properties"]["title"], "Coastal light")


class IssueReportWorkflowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="reporter",
            password="test-password",
            role=User.Role.CITIZEN,
        )
        self.jurisdiction = Jurisdiction.objects.create(
            name="Reporting Municipality",
            jurisdiction_type=Jurisdiction.JurisdictionType.MUNICIPALITY,
        )

    @staticmethod
    def make_png():
        buffer = BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(buffer, format="PNG")
        return SimpleUploadedFile(
            "streetlight.png",
            buffer.getvalue(),
            content_type="image/png",
        )

    def report_data(self):
        return {
            "title": "Streetlight out near the school",
            "description": "The streetlight has not worked for several nights.",
            "category": Issue.Category.ELECTRICITY,
            "severity": Issue.Severity.HIGH,
            "jurisdiction": self.jurisdiction.pk,
            "latitude": "12.345678",
            "longitude": "76.543210",
        }

    def test_anonymous_reporter_is_sent_to_sign_in(self):
        response = self.client.get(reverse("issues:create"))

        self.assertRedirects(
            response,
            f"{reverse('accounts:login')}?next={reverse('issues:create')}",
        )

    def test_report_form_has_map_controls_without_visible_coordinates(self):
        self.client.force_login(self.user)

        response = self.client.get(reverse("issues:create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="issueLocationMap"')
        self.assertContains(response, 'id="useCurrentLocation"')
        self.assertContains(response, "Click anywhere on the map")
        self.assertNotContains(response, 'id="selectedLatitude"')
        self.assertNotContains(response, 'id="selectedLongitude"')
        self.assertTrue(response.context["form"].fields["images"].required)

    def test_report_saves_reporter_image_and_initial_status_history(self):
        self.client.force_login(self.user)
        media_directory = TemporaryDirectory()
        self.addCleanup(media_directory.cleanup)

        with override_settings(MEDIA_ROOT=media_directory.name):
            response = self.client.post(
                reverse("issues:create"),
                {**self.report_data(), "images": self.make_png()},
            )
            issue = Issue.objects.get(title="Streetlight out near the school")
            uploaded_image = issue.images.get()
            self.assertTrue(uploaded_image.image.storage.exists(uploaded_image.image.name))

        self.assertRedirects(response, reverse("issues:detail", args=(issue.pk,)))
        self.assertEqual(issue.reporter, self.user)
        self.assertEqual(issue.status, Issue.Status.REPORTED)
        self.assertEqual(issue.images.count(), 1)
        self.assertEqual(issue.images.get().uploaded_by, self.user)
        update = issue.updates.get()
        self.assertEqual(update.new_status, Issue.Status.REPORTED)
        self.assertEqual(update.updated_by, self.user)

    def test_report_is_routed_to_matching_department(self):
        department = Department.objects.create(
            name="Electrical Services",
            jurisdiction=self.jurisdiction,
        )
        official = User.objects.create_user(
            username="routed-official",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        department.officials.add(official)
        DepartmentRouting.objects.create(
            jurisdiction=self.jurisdiction,
            category=Issue.Category.ELECTRICITY,
            department=department,
            assigned_official=official,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("issues:create"),
            {**self.report_data(), "images": self.make_png()},
        )

        issue = Issue.objects.get(title="Streetlight out near the school")
        assignment = issue.assignments.get()
        self.assertRedirects(response, reverse("issues:detail", args=(issue.pk,)))
        self.assertEqual(issue.status, Issue.Status.ASSIGNED)
        self.assertEqual(assignment.department, department)
        self.assertEqual(assignment.assigned_official, official)
        self.assertIsNone(assignment.assigned_by)
        update = issue.updates.get()
        self.assertEqual(update.new_status, Issue.Status.ASSIGNED)
        self.assertIn(department.name, update.description)

    def test_report_without_photograph_is_rejected(self):
        self.client.force_login(self.user)

        response = self.client.post(reverse("issues:create"), self.report_data())

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("images"))
        self.assertEqual(Issue.objects.count(), 0)

    def test_invalid_image_is_rejected_without_creating_issue(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("issues:create"),
            {
                **self.report_data(),
                "images": SimpleUploadedFile(
                    "not-an-image.txt",
                    b"not an image",
                    content_type="text/plain",
                ),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("images"))
        self.assertEqual(Issue.objects.count(), 0)

    def test_missing_location_is_rejected_without_creating_issue(self):
        self.client.force_login(self.user)
        data = self.report_data()
        data.pop("latitude")
        data.pop("longitude")
        data["images"] = self.make_png()

        response = self.client.post(reverse("issues:create"), data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("latitude"))
        self.assertTrue(response.context["form"].has_error("longitude"))
        self.assertEqual(Issue.objects.count(), 0)

    def test_invalid_coordinates_are_rejected_without_creating_issue(self):
        self.client.force_login(self.user)
        data = self.report_data()
        data["latitude"] = "91"
        data["longitude"] = "-181"
        data["images"] = self.make_png()

        response = self.client.post(reverse("issues:create"), data)

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].has_error("latitude"))
        self.assertTrue(response.context["form"].has_error("longitude"))
        self.assertEqual(Issue.objects.count(), 0)

    def test_non_citizen_cannot_submit_report(self):
        official = User.objects.create_user(
            username="official-report-test",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        self.client.force_login(official)

        response = self.client.get(reverse("issues:create"))

        self.assertEqual(response.status_code, 403)

    def test_public_detail_shows_report_and_location(self):
        data = self.report_data()
        data["jurisdiction"] = self.jurisdiction
        issue = Issue.objects.create(
            **data,
            reporter=self.user,
        )
        IssueUpdate.objects.create(
            issue=issue,
            new_status=Issue.Status.REPORTED,
            updated_by=self.user,
            description="Report submitted.",
        )

        response = self.client.get(reverse("issues:detail", args=(issue.pk,)))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, issue.title)
        self.assertContains(response, "Reported location")
        self.assertContains(response, "Report submitted.")

    def test_citizen_can_add_comment(self):
        issue = Issue.objects.create(
            title="Community comment test",
            description="A report for comment testing.",
            category=Issue.Category.OTHER,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("issues:comment", args=(issue.pk,)),
            {"content": "This has happened near the south entrance."},
        )

        self.assertRedirects(response, reverse("issues:detail", args=(issue.pk,)))
        comment = Comment.objects.get(issue=issue)
        self.assertEqual(comment.user, self.user)
        self.assertEqual(comment.content, "This has happened near the south entrance.")

    def test_citizen_can_toggle_support(self):
        issue = Issue.objects.create(
            title="Community support test",
            description="A report for support testing.",
            category=Issue.Category.OTHER,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )
        self.client.force_login(self.user)

        first_response = self.client.post(reverse("issues:vote", args=(issue.pk,)))
        self.assertEqual(Vote.objects.filter(issue=issue, user=self.user).count(), 1)

        second_response = self.client.post(reverse("issues:vote", args=(issue.pk,)))
        self.assertEqual(Vote.objects.filter(issue=issue, user=self.user).count(), 0)
        self.assertRedirects(first_response, reverse("issues:detail", args=(issue.pk,)))
        self.assertRedirects(second_response, reverse("issues:detail", args=(issue.pk,)))

    def test_hidden_reporter_issue_does_not_offer_upvote(self):
        issue = Issue.objects.create(
            title="Hidden report",
            description="A report that is not publicly visible.",
            category=Issue.Category.OTHER,
            status=Issue.Status.REJECTED,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )
        self.client.force_login(self.user)

        detail_response = self.client.get(reverse("issues:detail", args=(issue.pk,)))
        vote_response = self.client.post(
            reverse("issues:vote", args=(issue.pk,)),
            follow=True,
        )

        self.assertEqual(detail_response.status_code, 200)
        self.assertNotContains(detail_response, "Upvote this report")
        self.assertEqual(vote_response.status_code, 200)
        self.assertContains(
            vote_response,
            "Upvotes are not available for rejected or duplicate reports.",
        )
        self.assertFalse(Vote.objects.filter(issue=issue, user=self.user).exists())

        another_citizen = User.objects.create_user(
            username="another-citizen",
            password="test-password",
        )
        self.client.force_login(another_citizen)
        inaccessible_vote_response = self.client.post(
            reverse("issues:vote", args=(issue.pk,)),
        )

        self.assertEqual(inaccessible_vote_response.status_code, 404)

    def test_official_can_upvote_issue(self):
        issue = Issue.objects.create(
            title="Official upvote test",
            description="A report for upvote permission testing.",
            category=Issue.Category.OTHER,
            latitude=Decimal("12.345678"),
            longitude=Decimal("76.543210"),
            reporter=self.user,
            jurisdiction=self.jurisdiction,
        )
        official = User.objects.create_user(
            username="official-voter",
            password="test-password",
            role=User.Role.OFFICIAL,
        )
        self.client.force_login(official)

        response = self.client.post(reverse("issues:vote", args=(issue.pk,)))

        self.assertRedirects(response, reverse("issues:detail", args=(issue.pk,)))
        self.assertTrue(Vote.objects.filter(issue=issue, user=official).exists())

from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponseBadRequest, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.models import User
from accounts.decorators import role_required
from departments.models import DepartmentRouting

from .forms import CommentForm, IssueReportForm
from .models import Assignment, Issue, IssueImage, IssueNotification, IssueUpdate, Vote


MAX_MAP_RESULTS = 500
HIDDEN_PUBLIC_STATUSES = (Issue.Status.REJECTED, Issue.Status.DUPLICATE)


def _coordinates_from_query(request):
    latitude = request.GET.get("latitude")
    longitude = request.GET.get("longitude")
    if latitude is None and longitude is None:
        return None, None
    if not latitude or not longitude:
        return None, "Both latitude and longitude are required."
    if len(latitude) > 32 or len(longitude) > 32:
        return None, "Location coordinates are too long."

    try:
        latitude = Decimal(latitude)
        longitude = Decimal(longitude)
    except InvalidOperation:
        return None, "Location coordinates must be numeric."
    if (
        not latitude.is_finite()
        or not longitude.is_finite()
        or not -90 <= latitude <= 90
        or not -180 <= longitude <= 180
    ):
        return None, "Location coordinates are outside valid ranges."
    return (latitude, longitude), None


@require_GET
def issue_map(request):
    coordinates, coordinate_error = _coordinates_from_query(request)
    if coordinate_error:
        return HttpResponseBadRequest(coordinate_error)

    initial_latitude, initial_longitude = coordinates or ("", "")
    return render(
        request,
        "issues/map.html",
        {
            "categories": Issue.Category.choices,
            "statuses": tuple(
                choice
                for choice in Issue.Status.choices
                if choice[0] not in HIDDEN_PUBLIC_STATUSES
            ),
            "map_center_latitude": settings.MAP_CENTER_LATITUDE,
            "map_center_longitude": settings.MAP_CENTER_LONGITUDE,
            "map_default_zoom": settings.MAP_DEFAULT_ZOOM,
            "initial_latitude": initial_latitude,
            "initial_longitude": initial_longitude,
            "selection_mode": request.GET.get("pick") == "1",
            "report_url": reverse("issues:create"),
        },
    )


def _parse_bbox(value):
    if not value:
        return None, None
    if len(value) > 128:
        return None, "Bounding box is too long."

    try:
        west, south, east, north = (Decimal(part) for part in value.split(","))
    except (InvalidOperation, ValueError):
        return None, "Bounding box must contain four numeric coordinates."

    if not all(value.is_finite() for value in (west, south, east, north)):
        return None, "Bounding box coordinates must be finite numbers."
    if not (
        -180 <= west <= 180
        and -180 <= east <= 180
        and west != east
        and -90 <= south < north <= 90
    ):
        return None, "Bounding box coordinates are outside valid ranges."
    return (west, south, east, north), None


@require_GET
def issue_map_data(request):
    category = request.GET.get("category", "")
    status = request.GET.get("status", "")
    search = request.GET.get("q", "").strip()

    if category and category not in Issue.Category.values:
        return JsonResponse({"error": "Choose a valid issue category."}, status=400)
    if status and status not in Issue.Status.values:
        return JsonResponse({"error": "Choose a valid issue status."}, status=400)
    if len(search) > 100:
        return JsonResponse({"error": "Search text must be 100 characters or fewer."}, status=400)

    bbox, bbox_error = _parse_bbox(request.GET.get("bbox", ""))
    if bbox_error:
        return JsonResponse({"error": bbox_error}, status=400)

    issues = Issue.objects.exclude(status__in=HIDDEN_PUBLIC_STATUSES)
    if category:
        issues = issues.filter(category=category)
    if status:
        issues = issues.filter(status=status)
    if search:
        issues = issues.filter(Q(title__icontains=search) | Q(description__icontains=search))
    if bbox:
        west, south, east, north = bbox
        longitude_filter = (
            Q(longitude__gte=west) | Q(longitude__lte=east)
            if west > east
            else Q(longitude__gte=west, longitude__lte=east)
        )
        issues = issues.filter(longitude_filter, latitude__gte=south, latitude__lte=north)

    rows = list(
        issues.order_by("-created_at", "id")
        .values("id", "title", "category", "status", "severity", "latitude", "longitude")[
            : MAX_MAP_RESULTS + 1
        ]
    )
    truncated = len(rows) > MAX_MAP_RESULTS
    features = [
        {
            "type": "Feature",
            "geometry": {
                "type": "Point",
                "coordinates": [float(issue["longitude"]), float(issue["latitude"])],
            },
            "properties": {
                "id": issue["id"],
                "title": issue["title"],
                "category": issue["category"],
                "category_label": Issue.Category(issue["category"]).label,
                "status": issue["status"],
                "status_label": Issue.Status(issue["status"]).label,
                "severity": issue["severity"],
                "severity_label": Issue.Severity(issue["severity"]).label,
                "detail_url": reverse("issues:detail", args=(issue["id"],)),
            },
        }
        for issue in rows[:MAX_MAP_RESULTS]
    ]
    return JsonResponse(
        {
            "type": "FeatureCollection",
            "features": features,
            "truncated": truncated,
        },
        content_type="application/geo+json",
    )


@role_required(User.Role.CITIZEN)
@require_http_methods(["GET", "POST"])
def issue_create(request):
    coordinates, coordinate_error = _coordinates_from_query(request)
    if coordinate_error:
        return HttpResponseBadRequest(coordinate_error)

    if request.method == "POST":
        form = IssueReportForm(request.POST, request.FILES)
    else:
        initial = {}
        if coordinates:
            initial.update(latitude=coordinates[0], longitude=coordinates[1])
        form = IssueReportForm(initial=initial)

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            issue = form.save(commit=False)
            issue.reporter = request.user
            issue.full_clean()
            routing = (
                DepartmentRouting.objects.filter(
                    jurisdiction=issue.jurisdiction,
                    category=issue.category,
                    jurisdiction__is_active=True,
                    department__is_active=True,
                )
                .select_related("department")
                .first()
            )
            if routing:
                issue.status = Issue.Status.ASSIGNED
            issue.save()
            if routing:
                Assignment.objects.create(
                    issue=issue,
                    department=routing.department,
                    assigned_official=routing.assigned_official,
                    assigned_by=None,
                )
            for image in form.cleaned_data["images"]:
                IssueImage.objects.create(
                    issue=issue,
                    image=image,
                    uploaded_by=request.user,
                )
            IssueUpdate.objects.create(
                issue=issue,
                new_status=issue.status,
                updated_by=request.user,
                description=(
                    f"Report submitted and automatically routed to "
                    f"{routing.department.name}."
                    if routing
                    else "Report submitted. It is awaiting department routing."
                ),
            )
        messages.success(request, "Your issue report was submitted.")
        return redirect("issues:detail", pk=issue.pk)

    return render(
        request,
        "issues/report_form.html",
        {
            "form": form,
            "jurisdictions_available": form.fields["jurisdiction"].queryset.exists(),
            "map_center_latitude": settings.MAP_CENTER_LATITUDE,
            "map_center_longitude": settings.MAP_CENTER_LONGITUDE,
            "map_default_zoom": settings.MAP_DEFAULT_ZOOM,
        },
    )


@require_GET
def issue_detail(request, pk):
    issues = Issue.objects.all()
    user = request.user
    can_view_hidden = (
        user.is_authenticated
        and (user.role == User.Role.ADMINISTRATOR or Issue.objects.filter(pk=pk, reporter=user).exists())
    )
    if not can_view_hidden:
        issues = issues.exclude(status__in=HIDDEN_PUBLIC_STATUSES)
    issue = get_object_or_404(
        issues.select_related("jurisdiction").prefetch_related(
            "images",
            "updates__updated_by",
            "comments__user",
        ),
        pk=pk,
    )
    current_assignment = issue.assignments.select_related("department").first()
    has_voted = (
        request.user.is_authenticated
        and issue.votes.filter(user=request.user).exists()
    )
    comment_form = CommentForm()
    return render(
        request,
        "issues/detail.html",
        {
            "issue": issue,
            "current_assignment": current_assignment,
            "vote_count": issue.votes.count(),
            "has_voted": has_voted,
            "can_vote": issue.status not in HIDDEN_PUBLIC_STATUSES,
            "comment_form": comment_form,
        },
    )


@require_POST
@login_required
def issue_vote(request, pk):
    issues = Issue.objects.all()
    can_view_hidden = (
        request.user.role == User.Role.ADMINISTRATOR
        or Issue.objects.filter(pk=pk, reporter=request.user).exists()
    )
    if not can_view_hidden:
        issues = issues.exclude(status__in=HIDDEN_PUBLIC_STATUSES)
    issue = get_object_or_404(issues, pk=pk)
    if issue.status in HIDDEN_PUBLIC_STATUSES:
        messages.error(request, "Upvotes are not available for rejected or duplicate reports.")
        return redirect("issues:detail", pk=issue.pk)

    if (
        request.user.account_status != User.AccountStatus.ACTIVE
        or not request.user.is_active
    ):
        raise PermissionDenied

    vote, created = Vote.objects.get_or_create(issue=issue, user=request.user)
    if not created:
        vote.delete()
        messages.success(request, "Your support was removed.")
    else:
        messages.success(request, "Thanks for supporting this issue.")
    return redirect("issues:detail", pk=issue.pk)


@require_POST
@login_required
def issue_comment(request, pk):
    issue = get_object_or_404(Issue.objects.exclude(status__in=HIDDEN_PUBLIC_STATUSES), pk=pk)
    if request.user.role != User.Role.CITIZEN or request.user.account_status != User.AccountStatus.ACTIVE:
        raise PermissionDenied

    form = CommentForm(request.POST)
    if form.is_valid():
        comment = form.save(commit=False)
        comment.issue = issue
        comment.user = request.user
        comment.save()
        messages.success(request, "Your comment was posted.")
    else:
        for error in form.errors.values():
            messages.error(request, " ".join(error))
    return redirect("issues:detail", pk=issue.pk)


@role_required(User.Role.CITIZEN)
@require_POST
def mark_notification_read(request, pk):
    notification = get_object_or_404(
        IssueNotification.objects.filter(recipient=request.user),
        pk=pk,
    )
    if notification.read_at is None:
        notification.read_at = timezone.now()
        notification.save(update_fields=("read_at",))
    return redirect("issues:detail", pk=notification.issue_id)

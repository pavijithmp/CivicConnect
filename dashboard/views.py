from django.contrib import messages
from django.db import transaction
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST

from accounts.decorators import role_required
from accounts.models import User
from departments.models import Department, Jurisdiction
from issues.models import (
    Assignment,
    Issue,
    IssueUpdate,
    allowed_issue_status_transitions,
    notify_issue_reporter,
)

from .forms import AssignmentForm


def _record_status_change(issue, updated_by, new_status, description):
    previous_status = issue.status
    issue.status = new_status
    issue.save(update_fields=("status", "updated_at"))
    IssueUpdate.objects.create(
        issue=issue,
        previous_status=previous_status,
        new_status=new_status,
        updated_by=updated_by,
        description=description,
    )
    notify_issue_reporter(issue)


def _assigned_issues_for_official(official):
    return Issue.objects.filter(
        Q(assignments__assigned_official=official)
        | Q(
            assignments__assigned_official__isnull=True,
            assignments__department__officials=official,
        )
    )


def home(request):
    issue_counts = Issue.objects.aggregate(
        total=Count("id"),
        resolved=Count("id", filter=Q(status=Issue.Status.RESOLVED)),
        active=Count(
            "id",
            filter=~Q(
                status__in=(
                    Issue.Status.RESOLVED,
                    Issue.Status.REJECTED,
                    Issue.Status.DUPLICATE,
                )
            ),
        ),
    )
    recent_issues = Issue.objects.only(
        "title",
        "category",
        "severity",
        "status",
        "created_at",
    )[:4]

    return render(
        request,
        "home.html",
        {
            "issue_counts": issue_counts,
            "recent_issues": recent_issues,
        },
    )


@role_required(User.Role.OFFICIAL)
def official_dashboard(request):
    assigned_issues = (
        _assigned_issues_for_official(request.user)
        .select_related("jurisdiction")
        .distinct()
        .order_by("-updated_at")
    )
    status_filter = request.GET.get("status", "")
    if status_filter in Issue.Status.values:
        assigned_issues = assigned_issues.filter(status=status_filter)

    return render(
        request,
        "dashboard/official.html",
        {
            "assigned_issues": assigned_issues,
            "status_choices": Issue.Status.choices,
            "status_filter": status_filter,
        },
    )


@require_POST
@role_required(User.Role.OFFICIAL)
def update_issue_status(request, pk):
    new_status = request.POST.get("status", "")
    description = request.POST.get("description", "").strip()

    if len(description) > 1000:
        messages.error(request, "The update description must be 1,000 characters or fewer.")
        return redirect("dashboard:official")

    with transaction.atomic():
        issue = get_object_or_404(
            _assigned_issues_for_official(request.user).select_for_update(),
            pk=pk,
        )
        if new_status not in Issue.Status.values or new_status == issue.status:
            messages.error(
                request,
                "Choose a valid status different from the report's current status.",
            )
            return redirect("dashboard:official")
        _record_status_change(issue, request.user, new_status, description)

    messages.success(request, f"{issue.title} was updated to {issue.get_status_display()}.")
    return redirect("dashboard:official")


def _admin_report_register_context(request):
    jurisdiction_filter = request.GET.get("jurisdiction", "")
    department_filter = request.GET.get("department", "")
    status_filter = request.GET.get("status", "")

    reports = Issue.objects.select_related("jurisdiction").prefetch_related(
        Prefetch(
            "assignments",
            queryset=Assignment.objects.select_related("department"),
        )
    )
    if jurisdiction_filter.isdigit() and Jurisdiction.objects.filter(
        pk=jurisdiction_filter
    ).exists():
        reports = reports.filter(jurisdiction_id=jurisdiction_filter)
    else:
        jurisdiction_filter = ""
    if department_filter.isdigit() and Department.objects.filter(
        pk=department_filter
    ).exists():
        reports = reports.filter(assignments__department_id=department_filter)
    else:
        department_filter = ""
    if status_filter in Issue.Status.values:
        reports = reports.filter(status=status_filter)
    else:
        status_filter = ""

    reports = reports.annotate(vote_count=Count("votes", distinct=True)).order_by(
        "-created_at"
    )
    reports_page = Paginator(reports, 25).get_page(request.GET.get("page"))
    for report in reports_page.object_list:
        report.current_assignment = next(iter(report.assignments.all()), None)

    return {
        "reports_page": reports_page,
        "jurisdictions": Jurisdiction.objects.all(),
        "departments": Department.objects.select_related("jurisdiction").all(),
        "report_status_choices": Issue.Status.choices,
        "report_filters": {
            "jurisdiction": jurisdiction_filter,
            "department": department_filter,
            "status": status_filter,
        },
    }


def _assignment_queue_context(bound_issue_id=None, bound_form=None, request=None):
    issues = list(
        Issue.objects.filter(
            assignments__isnull=True,
            status__in=(
                Issue.Status.REPORTED,
                Issue.Status.UNDER_REVIEW,
                Issue.Status.VERIFIED,
            ),
        )
        .select_related("jurisdiction")
        .order_by("-created_at")
    )
    for issue in issues:
        issue.review_statuses = tuple(
            (status, Issue.Status(status).label)
            for status in allowed_issue_status_transitions(issue.status)
            if status != Issue.Status.ASSIGNED
        )
        issue.assignment_form = (
            bound_form
            if issue.pk == bound_issue_id and bound_form is not None
            else AssignmentForm(issue=issue)
            if issue.status == Issue.Status.VERIFIED
            else None
        )
    context = {"queued_issues": issues}
    if request is not None:
        context.update(_admin_report_register_context(request))
    return context


@role_required(User.Role.ADMINISTRATOR)
def assignment_dashboard(request):
    return render(
        request,
        "dashboard/assignments.html",
        _assignment_queue_context(request=request),
    )


@require_POST
@role_required(User.Role.ADMINISTRATOR)
def update_issue_review_status(request, pk):
    issue = get_object_or_404(
        Issue.objects.filter(assignments__isnull=True),
        pk=pk,
    )
    new_status = request.POST.get("status", "")
    description = request.POST.get("description", "").strip()
    allowed_statuses = tuple(
        status
        for status in allowed_issue_status_transitions(issue.status)
        if status != Issue.Status.ASSIGNED
    )

    if new_status not in allowed_statuses:
        messages.error(
            request,
            f"A report cannot move from {issue.get_status_display()} to that status.",
        )
        return redirect("dashboard:assignments")
    if len(description) > 1000:
        messages.error(request, "The update description must be 1,000 characters or fewer.")
        return redirect("dashboard:assignments")

    with transaction.atomic():
        issue = get_object_or_404(
            Issue.objects.select_for_update().filter(assignments__isnull=True),
            pk=pk,
        )
        if new_status not in tuple(
            status
            for status in allowed_issue_status_transitions(issue.status)
            if status != Issue.Status.ASSIGNED
        ):
            messages.error(request, "This report has changed. Refresh and try again.")
            return redirect("dashboard:assignments")
        _record_status_change(issue, request.user, new_status, description)

    messages.success(request, f"{issue.title} was updated to {issue.get_status_display()}.")
    return redirect("dashboard:assignments")


@require_http_methods(["GET", "POST"])
@role_required(User.Role.ADMINISTRATOR)
def assign_issue(request, pk):
    issue = get_object_or_404(
        Issue.objects.filter(
            assignments__isnull=True,
            status=Issue.Status.VERIFIED,
        ).select_related("jurisdiction"),
        pk=pk,
    )
    form = AssignmentForm(
        issue=issue,
        data=request.POST if request.method == "POST" else None,
    )

    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            issue = get_object_or_404(
                Issue.objects.select_for_update().filter(
                    assignments__isnull=True,
                    status=Issue.Status.VERIFIED,
                ),
                pk=pk,
            )
            assignment = form.save(commit=False)
            assignment.issue = issue
            assignment.assigned_by = request.user
            assignment.full_clean()
            assignment.save()
            _record_status_change(
                issue,
                request.user,
                Issue.Status.ASSIGNED,
                "Assigned to a department and official.",
            )

        messages.success(request, f"{issue.title} was assigned.")
        return redirect("dashboard:assignments")

    return render(
        request,
        "dashboard/assignments.html",
        _assignment_queue_context(
            bound_issue_id=issue.pk,
            bound_form=form,
            request=request,
        ),
    )

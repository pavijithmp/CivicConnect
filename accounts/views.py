from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme

from .forms import CitizenRegistrationForm, ProfileForm
from .models import User


def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile")

    next_url = request.POST.get("next", request.GET.get("next", ""))
    if request.method == "POST":
        form = CitizenRegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, "Your citizen account has been created.")
            if url_has_allowed_host_and_scheme(
                next_url,
                allowed_hosts={request.get_host()},
                require_https=request.is_secure(),
            ):
                return redirect(next_url)
            return redirect("accounts:profile")
    else:
        form = CitizenRegistrationForm()

    return render(request, "accounts/register.html", {"form": form, "next": next_url})


@login_required
def profile(request):
    if request.user.account_status != User.AccountStatus.ACTIVE:
        raise PermissionDenied
    reports = request.user.reported_issues.select_related("jurisdiction")
    notifications = request.user.issue_notifications.select_related("issue")
    return render(
        request,
        "accounts/profile.html",
        {
            "reports": reports,
            "notifications": notifications,
            "unread_notification_count": notifications.filter(read_at__isnull=True).count(),
        },
    )


@login_required
def profile_edit(request):
    if request.user.account_status != User.AccountStatus.ACTIVE:
        raise PermissionDenied
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("accounts:profile")
    else:
        form = ProfileForm(instance=request.user)
    return render(request, "accounts/profile_edit.html", {"form": form})

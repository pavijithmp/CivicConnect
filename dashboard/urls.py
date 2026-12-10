from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("official/", views.official_dashboard, name="official"),
    path("official/issues/<int:pk>/status/", views.update_issue_status, name="update-status"),
    path("manage/assignments/", views.assignment_dashboard, name="assignments"),
    path(
        "manage/issues/<int:pk>/review/",
        views.update_issue_review_status,
        name="review-status",
    ),
    path(
        "manage/issues/<int:pk>/assign/",
        views.assign_issue,
        name="assign-issue",
    ),
]

from django.urls import path

from . import views

app_name = "issues"

urlpatterns = [
    path("map/", views.issue_map, name="map"),
    path("map/data/", views.issue_map_data, name="map-data"),
    path("issues/new/", views.issue_create, name="create"),
    path("issues/<int:pk>/", views.issue_detail, name="detail"),
    path("issues/<int:pk>/vote/", views.issue_vote, name="vote"),
    path("issues/<int:pk>/comment/", views.issue_comment, name="comment"),
    path(
        "notifications/<int:pk>/read/",
        views.mark_notification_read,
        name="notification-read",
    ),
]

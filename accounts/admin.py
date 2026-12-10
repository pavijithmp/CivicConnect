from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import User


@admin.register(User)
class CivicUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Civic Connect", {"fields": ("role", "account_status", "created_at")}),
    )
    readonly_fields = ("created_at",)
    list_display = (
        "username",
        "email",
        "first_name",
        "last_name",
        "role",
        "account_status",
        "is_active",
    )
    list_filter = ("role", "account_status", "is_staff", "is_superuser", "is_active")

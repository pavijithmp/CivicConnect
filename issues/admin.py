from django.contrib import admin

from accounts.models import User

from .models import Assignment, Comment, Issue, IssueImage, IssueUpdate, Vote


class IssueImageInline(admin.TabularInline):
    model = IssueImage
    extra = 0


@admin.register(Issue)
class IssueAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "category",
        "severity",
        "status",
        "jurisdiction",
        "reporter",
        "created_at",
    )
    list_filter = ("status", "category", "severity", "jurisdiction")
    search_fields = ("title", "description", "reporter__username")
    readonly_fields = ("created_at", "updated_at")
    inlines = (IssueImageInline,)


@admin.register(Assignment)
class AssignmentAdmin(admin.ModelAdmin):
    list_display = ("issue", "department", "assigned_official", "assigned_by", "assigned_at")
    list_filter = ("department",)
    search_fields = ("issue__title", "department__name", "assigned_official__username")
    readonly_fields = ("assigned_at",)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "assigned_official":
            kwargs["queryset"] = User.objects.filter(
                role=User.Role.OFFICIAL,
                account_status=User.AccountStatus.ACTIVE,
                is_active=True,
            )
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


@admin.register(IssueUpdate)
class IssueUpdateAdmin(admin.ModelAdmin):
    list_display = ("issue", "previous_status", "new_status", "updated_by", "created_at")
    list_filter = ("new_status",)
    search_fields = ("issue__title", "description", "updated_by__username")
    readonly_fields = ("created_at",)


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ("issue", "user", "created_at")
    search_fields = ("issue__title", "user__username", "content")
    readonly_fields = ("created_at",)


@admin.register(Vote)
class VoteAdmin(admin.ModelAdmin):
    list_display = ("issue", "user", "created_at")
    search_fields = ("issue__title", "user__username")
    readonly_fields = ("created_at",)

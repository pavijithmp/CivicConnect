from django.contrib import admin

from accounts.models import User

from .models import Department, DepartmentRouting, Jurisdiction


@admin.register(Jurisdiction)
class JurisdictionAdmin(admin.ModelAdmin):
    list_display = ("name", "jurisdiction_type", "district", "state", "is_active")
    list_filter = ("jurisdiction_type", "is_active", "state")
    search_fields = ("name", "district", "state")


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name", "jurisdiction", "is_active")
    list_filter = ("is_active", "jurisdiction")
    search_fields = ("name", "jurisdiction__name")
    filter_horizontal = ("officials",)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "officials":
            kwargs["queryset"] = User.objects.filter(
                role=User.Role.OFFICIAL,
                account_status=User.AccountStatus.ACTIVE,
                is_active=True,
            )
        return super().formfield_for_manytomany(db_field, request, **kwargs)


@admin.register(DepartmentRouting)
class DepartmentRoutingAdmin(admin.ModelAdmin):
    list_display = ("jurisdiction", "category", "department", "assigned_official")
    list_filter = ("jurisdiction", "category")
    search_fields = ("jurisdiction__name", "department__name")

from django import forms

from accounts.models import User
from departments.models import Department
from issues.models import Assignment


class AssignmentForm(forms.ModelForm):
    class Meta:
        model = Assignment
        fields = ("department", "assigned_official")

    def __init__(self, *, issue, **kwargs):
        super().__init__(prefix=f"issue-{issue.pk}", **kwargs)
        self.issue = issue
        self.fields["department"].queryset = Department.objects.filter(
            jurisdiction=issue.jurisdiction,
            is_active=True,
        )
        self.fields["assigned_official"].queryset = User.objects.filter(
            role=User.Role.OFFICIAL,
            account_status=User.AccountStatus.ACTIVE,
            is_active=True,
            departments__jurisdiction=issue.jurisdiction,
            departments__is_active=True,
        ).distinct()
        self.fields["department"].empty_label = "Choose a department"
        self.fields["assigned_official"].empty_label = "Choose an official"
        self.fields["assigned_official"].required = True

        if self.is_bound:
            department_id = self.data.get(self.add_prefix("department"))
            if department_id:
                try:
                    department = self.fields["department"].queryset.get(pk=department_id)
                except (Department.DoesNotExist, ValueError):
                    self.fields["assigned_official"].queryset = User.objects.none()
                else:
                    self.fields["assigned_official"].queryset = (
                        department.officials.filter(
                            role=User.Role.OFFICIAL,
                            account_status=User.AccountStatus.ACTIVE,
                            is_active=True,
                        )
                    )

        for field in self.fields.values():
            field.widget.attrs["class"] = "form-select"

    def clean(self):
        cleaned_data = super().clean()
        department = cleaned_data.get("department")
        official = cleaned_data.get("assigned_official")
        if department and department.jurisdiction_id != self.issue.jurisdiction_id:
            self.add_error("department", "Choose a department in this report's jurisdiction.")
        if department and official and not department.officials.filter(pk=official.pk).exists():
            self.add_error(
                "assigned_official",
                "Choose an official authorized for the selected department.",
            )
        return cleaned_data

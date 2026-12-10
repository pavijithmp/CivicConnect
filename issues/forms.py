from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator

from departments.models import Jurisdiction

from .models import Comment, Issue, validate_image_size


MAX_ISSUE_IMAGES = 5


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ("content",)
        widgets = {
            "content": forms.Textarea(
                attrs={
                    "class": "form-control",
                    "rows": 3,
                    "maxlength": 2000,
                    "placeholder": "Add useful context or an update...",
                }
            )
        }
    
    def clean_content(self):
        content = self.cleaned_data["content"].strip()
        if not content:
            raise ValidationError("A comment cannot be empty.")
        if len(content) > 2000:
            raise ValidationError("Comments must be 2,000 characters or fewer.")
        return content


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            if self.required:
                raise ValidationError(self.error_messages["required"], code="required")
            return []

        images = data if isinstance(data, (list, tuple)) else [data]
        if len(images) > MAX_ISSUE_IMAGES:
            raise ValidationError(f"Upload no more than {MAX_ISSUE_IMAGES} images.")

        return [super(MultipleImageField, self).clean(image, initial) for image in images]


class IssueReportForm(forms.ModelForm):
    jurisdiction = forms.ModelChoiceField(
        queryset=Jurisdiction.objects.none(),
        empty_label="Select your municipality or panchayat",
    )
    latitude = forms.DecimalField(
        min_value=-90,
        max_value=90,
        max_digits=9,
        decimal_places=6,
        widget=forms.HiddenInput,
    )
    longitude = forms.DecimalField(
        min_value=-180,
        max_value=180,
        max_digits=9,
        decimal_places=6,
        widget=forms.HiddenInput,
    )
    images = MultipleImageField(
        required=True,
        validators=[
            FileExtensionValidator(allowed_extensions=("jpg", "jpeg", "png", "webp")),
            validate_image_size,
        ],
    )

    class Meta:
        model = Issue
        fields = (
            "title",
            "description",
            "category",
            "severity",
            "jurisdiction",
            "latitude",
            "longitude",
        )
        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 200}),
            "description": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["jurisdiction"].queryset = Jurisdiction.objects.filter(is_active=True)
        for field_name in ("title", "description", "images"):
            self.fields[field_name].widget.attrs["class"] = "form-control"
        for field_name in ("category", "severity", "jurisdiction"):
            self.fields[field_name].widget.attrs["class"] = "form-select"
        self.order_fields(
            (
                "title",
                "description",
                "category",
                "severity",
                "jurisdiction",
                "latitude",
                "longitude",
                "images",
            )
        )

    def clean(self):
        cleaned_data = super().clean()
        latitude = cleaned_data.get("latitude")
        longitude = cleaned_data.get("longitude")
        if latitude is None:
            self.add_error("latitude", "Select an issue location on the map.")
        elif not -90 <= latitude <= 90:
            self.add_error("latitude", "Latitude must be between -90 and 90.")
        if longitude is None:
            self.add_error("longitude", "Select an issue location on the map.")
        elif not -180 <= longitude <= 180:
            self.add_error("longitude", "Longitude must be between -180 and 180.")
        return cleaned_data

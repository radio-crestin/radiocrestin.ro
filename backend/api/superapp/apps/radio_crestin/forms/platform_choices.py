"""Admin form fields that store a list of Platform keys in a JSONField, as checkboxes."""
from django import forms
from unfold.widgets import UnfoldAdminCheckboxSelectMultipleWidget

from ..models import Platform


class PlatformsField(forms.MultipleChoiceField):
    def __init__(self, **kwargs):
        kwargs.setdefault('required', False)
        super().__init__(choices=Platform.choices, widget=UnfoldAdminCheckboxSelectMultipleWidget, **kwargs)

    def clean(self, value):
        chosen = set(super().clean(value))
        # Stored in the platforms' own order, whatever order the browser sent.
        return [key for key in Platform.values if key in chosen]


class StationPlatformsForm(forms.ModelForm):
    hidden_platforms = PlatformsField()


class StationPlatformSettingsForm(forms.ModelForm):
    permission_required_platforms = PlatformsField()

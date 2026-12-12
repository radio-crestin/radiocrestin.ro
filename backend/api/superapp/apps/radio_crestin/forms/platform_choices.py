"""Admin form fields that store a list of Platform keys in a JSONField, as checkboxes."""
from django import forms
from django.utils.translation import gettext_lazy as _
from unfold.widgets import UnfoldAdminCheckboxSelectMultipleWidget

from ..models import Platform, StationPlatformSettings


class PlatformsField(forms.MultipleChoiceField):
    def __init__(self, **kwargs):
        kwargs.setdefault('required', False)
        super().__init__(choices=Platform.choices, widget=UnfoldAdminCheckboxSelectMultipleWidget, **kwargs)

    def clean(self, value):
        chosen = set(super().clean(value))
        # Stored in the platforms' own order, whatever order the browser sent.
        return [key for key in Platform.values if key in chosen]

    def ui_read(self, value):
        """The ticked platforms in words, as a record page shows them (admin_portal's ui_value)."""
        return platforms_in_words(value)


def platforms_in_words(keys):
    """"All platforms", "None", or the platforms' names in their own order."""
    chosen = set(keys or ())
    if not chosen:
        return _('None')
    if chosen >= set(Platform.values):
        return _('All platforms')
    return ', '.join(str(label) for key, label in Platform.choices if key in chosen)


class StationPlatformsForm(forms.ModelForm):
    """The station's platforms, ticked where it may show; kept as `hidden_platforms`, the ones left unticked,
    so a platform added later shows every station until someone unticks it."""

    allowed_platforms = PlatformsField(
        label=_("Platforms"),
        help_text=_("Where the station may show. A station that asked to be removed shows nowhere, and one whose "
                    "owner hasn't accepted yet stays off the platforms chosen in Station platforms (Configuration)."),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        hidden = set(self.instance.hidden_platforms or [])
        self.fields['allowed_platforms'].initial = [key for key in Platform.values if key not in hidden]

    def save(self, commit=True):
        allowed = set(self.cleaned_data['allowed_platforms'])
        self.instance.hidden_platforms = [key for key in Platform.values if key not in allowed]
        return super().save(commit)


class StationPlatformSettingsForm(forms.ModelForm):
    permission_required_platforms = PlatformsField(
        label=_("Keep the station off"),
        help_text=_("Ticked: the station shows there once its owner accepts. Unticked: it shows there already."),
    )

    class Meta:
        model = StationPlatformSettings
        fields = ['permission_required_platforms']

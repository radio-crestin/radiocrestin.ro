"""The announcement edit form: list fields typed one per line, a markdown preview, and the button rules."""
import re

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.widgets import (
    UnfoldAdminCheckboxSelectMultipleWidget, UnfoldAdminRadioSelectWidget, UnfoldAdminTextareaWidget,
)

from ..models import (
    ActionType, Announcement, ButtonStyle, CountOn, HideClickTarget, Placement, PushSchedule, TargetPlatform,
)
from ..services import announcement_push_test
from ..services.announcement_icons import ImageRejected, clean_icon

ICON_REJECTIONS = {
    'file_too_large': _('This file is too large: an SVG may be up to 512 KB, a picture up to 10 MB.'),
    'unsupported_icon': _('Upload an SVG, PNG, JPG or WebP file.'),
    'unsupported_image': _('This picture could not be read. Upload an SVG, PNG, JPG or WebP file.'),
    'image_too_large_dimensions': _('This picture has too many pixels.'),
    'invalid_svg': _('This SVG could not be read. Export it again as a plain SVG (UTF-8).'),
    'unsafe_svg': _('This SVG declares entities, which are not allowed. Export it again as a plain SVG.'),
}
# Choices with a default the form fills when they come empty.
OPTIONAL_CHOICES = {'hide_click_target': HideClickTarget.MAIN, 'count_on': CountOn.VISITS}
# What an A/B test was sent with, and how its winner is picked.
SENT_TEST_FIELDS = ('push_enabled', 'push_schedule', 'push_title', 'push_body', 'push_image', 'push_subtitle',
                    'push_color', 'push_ab_test', 'push_ab_percent')
WINNER_FIELDS = ('push_ab_winner', 'push_ab_hours')
OPTIONAL_PUSH = ('push_ab_percent', *WINNER_FIELDS)
RESERVED_SLUGS = {'events'}  # /api/v1/announcements/events/ is the events endpoint
LOCALE_PATTERN = re.compile(r'^[a-z]{2,3}([-_][a-z0-9]{2,8})*$', re.IGNORECASE)


class MarkdownPreviewWidget(UnfoldAdminTextareaWidget):
    """A textarea with a live preview next to it (static/radio_crestin/announcements/markdown_preview.js)."""

    def __init__(self, mode='inline', attrs=None):
        self.mode = mode
        super().__init__(attrs={'rows': 6, **(attrs or {}), 'data-markdown-preview': mode})

    def render(self, name, value, attrs=None, renderer=None):
        textarea = super().render(name, value, attrs, renderer)
        return format_html(
            '<div class="announcement-md">{}<div class="announcement-md__preview" data-preview-for="{}" '
            'data-empty="{}" aria-live="polite"></div></div>',
            textarea, (attrs or {}).get('id', f'id_{name}'), _('Preview'),
        )

    class Media:
        css = {'all': ('radio_crestin/announcements/markdown_preview.css',)}
        js = ('radio_crestin/announcements/markdown_preview.js',)


class ListTextField(forms.CharField):
    """A list typed as text: one value per line, commas and spaces also separate."""

    widget = UnfoldAdminTextareaWidget

    def __init__(self, *, normalize=str.strip, validate_item=None, **kwargs):
        self.normalize, self.validate_item = normalize, validate_item
        kwargs.setdefault('required', False)
        super().__init__(**kwargs)
        self.widget.attrs['rows'] = 2

    def prepare_value(self, value):
        return '\n'.join(value) if isinstance(value, (list, tuple)) else value

    def to_python(self, value):
        items = [self.normalize(item) for item in re.split(r'[\s,;]+', super().to_python(value) or '') if item]
        return list(dict.fromkeys(items))

    def validate(self, value):
        super().validate(value)
        invalid = [item for item in value if self.validate_item and not self.validate_item(item)]
        if invalid:
            raise forms.ValidationError(_('Not valid: %(items)s'), params={'items': ', '.join(invalid)})


class HidePreset:
    """The "Hide it" presets: each sets hide_after_clicks and impressions_after_click (docs/announcement-hide-rules.md)."""
    NEVER = 'never'
    ONE_CLICK = 'one_click'
    CLICKS = 'clicks'
    CLICKS_THEN_IMPRESSIONS = 'clicks_then_impressions'
    CHOICES = [
        (NEVER, _('Never: clicks don\'t hide it')),
        (ONE_CLICK, _('After one click')),
        (CLICKS, _('After a number of clicks')),
        (CLICKS_THEN_IMPRESSIONS, _('After clicks, then a few more impressions')),
    ]

    @classmethod
    def of(cls, hide_after_clicks, impressions_after_click):
        if hide_after_clicks is None:
            return cls.NEVER
        if impressions_after_click:
            return cls.CLICKS_THEN_IMPRESSIONS
        return cls.ONE_CLICK if hide_after_clicks == 1 else cls.CLICKS


class AnnouncementAdminForm(forms.ModelForm):
    hide_preset = forms.ChoiceField(
        label=_('Hide it after clicks'), choices=HidePreset.CHOICES, required=False,
        widget=UnfoldAdminRadioSelectWidget,
        help_text=_('Counted on each device. "Then a few more impressions" keeps reminding people who clicked, '
                    'then hides it. Closing it and the max impressions above still hide it too, whichever '
                    'comes first.'),
    )
    platforms = forms.MultipleChoiceField(
        label=_('Platforms'), choices=TargetPlatform.choices, required=False,
        widget=UnfoldAdminCheckboxSelectMultipleWidget, help_text=_('None ticked means everywhere.'),
    )
    countries_include = ListTextField(
        label=_('Only in countries'), normalize=str.upper, validate_item=lambda item: re.fullmatch(r'[A-Z]{2}', item),
        help_text=_('ISO codes such as RO, MD, DE. Empty means everyone.'),
    )
    countries_exclude = ListTextField(
        label=_('Except countries'), normalize=str.upper, validate_item=lambda item: re.fullmatch(r'[A-Z]{2}', item),
    )
    locales = ListTextField(
        label=_('Languages'), validate_item=LOCALE_PATTERN.match,
        help_text=_('Language codes such as ro, en or hu; ro also matches ro-RO and ro_RO.'),
    )
    class Meta:
        model = Announcement
        # Written by the server: event totals and the push send state.
        exclude = [
            'impressions', 'clicks', 'secondary_clicks', 'dismissals', 'page_views', 'push_opens', 'video_plays',
            'push_confirmed_at', 'push_sent_at', 'push_sent_count',
        ]
        widgets = {
            'body_markdown': MarkdownPreviewWidget(mode='inline', attrs={'rows': 4}),
            'page_markdown': MarkdownPreviewWidget(mode='full', attrs={'rows': 16}),
        }
        help_texts = {
            'body_markdown': _(
                'Inline markdown only: **bold**, *italic*, [link](https://...). About 3 lines fit on the card; '
                'longer text is cut with an ellipsis. Optional when the card has a button with a label.'
            ),
            'page_markdown': _(
                'Full markdown: headings, lists, quotes, images and links. Upload images below and paste their '
                'markdown. Paste a YouTube link on its own line to embed it.'
            ),
            'push_title': _('Plain text. Empty uses the announcement title.'),
            'push_body': _('Plain text. Empty uses the description without markdown.'),
            'push_image': _('Android shows it; iPhones show only the text.'),
            'push_subtitle': _('A second bold line under the title, only on iPhones.'),
            'push_color': _("Colors the app's small icon, such as #0F6E63. Empty: the app's own color."),
            'push_ab_test': _('Send several variants of this notification, each to other phones, and see which one '
                              'is opened more. Add the variants below; this notification is variant A.'),
            'push_ab_percent': _('Picked at random and split evenly between the variants. The rest get the winner; '
                                 '100 tests on everyone, with no winner to send.'),
            'push_ab_hours': _('Most opens come in the first hours. A winner due at night (22:00 to 8:00) waits for '
                               'the morning.'),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in (*OPTIONAL_CHOICES, *OPTIONAL_PUSH):  # hidden when unused (and absent from older forms): the default applies
            if name in self.fields:
                self.fields[name].required = False
        if 'hide_preset' not in self.initial:
            self.initial['hide_preset'] = HidePreset.of(
                self.instance.hide_after_clicks, self.instance.impressions_after_click)
        if 'hide_preset' in self.fields:  # the record page reads the preset's words (admin_portal's ui_value)
            self.fields['hide_preset'].ui_read = lambda value: dict(HidePreset.CHOICES).get(value, value)

        if 'push_schedule' in self.fields and self.instance.pk and announcement_push_test.is_on(self.instance):
            # The button at the top is called so then (AnnouncementAdmin.get_actions_detail).
            self.fields['push_schedule'].choices = [
                (value, _('Send with the "Start the A/B test" button') if value == PushSchedule.MANUAL else label)
                for value, label in PushSchedule.choices]
        self._lock_sent_test()
        # An error in the variants, a form of their own, shows on the Notification tab too (PushVariantFormSet).
        self.instance.edit_form = self

    def _lock_sent_test(self):
        """Once the A/B test was sent its notification stays as it was sent; who picks the winner can change until one
        is picked. Disabled, not read-only: the form's conditions (conditional_fields) read these fields."""
        test = getattr(self.instance, 'push_test', None) if self.instance.pk else None
        if test is None:
            return
        locked = SENT_TEST_FIELDS + (WINNER_FIELDS if test.decided_at or not test.has_rest else ())
        for name in locked:
            if name in self.fields:
                self.fields[name].disabled = True

    def clean_slug(self):
        slug = self.cleaned_data['slug']
        if slug in RESERVED_SLUGS:
            raise forms.ValidationError(_('This slug is reserved.'))
        return slug

    def clean_icon_image(self):
        """A new upload is stored cleaned: pictures re-encoded, SVGs rebuilt without anything that could run."""
        upload = self.cleaned_data.get('icon_image')
        if not isinstance(upload, UploadedFile):
            return upload  # unchanged, or cleared
        try:
            return clean_icon(upload)
        except ImageRejected as rejected:
            raise forms.ValidationError(ICON_REJECTIONS.get(rejected.code, ICON_REJECTIONS['unsupported_icon']))

    def clean(self):
        data = super().clean()
        self._require_icon(data)
        self._check_schedule(data)
        self._check_placement(data)
        self._check_button(data)
        self._require_body_or_button(data)
        self._apply_hide_preset(data)
        self._apply_push_defaults(data)
        return data

    def _apply_push_defaults(self, data):
        """A form without the A/B test's fields, or with one left empty, keeps the defaults. A typed 0 is refused as any
        other number out of range (the model's), unless the test is off and its fields are hidden."""
        empty = (None, '') if data.get('push_ab_test') else (None, '', 0)
        for name in OPTIONAL_PUSH:
            if name in self.fields and data.get(name) in empty and name not in self.errors:
                data[name] = Announcement._meta.get_field(name).default

    def _apply_hide_preset(self, data):
        """The preset decides which of the click fields apply; the ones it hides are cleared, not kept."""
        for name, default in OPTIONAL_CHOICES.items():
            if name in self.fields and not data.get(name):
                data[name] = default
        preset = data.get('hide_preset')
        if preset == HidePreset.NEVER:
            data['hide_after_clicks'] = data['impressions_after_click'] = None
        elif preset == HidePreset.ONE_CLICK:
            data['hide_after_clicks'], data['impressions_after_click'] = 1, None
        elif preset == HidePreset.CLICKS:
            data['impressions_after_click'] = None
            self._require(data, 'hide_after_clicks', _('How many clicks hide it?'))
        elif preset == HidePreset.CLICKS_THEN_IMPRESSIONS:
            self._require(data, 'hide_after_clicks', _('How many clicks hide it?'))
            self._require(data, 'impressions_after_click', _('How many more times should it show after that?'))

    def _require(self, data, field, message):
        if not data.get(field):
            self.add_error(field, message)

    def _require_body_or_button(self, data):
        """No card is ever empty: without a visible button (an action with a label) it needs a description."""
        has_button = data.get('action_type') not in (None, ActionType.NONE) and (data.get('action_label') or '').strip()
        if not (data.get('body_markdown') or '').strip() and not has_button:
            self.add_error('body_markdown', _('Write a description, or add a button with a label.'))

    def _require_icon(self, data):
        if not data.get('icon_name') and not data.get('icon_image'):
            self.add_error('icon_name', _('Pick an icon or upload your own.'))

    def _check_schedule(self, data):
        starts_at, ends_at = data.get('starts_at'), data.get('ends_at')
        if starts_at and ends_at and ends_at <= starts_at:
            self.add_error('ends_at', _('The end must be after the start.'))

    def _check_placement(self, data):
        if data.get('placement') == Placement.STATION and not data.get('stations'):
            self.add_error('stations', _('Pick at least one station.'))

    def _check_action(self, data, action_type):
        if action_type in (ActionType.EXTERNAL, ActionType.IN_APP_BROWSER):
            self._require(data, 'action_url', _('This action needs a link.'))
        elif action_type == ActionType.ANDROID_INTENT:
            self._require(data, 'android_intent_uri', _('This action needs an Android intent URI.'))
            self._require(data, 'fallback_url', _('Websites and iPhones open the fallback link.'))
        elif action_type == ActionType.STATION:
            self._require(data, 'station', _('Pick the station to start.'))
        elif action_type == ActionType.FORM:
            self._require(data, 'form', _('Pick the form to open.'))
        elif action_type == ActionType.PAGE and not (data.get('page_title') or data.get('page_markdown')):
            self.add_error('page_markdown', _('Write the announcement page.'))

    def _check_button(self, data):
        action_type = data.get('action_type')
        if action_type == ActionType.NONE:
            return
        if data.get('button_style') != ButtonStyle.HIDDEN:
            self._require(data, 'action_label', _('Write the button text, or choose the hidden style.'))
        self._check_action(data, action_type)

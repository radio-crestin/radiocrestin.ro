"""The WhatsApp number, with "Același număr ca la telefon" under it (the website's WhatsAppField.tsx): ticked, the
number is the phone field's, shown in the input (which can't be changed then) and saved as the phone's.

The field reads the phone field of its own form, so it needs `phone_field`, the phone's name in that form.
"""
from django import forms
from django.core.exceptions import ValidationError
from django.forms.boundfield import BoundField
from django.utils.translation import gettext_lazy as _

from ..services import agreements
from ..services.contact_form import clean_text
from .media import WIDGET_MEDIA, with_class

MAX_LENGTH = 40
ERRORS = {
    'invalid': _('Check the phone number. Example: 0712 345 678'),
    'max_length': _('Write at most %(limit_value)d characters.'),
    'required': _('Fill in this field.'),
}


class SameAsPhone(str):
    """The phone's number, sent for WhatsApp because the box was ticked."""


class WhatsAppInput(forms.TextInput):
    """The number and the box (`<name>-same`). WhatsAppBoundField tells it the phone field's name and value."""

    input_type = 'tel'
    template_name = 'radio_crestin/widgets/whatsapp.html'
    media = WIDGET_MEDIA
    skeleton_px = (62, 62)  # the number and its box under it, while a dialog's form loads (admin_portal containers)

    def __init__(self, attrs=None):
        defaults = {'inputmode': 'tel', 'autocomplete': 'off', 'placeholder': _('e.g. 0712 345 678')}
        super().__init__(with_class({**defaults, **(attrs or {})}, 'el-input'))
        self.phone_name = ''
        self.phone_value = ''
        self.form_is_bound = False

    @staticmethod
    def same_name(name):
        return f'{name}-same'

    def value_omitted_from_data(self, data, files, name):
        return super().value_omitted_from_data(data, files, name) and self.same_name(name) not in data

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        # Ticked: the box was sent ticked, or (before any answer) WhatsApp has the phone's number already.
        same = isinstance(value, SameAsPhone) or (
            not self.form_is_bound and bool(value) and str(value).strip() == str(self.phone_value or '').strip()
        )
        context['widget'].update(same=same, same_name=self.same_name(name), phone_name=self.phone_name,
                                 same_label=_('Same number as the phone'))
        return context


class WhatsAppBoundField(BoundField):
    """Reads the box: ticked, the field's data is the phone field's (as SameAsPhone)."""

    @property
    def phone(self):
        return self.form[self.field.phone_field]

    @property
    def data(self):
        if self.form.data.get(WhatsAppInput.same_name(self.html_name)):
            return SameAsPhone(self.phone.data or '')
        return super().data

    def as_widget(self, widget=None, attrs=None, only_initial=False):
        widget = widget or self.field.widget
        widget.phone_name = self.phone.html_name
        widget.phone_value = self.phone.value()
        widget.form_is_bound = self.form.is_bound
        return super().as_widget(widget, attrs, only_initial)


class WhatsAppField(forms.CharField):
    """A WhatsApp number with the update page's phone rules (6 to 15 digits; spaces, + - . ( ) /). Ticked "the same
    as the phone", it cleans to the phone's number without errors of its own (the phone field shows them)."""

    widget = WhatsAppInput
    default_error_messages = ERRORS

    def __init__(self, *, phone_field='phone', **kwargs):
        self.phone_field = phone_field
        kwargs.setdefault('max_length', MAX_LENGTH)
        kwargs.setdefault('required', False)
        super().__init__(**kwargs)

    def get_bound_field(self, form, field_name):
        return WhatsAppBoundField(form, self, field_name)

    def to_python(self, value):
        cleaned = ' '.join(clean_text(super().to_python(value)).split())
        return SameAsPhone(cleaned) if isinstance(value, SameAsPhone) else cleaned

    def clean(self, value):
        if isinstance(value, SameAsPhone):
            return str(self.to_python(value))
        return super().clean(value)

    def run_validators(self, value):
        super().run_validators(value)
        # The API's check of a phone number (agreements._check 'phone').
        if value and agreements._check('phone', value):
            raise ValidationError(self.error_messages['invalid'], code='invalid')

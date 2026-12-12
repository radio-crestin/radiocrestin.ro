from email.utils import getaddresses

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.utils.translation import gettext_lazy as _
from django.utils.translation import pgettext_lazy

from .models import Kind, Mailbox
from .services.compose import MAX_UPLOAD_BYTES, MAX_UPLOADS_BYTES

MAX_UPLOADS = 10
MAX_RECIPIENTS = 50


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data] if data else []
        return [super(MultipleFileField, self).clean(item, initial) for item in files]


def parse_addresses(value: str) -> list[str]:
    addresses = [address.strip() for _name, address in getaddresses([value or ''])]
    addresses = [address for address in addresses if address]
    for address in addresses:
        validate_email(address)
    if len(addresses) > MAX_RECIPIENTS:
        raise ValidationError(_('At most %(count)s addresses.'), params={'count': MAX_RECIPIENTS})
    return addresses


class ComposeForm(forms.Form):
    mailbox = forms.ModelChoiceField(label=_('From'), queryset=Mailbox.objects.filter(is_active=True), empty_label=None)
    to = forms.CharField(label=pgettext_lazy('email address', 'To'), required=False, max_length=5000,
                         widget=forms.TextInput(attrs={'autocomplete': 'off', 'spellcheck': 'false'}))
    cc = forms.CharField(label=_('Cc'), required=False, max_length=5000,
                         widget=forms.TextInput(attrs={'autocomplete': 'off', 'spellcheck': 'false'}))
    bcc = forms.CharField(label=_('Bcc'), required=False, max_length=5000,
                          widget=forms.TextInput(attrs={'autocomplete': 'off', 'spellcheck': 'false'}))
    subject = forms.CharField(label=_('Subject'), required=False, max_length=255)
    body = forms.CharField(required=False, widget=forms.HiddenInput, max_length=500_000)
    kind = forms.ChoiceField(choices=Kind.choices, required=False, widget=forms.HiddenInput)
    files = MultipleFileField(label=_('Attach files or images'), required=False)

    def _addresses(self, name):
        try:
            return parse_addresses(self.cleaned_data.get(name, ''))
        except ValidationError:
            raise ValidationError(_('Check the addresses: one of them is not an email address.'))

    def clean_to(self):
        return self._addresses('to')

    def clean_cc(self):
        return self._addresses('cc')

    def clean_bcc(self):
        return self._addresses('bcc')

    def clean_files(self):
        files = self.cleaned_data.get('files') or []
        if len(files) > MAX_UPLOADS:
            raise ValidationError(_('At most %(count)s files at a time.'), params={'count': MAX_UPLOADS})
        if any(item.size > MAX_UPLOAD_BYTES for item in files) or sum(item.size for item in files) > MAX_UPLOADS_BYTES:
            raise ValidationError(_('Files are limited to 20 MB each and 25 MB together.'))
        return files

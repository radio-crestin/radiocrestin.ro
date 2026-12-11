"""The partners' forms. Each field follows the rules of the website's update pages (radio_crestin
services/agreements.py: lengths, emails, web addresses, phones, a Facebook page), so a value a partner saves is one
the page would have saved; the errors are the page's sentences (forms/copy.py; Romanian in the admin's catalogue)."""
from django import forms
from django.contrib.auth.forms import SetPasswordForm
from django.utils.translation import gettext_lazy as _

from superapp.apps.radio_crestin.models import OwnerType
from superapp.apps.radio_crestin.services import agreements as rc, contact_form
from superapp.apps.radio_crestin.widgets import LogoField, LogoInput, StreamUrlField, StreamUrlInput, WhatsAppField

from . import copy

INPUT = 'el-input el-input-lg'
TEXTAREA = 'el-textarea'


def text(label, *, placeholder='', hint='', kind='text', textarea=False, autocomplete=''):
    """A text field drawn in the theme's look. Never required by itself: RulesForm.clean checks the page's rules."""
    attrs = {'class': TEXTAREA if textarea else INPUT}
    if placeholder:
        attrs['placeholder'] = placeholder
    if autocomplete:
        attrs['autocomplete'] = autocomplete
    if kind in ('url', 'phone'):
        attrs['inputmode'] = 'url' if kind == 'url' else 'tel'
    if kind == 'email':
        widget = forms.EmailInput(attrs=attrs)
    elif textarea:
        widget = forms.Textarea(attrs={**attrs, 'rows': 4})
    else:
        widget = forms.TextInput(attrs=attrs)
    return forms.CharField(label=label, required=False, help_text=hint, widget=widget, strip=True)


class RulesForm(forms.Form):
    """A form whose fields are checked by the update page's rules: `specs` {name: (max length, kind)}, `required`
    the names it must have."""

    specs: dict = {}
    required: tuple = ()

    class Media:  # the partner pages' script (owner form, file inputs)
        js = ['partners/admin.js']

    def required_names(self, values: dict) -> tuple:
        return self.required

    def clean(self):
        cleaned = super().clean()
        raw = {name: cleaned.get(name) or '' for name in self.specs}
        values, errors = rc.read_fields(raw, self.specs)
        for name in self.required_names(values):
            if not values.get(name) and name not in errors:
                errors[name] = 'required'
        for name, code in errors.items():
            if name in self.fields:
                self.add_error(name, copy.error(code))
        cleaned.update(values)
        return cleaned


def show_logo(form, name, *, subject, current_url='', pending_url=''):
    """What the logo's row draws (radio_crestin/widgets LogoField): the picture shown now and one waiting for review."""
    form.fields[name].widget.show(subject=subject, current_url=current_url or '', pending_url=pending_url or '')


# Signing up and onboarding ---------------------------------------------------------------------------------

class PartnerPasswordForm(SetPasswordForm):
    """The new account's password, twice, checked by Django's password validators (AUTH_PASSWORD_VALIDATORS), under
    the address the account is made with (shown, never sent: the agreement decides it)."""

    email = forms.EmailField(
        label=_('Email address'), disabled=True, required=False,
        help_text=_('The address we sent the link to. For another, write to us at contact@radiocrestin.ro.'),
        widget=forms.EmailInput(attrs={'autocomplete': 'username'}))

    field_order = ('email', 'new_password1', 'new_password2')

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.order_fields(self.field_order)
        for name in ('new_password1', 'new_password2'):
            self.fields[name].widget.attrs.update({'autocomplete': 'new-password'})
        self.fields['new_password1'].label = _('Password')
        self.fields['new_password2'].label = _('Password again')

    def save(self, commit=True):  # the account is made by services/accounts.create
        raise NotImplementedError


class TermsForm(forms.Form):
    """One checkbox per confirmation of the version, labelled with its exact text."""

    def __init__(self, consents: list[dict], *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.consents = consents
        for consent in consents:
            self.fields[f'consent_{consent["key"]}'] = forms.BooleanField(
                label=consent['text'], required=True, widget=forms.CheckboxInput(attrs={'class': 'el-check'}),
                error_messages={'required': _('Tick this box.')})

    def ticked(self) -> list[dict]:
        return [consent for consent in self.consents if self.cleaned_data.get(f'consent_{consent["key"]}')]


OWNER_SPECS = {name: rc.OWNER_FIELDS[name] for name in (
    'owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country', 'rights_info',
    'representative_name', 'representative_role', 'representative_email', 'representative_phone')}
REPRESENTATIVE = ('representative_name', 'representative_role', 'representative_email', 'representative_phone')


class OwnershipForm(RulesForm):
    """Who owns it, an organization (a company, an association, a church) or a person, and who represents an
    organization. A person is its own representative: its name, the account's address and its phone."""

    specs = OWNER_SPECS
    owner_type = forms.ChoiceField(
        label=_('The owner is'), choices=[(key, label) for key, label, _hint in copy.OWNER_TYPES],
        widget=forms.RadioSelect(attrs={'class': 'el-radio'}),
        error_messages={'required': copy.error('required'), 'invalid_choice': copy.error('invalid_choice')})
    legal_name = text(_("Owner's name"), hint=_("The organization's name, or the person's full name, as in the "
                                                "documents."))
    tax_id = text(_('Tax identification code (CUI/CIF)'), placeholder='RO12345678')
    registration_number = text(_('Registration number (optional)'),
                               hint=_('From the Trade Register or the register of associations.'))
    address = text(_('Address'), hint=_("The registered office, or a person's home."), autocomplete='street-address')
    country = text(_('Country'), placeholder='România', autocomplete='country-name')
    rights_info = text(_('Rights and licences (optional)'), textarea=True,
                       hint=_('For example: UCMR-ADA no. …, CREDIDAM no. …, UPFR no. … or "we broadcast only our '
                              'own content". It helps us show that the owner holds the rights needed.'))
    representative_name = text(_("Representative's full name"), autocomplete='name')
    representative_role = text(_('Position'), placeholder=_('Director, president or administrator'))
    representative_email = text(_("Representative's email"), kind='email', placeholder='nume@exemplu.ro',
                                autocomplete='email')
    representative_phone = text(_('Contact phone'), kind='phone', placeholder='0712 345 678', autocomplete='tel',
                                hint=_("The representative's, or the owner's for an individual. Not published."))

    def __init__(self, *args, account_email: str = '', **kwargs):
        super().__init__(*args, **kwargs)
        self.account_email = account_email

    def owner_type_cards(self):
        """Each owner type's radio with its hint, for the cards (owner_fields.html)."""
        hints = {value: hint for value, _label, hint in copy.OWNER_TYPES}
        return [(choice, hints.get(choice.data['value'], '')) for choice in self['owner_type']]

    def required_names(self, values):
        if values.get('owner_type') == OwnerType.INDIVIDUAL:
            return ('owner_type', 'legal_name', 'address', 'country')
        return (*rc.OWNER_ACCEPT_REQUIRED, *rc.ENTITY_REQUIRED)

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('owner_type') == OwnerType.INDIVIDUAL:
            # Their own representative: not asked again.
            for name in ('representative_name', 'representative_role', 'representative_email'):
                self.errors.pop(name, None)
            cleaned.update(representative_name=cleaned.get('legal_name', ''), representative_role='Titular',
                           representative_email=self.account_email, tax_id=cleaned.get('tax_id', ''))
        return cleaned


# The portal's pages ----------------------------------------------------------------------------------------

class StationForm(RulesForm):
    specs = rc.STATION_FIELDS
    required = rc.STATION_REQUIRED
    name = text(_("Station's name"))
    # The logo editor; cleans to a square PNG, None (unchanged) or False (the logo waiting for review dropped).
    logo = LogoField(label=_("Station's logo"), required=False)
    # Played and checked in the browser (its page answers with StreamCheckPolicyMixin's policy).
    stream_url = StreamUrlField(label=_('Live stream address'), required=False, widget=StreamUrlInput(),
                                help_text=_('The address the station is listened from. If you change it, we check '
                                            'it and change it ourselves.'))
    website = text(_('Website'), kind='url', placeholder='radio-exemplu.ro')
    facebook = text('Facebook', kind='url', placeholder='facebook.com/radio-exemplu')
    public_email = text(_("Station's public email address"), kind='email', placeholder='contact@radio-exemplu.ro')
    phone = text(_('Phone'), kind='phone', placeholder='0264 123 456')
    whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')


class ContactsForm(RulesForm):
    specs = rc.OWNER_CONTACT_FIELDS
    public_email = text(_('Public email address'), kind='email', placeholder='contact@radio-exemplu.ro')
    phone = text(_('Phone'), kind='phone', placeholder='0264 123 456')
    whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')


class ProducerForm(RulesForm):
    specs = {'name': rc.PUBLIC_DETAILS['name'], 'website': rc.PUBLIC_DETAILS['website'],
             'public_email': rc.PUBLIC_DETAILS['public_email'], 'catalogue': rc.OWN_FIELDS['producer'][0]['catalogue']}
    required = ('name', 'catalogue')
    name = text(_("The artist's, the band's or the producer's name"))
    picture = LogoField(label=_("Artist's picture"), required=False, kind='producer')
    website = text(_('Website'), kind='url', placeholder='artist-exemplu.ro')
    public_email = text(_('Public email address'), kind='email', placeholder='contact@artist-exemplu.ro')
    catalogue = text(_('Where we find the songs'), textarea=True,
                     hint=_("The albums' addresses, a YouTube channel's or a folder of files'; or the list of the "
                            "songs, one per line."))


class NewStationForm(forms.Form):
    """A station to add, with the contact page's new-station questions; checked by its rules
    (contact_form.validate_new_station), its logo included."""

    class Media:
        js = ['partners/admin.js']

    station_name = forms.CharField(label=_("Station's name"), required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT}))
    website = forms.CharField(label=_('Website'), required=False,
                              widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                            'placeholder': 'radio-exemplu.ro'}))
    listen_url = forms.CharField(
        label=_('Live stream address'), required=False,
        help_text=_('Or the page it is listened on. Fill in at least the website or the live stream address.'),
        widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                      'placeholder': 'https://stream.radio-exemplu.ro/live'}))
    denomination = forms.ChoiceField(label=_('Which church or denomination does the station belong to?'),
                                     required=False, choices=[('', _('Choose…')), *copy.DENOMINATIONS],
                                     widget=forms.Select(attrs={'class': 'el-select'}))
    denomination_other = forms.CharField(label=_('Which church or denomination? (only for "Another denomination")'),
                                         required=False, widget=forms.TextInput(attrs={'class': INPUT}))
    description = forms.CharField(label=_('Short description (optional)'), required=False,
                                  help_text=_('What the station broadcasts (music, sermons, shows) and from where.'),
                                  widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    mission = forms.CharField(label=_("Station's mission (optional)"), required=False,
                              widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    station_email = forms.CharField(label=_("Station's email address (optional)"), required=False,
                                    widget=forms.EmailInput(attrs={'class': INPUT}))
    facebook_url = forms.CharField(label=_('Facebook (optional)'), required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                                 'placeholder': 'facebook.com/radio-exemplu'}))
    note = forms.CharField(label=_('Other useful information (optional)'), required=False,
                           widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    # The logo editor's input; the file itself is checked with the rest (contact_form.validate_new_station).
    logo = forms.FileField(label=_('Logo (optional)'), required=False, widget=LogoInput(kind='station'))

    def clean(self):
        cleaned = super().clean()
        self.result = contact_form.validate_new_station(self.data, self.files)
        for name, code in self.result.errors.items():
            field = name if name in self.fields else ('logo' if name in ('logo', 'images') else None)
            self.add_error(field, copy.error(code))
        return cleaned

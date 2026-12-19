"""The partners' forms. Each field follows the rules of the website's update pages (radio_crestin
services/agreements.py: lengths, emails, web addresses, phones, a Facebook page), so a value a partner saves is one
the page would have saved; the errors are the page's sentences (forms/copy.py; Romanian in the admin's catalogue)."""
import json

from django import forms
from django.contrib.auth.forms import SetPasswordForm
from django.utils.translation import gettext_lazy as _, pgettext_lazy

from superapp.apps.admin_portal.ui import containers
from superapp.apps.radio_crestin.models import AgreementKind, OwnerType
from superapp.apps.radio_crestin.services import agreements as rc, contact_form
from superapp.apps.radio_crestin.widgets import (
    LogoField, LogoInput, RightsField, StreamUrlField, StreamUrlInput, WhatsAppField,
)

from . import copy

# Inside the admin, the admin's own size; the first steps, in the sign-in card, enlarge them (large_inputs).
INPUT = 'el-input'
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
            if name in self.fields and name not in self.errors:  # a field's own check said it already
                self.add_error(name, copy.error(code))
        cleaned.update(values)
        return cleaned


def large_inputs(form):
    """The sign-in card's size for a form's text inputs (their widgets' `el-input`, the stream and WhatsApp fields'
    too): 40 px, 16 px, as the card's own fields."""
    for field in form.fields.values():
        classes = field.widget.attrs.get('class', '').split()
        if 'el-input' in classes and 'el-input-lg' not in classes:
            field.widget.attrs['class'] = ' '.join([*classes, 'el-input-lg'])
    return form


def show_logo(form, name, *, subject, current_url='', pending_url=''):
    """What the logo's row draws (radio_crestin/widgets LogoField): the picture shown now and one waiting for review."""
    form.fields[name].widget.show(subject=subject, current_url=current_url or '', pending_url=pending_url or '')


# Signing up and onboarding ---------------------------------------------------------------------------------

# Django's password validators, by what the sign-up page checks as the partner types (admin.js partnerPasswordRules).
PASSWORD_RULES = {'MinimumLengthValidator': 'length', 'NumericPasswordValidator': 'numeric',
                  'CommonPasswordValidator': 'common', 'UserAttributeSimilarityValidator': 'similar'}


class PartnerPasswordForm(SetPasswordForm):
    """The link's sign-up: the account's address, the one we wrote to until the partner types its own (the user: "let
    the user put their own email address and use that one"), and its password, twice, checked by Django's password
    validators (AUTH_PASSWORD_VALIDATORS) against that address. Whether another account has it: accounts.activate."""

    email = forms.EmailField(label=_('Email address'), max_length=254,
                             help_text=_('You will sign in with this address.'))

    field_order = ('email', 'new_password1', 'new_password2')

    class Media:  # the password's rules, ticked as it is typed (admin.js)
        js = ['partners/admin.js']
        css = {'all': ['partners/onboarding.css']}

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        self.fields['email'].initial = user.email
        self.fields['email'].widget.attrs.update({'class': INPUT, 'autocomplete': 'username'})
        for name in ('new_password1', 'new_password2'):
            self.fields[name].widget.attrs.update({'class': INPUT, 'autocomplete': 'new-password'})
        large_inputs(self)
        self.fields['new_password1'].label = _('Password')
        self.fields['new_password2'].label = _('Password again')
        self.fields['new_password1'].help_text = ''  # the rules are a checklist under it (password_rules)

    def password_rules(self) -> list[dict]:
        """The password validators' own rules (AUTH_PASSWORD_VALIDATORS, unchanged; their words), for the checklist
        that ticks as the partner types (admin.js): {key, text, min}; a rule the page can't check ("other") ticks only
        on the server's word."""
        from django.contrib.auth import password_validation

        rules = []
        for validator in password_validation.get_default_password_validators():
            key = PASSWORD_RULES.get(type(validator).__name__, 'other')
            rules.append({'key': key, 'text': validator.get_help_text(),
                          'min': getattr(validator, 'min_length', 0)})
        return rules

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        self.user.email = email  # the password validators compare the password with it
        return email

    def save(self, commit=True):  # the password is set by services/accounts.activate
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


# Who owns it: the owner's step, then its representative's (an organization's only).
OWNER_PART = ('owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country',
              'representative_phone', 'rights_info')
REPRESENTATIVE_PART = ('representative_name', 'representative_role')
# The rest is optional, for a person and for an organization alike: its CUI, address and phone too (the user,
# 2026-12-12: "the organization CUI, adresa, telefon contact can be optional"). Each optional label says so.
OWNER_REQUIRED = ('owner_type', 'legal_name', 'country')


# What an owner field says for each owner type, and before one is chosen (''): its label, placeholder and hint. The
# page draws the chosen type's (OwnerForm.word_for_owner_type) and switches them as the radio changes (admin.js
# partnerOwnerForm, from OwnerForm.owner_wording).
OWNER_WORDING = {
    'legal_name': {
        '': (_("Owner's name"), _('e.g. Elim Christian Association'),
             _("The organization's name, or the person's full name, as in the documents.")),
        OwnerType.ORGANIZATION: (_("Organization's name"), _('e.g. Elim Christian Association'),
                                 _("As in the organization's documents.")),
        OwnerType.INDIVIDUAL: (pgettext_lazy('a person', 'Full name'), _('e.g. Ion Popescu'),
                               _('As in the identity card.')),
    },
    'address': {
        '': (_('Address (optional)'), _('e.g. 1 Mare Street, Cluj-Napoca'), _('Registered office or home address')),
        OwnerType.ORGANIZATION: (_('Registered office address (optional)'), _('e.g. 1 Mare Street, Cluj-Napoca'),
                                 _("As in the organization's documents.")),
        OwnerType.INDIVIDUAL: (_('Home address (optional)'), _('e.g. 1 Mare Street, Cluj-Napoca'),
                               _('As in the identity card.')),
    },
    'representative_phone': {
        '': (_('Contact phone (optional)'), _('e.g. 0712 345 678'), _('For us only: not published.')),
        OwnerType.ORGANIZATION: (_('Contact phone (optional)'), _('e.g. 0712 345 678'), _('For us only: not published.')),
        OwnerType.INDIVIDUAL: (_('Contact phone (optional)'), _('e.g. 0712 345 678'), _('For us only: not published.')),
    },
}


# What the rights' list is for (radio_crestin widgets/rights.py has each kind's choices).
RIGHTS_HINTS = {
    # One plain sentence (the user approved its Romanian, 2026-12-19, RADIO-048); the sign-up shows it above the boxes.
    AgreementKind.STATION: _('Tick the licences you broadcast music with, and write their numbers if you have them at '
                             'hand.'),
    AgreementKind.PRODUCER: _('What lets you give us the songs: tick each that applies. It helps us show that the '
                              'rights are held.'),
}


def own_representative(values: dict) -> dict:
    """An individual represents itself: its name, as "Titular"."""
    return {'representative_name': values.get('legal_name', ''), 'representative_role': 'Titular'}


class OwnerForm(RulesForm):
    """Who owns it: an organization (a company, an association, a church: with its codes, and a representative named
    next) or a person (its own representative)."""

    specs = {name: rc.OWNER_FIELDS[name] for name in OWNER_PART}
    owner_type = forms.ChoiceField(
        label=_('The owner is'), choices=[(key, label) for key, label, _hint in copy.OWNER_TYPES],
        widget=forms.RadioSelect(attrs={'class': 'el-radio'}),
        error_messages={'required': copy.error('required'), 'invalid_choice': copy.error('invalid_choice')})
    legal_name = text(_("Owner's name"))  # its words: OWNER_WORDING
    tax_id = text(_('Tax identification code (CUI/CIF) (optional)'), placeholder=_('e.g. RO12345678'))
    registration_number = text(_('Registration number (optional)'), placeholder=_('e.g. J12/345/2010'),
                               hint=_('From the Trade Register or the register of associations.'))
    address = text(_('Address'), autocomplete='street-address')  # its words: OWNER_WORDING
    country = text(_('Country'), placeholder=_('e.g. Romania'), autocomplete='country-name')
    representative_phone = text(_('Contact phone'), kind='phone', autocomplete='tel')  # its words: OWNER_WORDING
    rights_info = RightsField(label=_('Rights and licences'))  # required; its choices and hint: the kind's

    def __init__(self, *args, kind=AgreementKind.STATION, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['rights_info'].set_kind(kind)
        self.fields['rights_info'].help_text = RIGHTS_HINTS[kind]
        self.word_for_owner_type(self['owner_type'].value())

    def word_for_owner_type(self, owner_type):
        """The labels, placeholders and hints of the chosen type, on the first visit, after an error and on reload."""
        for name, wording in OWNER_WORDING.items():
            label, placeholder, hint = wording.get(owner_type, wording[''])
            field = self.fields[name]
            field.label, field.help_text = label, hint
            field.widget.attrs['placeholder'] = placeholder

    def owner_wording(self) -> str:
        """OWNER_WORDING in the page's language, as JSON for the page's script: {field: {"id", type: [label,
        placeholder, hint]}}."""
        return json.dumps({name: {'id': self[name].auto_id, **{key: [str(text) for text in words]
                                                                for key, words in wording.items()}}
                           for name, wording in OWNER_WORDING.items()}, ensure_ascii=False)

    def owner_type_cards(self):
        """Each owner type's radio with its hint, for the cards (owner_fields.html)."""
        hints = {value: hint for value, _label, hint in copy.OWNER_TYPES}
        return [(choice, hints.get(choice.data['value'], '')) for choice in self['owner_type']]

    def is_individual(self, values) -> bool:
        return values.get('owner_type') == OwnerType.INDIVIDUAL

    def required_names(self, values):
        return OWNER_REQUIRED

    def clean(self):
        cleaned = super().clean()
        if self.is_individual(cleaned):  # a person has no codes
            cleaned.update(tax_id='', registration_number='')
        return cleaned


class RepresentativeForm(RulesForm):
    """Who agrees on the organization's behalf: name and position. No email: the account's address is the one."""

    specs = {name: rc.OWNER_FIELDS[name] for name in REPRESENTATIVE_PART}
    required = REPRESENTATIVE_PART
    representative_name = text(_("Representative's full name"), placeholder=_('e.g. Ion Popescu'), autocomplete='name')
    representative_role = text(_('Job title'), placeholder=_('e.g. President'),
                               hint=_('Director, president or administrator'))


class OwnerStepForm(OwnerForm):
    """The first steps' owner page (views/onboarding.py OwnerStep; the user, 2026-12-19, RADIO-040's suggestion 6):
    the owner and, for an organization, who signs for it, on one page, so the representative's own step is skipped.
    Stored as before: the owner's part and the representative's (services/onboarding.py). A form posted without the
    page's `with_representative` (an older page) is the owner alone, and the representative's step follows."""

    specs = {name: rc.OWNER_FIELDS[name] for name in (*OWNER_PART, *REPRESENTATIVE_PART)}
    representative_name = RepresentativeForm.base_fields['representative_name']
    representative_role = RepresentativeForm.base_fields['representative_role']
    with_representative = forms.BooleanField(required=False, widget=forms.HiddenInput)

    class Media:
        css = {'all': ['partners/onboarding.css']}

    def names_representative(self, values) -> bool:
        return bool(self.cleaned_data.get('with_representative')) and not self.is_individual(values)

    def required_names(self, values):
        return (*OWNER_REQUIRED, *REPRESENTATIVE_PART) if self.names_representative(values) else OWNER_REQUIRED

    def parts(self) -> dict:
        """What the page saves: {"owner": ...}, and {"representative": ...} when it named one."""
        cleaned = self.cleaned_data
        found = {'owner': {name: cleaned.get(name, '') for name in OWNER_PART}}
        if self.names_representative(cleaned):
            found['representative'] = {name: cleaned.get(name, '') for name in REPRESENTATIVE_PART}
        return found


class OwnershipForm(OwnerForm):
    """The owner and, for an organization, its representative, on one page ("My account › Owner")."""

    specs = {name: rc.OWNER_FIELDS[name] for name in (*OWNER_PART, *REPRESENTATIVE_PART)}
    representative_name = RepresentativeForm.base_fields['representative_name']
    representative_role = RepresentativeForm.base_fields['representative_role']

    def required_names(self, values):
        return OWNER_REQUIRED if self.is_individual(values) else (*OWNER_REQUIRED, *REPRESENTATIVE_PART)

    def clean(self):
        cleaned = super().clean()
        if self.is_individual(cleaned):
            for name in REPRESENTATIVE_PART:
                self.errors.pop(name, None)
            cleaned.update(own_representative(cleaned))
        return cleaned


# The portal's pages ----------------------------------------------------------------------------------------

class StationForm(RulesForm):
    specs = rc.PORTAL_STATION_FIELDS
    required = rc.STATION_REQUIRED
    name = text(_("Station's name"), placeholder=_('e.g. Radio Elim'))
    # The logo editor; cleans to a square PNG, None (unchanged) or False (the logo waiting for review dropped).
    logo = LogoField(label=_("Station's logo"), required=False)
    # Played and checked in the browser (its page answers with StreamCheckPolicyMixin's policy).
    stream_url = StreamUrlField(label=_('Live stream address'), required=False, widget=StreamUrlInput(),
                                help_text=_("Enter the link listeners use to hear your station live. If you send a "
                                            "new link, we’ll check it before updating it for you."))
    website = text(_('Website'), kind='url', placeholder=_('e.g. radio-exemplu.ro'))
    facebook = text('Facebook', kind='url', placeholder=_('e.g. facebook.com/radio-exemplu'))
    public_email = text(_("Station's public email address"), kind='email',
                        placeholder=_('e.g. contact@radio-exemplu.ro'))
    phone = text(_('Phone'), kind='phone', placeholder=_('e.g. 0264 123 456'))
    whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')
    description = text(_('Description'), textarea=True,
                       placeholder=_('A few words about the station: what it broadcasts, who it is for.'))
    description_action_title = text(_("Button text"), placeholder=_('e.g. Donate'))
    description_link = text(_("Button link"), kind='url', placeholder=_('e.g. radio-exemplu.ro/doneaza'))
    rss_feed = text(_('RSS feed'), kind='url', placeholder=_('e.g. radio-exemplu.ro/blog/feed'),
                    hint=_("Your blog's feed: the apps show your latest posts from it. On a WordPress site, it is "
                           "the site's address followed by /feed."))

    def clean(self):
        cleaned = super().clean()
        # A button needs somewhere to go (the apps name it by its link when it has no text).
        if cleaned.get('description_action_title') and not cleaned.get('description_link') \
                and 'description_link' in self.fields and not self.has_error('description_link'):
            self.add_error('description_link', _("Add the link the button opens."))
        return cleaned


# The station page's sections a partner changes on their own (views/stations.py StationSectionPage), every field of
# StationForm in one of them (the user, 2026-12-12: no whole form; each section shows all it holds, its pencil changes
# it): the fields of each, as its rows show them (radio_crestin/admin/station_sections.py partner_public_details,
# partner_listening).
STATION_SECTIONS = {
    'public': ('name', 'logo', 'website', 'facebook', 'public_email', 'phone', 'whatsapp', 'description',
               'description_action_title', 'description_link', 'rss_feed'),
    'listening': ('stream_url',),
}


# station_fields.html's lines (names side by side in a tuple), the contacts' label and note over the public email
# (not in the review's dialog: station_skeleton's contacts_note), and the description's lines after them, in rows of a
# plain field (admin_portal containers.skeleton's words).
STATION_LINES = ('name', 'logo', 'stream_url', ('website', 'facebook'))
STATION_CONTACT_LINES = ('public_email', ('phone', 'whatsapp'))
CONTACTS_NOTE = '1.28'
STATION_DESCRIPTION_LINES = ('description', ('description_action_title', 'description_link'), 'rss_feed')


def form_skeleton(form, lines=None) -> str:
    """A dialog's or drawer's form as admin_portal's skeleton while it loads (`data-ui-rows`): its `lines` as its
    template draws them (a line of fields it doesn't have is left out), else its fields one under the other."""
    return containers.skeleton([(None, {'fields': list(lines or form.fields)})], form.fields, titled=False)


def station_skeleton(form, contacts_note=True) -> str:
    """station_fields.html's skeleton, for the fields `form` has (a section's: only_fields); the review's dialog draws
    no contacts' note (`contacts_note=False`)."""
    contacts = form_skeleton(form, STATION_CONTACT_LINES)
    parts = (form_skeleton(form, STATION_LINES), contacts and contacts_note and CONTACTS_NOTE, contacts,
             form_skeleton(form, STATION_DESCRIPTION_LINES))
    return ' '.join(part for part in parts if part)


def only_fields(form: RulesForm, names) -> RulesForm:
    """The form with only these fields, its rules too (the others aren't asked, so they aren't required)."""
    for name in [name for name in form.fields if name not in names]:
        del form.fields[name]
    form.specs = {name: spec for name, spec in form.specs.items() if name in names}
    form.required = tuple(name for name in form.required if name in names)
    return form


class ContactsForm(RulesForm):
    specs = rc.OWNER_CONTACT_FIELDS
    public_email = text(_('Public email address'), kind='email', placeholder=_('e.g. contact@radio-exemplu.ro'))
    phone = text(_('Phone'), kind='phone', placeholder=_('e.g. 0264 123 456'))
    whatsapp = WhatsAppField(label=_('WhatsApp'), phone_field='phone')


class ProducerForm(RulesForm):
    specs = {'name': rc.PUBLIC_DETAILS['name'], 'website': rc.PUBLIC_DETAILS['website'],
             'public_email': rc.PUBLIC_DETAILS['public_email'], 'catalogue': rc.OWN_FIELDS['producer'][0]['catalogue']}
    required = ('name', 'catalogue')
    name = text(_("The artist's, the band's or the producer's name"), placeholder=_('e.g. Elim Choir'))
    picture = LogoField(label=_("Artist's picture"), required=False, kind='producer')
    website = text(_('Website'), kind='url', placeholder=_('e.g. artist-exemplu.ro'))
    public_email = text(_('Public email address'), kind='email', placeholder=_('e.g. contact@artist-exemplu.ro'))
    catalogue = text(_('Where we find the songs'), textarea=True,
                     hint=_("The albums' addresses, a YouTube channel's or a folder of files'; or the list of the "
                            "songs, one per line."))


class NewStationForm(forms.Form):
    """A station to add, with the contact page's new-station questions; checked by its rules
    (contact_form.validate_new_station), its logo included."""

    class Media:
        js = ['partners/admin.js']

    station_name = forms.CharField(label=_("Station's name"), required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT, 'placeholder': _('e.g. Radio Elim')}))
    website = forms.CharField(label=_('Website'), required=False,
                              widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                            'placeholder': _('e.g. radio-exemplu.ro')}))
    listen_url = forms.CharField(
        label=_('Live stream address'), required=False,
        help_text=_('Or the page it is listened on. Fill in at least the website or the live stream address.'),
        widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                      'placeholder': _('e.g. https://stream.radio-exemplu.ro/live')}))
    denomination = forms.ChoiceField(label=_('Which church or denomination does the station belong to?'),
                                     required=False, choices=[('', _('Choose…')), *copy.DENOMINATIONS],
                                     widget=forms.Select(attrs={'class': 'el-select'}))
    denomination_other = forms.CharField(label=_('Which church or denomination? (only for "Another denomination")'),
                                         required=False, widget=forms.TextInput(
                                             attrs={'class': INPUT, 'placeholder': _('e.g. Reformed Church')}))
    description = forms.CharField(label=_('Short description (optional)'), required=False,
                                  help_text=_('What the station broadcasts (music, sermons, shows) and from where.'),
                                  widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    mission = forms.CharField(label=_("Station's mission (optional)"), required=False,
                              widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    station_email = forms.CharField(label=_("Station's email address (optional)"), required=False,
                                    widget=forms.EmailInput(attrs={'class': INPUT,
                                                                   'placeholder': _('e.g. contact@radio-exemplu.ro')}))
    facebook_url = forms.CharField(label=_('Facebook (optional)'), required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                                 'placeholder': _('e.g. facebook.com/radio-exemplu')}))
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

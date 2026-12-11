"""The portal's forms. Each field follows the rules of the website's update pages (radio_crestin
services/agreements.py: lengths, emails, web addresses, phones, a Facebook page), so a value the portal saves is one
the page would have saved; the errors are the page's Romanian sentences (forms/copy.py)."""
from django import forms
from django.contrib.auth.forms import SetPasswordForm

from superapp.apps.radio_crestin.models import OwnerType
from superapp.apps.radio_crestin.models.reviews import MAX_STATION_REPLY_LENGTH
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
    """The new account's password, twice, checked by Django's password validators (AUTH_PASSWORD_VALIDATORS)."""

    def __init__(self, user, *args, **kwargs):
        super().__init__(user, *args, **kwargs)
        for name in ('new_password1', 'new_password2'):
            self.fields[name].widget.attrs.update({'class': INPUT, 'autocomplete': 'new-password'})
        self.fields['new_password1'].label = 'Parola'
        self.fields['new_password2'].label = 'Parola din nou'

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
                error_messages={'required': 'Bifați această căsuță.'})

    def ticked(self) -> list[dict]:
        return [consent for consent in self.consents if self.cleaned_data.get(f'consent_{consent["key"]}')]


OWNER_SPECS = {name: rc.OWNER_FIELDS[name] for name in (
    'owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'country', 'rights_info',
    'representative_name', 'representative_role', 'representative_email', 'representative_phone')}
REPRESENTATIVE = ('representative_name', 'representative_role', 'representative_email', 'representative_phone')


class OwnershipForm(RulesForm):
    """Who owns it (a person, a company or an organization) and, for the last two, who represents it. A person is
    its own representative: its name, the account's address and its phone."""

    specs = OWNER_SPECS
    owner_type = forms.ChoiceField(
        label='Titularul este', choices=[(key, label) for key, label, _hint in copy.OWNER_TYPES],
        widget=forms.RadioSelect(attrs={'class': 'el-radio'}),
        error_messages={'required': copy.error('required'), 'invalid_choice': copy.error('invalid_choice')})
    legal_name = text('Numele titularului', hint='Numele organizației, al firmei sau numele și prenumele '
                      'persoanei, ca în acte.')
    tax_id = text('Codul de identificare fiscală (CUI/CIF)', placeholder='RO12345678')
    registration_number = text('Numărul de înregistrare (opțional)',
                               hint='Din Registrul Comerțului sau din registrul asociațiilor.')
    address = text('Adresa', hint='Sediul, sau domiciliul unei persoane.', autocomplete='street-address')
    country = text('Țara', placeholder='România', autocomplete='country-name')
    rights_info = text('Drepturi și licențe (opțional)', textarea=True,
                       hint='De exemplu: UCMR-ADA nr. …, CREDIDAM nr. …, UPFR nr. … sau „difuzăm doar conținut '
                            'propriu”. Ne ajută să dovedim că titularul are drepturile necesare.')
    representative_name = text('Numele și prenumele reprezentantului', autocomplete='name')
    representative_role = text('Funcția', placeholder='Director, președinte sau administrator')
    representative_email = text('E-mailul reprezentantului', kind='email', placeholder='nume@exemplu.ro',
                                autocomplete='email')
    representative_phone = text('Telefon de contact', kind='phone', placeholder='0712 345 678', autocomplete='tel',
                                hint='Al reprezentantului, sau al titularului dacă este o persoană fizică. Nu se '
                                     'publică.')

    def __init__(self, *args, account_email: str = '', **kwargs):
        super().__init__(*args, **kwargs)
        self.account_email = account_email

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
    name = text('Numele stației')
    # The logo editor; cleans to a square PNG, None (unchanged) or False (the logo waiting for review dropped).
    logo = LogoField(label='Sigla stației', required=False)
    # Played and checked in the browser (its page answers with StreamCheckPolicyMixin's policy).
    stream_url = StreamUrlField(label='Adresa fluxului live', required=False, widget=StreamUrlInput(),
                                help_text='Adresa de la care se ascultă stația. Dacă o schimbați, o verificăm și o '
                                          'schimbăm noi.')
    website = text('Site web', kind='url', placeholder='radio-exemplu.ro')
    facebook = text('Facebook', kind='url', placeholder='facebook.com/radio-exemplu')
    public_email = text('Adresa de e-mail publică a stației', kind='email', placeholder='contact@radio-exemplu.ro')
    phone = text('Telefon', kind='phone', placeholder='0264 123 456')
    whatsapp = WhatsAppField(label='WhatsApp', phone_field='phone')


class ContactsForm(RulesForm):
    specs = rc.OWNER_CONTACT_FIELDS
    public_email = text('Adresa de e-mail publică', kind='email', placeholder='contact@radio-exemplu.ro')
    phone = text('Telefon', kind='phone', placeholder='0264 123 456')
    whatsapp = WhatsAppField(label='WhatsApp', phone_field='phone')


class ProducerForm(RulesForm):
    specs = {'name': rc.PUBLIC_DETAILS['name'], 'website': rc.PUBLIC_DETAILS['website'],
             'public_email': rc.PUBLIC_DETAILS['public_email'], 'catalogue': rc.OWN_FIELDS['producer'][0]['catalogue']}
    required = ('name', 'catalogue')
    name = text('Numele artistului, al formației sau al producătorului')
    picture = LogoField(label='Imaginea artistului', required=False, kind='producer')
    website = text('Site web', kind='url', placeholder='artist-exemplu.ro')
    public_email = text('Adresa de e-mail publică', kind='email', placeholder='contact@artist-exemplu.ro')
    catalogue = text('Unde găsim melodiile', textarea=True,
                     hint='Adresele albumelor, ale unui canal YouTube sau ale unui dosar cu fișiere; ori lista '
                          'melodiilor, câte una pe rând.')


class NewStationForm(forms.Form):
    """A station to add, with the contact page's new-station questions; checked by its rules
    (contact_form.validate_new_station), its logo included."""

    station_name = forms.CharField(label='Numele stației', required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT}))
    website = forms.CharField(label='Site web', required=False,
                              widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                            'placeholder': 'radio-exemplu.ro'}))
    listen_url = forms.CharField(
        label='Adresa fluxului live', required=False,
        help_text='Sau pagina de pe care se ascultă. Completați cel puțin site-ul web sau adresa fluxului live.',
        widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                      'placeholder': 'https://stream.radio-exemplu.ro/live'}))
    denomination = forms.ChoiceField(label='Cărei biserici sau confesiuni aparține stația?', required=False,
                                     choices=[('', 'Alegeți…'), *copy.DENOMINATIONS],
                                     widget=forms.Select(attrs={'class': 'el-select'}))
    denomination_other = forms.CharField(label='Care biserică sau confesiune? (doar pentru „Altă confesiune”)',
                                         required=False, widget=forms.TextInput(attrs={'class': INPUT}))
    description = forms.CharField(label='Descriere scurtă (opțional)', required=False,
                                  help_text='Ce difuzează stația (muzică, predici, emisiuni) și de unde.',
                                  widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    mission = forms.CharField(label='Misiunea stației (opțional)', required=False,
                              widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    station_email = forms.CharField(label='Adresa de e-mail a stației (opțional)', required=False,
                                    widget=forms.EmailInput(attrs={'class': INPUT}))
    facebook_url = forms.CharField(label='Facebook (opțional)', required=False,
                                   widget=forms.TextInput(attrs={'class': INPUT, 'inputmode': 'url',
                                                                 'placeholder': 'facebook.com/radio-exemplu'}))
    note = forms.CharField(label='Alte informații utile (opțional)', required=False,
                           widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 3}))
    # The logo editor's input; the file itself is checked with the rest (contact_form.validate_new_station).
    logo = forms.FileField(label='Sigla (opțional)', required=False, widget=LogoInput(kind='station'))

    def clean(self):
        cleaned = super().clean()
        self.result = contact_form.validate_new_station(self.data, self.files)
        for name, code in self.result.errors.items():
            field = name if name in self.fields else ('logo' if name in ('logo', 'images') else None)
            self.add_error(field, copy.error(code))
        return cleaned


# Reviews ----------------------------------------------------------------------------------------------------

class ReplyForm(forms.Form):
    """The station's public reply to a review (radio_crestin services/review_replies.py keeps it)."""

    reply = forms.CharField(
        label='Răspunsul stației', strip=True, max_length=MAX_STATION_REPLY_LENGTH,
        help_text='Apare public sub recenzie, pe site și în aplicații. Dacă ascultătorul ne-a lăsat adresa de '
                  'e-mail, îi trimitem și lui răspunsul; adresa lui nu o vedeți.',
        widget=forms.Textarea(attrs={'class': TEXTAREA, 'rows': 6, 'maxlength': MAX_STATION_REPLY_LENGTH}),
        error_messages={'required': 'Scrieți răspunsul.',
                        'max_length': f'Răspunsul poate avea cel mult {MAX_STATION_REPLY_LENGTH} de caractere.'},
    )


class ReviewEmailsForm(forms.Form):
    """"Contul meu": an email for each new review with a message, or none."""

    review_emails = forms.BooleanField(required=False)

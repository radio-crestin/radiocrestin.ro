"""A station's permission for Radio Creștin to carry it (App Store guideline 5.2.3).

`StationAgreement` is the request: one per station, with the secret `code` of the station's own page
(www.radiocrestin.ro/acord-statie/<code>/), where it checks what we prefilled and accepts or declines.
`StationAgreementSubmission` is each answer, kept unchanged as evidence: what was filled in, the exact
consent texts shown, the terms version, when, from which IP, browser and browser session. Ticking the
confirmations and sending the form, in the representative's name, is the electronic signature.
"""
import secrets

from django.db import models
from django.utils.translation import gettext_lazy as _

from .stations import Stations

# Lowercase letters and digits that can't be mistaken for one another (no 0/o, 1/l/i).
CODE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
CODE_LENGTH = 10


def new_code() -> str:
    return ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


class AgreementStatus(models.TextChoices):
    NOT_SENT = 'not_sent', _('Not sent')
    SENT = 'sent', _('Sent')
    OPENED = 'opened', _('Opened')
    ACCEPTED = 'accepted', _('Accepted')
    DECLINED = 'declined', _('Declined')


class OwnerType(models.TextChoices):
    COMPANY = 'company', _('Company')
    ORGANIZATION = 'organization', _('Non-profit or church')
    INDIVIDUAL = 'individual', _('Individual')


class Decision(models.TextChoices):
    ACCEPT = 'accept', _('Accepts')
    DECLINE = 'decline', _('Declines')


class StationAgreement(models.Model):
    station = models.OneToOneField(
        Stations, verbose_name=_("Station"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='agreement',
    )
    # Kept so the evidence still names the station if it is ever deleted.
    station_title = models.CharField(_("Station title"), max_length=200, blank=True, default='')
    code = models.CharField(_("Secret code"), max_length=32, unique=True, default=new_code, editable=False)
    status = models.CharField(
        _("Status"), max_length=16, choices=AgreementStatus.choices, default=AgreementStatus.NOT_SENT,
        db_index=True,
    )
    send_to = models.EmailField(
        _("Send to"), max_length=254, blank=True, default='',
        help_text=_("Where the request email goes. The station's email at first."),
    )
    sent_count = models.PositiveIntegerField(_("Emails sent"), default=0)
    last_sent_at = models.DateTimeField(_("Last sent"), null=True, blank=True)
    first_opened_at = models.DateTimeField(_("First opened"), null=True, blank=True)
    last_opened_at = models.DateTimeField(_("Last opened"), null=True, blank=True)
    answered_at = models.DateTimeField(_("Answered"), null=True, blank=True)
    latest_submission = models.ForeignKey(
        'StationAgreementSubmission', verbose_name=_("Latest answer"), on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )
    admin_notes = models.TextField(_("Admin notes"), blank=True, default='')
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'station_agreements'
        ordering = ('station_title',)
        verbose_name = _("Station Agreement")
        verbose_name_plural = _("Station Agreements")

    def __str__(self):
        return self.station_title or str(self.station or self.code)


class StationAgreementSubmission(models.Model):
    """One answer from the station's page, never edited: the evidence."""

    agreement = models.ForeignKey(
        StationAgreement, verbose_name=_("Agreement"), on_delete=models.CASCADE, related_name='submissions',
    )
    decision = models.CharField(_("Decision"), max_length=16, choices=Decision.choices)

    station_name = models.CharField(_("Station name"), max_length=200, blank=True, default='')
    station_website = models.CharField(_("Station website"), max_length=300, blank=True, default='')
    station_email = models.CharField(_("Station public email"), max_length=254, blank=True, default='')
    stream_urls = models.TextField(_("Stream URLs"), blank=True, default='')

    owner_type = models.CharField(_("Owner type"), max_length=16, choices=OwnerType.choices, blank=True, default='')
    legal_name = models.CharField(_("Legal name"), max_length=200, blank=True, default='')
    tax_id = models.CharField(_("Tax ID (CUI/CIF)"), max_length=40, blank=True, default='')
    registration_number = models.CharField(_("Registration number"), max_length=80, blank=True, default='')
    address = models.CharField(_("Address"), max_length=300, blank=True, default='')
    country = models.CharField(_("Country"), max_length=100, blank=True, default='')
    music_licences = models.TextField(_("Music licences"), blank=True, default='')

    representative_name = models.CharField(_("Representative"), max_length=100, blank=True, default='')
    representative_role = models.CharField(_("Representative role"), max_length=100, blank=True, default='')
    representative_email = models.CharField(_("Representative email"), max_length=254, blank=True, default='')
    representative_phone = models.CharField(_("Representative phone"), max_length=40, blank=True, default='')

    notes = models.TextField(_("Notes"), blank=True, default='')
    decline_reason = models.TextField(_("Reason for declining"), blank=True, default='')

    consents = models.JSONField(
        _("Consents"), default=list, blank=True,
        help_text=_("Each confirmation ticked, with the exact text shown: [{key, text}]."),
    )
    terms_version = models.CharField(_("Terms version"), max_length=32, blank=True, default='')

    ip = models.GenericIPAddressField(_("IP"), null=True, blank=True)
    session_id = models.CharField(
        _("Browser session"), max_length=64, blank=True, default='',
        help_text=_("A random id the page made when it was opened, the same for every answer sent from that tab."),
    )
    country_code = models.CharField(_("Country (from IP)"), max_length=2, blank=True, default='')
    user_agent = models.CharField(_("User agent"), max_length=300, blank=True, default='')
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True, db_index=True)

    class Meta:
        managed = True
        db_table = 'station_agreement_submissions'
        ordering = ('-created_at',)
        verbose_name = _("Station Agreement Answer")
        verbose_name_plural = _("Station Agreement Answers")

    def __str__(self):
        return f"{self.station_name or self.agreement} · {self.get_decision_display()} · {self.created_at:%Y-%m-%d}"

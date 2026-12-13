"""Permission from the people whose content Radio Creștin carries (App Store guideline 5.2.3).

An `Agreement` asks one party (a radio station, or a music producer for the music on demand) to check its
details and confirm its rights on its own page (www.radiocrestin.ro/actualizare-radio/<slug>/<code>/, or
/actualizare-producator/…), opened with the secret `code`. Each `AgreementAnswer` is kept unchanged as
evidence: what was filled in, the exact confirmations shown, the terms version, when, from which IP,
browser and browser session. Ticking the confirmations and sending the form in the representative's name
is the electronic signature.

Nothing an answer changes (name, site, email, phones, Facebook page, logo) reaches the station on its own: an admin reviews the
changes and applies the ones it wants (`services/agreement_changes.py`).
"""
import secrets

from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _

from superapp.apps.storage.config import get_private_storage
from .artists import Artists
from .station_owners import SIGNED_OWNER_TYPES, StationOwner
from .stations import Stations

# Lowercase letters and digits that can't be mistaken for one another (no 0/o, 1/l/i).
CODE_ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'
CODE_LENGTH = 10


def new_code() -> str:
    return ''.join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


class AgreementKind(models.TextChoices):
    STATION = 'station', _('Radio station')
    PRODUCER = 'producer', _('Music producer')


class AgreementStatus(models.TextChoices):
    NOT_SENT = 'not_sent', _('Not sent')
    SENT = 'sent', _('Sent')
    OPENED = 'opened', _('Opened')
    ACCEPTED = 'accepted', _('Accepted')
    DECLINED = 'declined', _('Declined')


class Decision(models.TextChoices):
    ACCEPT = 'accept', _('Accepts')
    DECLINE = 'decline', _('Declines')


class Agreement(models.Model):
    kind = models.CharField(
        _("Kind"), max_length=16, choices=AgreementKind.choices, default=AgreementKind.STATION, db_index=True,
    )
    owner = models.OneToOneField(
        StationOwner, verbose_name=_("Station owner"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='agreement', help_text=_("Radio stations only: one link for all the owner's stations."),
    )
    artist = models.ForeignKey(
        Artists, verbose_name=_("Artist"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='agreements', help_text=_("Music producers only, optional: the artist whose songs it covers."),
    )
    # The owner's or producer's name, kept so the evidence still names it if the owner is deleted.
    title = models.CharField(_("Name"), max_length=200, blank=True, default='')
    code = models.CharField(_("Secret code"), max_length=32, unique=True, default=new_code, editable=False)
    status = models.CharField(
        _("Status"), max_length=16, choices=AgreementStatus.choices, default=AgreementStatus.NOT_SENT,
        db_index=True,
    )
    send_to = models.EmailField(
        _("Send to"), max_length=254, blank=True, default='',
        help_text=_("Music producers: where the request email goes (a station owner's goes to the owner's email)."),
    )
    sent_count = models.PositiveIntegerField(_("Emails sent"), default=0)
    last_sent_at = models.DateTimeField(_("Last sent"), null=True, blank=True)
    first_opened_at = models.DateTimeField(_("First opened"), null=True, blank=True)
    last_opened_at = models.DateTimeField(_("Last opened"), null=True, blank=True)
    answered_at = models.DateTimeField(_("Answered"), null=True, blank=True)
    latest_answer = models.ForeignKey(
        'AgreementAnswer', verbose_name=_("Latest answer"), on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )
    to_review = models.BooleanField(
        _("Changes to review"), default=False, db_index=True,
        help_text=_("Its latest answer changes something (name, site, email, phones, Facebook page, logo) "
                    "nobody reviewed yet."),
    )
    admin_notes = models.TextField(_("Admin notes"), blank=True, default='')
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    class Meta:
        managed = True
        db_table = 'agreements'
        ordering = ('kind', 'title')
        verbose_name = _("agreement")
        verbose_name_plural = _("agreements")

    def __str__(self):
        return self.title or str(self.owner or self.code)


class AgreementAnswer(models.Model):
    """One answer from the agreement's page, never edited: the evidence."""

    agreement = models.ForeignKey(
        Agreement, verbose_name=_("Agreement"), on_delete=models.CASCADE, related_name='answers',
    )
    decision = models.CharField(_("Decision"), max_length=16, choices=Decision.choices)

    name = models.CharField(_("Name"), max_length=200, blank=True, default='')
    website = models.CharField(_("Website"), max_length=300, blank=True, default='')
    public_email = models.CharField(_("Public email"), max_length=254, blank=True, default='')
    phone = models.CharField(_("Public phone"), max_length=40, blank=True, default='')
    whatsapp = models.CharField(_("WhatsApp"), max_length=40, blank=True, default='')
    facebook = models.CharField(_("Facebook page"), max_length=300, blank=True, default='')
    stream_url = models.CharField(
        _("Stream URL"), max_length=500, blank=True, default='', help_text=_("Radio stations: the live stream."),
    )
    catalogue = models.TextField(
        _("Songs"), blank=True, default='', help_text=_("Music producers: where we find the songs."),
    )

    owner_type = models.CharField(
        _("Owner type"), max_length=16, choices=SIGNED_OWNER_TYPES, blank=True, default='',
    )
    legal_name = models.CharField(_("Legal name"), max_length=200, blank=True, default='')
    tax_id = models.CharField(_("Tax ID (CUI/CIF)"), max_length=40, blank=True, default='')
    registration_number = models.CharField(_("Registration number"), max_length=80, blank=True, default='')
    address = models.CharField(_("Address"), max_length=300, blank=True, default='')
    country = models.CharField(_("Country"), max_length=100, blank=True, default='')
    rights_info = models.TextField(
        _("Rights and licences"), blank=True, default='',
        help_text=_("Licences or memberships of collective management organisations (UCMR-ADA, CREDIDAM, UPFR…)."),
    )

    representative_name = models.CharField(_("Representative"), max_length=100, blank=True, default='')
    representative_role = models.CharField(_("Representative role"), max_length=100, blank=True, default='')
    representative_email = models.CharField(_("Representative email"), max_length=254, blank=True, default='')
    representative_phone = models.CharField(_("Representative phone"), max_length=40, blank=True, default='')

    artwork = models.ImageField(
        _("New logo"), storage=get_private_storage, upload_to='agreements/artwork/', blank=True, default='',
        help_text=_("The logo they sent: square PNG, at most 1024 px. Kept until an admin uses it."),
    )

    owner_contacts = models.JSONField(
        _("Owner's public contacts"), null=True, blank=True,
        help_text=_("Station owners: {public_email, phone, whatsapp} for the listeners of all its stations; "
                    "empty when the page didn't ask (before owners)."),
    )
    new_stations = models.JSONField(
        _("Stations to add"), default=list, blank=True,
        help_text=_("Station owners: the stations it asked us to add, as the contact page's new-station form "
                    "(each also became a contact message)."),
    )

    notes = models.TextField(_("Notes"), blank=True, default='')
    decline_reason = models.TextField(_("Reason for declining"), blank=True, default='')

    consents = models.JSONField(
        _("Consents"), default=list, blank=True,
        help_text=_("Each confirmation ticked, with the exact text shown: [{key, text}]."),
    )
    terms_version = models.CharField(_("Terms version"), max_length=32, blank=True, default='')

    ip = models.GenericIPAddressField(_("IP"), null=True, blank=True)
    country_code = models.CharField(_("Country (from IP)"), max_length=2, blank=True, default='')
    session_id = models.CharField(
        _("Browser session"), max_length=64, blank=True, default='',
        help_text=_("A random id the page made when it was opened, the same for every answer sent from that tab."),
    )
    user_agent = models.CharField(_("User agent"), max_length=300, blank=True, default='')
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True, db_index=True)

    # The review: not part of the evidence, filled in when an admin applies or dismisses the changes.
    reviewed_at = models.DateTimeField(_("Reviewed"), null=True, blank=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Reviewed by"), on_delete=models.SET_NULL,
        null=True, blank=True, related_name='+',
    )
    applied_fields = models.JSONField(
        _("Applied to the station"), default=list, blank=True,
        help_text=_("The changes the admin applied: <station id>:<field> for a station (name, website, "
                    "public_email, phone, whatsapp, facebook, artwork), owner:<field> for the owner's contacts."),
    )

    class Meta:
        managed = True
        db_table = 'agreement_answers'
        ordering = ('-created_at',)
        verbose_name = _("agreement answer")
        verbose_name_plural = _("agreement answers")

    def __str__(self):
        return f"{self.name or self.agreement} · {self.get_decision_display()} · {self.created_at:%Y-%m-%d}"


class AgreementAnswerStation(models.Model):
    """One station's public details in an owner's answer, never edited: part of the evidence."""

    answer = models.ForeignKey(
        AgreementAnswer, verbose_name=_("Answer"), on_delete=models.CASCADE, related_name='stations',
    )
    station = models.ForeignKey(
        Stations, verbose_name=_("Station"), on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
    )
    name = models.CharField(_("Name"), max_length=200, blank=True, default='')
    website = models.CharField(_("Website"), max_length=300, blank=True, default='')
    facebook = models.CharField(_("Facebook page"), max_length=300, blank=True, default='')
    stream_url = models.CharField(_("Stream URL"), max_length=500, blank=True, default='')
    public_email = models.CharField(
        _("Public email"), max_length=254, blank=True, default='', help_text=_("Its own; empty: the owner's."),
    )
    phone = models.CharField(
        _("Public phone"), max_length=40, blank=True, default='', help_text=_("Its own; empty: the owner's."),
    )
    whatsapp = models.CharField(
        _("WhatsApp"), max_length=40, blank=True, default='', help_text=_("Its own; empty: the owner's."),
    )
    # Asked by the partner portal only (the website's page never did): empty changes nothing.
    description = models.TextField(_("Description"), blank=True, default='')
    description_action_title = models.CharField(_("Description button text"), max_length=100, blank=True,
                                                default='')
    description_link = models.CharField(_("Description button link"), max_length=200, blank=True, default='')
    rss_feed = models.CharField(_("RSS feed"), max_length=200, blank=True, default='')
    remove = models.BooleanField(
        _("Remove"), default=False,
        help_text=_("The owner asks us to take this station out of Radio Creștin (applied from Review changes)."),
    )
    artwork = models.ImageField(
        _("New logo"), storage=get_private_storage, upload_to='agreements/artwork/', blank=True, default='',
        help_text=_("The logo they sent: square PNG, at most 1024 px. Kept until an admin uses it."),
    )

    class Meta:
        managed = True
        db_table = 'agreement_answer_stations'
        ordering = ('answer', 'id')
        verbose_name = _("agreement answer station")
        verbose_name_plural = _("agreement answer stations")

    def __str__(self):
        return self.name or str(self.station or self.pk)

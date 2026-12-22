"""The partners' terms: each published version, and every decision on one (the evidence, never edited)."""
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

# A new version counts as accepted this long after it is published, unless the partner rejects it.
TACIT_DAYS = 30
# The reminder goes out this long before the version applies.
REMINDER_DAYS = 7


class TermsKind(models.TextChoices):
    STATION = 'station', _('Radio station')
    PRODUCER = 'producer', _('Music producer')


class TermsVersionQuerySet(models.QuerySet):
    def published(self):
        return self.filter(published_at__isnull=False, published_at__lte=timezone.now())

    def notifying(self):
        """The published versions that partners who accepted an earlier one are told about, and decide on."""
        return self.published().filter(quiet=False)


class TermsVersion(models.Model):
    kind = models.CharField(_("Kind"), max_length=16, choices=TermsKind.choices, db_index=True)
    version = models.CharField(
        _("Version"), max_length=32, help_text=_("Its date, as on the website's terms page (2027-03-01)."),
    )
    title = models.CharField(_("Title"), max_length=200)
    url = models.URLField(
        _("Terms page"), max_length=300,
        help_text=_("The website's page with this version's full text (keep the old versions published)."),
    )
    summary = models.TextField(
        _("What changed"), blank=True, default='',
        help_text=_("In Romanian, for the partners: the email and the portal's banner show it."),
    )
    consents = models.JSONField(
        _("Confirmations"), default=list, blank=True,
        help_text=_("What a partner ticks to accept, word for word: [{key, ro, ro_many, en, en_many}]."),
    )
    published_at = models.DateTimeField(_("Published"), null=True, blank=True, db_index=True)
    effective_at = models.DateTimeField(
        _("Applies from"), null=True, blank=True,
        help_text=_("30 days after publishing: from then on it counts as accepted by whoever didn't reject it."),
    )
    notified_at = models.DateTimeField(_("Partners emailed"), null=True, blank=True)
    reminded_at = models.DateTimeField(_("Reminder sent"), null=True, blank=True)
    quiet = models.BooleanField(
        _("Published quietly"), default=False,
        help_text=_("Nobody was notified: new partners accept this version, and the others stay on the one they "
                    "accepted."),
    )
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("Updated at"), auto_now=True)

    objects = TermsVersionQuerySet.as_manager()

    class Meta:
        db_table = 'partner_terms_versions'
        ordering = ('kind', '-published_at', '-created_at')
        verbose_name = _("terms version")
        verbose_name_plural = _("terms versions")
        constraints = [models.UniqueConstraint(fields=('kind', 'version'), name='partner_terms_unique_version')]

    def __str__(self):
        return f'{self.get_kind_display()} {self.version}'

    @property
    def is_published(self) -> bool:
        return self.published_at is not None

    @property
    def in_force(self) -> bool:
        return self.effective_at is not None and self.effective_at <= timezone.now()

    @property
    def reminder_due_at(self):
        return self.effective_at - timedelta(days=REMINDER_DAYS) if self.effective_at else None

    def consent_texts(self, many: bool = False) -> list[dict]:
        """What a partner ticks: [{key, text}], the plural wording for an owner of several stations."""
        return [{'key': item['key'], 'text': (many and item.get('ro_many')) or item['ro']}
                for item in self.consents or []]


class TermsDecisionKind(models.TextChoices):
    ACCEPT = 'accept', _('Accepted')
    # Partners leave by deleting their account (My account, services/leaving.py). Until 2026-12-11 they left by
    # rejecting the terms: those decisions stay as they were, readable.
    REJECT = 'reject', _('Rejected')
    ACCOUNT_DELETED = 'account_deleted', _('Account deleted')


LEAVING = (TermsDecisionKind.REJECT, TermsDecisionKind.ACCOUNT_DELETED)


class TermsDecisionMethod(models.TextChoices):
    EXPLICIT = 'explicit', _('Explicitly')
    TACIT = 'tacit', _('Tacitly (30 days, account kept)')


class TermsDecision(models.Model):
    """One partner's decision on one version of the terms: kept unchanged, also after its login is deleted."""

    agreement = models.ForeignKey(
        'radio_crestin.Agreement', verbose_name=_("Agreement"), on_delete=models.PROTECT,
        related_name='terms_decisions',
    )
    terms_version = models.ForeignKey(
        TermsVersion, verbose_name=_("Terms version"), on_delete=models.PROTECT, related_name='decisions',
    )
    decision = models.CharField(_("Decision"), max_length=16, choices=TermsDecisionKind.choices)
    method = models.CharField(_("How"), max_length=16, choices=TermsDecisionMethod.choices)
    email = models.CharField(
        _("Account email"), max_length=254, blank=True, default='',
        help_text=_("The partner's address when it decided (kept if its login is deleted)."),
    )
    consents = models.JSONField(
        _("Confirmations"), default=list, blank=True,
        help_text=_("The confirmations shown and ticked, word for word: [{key, text}]."),
    )
    ip = models.GenericIPAddressField(_("IP"), null=True, blank=True)
    user_agent = models.CharField(_("User agent"), max_length=300, blank=True, default='')
    session_id = models.CharField(
        _("Browser session"), max_length=64, blank=True, default='',
        help_text=_("A random id given to the signed-in browser session."),
    )
    created_at = models.DateTimeField(_("Decided at"), auto_now_add=True, db_index=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Account"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )

    class Meta:
        db_table = 'partner_terms_decisions'
        ordering = ('-created_at',)
        verbose_name = _("terms decision")
        verbose_name_plural = _("terms decisions")

    def __str__(self):
        return f'{self.agreement} · {self.terms_version.version} · {self.get_decision_display()}'

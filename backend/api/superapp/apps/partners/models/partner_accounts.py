"""A partner's login: one account per agreement (a station owner's, or a music producer's)."""
from django.conf import settings
from django.db import models
from django.utils.translation import gettext_lazy as _


class PartnerAccount(models.Model):
    """Links a partner's User (access.py) to the agreement it may see and change. Deleting the User (the partner deleting its account)
    deletes this link only: the agreement, its answers and its terms decisions stay as evidence."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, verbose_name=_("User"), on_delete=models.CASCADE, related_name='partner_account',
    )
    agreement = models.OneToOneField(
        'radio_crestin.Agreement', verbose_name=_("Agreement"), on_delete=models.CASCADE,
        related_name='partner_account',
    )
    onboarded_at = models.DateTimeField(
        _("Onboarding finished"), null=True, blank=True,
        help_text=_("When the partner finished the first steps: password, owner, representative, terms."),
    )
    # The first steps' answers until the terms are accepted ({"owner": {...}, "representative": {...}}): then they
    # become the accepting answer (services/onboarding.py) and this is emptied.
    draft = models.JSONField(_("First steps in progress"), default=dict, blank=True)
    review_emails = models.BooleanField(
        _("Emails about new reviews"), default=True,
        help_text=_("An email for each new review with a message on its stations (at most 20 a day). The partner "
                    "turns it off in \"My account\"."),
    )
    announcements_explained_at = models.DateTimeField(
        _("Saw where announcements appear"), null=True, blank=True,
        help_text=_("When the partner first saw the explainer of where announcements appear: it opens by itself only "
                    "until then."),
    )
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)

    class Meta:
        db_table = 'partner_accounts'
        verbose_name = _("partner account")
        verbose_name_plural = _("partner accounts")

    def __str__(self):
        return self.user.email or str(self.agreement)

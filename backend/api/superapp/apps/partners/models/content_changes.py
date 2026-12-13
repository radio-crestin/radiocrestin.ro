"""A station owner's article or announcement waiting for staff's approval: what it asks for, kept as values
(`data`), and what staff decided. Nothing reaches listeners before the approval (services/content_changes.py)."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils.translation import gettext_lazy as _


class ContentKind(models.TextChoices):
    POST = 'post', _('Article')
    ANNOUNCEMENT = 'announcement', _('Announcement')


class ContentAction(models.TextChoices):
    CREATE = 'create', _('New')
    CHANGE = 'change', _('Changes')


class ContentChangeStatus(models.TextChoices):
    PENDING = 'pending', _('Waiting for approval')
    APPROVED = 'approved', _('Approved')
    REJECTED = 'rejected', _('Not approved')
    REPLACED = 'replaced', _('Replaced by a newer version')


class ContentChange(models.Model):
    """One version of an article or an announcement that its owner sent: a new one (`create`: the row exists, hidden
    until approved) or changes to one listeners see (`change`: the row stays as it is until approved). A newer
    version replaces the one still waiting. Approving copies `data` into the row; `before` keeps what it replaced."""

    owner = models.ForeignKey(
        'radio_crestin.StationOwner', verbose_name=_("Station owner"), on_delete=models.CASCADE, related_name='+',
    )
    kind = models.CharField(_("Content"), max_length=16, choices=ContentKind.choices)
    action = models.CharField(_("Request"), max_length=8, choices=ContentAction.choices)
    post = models.ForeignKey(
        'radio_crestin.Posts', verbose_name=_("Article"), on_delete=models.CASCADE, null=True, blank=True,
        related_name='content_changes',
    )
    announcement = models.ForeignKey(
        'radio_crestin.Announcement', verbose_name=_("Announcement"), on_delete=models.CASCADE, null=True,
        blank=True, related_name='content_changes',
    )
    data = models.JSONField(_("Proposed version"), default=dict, blank=True)
    before = models.JSONField(_("Version it replaces"), default=dict, blank=True)
    status = models.CharField(
        _("Status"), max_length=16, choices=ContentChangeStatus.choices, default=ContentChangeStatus.PENDING,
        db_index=True,
    )
    reason = models.TextField(
        _("Reason"), blank=True, default='',
        help_text=_("Why it wasn't approved: the owner reads it in the admin and in the email."),
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Sent by"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )
    created_at = models.DateTimeField(_("Sent at"), auto_now_add=True, db_index=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name=_("Decided by"), on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+',
    )
    decided_at = models.DateTimeField(_("Decided at"), null=True, blank=True)
    team_emailed_at = models.DateTimeField(_("Team emailed at"), null=True, blank=True)

    class Meta:
        db_table = 'partner_content_changes'
        verbose_name = _("content to approve")
        verbose_name_plural = _("content to approve")
        ordering = ('-created_at', '-pk')
        constraints = [
            models.CheckConstraint(
                condition=Q(kind='post', post__isnull=False, announcement__isnull=True)
                | Q(kind='announcement', announcement__isnull=False, post__isnull=True),
                name='partner_content_change_one_target',
            ),
            models.UniqueConstraint(fields=['post'], condition=Q(status='pending'),
                                    name='partner_content_change_one_pending_post'),
            models.UniqueConstraint(fields=['announcement'], condition=Q(status='pending'),
                                    name='partner_content_change_one_pending_announcement'),
        ]

    def __str__(self):
        return str(self.data.get('title') or self.target or self.pk)

    @property
    def target(self):
        return self.post if self.kind == ContentKind.POST else self.announcement

    @property
    def is_pending(self) -> bool:
        return self.status == ContentChangeStatus.PENDING

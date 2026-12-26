"""The partners' terms in the admin: each version (written as a draft, then published: the partners who accepted an
earlier one are emailed, and it applies 30 days later; or published quietly, for new partners only) and every decision
on one (read-only: the evidence)."""
import json

from django import forms
from django.forms.fields import InvalidJSONInput
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html_join
from django.utils.translation import gettext, gettext_lazy as _, ngettext
from unfold.decorators import display

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.components.inputs import RadioCards
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import record_views
from superapp.apps.admin_portal.ui.pages import DetailRow
from superapp.apps.admin_portal.ui.record import time_html
from superapp.apps.admin_portal.ui.record_actions import ObjectAction

from ..models import LEAVING, TACIT_DAYS, TermsDecision, TermsDecisionKind, TermsVersion
from ..services import terms
from ..tasks.terms import queue_published

TERMS_SECTION = (_("Terms"), ("partners.termsversion", "partners.termsdecision"))
VERSION_LABELS = {'draft': '', 'published': 'info', 'in_force': 'success'}
DECISION_LABELS = {TermsDecisionKind.ACCEPT: 'success', TermsDecisionKind.REJECT: 'danger',
                   TermsDecisionKind.ACCOUNT_DELETED: 'danger'}
CONSENT_KEYS = {'key', 'ro', 'ro_many', 'en', 'en_many'}


def version_state(version: TermsVersion) -> tuple[str, str]:
    if not version.is_published:
        return 'draft', gettext('Draft')
    if version.in_force:
        return 'in_force', gettext('In force')
    return 'published', gettext('Published, applies %(day)s') % {'day': f'{version.effective_at:%-d %b}'}


class ReadableJSONField(forms.JSONField):
    """JSON shown indented, with the diacritics as typed."""

    def prepare_value(self, value):
        if isinstance(value, InvalidJSONInput):
            return value
        return json.dumps(value, ensure_ascii=False, indent=2)


class TermsVersionForm(forms.ModelForm):
    consents = ReadableJSONField(
        label=_('Confirmations'), widget=forms.Textarea(attrs={'rows': 14, 'class': 'el-mono'}),
        help_text=_('What a partner ticks to accept, word for word, as a list: [{"key": …, "ro": …, "ro_many": …, '
                    '"en": …, "en_many": …}]. "ro_many": the wording for an owner of several stations; "en": the '
                    'translation the App Store evidence prints.'))

    class Meta:
        model = TermsVersion
        fields = ['kind', 'version', 'title', 'url', 'summary', 'consents']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if 'summary' in self.fields:
            self.fields['summary'].required = True

    def clean_summary(self):
        summary = self.cleaned_data['summary'].strip()
        if not summary:
            raise forms.ValidationError(_('Say what changed, in Romanian: the email and the portal\'s banner show it.'))
        return summary

    def clean_consents(self):
        consents = self.cleaned_data['consents']
        if not isinstance(consents, list) or not consents:
            raise forms.ValidationError(_('Write at least one confirmation: [{"key": …, "ro": …, "en": …}].'))
        for consent in consents:
            if not isinstance(consent, dict) or not consent.get('key') or not consent.get('ro') \
                    or not consent.get('en') or set(consent) - CONSENT_KEYS:
                raise forms.ValidationError(_('Each confirmation needs "key", "ro" and "en" (and optionally '
                                              '"ro_many", "en_many" for owners of several stations).'))
        return consents


class PublishForm(forms.Form):
    """Who is told: the partners who accepted an earlier version (`recipients` says who), or nobody."""

    EMAIL, QUIET = 'email', 'quiet'
    notify = forms.ChoiceField(
        label=_('Who to notify'), initial=EMAIL,
        choices=[(EMAIL, _('Email partners')), (QUIET, _("Don't notify anyone"))])

    def __init__(self, *args, recipients: str, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['notify'].widget = RadioCards(choices=self.fields['notify'].choices, descriptions={
            self.EMAIL: recipients,
            self.QUIET: _('For wording-only changes. New partners accept this version. Existing partners stay on the '
                          'version they accepted: no email, no banner and no acceptance after 30 days.')})

    @property
    def quiet(self) -> bool:
        return self.cleaned_data['notify'] == self.QUIET


@admin.register(TermsVersion, site=superapp_admin_site)
class TermsVersionAdmin(SuperAppModelAdmin):
    form = TermsVersionForm
    ui_section = TERMS_SECTION
    ui_summary = _("Publish a new version to notify partners who accepted an earlier one by email. After 30 days, "
                   "partners who keep their accounts are deemed to have accepted the new terms.")
    ui_add_label = _("Add terms version")
    ui_create_description = _("New terms for stations or producers")
    ui_empty_text = _("Versions appear here once written; the first ones came with the partner portal.")
    ui_views = (
        (_("Stations"), {"kind__exact": "station"}, {"key": "station"}),
        (_("Producers"), {"kind__exact": "producer"}, {"key": "producer"}),
        (_("Drafts"), {"published_at__isnull": "True"}, {"key": "drafts"}),
    )
    list_display = ['title', 'kind', 'status_badge', 'version', 'published_at', 'effective_at']
    list_filter = ['kind']
    search_fields = ['title', 'version', 'summary']
    ordering = ['kind', '-published_at']
    readonly_fields = ['published_at', 'effective_at', 'notified_at', 'reminded_at', 'quiet', 'consents_display']
    fieldsets = [
        (None, {'fields': ['kind', 'version', 'title', 'url', 'summary']}),
        (_('Confirmations'), {'fields': ['consents', 'consents_display']}),
        (_('Dates'), {'fields': ['published_at', 'effective_at', 'notified_at', 'reminded_at', 'quiet'],
                      'classes': ('ui-aside',)}),
    ]
    ui_related = (
        ('decisions', {'columns': ('agreement', 'decision_badge', 'method', 'created_at'), 'title': _('Decisions'),
                       'add': False}),
    )

    def get_readonly_fields(self, request, obj=None):
        found = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.is_published:
            # Published words are evidence: they never change.
            found += ['kind', 'version', 'title', 'url', 'summary', 'consents']
        return found

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        shown = 'consents_display' if obj is not None and obj.is_published else 'consents'
        return [(name, {**options, 'fields': [f for f in options['fields']
                                              if f not in ('consents', 'consents_display') or f == shown]})
                for name, options in fieldsets]

    def get_changeform_initial_data(self, request):
        """A new version starts from the newest one of its kind: its title, page and confirmations."""
        initial = super().get_changeform_initial_data(request)
        kind = initial.get('kind') or 'station'
        latest = terms.current(kind)
        if latest is not None:
            initial.setdefault('kind', kind)
            initial.setdefault('title', latest.title)
            initial.setdefault('url', latest.url)
            initial.setdefault('consents', latest.consents)
        initial.setdefault('version', f'{timezone.localdate():%Y-%m-%d}')
        return initial

    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.is_published:
            return False
        return super().has_delete_permission(request, obj)

    @display(description=_('Status'), label=VERSION_LABELS)
    def status_badge(self, obj):
        return version_state(obj)

    @admin.display(description=_('Confirmations'))
    def consents_display(self, obj):
        return format_html_join('', '<p class="mb-2"><strong>{}</strong> {}<br><span class="text-text-3">{}</span></p>',
                                ((item.get('key'), item.get('ro'), item.get('en')) for item in obj.consents or []))

    # The record page --------------------------------------------------------------------------------------

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Kind'), obj.get_kind_display()), DetailRow(_('Version'), obj.version, mono=True)]

    def get_ui_insights(self, request, obj):
        if not obj.is_published:
            return [DetailRow(_("Email recipients"), terms.eligible(obj, at=timezone.now()).count())]
        decided = obj.decisions.values_list('decision', flat=True)
        return [
            DetailRow(_('Accepted'), sum(1 for d in decided if d == TermsDecisionKind.ACCEPT)),
            DetailRow(_('Left'), sum(1 for d in decided if d in LEAVING)),
            DetailRow(_('Email recipients'), _('None: published quietly')) if obj.quiet
            else DetailRow(_('Not decided yet'), terms.eligible(obj).count()),
        ]

    def get_object_actions(self, request, obj):
        actions = []
        if self.has_change_permission(request, obj):
            if not obj.is_published and not obj.summary.strip():
                actions.append(ObjectAction(_('Publish terms'), '', icon='send', disabled_reason=_(
                    'Say what changed first: the email and the portal\'s banner show it.')))
            elif not obj.is_published:
                actions.append(ObjectAction(_('Publish terms'), self._url('publish', obj), kind='primary',
                                            container='dialog', icon='send'))
            else:
                actions.append(ObjectAction(_('Publish terms'), '', icon='send',
                                            disabled_reason=_('Published on %(day)s.') % {
                                                'day': f'{obj.published_at:%-d %b %Y}'}))
        return actions + super().get_object_actions(request, obj)

    def get_urls(self):
        return [path('<path:object_id>/publish/', self.admin_site.admin_view(self.publish_view),
                     name='partners_termsversion_publish')] + super().get_urls()

    def _url(self, name, obj):
        return reverse(f'admin:partners_termsversion_{name}', args=(obj.pk,))

    def publish_view(self, request, object_id):
        """"Publish terms": the dialog names who will be emailed; publishing emails them (30 a minute), or nobody
        when it is quiet."""
        version = record_views.record_or_404(self, request, object_id)
        if not self.has_change_permission(request, version) or version.is_published or not version.summary.strip():
            raise PermissionDenied
        concerned = list(terms.eligible(version, at=timezone.now()))
        form = PublishForm(request.POST if request.method == 'POST' else None, recipients=self._recipients(concerned))
        if request.method == 'POST' and form.is_valid():
            try:
                ids = terms.publish(version, quiet=form.quiet)
            except terms.AlreadyPublished:
                form.add_error(None, _("Another user has already published this version."))
            else:
                queue_published(version, ids)
                return record_views.saved_response(self, request, version, toast=str(
                    _('Terms published, nobody notified') if form.quiet else _('Terms published')))
        return record_views.dialog_response(request, {
            **self.admin_site.each_context(request),
            'title': _('Publish %(name)s?') % {'name': version.title},
            'notice': _('You can’t edit the text after publication.'),
            'form': form, 'url': self._url('publish', version),
            'cancel': reverse('admin:partners_termsversion_change', args=(version.pk,)),
            'submit': _('Publish terms'), 'opts': self.opts, 'original': version,
        })

    @staticmethod
    def _recipients(concerned) -> str:
        """What "Email partners" does: who is emailed, and what follows."""
        names = ', '.join(str(agreement) for agreement in concerned[:20])
        more = len(concerned) - 20
        found = ngettext(
            'Emails %(count)d partner who accepted an earlier version: %(names)s.',
            'Emails %(count)d partners who accepted an earlier version: %(names)s.', len(concerned),
        ) % {'count': len(concerned), 'names': names + (gettext(' and %(more)d more') % {'more': more} if more > 0
                                                         else '')} if concerned else \
            gettext("No emails will be sent because no partners have accepted a previous version.")
        return found + ' ' + gettext("The new terms take effect in %(days)d days. We’ll send a reminder 7 days "
                                     "before then. Partners who keep their accounts until that date are deemed to "
                                     "have accepted the terms.") % {'days': TACIT_DAYS}


@admin.register(TermsDecision, site=superapp_admin_site)
class TermsDecisionAdmin(SuperAppModelAdmin):
    """Every decision on the terms, read-only: the evidence is never edited or deleted."""

    ui_section = TERMS_SECTION
    ui_summary = _("See who accepted each version of the terms or deleted their account, when and from where.")
    ui_empty_text = _("Decisions appear here as partners accept the terms or delete their account.")
    ui_views = (
        (_("Accepted"), {"decision__exact": "accept"}, {"key": "accepted"}),
        (_("Account deleted"), {"decision__exact": "account_deleted"}, {"key": "deleted"}),
        (_("Rejected"), {"decision__exact": "reject"}, {"key": "rejected"}),
        (_("Tacit"), {"method__exact": "tacit"}, {"key": "tacit"}),
    )
    list_display = ['agreement', 'decision_badge', 'terms_version', 'method', 'email', 'created_at']
    list_filter = ['decision', 'method', 'terms_version']
    list_select_related = ['agreement', 'terms_version']
    search_fields = ['agreement__title', 'email', 'ip']
    ordering = ['-created_at']
    ui_edit_action = False
    fieldsets = [
        (None, {'fields': ['agreement', 'terms_version', 'decision', 'method', 'consents_display']}),
        (_('Who and where'), {'fields': ['email', 'decided_by', 'ip', 'user_agent', 'session_id', 'created_at'],
                              'classes': ('ui-aside',)}),
    ]

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in self.model._meta.fields] + ['consents_display']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    @display(description=_('Decision'), ordering='decision', label=DECISION_LABELS)
    def decision_badge(self, obj):
        return obj.decision, obj.get_decision_display()

    @admin.display(description=_('Confirmations ticked'))
    def consents_display(self, obj):
        if not obj.consents:
            return gettext('None (tacit, a deleted account, or a rejection).')
        return format_html_join('', '<p class="mb-2">{}</p>', ((item.get('text'),) for item in obj.consents))

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Decided'), time_html(obj.created_at)), DetailRow(_('Email'), obj.email, copy=True)]


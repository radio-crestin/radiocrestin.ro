import csv
from dataclasses import replace
from datetime import timedelta

import unfold.decorators
from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.template.loader import render_to_string
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html_join
from django.utils.translation import gettext_lazy as _
from unfold.admin import TabularInline
from unfold.decorators import display
from unfold.widgets import UnfoldAdminTextareaWidget

from superapp.apps.admin_portal.utils.post_actions import shows_own_page
from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui import crumbs
from superapp.apps.admin_portal.ui.pages import DetailCard, DetailRow, QuickFilter
from superapp.apps.admin_portal.ui.record import time_html
from ..models import Form, FormKind, FormQuestion, FormSubmission, QuestionType
from ..models.forms import CHOICE_TYPES
from ..services import forms as form_service
from .app_users import PlatformFilter

TEXT_ANSWERS_PER_PAGE = 50


class OptionsField(forms.CharField):
    """Choice options typed one per line."""

    def prepare_value(self, value):
        return '\n'.join(value) if isinstance(value, (list, tuple)) else value

    def to_python(self, value):
        lines = [line.strip() for line in (super().to_python(value) or '').splitlines()]
        return list(dict.fromkeys(line for line in lines if line))


class FormQuestionAdminForm(forms.ModelForm):
    options = OptionsField(
        label=_('Options'), required=False, widget=UnfoldAdminTextareaWidget(attrs={'rows': 4}),
        help_text=_('Choice questions: one option per line.'),
    )

    class Meta:
        model = FormQuestion
        fields = ['order', 'type', 'text', 'hint', 'required', 'options']

    def clean(self):
        data = super().clean()
        options = data.get('options') or []
        if data.get('type') in CHOICE_TYPES and len(options) < 2:
            self.add_error('options', _('Write at least two options, one per line.'))
        if data.get('type') not in CHOICE_TYPES:
            data['options'] = []
        return data


class FormQuestionFormSet(TabularInline.formset):
    """A poll is one single-choice question; "one question" is exactly one question."""

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        kept = [form.cleaned_data for form in self.forms
                if form.cleaned_data and not form.cleaned_data.get('DELETE')]
        kind = self.instance.kind
        if not kept:
            raise forms.ValidationError(_('Add at least one question.'))
        if kind in (FormKind.POLL, FormKind.QUESTION) and len(kept) != 1:
            raise forms.ValidationError(_('This kind of form has exactly one question.'))
        if kind == FormKind.POLL and kept[0].get('type') != QuestionType.SINGLE_CHOICE:
            raise forms.ValidationError(_('A poll question must be single choice.'))


class FormQuestionInline(TabularInline):
    model = FormQuestion
    form = FormQuestionAdminForm
    formset = FormQuestionFormSet
    extra = 0
    ordering_field = 'order'
    hide_ordering_field = True
    fields = ['order', 'type', 'text', 'hint', 'required', 'options']
    verbose_name_plural = _('Questions')


FORMS = (_('Forms'), ('radio_crestin.form', 'radio_crestin.formsubmission'))
STATE_LABELS = {'open': 'success', 'closed': '', 'off': ''}
STATE_TEXT = {'open': _('Open'), 'closed': _('Closed'), 'off': _('Inactive')}


def state_of(form):
    """Open (taking answers), closed (past its closing time) or inactive (switched off)."""
    if not form.is_active:
        return 'off'
    return 'open' if form.is_open() else 'closed'


def open_q():
    return Q(is_active=True) & (Q(closes_at__isnull=True) | Q(closes_at__gt=timezone.now()))


def closed_q():
    return Q(is_active=False) | Q(closes_at__lte=timezone.now())


@admin.register(Form, site=superapp_admin_site)
class FormAdmin(SuperAppModelAdmin):
    """Questions, polls and questionnaires the apps and the website open from an announcement. The list shows whether
    each takes answers and how many it has; a form's page shows its questions, its results (loaded after the page)
    and its latest answers; editing stays on Unfold's form (its questions drag into order)."""

    list_display = ['title', 'state_badge', 'kind', 'submission_count', 'closes_at', 'created_at', 'slug']
    default_hidden_columns = ('slug',)
    list_filter = ['kind', 'is_active', 'category', 'closes_at', 'created_at']
    search_fields = ['title', 'slug']
    prepopulated_fields = {'slug': ('title',)}
    autocomplete_fields = ['category']
    inlines = [FormQuestionInline]
    readonly_fields = ['created_at', 'updated_at']
    fieldsets = (
        (None, {'fields': ('title', 'slug', 'kind', 'category', 'intro_markdown')}),
        (_('Answers'), {'fields': (
            ('is_active', 'closes_at'), 'allow_multiple_submissions', 'show_results', 'thank_you_markdown',
        )}),
        (_('Timestamps'), {'fields': ('created_at', 'updated_at'), 'classes': ('collapse', 'ui-form-only')}),
    )
    actions_detail = ['view_results', 'export_csv', 'preview_light', 'preview_dark']
    # The record page is the theme's; editing stays on Unfold's form (_ui_form_request below).
    ui_detail = True
    ui_section = FORMS
    ui_status_column = 'state_badge'
    ui_quick_filters = (
        QuickFilter('open', _('Open'), q=open_q),
        QuickFilter('closed', _('Closed'), q=closed_q),
        QuickFilter('polls', _('Polls'), q=Q(kind=FormKind.POLL), more=True),
    )
    ui_empty_text = _('A form asks one question, a poll or a questionnaire from an announcement.')
    ui_create_description = _('A question, poll or questionnaire for the apps')
    ui_related = (
        ('submissions', {'columns': ('device_id', 'platform', 'country', 'created_at'), 'title': _('Latest answers'),
                         'add': False}),
    )

    def _ui_form_request(self, request, add):
        # Unfold's form edits a form, never the theme's: only it drags the questions into order (ordering_field).
        return False

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(submission_total=Count('submissions'))

    @display(description=_('Status'), ordering='is_active', label=STATE_LABELS)
    def state_badge(self, obj):
        state = state_of(obj)
        return state, STATE_TEXT[state]

    @display(description=_('Answers'), ordering='submission_total')
    def submission_count(self, obj):
        return obj.submission_total

    # ------------------------------------------------------------ record page

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Slug'), obj.slug, mono=True, copy=True), DetailRow(_('Kind'), obj.get_kind_display())]

    def get_ui_key_facts(self, request, obj):
        last = obj.submissions.order_by('-created_at').values_list('created_at', flat=True).first()
        return [
            DetailRow(_('Answers'), getattr(obj, 'submission_total', None) or obj.submissions.count()),
            DetailRow(_('Last answer'), time_html(last) if last else None),
            DetailRow(_('Closes'), time_html(obj.closes_at) if obj.closes_at else _('Never')),
            DetailRow(_('Questions'), obj.questions.count()),
        ]

    def get_ui_cards(self, request, obj):
        html = render_to_string('admin/radio_crestin/form/results_loading.html', {
            'url': reverse('admin:radio_crestin_form_results_module', args=(obj.pk,))}, request=request)
        return [DetailCard(html, before=_('Answers'))]

    def get_object_actions(self, request, obj):
        """Results first; previews and the CSV in "More actions"; then Edit, history, Delete."""
        found = super().get_object_actions(request, obj)
        groups = {
            reverse('admin:radio_crestin_form_preview_light', args=(obj.pk,)): _('Preview'),
            reverse('admin:radio_crestin_form_preview_dark', args=(obj.pk,)): _('Preview'),
            reverse('admin:radio_crestin_form_export_csv', args=(obj.pk,)): _('Answers'),
        }
        return [replace(action, group=groups[action.url]) if action.url in groups else action for action in found]

    def get_urls(self):
        view = self.admin_site.admin_view
        return [
            path('<path:object_id>/results-module/', view(self.results_module_view),
                 name='radio_crestin_form_results_module'),
        ] + super().get_urls()

    def results_module_view(self, request, object_id):
        """The record page's Results module, after the page (it reads every answer)."""
        form = get_object_or_404(Form, pk=object_id)
        if not self.has_view_permission(request, form):
            raise PermissionDenied
        return TemplateResponse(request, 'admin/radio_crestin/form/results_module.html', {
            'stats': form_service.question_stats(form),
            'results_url': reverse('admin:radio_crestin_form_view_results', args=(form.pk,)),
        })

    def _page_url(self, request, form: Form, theme: str) -> str:
        page = reverse('api_v1_form_page', args=(form.slug,))
        return request.build_absolute_uri(f'{page}?theme={theme}#device_id=admin-preview&platform=web')

    @shows_own_page
    @unfold.decorators.action(description=_('Preview (light)'), attrs={'target': '_blank'})
    def preview_light(self, request, object_id):
        return redirect(self._page_url(request, get_object_or_404(Form, pk=object_id), 'light'))

    @shows_own_page
    @unfold.decorators.action(description=_('Preview (dark)'), attrs={'target': '_blank'})
    def preview_dark(self, request, object_id):
        return redirect(self._page_url(request, get_object_or_404(Form, pk=object_id), 'dark'))

    @shows_own_page
    @unfold.decorators.action(description=_('Results'))
    def view_results(self, request, object_id):
        form = get_object_or_404(Form, pk=object_id)
        page = Paginator(form_service.text_answers(form), TEXT_ANSWERS_PER_PAGE).get_page(request.GET.get('page'))
        return TemplateResponse(request, 'admin/radio_crestin/form/results.html', {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': _('Results: %(title)s') % {'title': form.title},
            'crumbs': crumbs.within(self, request, form),
            'form_obj': form,
            'total': form.submissions.count(),
            'stats': form_service.question_stats(form),
            'text_page': page,
            'change_url': reverse('admin:radio_crestin_form_change', args=(form.pk,)),
            'csv_url': reverse('admin:radio_crestin_form_export_csv', args=(form.pk,)),
        })

    @shows_own_page
    @unfold.decorators.action(description=_('Export answers (CSV)'))
    def export_csv(self, request, object_id):
        form = get_object_or_404(Form, pk=object_id)
        response = HttpResponse(content_type='text/csv; charset=utf-8')
        response['Content-Disposition'] = f'attachment; filename="form-{form.slug}.csv"'
        response.write('\ufeff')  # so spreadsheet apps read the diacritics as UTF-8
        writer = csv.writer(response)
        for row in form_service.csv_rows(form):
            writer.writerow(row)
        return response


class SubmissionPlatformFilter(PlatformFilter):
    parameter_name = 'platform'


def recent_q():
    return Q(created_at__gte=timezone.now() - timedelta(days=7))


@admin.register(FormSubmission, site=superapp_admin_site)
class FormSubmissionAdmin(SuperAppModelAdmin):
    """One device's answers to a form. Read-only: the apps and the website send them."""

    list_display = ['form_cell', 'device_id', 'platform', 'country', 'app_version', 'created_at']
    list_filter = ['form', SubmissionPlatformFilter, 'country', 'created_at']
    list_select_related = ['form']
    search_fields = ['device_id', 'form__slug', 'form__title']
    readonly_fields = ['form', 'device_id', 'platform', 'app_version', 'locale', 'country', 'answers_display',
                       'created_at']
    fieldsets = (
        (_('Answers'), {'fields': ('answers_display',)}),
        (_('Device'), {'fields': ('form', 'device_id', 'platform', 'app_version', 'locale', 'country')}),
        (_('Timestamps'), {'fields': ('created_at',), 'classes': ('ui-form-only',)}),
    )
    ui_section = FORMS
    ui_quick_filters = (QuickFilter('recent', _('Last 7 days'), q=recent_q),)
    ui_empty_text = _('Answers appear here when someone sends a form.')
    ui_edit_action = False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def get_ui_search_placeholder(self, request):
        return _('Search by device ID or form')

    @display(description=_('Form'), ordering='form__title')
    def form_cell(self, obj):
        return obj.form.title

    @display(description=_('Answers'))
    def answers_display(self, obj):
        """Each question with this device's answer, in the form's order (a question added later: "—")."""
        if not obj or not obj.pk:
            return ''
        rows = [(question.text, _answer_text(obj.answers.get(str(question.id))))
                for question in obj.form.questions.all()]
        return format_html_join('', '<p class="font-semibold">{}</p><p class="whitespace-pre-wrap mb-2">{}</p>', rows)
    answers_display.ui_wide = True

    def get_ui_detail_title(self, request, obj):
        return _('Answer to %(form)s') % {'form': obj.form.title}

    def get_ui_detail_facts(self, request, obj):
        return [DetailRow(_('Device ID'), obj.device_id or None, mono=True, copy=bool(obj.device_id))]


def _answer_text(value):
    if value in (None, '', []):
        return '—'
    if isinstance(value, bool):
        return _('Yes') if value else _('No')
    if isinstance(value, list):
        return ', '.join(str(item) for item in value)
    return str(value)

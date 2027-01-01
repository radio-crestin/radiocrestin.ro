"""The A/B test of an announcement's notification in the admin: the variants in the edit form, the "A/B test" module of
its page (what each variant shows, then its phones and opens side by side), and the facts the send dialog gives.

How a test works: services/announcement_push_test.py and backend/docs/push-ab-tests.md.
"""
from datetime import timedelta

from django import forms
from django.forms.models import BaseInlineFormSet
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import number_format
from django.utils.translation import gettext_lazy as _

from superapp.apps.admin_portal.admin import SuperAppStackedInline
from superapp.apps.admin_portal.ui.table import short_date

from ..models import AnnouncementPushVariant, PushSchedule, PushWinner
from ..models.announcement_push_tests import MAX_VARIANTS, ORIGINAL
from ..services import announcement_push, announcement_push_test

# Fewer phones per variant than this: a small difference is often chance, so the send dialog says so.
FEW_PHONES = 1000
# While a send runs the page asks how it goes every few seconds, for an hour at most; then for new opens every half
# minute, while most of them come.
REFRESH_FOR, SEND_EVERY = timedelta(hours=1), 5
OPENS_FOR, OPENS_EVERY = timedelta(days=7), 30


def sent_test(announcement):
    """The announcement's A/B test once it was sent, or None (the reverse one-to-one, loaded once)."""
    return getattr(announcement, 'push_test', None)


# ---------------------------------------------------------------- the edit form

def _look(content, image):
    return content.title, content.body, content.subtitle, content.color.lower(), image


class PushVariantFormSet(BaseInlineFormSet):
    """With the A/B test on, there is a variant to compare, and each looks different from A and from the others."""

    def full_clean(self):
        """What is wrong with the variants is said at the switch too: the form opens on its tab, which counts it."""
        super().full_clean()
        form = getattr(self.instance, 'edit_form', None)
        if form is None or not self.is_bound or not self._is_tested() or not self.total_error_count():
            return
        if 'push_ab_test' in form.fields:
            form.add_error('push_ab_test', list(self.non_form_errors()) or _('Correct the variants below.'))

    def _is_tested(self):
        return self.instance.push_ab_test and self.instance.push_enabled

    def clean(self):
        super().clean()
        announcement = self.instance
        kept = [form for form in self.forms if form not in self.deleted_forms]
        for index, form in enumerate(kept, start=1):  # the letters the page shows (push_variants.js)
            form.instance.letter = chr(ord(ORIGINAL) + index)
        if not self._is_tested():
            return
        for form in kept:
            if not form.instance.pk and not form.has_changed():
                form.add_error(None, _('Variant %(letter)s is empty: change at least one thing, or remove it.') % {
                    'letter': form.instance.letter})
        if any(self.errors):
            return
        original = announcement_push.content_of(announcement)
        seen = {_look(original, str(announcement.push_image or '')): ORIGINAL}
        for form in kept:
            variant, letter = form.instance, form.instance.letter
            image = '' if variant.no_image else str(variant.image or announcement.push_image or '')
            look = _look(announcement_push_test.variant_content(original, variant), image)
            if look in seen:
                form.add_error(None, _('Variant %(letter)s looks the same as variant %(other)s: change its text or '
                                       'how it looks.') % {'letter': letter, 'other': seen[look]})
            seen.setdefault(look, letter)
        if not kept:
            raise forms.ValidationError(_('Add at least one variant to compare with the notification, or turn the '
                                          'A/B test off.'))


class PushVariantInline(SuperAppStackedInline):
    model = AnnouncementPushVariant
    formset = PushVariantFormSet
    template = 'admin/radio_crestin/announcement/push_variants_inline.html'
    extra = 0
    max_num = MAX_VARIANTS - 1
    fields = ['title', 'body', 'image', 'no_image', 'subtitle', 'color']
    verbose_name = _('Variant')
    verbose_name_plural = _('Variants of the notification (variant A is the notification above)')

    class Media:
        js = ('radio_crestin/announcements/push_variants.js',)

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(letter=ORIGINAL)

    # What was sent stays as it was sent: the results are about it.
    def has_add_permission(self, request, obj=None):
        return super().has_add_permission(request, obj) and sent_test(obj) is None

    def has_change_permission(self, request, obj=None):
        return super().has_change_permission(request, obj) and sent_test(obj) is None

    def has_delete_permission(self, request, obj=None):
        return super().has_delete_permission(request, obj) and sent_test(obj) is None


# ---------------------------------------------------------------- what a variant shows

def _preview(letter, content, image_url):
    return {'letter': letter, 'content': content, 'image': image_url}


def previews(announcement):
    """Each variant's notification as the phones will show it, A first, before the test is sent."""
    def url(image):
        return image.url if image else ''

    original = url(announcement.push_image)
    images = {ORIGINAL: original, **{
        variant.letter: '' if variant.no_image else url(variant.image) or original
        for variant in announcement_push_test.other_variants(announcement)}}
    return [_preview(letter, content, images[letter])
            for letter, content in announcement_push_test.contents(announcement).items()]


def same_on(shown, platform):
    """The letters of the variants that look the same on this platform ('ios' or 'android'), as 'A, B', or ''."""
    def look(item):
        content = item['content']
        return ((content.title, content.body, content.subtitle) if platform == 'ios'
                else (content.title, content.body, content.color.lower(), item['image']))

    groups = {}
    for item in shown:
        groups.setdefault(look(item), []).append(item['letter'])
    return ', '.join(letter for letters in groups.values() if len(letters) > 1 for letter in letters)


def plan(announcement, reach):
    """The send dialog's facts: how many phones each variant gets, how many wait for the winner, and when it goes."""
    shown = previews(announcement)
    size = announcement_push_test.test_size(reach['total'], announcement.push_ab_percent, len(shown))
    starts = announcement.starts_at if announcement.push_schedule == PushSchedule.AT_START else timezone.now()
    due = announcement_push_test.winner_due_at(max(starts, timezone.now()), announcement.push_ab_hours)
    automatic = announcement.push_ab_winner == PushWinner.AUTO
    rest = reach['total'] - size
    return {
        'previews': shown,
        'per_variant': size // len(shown),
        'few_phones': size // len(shown) < FEW_PHONES,
        'rest': rest,
        'automatic': automatic,
        'due': short_date(due),
        'ends_before': bool(rest and automatic and announcement.ends_at and announcement.ends_at <= due),
        'too_few': reach['total'] < len(shown),
        'same_on_iphone': same_on(shown, 'ios') if reach['ios'] else '',
        'same_on_android': same_on(shown, 'android') if reach['android'] else '',
    }


# ---------------------------------------------------------------- the module of the record page

def _rate(rate):
    return '—' if rate is None else f'{number_format(round(rate * 100, 1), 1)}%'  # number_format alone cuts, never rounds


def sent_preview(variant):
    """What a sent variant showed."""
    return _preview(variant.letter, announcement_push.Content(**variant.content), variant.content['image'])


def _rows(announcement, test, can_pick):
    variants = list(announcement.push_variants.all())
    leader = announcement_push_test.best(variants)
    opened = any(variant.open_count for variant in variants)
    top = max((variant.open_rate or 0) for variant in variants)
    return [{
        **sent_preview(variant),
        'sent': variant.sent_count,
        'opened': variant.open_count,
        'rate': _rate(variant.open_rate),
        'percent': round((variant.open_rate or 0) / top * 100, 1) if top else 0,
        'winner': test.winner_id == variant.pk,
        'leads': opened and not test.winner_id and variant.pk == leader.pk,
        'pick_url': reverse('admin:radio_crestin_announcement_pick_winner', args=(announcement.pk, variant.letter))
        if can_pick else '',
    } for variant in variants], announcement_push_test.is_clear(variants), opened


def _waiting(announcement, now):
    """When the winner goes out by itself, or why it won't."""
    if announcement.push_ab_winner != PushWinner.AUTO:
        return {'state': 'manual'}
    goes_at = announcement_push_test.winner_goes_at(announcement.push_test, now)
    if goes_at is None:
        return {'state': 'expired'}
    return {'state': 'automatic' if announcement.is_live(now) else 'hidden', 'due': short_date(goes_at)}


def _waits_for_start(announcement, now):
    return announcement.push_schedule == PushSchedule.AT_START and announcement.starts_at > now


def is_starting(announcement, now=None):
    """Whether the test was started and no worker took it yet."""
    now = now or timezone.now()
    return (sent_test(announcement) is None and announcement.push_sent_at is None
            and announcement.push_confirmed_at is not None and not _waits_for_start(announcement, now))


def stage(announcement):
    """Where the test is. The module asks for itself with the stage it shows, and once that is over the whole page is
    drawn again: its header, its button and its counts changed too (AnnouncementAdmin.push_test_view)."""
    test = sent_test(announcement)
    if test is None:
        return 'starting' if is_starting(announcement) else 'ready'
    if test.sent_at is None:
        return 'sending'
    if test.decided_at is None:
        return 'sent'
    return 'done' if test.rest_sent_at else 'sending-winner'


def _refresh(announcement, now, since, every):
    """The module's own refresh: {} once nothing changes any more."""
    if since is None or since < now - (REFRESH_FOR if every == SEND_EVERY else OPENS_FOR):
        return {}
    url = reverse('admin:radio_crestin_announcement_push_test', args=(announcement.pk,))
    return {'refresh_url': f'{url}?stage={stage(announcement)}', 'refresh_every': every}


def context(announcement, can_change):
    test, now = sent_test(announcement), timezone.now()
    if test is None:
        queued = is_starting(announcement, now)
        waits = bool(announcement.push_confirmed_at) and not queued and not announcement.push_sent_at
        return {
            'announcement': announcement, 'rows': previews(announcement), 'queued': queued,
            'at_start': short_date(announcement.starts_at) if waits else '',
            'automatic': announcement.push_ab_winner == PushWinner.AUTO,
            **_refresh(announcement, now, announcement.push_confirmed_at if queued else None, SEND_EVERY),
        }
    can_pick = announcement_push_test.can_pick(test, now)
    rows, clear, opened = _rows(announcement, test, can_pick and can_change)
    sending = test.sent_at is None or bool(test.decided_at and test.rest_sent_at is None)
    queued_at = test.queued_at or test.created_at
    runs = sending and queued_at > now - REFRESH_FOR
    return {
        'announcement': announcement, 'test': test, 'rows': rows, 'clear': clear, 'opened': opened,
        'tested': sum(row['sent'] for row in rows), 'sending': sending,
        'stopped': sending and queued_at < now - announcement_push_test.STUCK_AFTER
        and not announcement_push_test.can_go_on(test, now),
        'waiting': _waiting(announcement, now) if can_pick else None,
        'rest_rate': _rate(test.rest_open_count / test.rest_sent_count if test.rest_sent_count else None),
        **_refresh(announcement, now, queued_at, SEND_EVERY if runs else OPENS_EVERY),
    }


def module(announcement, can_change, request):
    """The "A/B test" module, or '' for a notification without one."""
    if sent_test(announcement) is None and not (
            announcement.push_enabled and announcement_push_test.is_on(announcement)):
        return ''
    return render_to_string(
        'admin/radio_crestin/announcement/push_test.html', context(announcement, can_change), request=request)

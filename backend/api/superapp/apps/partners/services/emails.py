"""The portal's emails to partners, in Romanian plain text (like radio_crestin's agreement emails): a new version
of the terms, its reminder, its tacit acceptance, and the confirmation that its account was deleted; and the team's
notice of it. The reviews' emails: a new written review to its station's owner, the station's reply to the reviewer
(who never sees the owner's address, nor the owner theirs). An article or announcement waiting for approval: the
team's notice, and staff's decision to the owner (services/content_changes.py). A partner's changes applied by staff:
"Modificările … sunt live" (services/changes_live.py). Replies go to CONTACT_EMAIL."""
import logging
import os
from zoneinfo import ZoneInfo

from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.dateparse import parse_datetime

from superapp.apps.radio_crestin.models import Agreement, AgreementKind, Reviews
from superapp.apps.radio_crestin.services import agreement_emails, agreement_terms, contact_notify, reviewer_email

from ..models import ContentAction, ContentChange, ContentKind, PartnerAccount, TermsDecision, TermsVersion
from . import accounts, content_changes, terms
from .reviews import MAX_REVIEW_EMAILS_PER_DAY

logger = logging.getLogger(__name__)

TEMPLATES = 'partners/emails/'
ROMANIA = ZoneInfo('Europe/Bucharest')


def day(moment) -> str:
    return moment.astimezone(ROMANIA).strftime('%d.%m.%Y') if moment else ''


def _one_line(text: str) -> str:
    return ' '.join(str(text).split())[:180]


def _name(agreement: Agreement) -> str:
    return agreement.owner.name if agreement.owner_id else agreement.title


def _link(agreement: Agreement) -> str:
    """The partner's terms page in the admin for a partner that signs in; the access link (to set its password) for
    the others."""
    if accounts.has_login(agreement):
        return accounts.absolute('admin:partners_terms')
    return agreement_terms.page_url(agreement)


def _message(name: str, context: dict, subject: str, to: str) -> EmailMessage:
    body = render_to_string(f'{TEMPLATES}{name}.txt', {**context, 'sender_name': agreement_emails.SENDER_NAME,
                                                         'contact_email': agreement_terms.CONTACT_EMAIL})
    return EmailMessage(subject=_one_line(subject), body=body, to=[to], reply_to=[agreement_terms.CONTACT_EMAIL])


def _version_context(version: TermsVersion, agreement: Agreement) -> dict:
    return {
        'name': _name(agreement),
        'is_station': agreement.kind == AgreementKind.STATION,
        'version': version,
        'summary': version.summary.strip(),
        'effective_on': day(version.effective_at),
        'terms_url': version.url,
        'link': _link(agreement),
    }


def terms_published(version: TermsVersion, agreement: Agreement) -> EmailMessage:
    return _message('terms_published', _version_context(version, agreement),
                    f'Termeni noi pentru {_name(agreement)}', terms.address_of(agreement))


def terms_reminder(version: TermsVersion, agreement: Agreement) -> EmailMessage:
    return _message('terms_reminder', _version_context(version, agreement),
                    f'Reamintire: termenii noi se aplică din {day(version.effective_at)}', terms.address_of(agreement))


def terms_tacit(decision: TermsDecision) -> EmailMessage:
    agreement, version = decision.agreement, decision.terms_version
    return _message('terms_tacit', _version_context(version, agreement),
                    f'Termenii noi se aplică de azi pentru {_name(agreement)}', decision.email or terms.address_of(agreement))


def account_deleted(agreement: Agreement, version: TermsVersion, email: str, station_titles: list[str]):
    context = {**_version_context(version, agreement), 'stations': station_titles}
    return _message('account_deleted', context, f'Contul pentru {_name(agreement)} a fost șters', email)


def team_account_deleted(agreement: Agreement, version: TermsVersion, email: str, station_titles: list[str]):
    lines = [
        f'{agreement.get_kind_display()} {_name(agreement)}și-a șters contul din portal ({email}).',
        '',
    ]
    if station_titles:
        lines += ['Stații dezactivate și scoase din aplicații:'] + [f'- {title}' for title in station_titles] + ['']
    lines += ['Păstrăm acordul, răspunsurile și deciziile ca dovadă.', '',
              f'Deschideți acordul în panoul de administrare: {agreement_emails.admin_url(agreement)}']
    return EmailMessage(subject=_one_line(f'[Radio Creștin] {_name(agreement)} și-a șters contul'),
                        body='\n'.join(lines), to=contact_notify.recipients(), reply_to=[email] if email else None)


def stars(count: int) -> str:
    return '★' * count + '☆' * (5 - count)


def _review_context(review: Reviews) -> dict:
    song = review.song
    return {
        'review': review,
        'station': review.station.title,
        'stars': stars(review.stars),
        'song': f'{song.name} – {song.artist.name}' if song and song.artist_id else (song.name if song else ''),
        'written_on': day(review.created_at),
    }


def review_reply(review: Reviews) -> EmailMessage:
    """To whoever left an address on the review: the station's reply, the stars and the date, never the review's own
    text (anyone can type anyone's address), the station's reviews on radiocrestin.ro and the "not me / stop" link."""
    context = {
        'station': review.station.title,
        'stars': stars(review.stars),
        'review': review,
        'written_on': day(review.created_at),
        'reply': review.public_reply,
        'reviews_url': f'{agreement_terms.site_url()}/{review.station.slug}#reviews',
        'stop_url': reviewer_email.stop_url(review),
    }
    return _message('review_reply', context, f'{review.station.title} a răspuns la o recenzie', review.email)


def new_review(review: Reviews, account: PartnerAccount) -> EmailMessage:
    """To the station owner's login: a new review with a message, and the link to its page in the admin."""
    context = {**_review_context(review),
               'reply_url': accounts.portal_url(reverse('admin:partners_partnerreview_change', args=(review.pk,))),
               'account_url': accounts.portal_url(reverse('admin:partners_account')),
               'max_per_day': MAX_REVIEW_EMAILS_PER_DAY}
    return _message('review_new', context,
                    f'Recenzie nouă pentru {review.station.title}: {review.stars} din 5', account.user.email)


# Articles and announcements waiting for approval ------------------------------------------------------------------

CONTENT_FIELDS = {
    'title': 'Titlu', 'description': 'Text', 'link': 'Link', 'published': 'Data publicării',
    'body_markdown': 'Text', 'action_label': 'Textul butonului', 'action_url': 'Linkul butonului',
    'starts_at': 'Începe', 'ends_at': 'Se termină', 'stations': 'Stații',
}


def _content_value(name: str, value) -> str:
    if name == 'stations':
        from superapp.apps.radio_crestin.models import Stations

        return ', '.join(Stations.objects.filter(pk__in=value or ()).order_by('title').values_list('title', flat=True))
    if name in content_changes.DATE_FIELDS:
        moment = parse_datetime(value) if value else None
        return moment.astimezone(ROMANIA).strftime('%d.%m.%Y %H:%M') if moment else '—'
    return str(value or '—')


def content_stations(change: ContentChange) -> list[str]:
    """The stations it concerns: an article's station, an announcement's (the proposed ones)."""
    if change.kind == ContentKind.POST:
        return [change.post.station.title]
    return _content_value('stations', change.data.get('stations')).split(', ') if change.data.get('stations') else []


def content_admin_url(change: ContentChange) -> str:
    base = os.environ.get(contact_notify.ADMIN_BASE_URL_ENV, contact_notify.DEFAULT_ADMIN_BASE_URL).rstrip('/')
    return base + reverse('admin:partners_contentchange_change', args=(change.pk,))


def content_team(change: ContentChange, reply_to: str = '') -> EmailMessage:
    """To the team: what the owner sent (every field of a new one; a change's fields before and after) and the link
    to approve it."""
    is_post = change.kind == ContentKind.POST
    title = change.data.get('title') or str(change.target)
    noun = 'articol' if is_post else 'anunț'
    if change.action == ContentAction.CREATE:
        what = f'{"un articol nou" if is_post else "un anunț nou"}'
        subject = f'[Radio Creștin] {noun.capitalize()} de aprobat: {title}'
    else:
        what = f'modificări la {"articolul" if is_post else "anunțul"} „{change.before.get("title") or title}”'
        subject = f'[Radio Creștin] Modificări de aprobat la {noun}ul „{title}”'
    lines = [f'{change.owner.name} a trimis {what} pentru {", ".join(content_stations(change))}.', '']
    for name in content_changes.changed_fields(change):
        label = CONTENT_FIELDS[name]
        if change.action == ContentAction.CREATE:
            lines.append(f'{label}: {_content_value(name, change.data.get(name))}')
        else:
            lines += [f'{label}', f'  Înainte: {_content_value(name, change.before.get(name))}',
                      f'  Propus: {_content_value(name, change.data.get(name))}']
    lines += ['', f'Aprobați sau respingeți în panoul de administrare: {content_admin_url(change)}']
    return EmailMessage(subject=_one_line(subject), body='\n'.join(lines), to=contact_notify.recipients(),
                        reply_to=[reply_to] if reply_to else None)


def content_decision(change: ContentChange, account: PartnerAccount) -> EmailMessage:
    """To the owner's login: staff approved its version, or didn't (and why), with the link to it in the admin."""
    from ..models import ContentChangeStatus

    is_post = change.kind == ContentKind.POST
    approved = change.status == ContentChangeStatus.APPROVED
    is_new = change.action == ContentAction.CREATE
    noun = 'articolul' if is_post else 'anunțul'
    title = change.data.get('title') or str(change.target)
    stations = content_stations(change)
    page = 'admin:partners_partnerpost_change' if is_post else 'admin:partners_partnerannouncement_change'
    starts = content_changes.readable('announcement', change.data).get('starts_at') if not is_post else None
    context = {
        'what': noun if is_new else f'modificările la {noun}', 'title': title, 'is_post': is_post, 'is_new': is_new,
        'stations': ', '.join(stations), 'several': len(stations) > 1, 'reason': change.reason,
        'starts_on': day(starts) if starts and starts > change.decided_at else '',
        'link': accounts.portal_url(reverse(page, args=(change.target.pk,))),
    }
    if approved:
        subject = f'Am aprobat {context["what"]} „{title}”'
    else:
        subject = f'Nu am aprobat {context["what"]} „{title}”'
    return _message('content_approved' if approved else 'content_rejected', context, subject, account.user.email)


# A partner's changes, live (services/changes_live.py) ---------------------------------------------------------------

def _value(change: dict) -> str:
    """A change's new value, as the email says it."""
    if change['name'] == 'artwork':
        return 'siglă nouă'
    if change['name'] == 'remove':
        return 'scoasă din aplicații, la cererea dumneavoastră'
    value = _one_line(change['value'])
    return value or 'șters'


def _names(titles: list[str]) -> str:
    if len(titles) <= 2:
        return ' și '.join(titles)
    return f'{titles[0]} și încă {len(titles) - 1} stații'


def changes_live(agreement: Agreement, changes: list[dict], stations: dict, account: PartnerAccount) -> EmailMessage:
    """To the owner's login, once per apply: what changed, by station (its current name and its page on
    radiocrestin.ro, unless it was removed) and the owner's public contacts, and the portal."""
    groups, order = {}, []
    for change in changes:
        target = change['target']
        if target not in groups:
            station = stations.get(target)
            removed = any(other['target'] == target and other['name'] == 'remove' for other in changes)
            groups[target] = {
                'name': station.title if station else (change['group'] or _name(agreement)),
                'url': f'{agreement_terms.site_url()}/{station.slug}' if station and not removed else '',
                'items': [],
            }
            order.append(target)
        groups[target]['items'].append({'label': change['label'], 'value': _value(change)})
    titles = [groups[target]['name'] for target in order if target in stations]
    context = {
        'groups': [groups[target] for target in order],
        'names': _names(titles) if titles else _name(agreement),
        'several': len(titles) > 1,
        'portal_url': accounts.portal_url(reverse('admin:partners_partnerstation_changelist')),
    }
    return _message('changes_live', context, f'Modificările pentru {context["names"]} sunt live', account.user.email)


def send(message: EmailMessage) -> bool:
    if not message.to or not any(message.to):
        return False
    message.send(fail_silently=False)
    return True


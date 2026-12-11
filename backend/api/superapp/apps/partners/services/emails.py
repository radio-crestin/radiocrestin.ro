"""The portal's emails to partners, in Romanian plain text (like radio_crestin's agreement emails): a new version
of the terms, its reminder, its tacit acceptance, and the confirmation of a rejection; and the team's notice of a
rejection. The reviews' emails: a new written review to its station's owner, the station's reply to the reviewer
(who never sees the owner's address, nor the owner theirs). Replies go to CONTACT_EMAIL."""
import logging
from zoneinfo import ZoneInfo

from django.core.mail import EmailMessage
from django.template.loader import render_to_string
from django.urls import reverse

from superapp.apps.radio_crestin.models import Agreement, AgreementKind, Reviews
from superapp.apps.radio_crestin.services import agreement_emails, agreement_terms, contact_notify, reviewer_email

from ..models import PartnerAccount, TermsDecision, TermsVersion
from . import accounts, terms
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
    """The partner's terms page in the admin for a partner with a login; the access link (to make one) for the
    others."""
    if PartnerAccount.objects.filter(agreement=agreement).exists():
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


def rejection_confirmed(agreement: Agreement, version: TermsVersion, email: str, station_titles: list[str]):
    context = {**_version_context(version, agreement), 'stations': station_titles}
    return _message('rejection_confirmed', context, f'Am primit refuzul termenilor pentru {_name(agreement)}', email)


def team_rejection(agreement: Agreement, version: TermsVersion, email: str, station_titles: list[str]):
    lines = [
        f'{agreement.get_kind_display()} {_name(agreement)}: a RESPINS termenii {version.version} din portal '
        f'(cont {email}).',
        '',
    ]
    if station_titles:
        lines += ['Stații dezactivate și scoase din aplicații:'] + [f'- {title}' for title in station_titles] + ['']
    lines += ['Contul de autentificare a fost șters; acordul, răspunsurile și deciziile rămân ca dovadă.', '',
              f'Deschide în admin: {agreement_emails.admin_url(agreement)}']
    return EmailMessage(subject=_one_line(f'[Radio Crestin] {_name(agreement)} a respins termenii'),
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


def send(message: EmailMessage) -> bool:
    if not message.to or not any(message.to):
        return False
    message.send(fail_silently=False)
    return True


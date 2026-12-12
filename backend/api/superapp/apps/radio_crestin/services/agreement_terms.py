"""What each kind of party agrees to: its page, its terms and the two confirmations it ticks.

TERMS are the first versions (2026-12-09): the website's old update pages and their API still use them. Since the
partner portal (superapp/apps/partners) the versions are `partners.TermsVersion` rows, published from the admin;
its data migration copied these. The full terms are the website's pages (/termeni-statii/, /termeni-producatori/):
a new version gets its own page, and the old text stays published, as these first ones do (/termeni-statii/2026-12-09/). The party's page is now the portal's access
link (page_url): /portal/acces/<code>/ on the admin's address.
"""
import os
from dataclasses import dataclass

from django.conf import settings

from ..models import Agreement, AgreementKind

OPERATOR_NAME = 'Nicolae Iosif'
CONTACT_EMAIL = 'contact@radiocrestin.ro'

SITE_URL_ENV = 'STATION_AGREEMENT_SITE_URL'
DEFAULT_SITE_URL = 'https://www.radiocrestin.ro'
PRIVACY_PATH = '/privacy-policy/'
DEFAULT_PORTAL_URL = 'https://admin.radiocrestin.ro'
# The admin's page that opens with the code (partners/urls.py, admin:partners_access).
PORTAL_ACCESS_PATH = '/portal/acces/'


@dataclass(frozen=True)
class Consent:
    key: str
    ro: str
    en: str
    # For a station owner with several stations; empty: the same text.
    ro_many: str = ''
    en_many: str = ''


@dataclass(frozen=True)
class Terms:
    version: str
    page_prefix: str
    terms_path: str
    consents: tuple[Consent, ...]

    @property
    def consent_keys(self) -> tuple[str, ...]:
        return tuple(consent.key for consent in self.consents)


# Kept to two each: everything else is spelled out in the terms the second one accepts.
TERMS = {
    AgreementKind.STATION: Terms(
        version='2026-12-09',
        page_prefix='/actualizare-radio/',
        terms_path='/termeni-statii/2026-12-09/',
        consents=(
            Consent(
                'rights',
                'Confirm că reprezint titularul stației și că acesta deține drepturile și licențele necesare '
                'pentru fluxul live și pentru materialele difuzate (muzică, emisiuni, siglă).',
                'I confirm that I represent the owner of the station and that it holds the rights and licences needed '
                'for the live stream and the material broadcast (music, programmes, logo).',
                'Confirm că reprezint titularul stațiilor și că acesta deține drepturile și licențele necesare '
                'pentru fluxurile live și pentru materialele difuzate (muzică, emisiuni, sigle).',
                'I confirm that I represent the owner of the stations and that it holds the rights and licences needed '
                'for the live streams and the material broadcast (music, programmes, logos).',
            ),
            Consent(
                'terms',
                'Am citit și accept Termenii pentru stații și Politica de confidențialitate.',
                'I have read and accept the Station Terms and the Privacy Policy.',
            ),
        ),
    ),
    AgreementKind.PRODUCER: Terms(
        version='2026-12-09',
        page_prefix='/actualizare-producator/',
        terms_path='/termeni-producatori/2026-12-09/',
        consents=(
            Consent(
                'rights',
                'Confirm că reprezint producătorul și că acesta deține drepturile și licențele necesare pentru '
                'melodiile pe care ni le oferă (înregistrări, compoziții, versuri, coperți).',
                'I confirm that I represent the producer and that it holds the rights and licences needed for the '
                'songs it gives us (recordings, compositions, lyrics, covers).',
            ),
            Consent(
                'terms',
                'Am citit și accept Termenii pentru producători și Politica de confidențialitate.',
                'I have read and accept the Producer Terms and the Privacy Policy.',
            ),
        ),
    ),
}


def terms_for(agreement: Agreement) -> Terms:
    return TERMS[agreement.kind]


def site_url() -> str:
    return os.environ.get(SITE_URL_ENV, DEFAULT_SITE_URL).rstrip('/')


def portal_url() -> str:
    return str(getattr(settings, 'PARTNER_PORTAL_URL', '') or DEFAULT_PORTAL_URL).rstrip('/')


def page_url(agreement: Agreement) -> str:
    """The party's link: the partner portal's access page, where it sets its password (then signs in)."""
    return f'{portal_url()}{PORTAL_ACCESS_PATH}{agreement.code}/'


def terms_url(agreement: Agreement) -> str:
    return site_url() + terms_for(agreement).terms_path


def privacy_url() -> str:
    return site_url() + PRIVACY_PATH


def consents_shown(agreement: Agreement) -> list[dict]:
    """What the page asks to tick: for an owner of several stations, the plural wording."""
    many = agreement.owner_id is not None and agreement.owner.stations.filter(disabled=False).count() > 1
    return [{'key': consent.key, 'text': (many and consent.ro_many) or consent.ro}
            for consent in terms_for(agreement).consents]


def english_text(kind: str, key: str, shown_text: str, published: list[dict] | None = None) -> str:
    """The English translation of a stored confirmation: of the first terms (TERMS), or of a later version
    published in the partner portal (partners.TermsVersion), whose Romanian text is the one shown. `published`:
    those versions' confirmations, read once by a caller that translates many (published_consents)."""
    consents = [{'key': c.key, 'ro': c.ro, 'ro_many': c.ro_many, 'en': c.en, 'en_many': c.en_many}
                for c in TERMS[kind].consents]
    consents += published_consents(kind) if published is None else published
    for consent in consents:
        if consent.get('key') != key:
            continue
        if consent.get('ro') == shown_text:
            return consent.get('en', '')
        if consent.get('ro_many') and consent.get('ro_many') == shown_text:
            return consent.get('en_many', '')
    return ''


def published_consents(kind: str) -> list[dict]:
    from django.apps import apps

    if not apps.is_installed('superapp.apps.partners'):
        return []
    versions = apps.get_model('partners', 'TermsVersion').objects.filter(kind=kind).values_list('consents', flat=True)
    return [consent for consents in versions for consent in consents or []]

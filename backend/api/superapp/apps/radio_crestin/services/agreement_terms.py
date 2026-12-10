"""What each kind of party agrees to: its page, its terms and the two confirmations it ticks.

The confirmations are shown on the page from here (the API sends them), stored word for word with each
answer, and translated for the App Store evidence report. The full terms are the website's pages
(/termeni-statii/, /termeni-producatori/): when one changes, bump its version here and on that page
together, and keep the old text published (see the page's comment). The version isn't shown to the
party; it's stored with each answer.
"""
import os
from dataclasses import dataclass

from django.utils.text import slugify

from ..models import Agreement, AgreementKind

OPERATOR_NAME = 'Nicolae Iosif'
CONTACT_EMAIL = 'contact@radiocrestin.ro'

SITE_URL_ENV = 'STATION_AGREEMENT_SITE_URL'
DEFAULT_SITE_URL = 'https://www.radiocrestin.ro'
PRIVACY_PATH = '/privacy-policy/'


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
        terms_path='/termeni-statii/',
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
        terms_path='/termeni-producatori/',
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


def page_url(agreement: Agreement) -> str:
    """/actualizare-radio/<owner's name>/<code>/: the slug only reads well, the code opens the page."""
    slug = slugify(agreement.owner.name if agreement.owner_id else agreement.title)
    return f'{site_url()}{terms_for(agreement).page_prefix}{slug or "pagina"}/{agreement.code}/'


def terms_url(agreement: Agreement) -> str:
    return site_url() + terms_for(agreement).terms_path


def privacy_url() -> str:
    return site_url() + PRIVACY_PATH


def consents_shown(agreement: Agreement) -> list[dict]:
    """What the page asks to tick: for an owner of several stations, the plural wording."""
    many = agreement.owner_id is not None and agreement.owner.stations.filter(disabled=False).count() > 1
    return [{'key': consent.key, 'text': (many and consent.ro_many) or consent.ro}
            for consent in terms_for(agreement).consents]


def english_text(kind: str, key: str, shown_text: str) -> str:
    """The English translation of a stored confirmation, if its Romanian text is still the one shown."""
    for consent in TERMS[kind].consents:
        if consent.key != key:
            continue
        if consent.ro == shown_text:
            return consent.en
        if consent.ro_many and consent.ro_many == shown_text:
            return consent.en_many
    return ''

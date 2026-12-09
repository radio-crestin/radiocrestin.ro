"""What a station agrees to: the operator, the terms version and each confirmation it ticks.

The confirmations are shown on the station's page from here (the API sends them), stored word for word
with each answer, and translated for the App Store evidence report. The full terms are the website's
/termeni-statii/ page: when they change, bump TERMS_VERSION here and the version on that page together,
and keep the old text published (see web/src/pages/termeni-statii/).
"""
import os
from dataclasses import dataclass

OPERATOR_NAME = 'Nicolae Iosif'
CONTACT_EMAIL = 'contact@radiocrestin.ro'
TERMS_VERSION = '2026-12-09'

SITE_URL_ENV = 'STATION_AGREEMENT_SITE_URL'
DEFAULT_SITE_URL = 'https://www.radiocrestin.ro'
PAGE_PATH = '/acord-statie/{code}/'
TERMS_PATH = '/termeni-statii/'
PRIVACY_PATH = '/privacy-policy/'


def site_url() -> str:
    return os.environ.get(SITE_URL_ENV, DEFAULT_SITE_URL).rstrip('/')


def page_url(code: str) -> str:
    return site_url() + PAGE_PATH.format(code=code)


def terms_url() -> str:
    return site_url() + TERMS_PATH


def privacy_url() -> str:
    return site_url() + PRIVACY_PATH


@dataclass(frozen=True)
class Consent:
    key: str
    ro: str
    en: str


# Kept to two: everything else is spelled out in the Station Terms the second one accepts.
CONSENTS = (
    Consent(
        'rights',
        'Reprezint stația și confirm că are drepturile și licențele pentru ce difuzează (muzică, emisiuni, siglă).',
        'I represent the station and confirm that it holds the rights and licences for what it broadcasts '
        '(music, programmes, logo).',
    ),
    Consent(
        'terms',
        'Accept Termenii pentru stații (versiunea {version}) și Politica de confidențialitate.',
        'I accept the Station Terms (version {version}) and the Privacy Policy.',
    ),
)

# The platforms' names in the signer's copy (the website's form has its own copy of them).
PLATFORM_LABELS_RO = {
    'web': 'Site-ul radiocrestin.ro',
    'ios': 'iPhone și iPad',
    'carplay': 'CarPlay',
    'android': 'Android (telefon și tabletă)',
    'android_auto': 'Android Auto',
    'apple_tv': 'Apple TV',
    'android_tv': 'Android TV',
    'desktop': 'Calculator (Mac, Windows, Linux)',
}
CONSENT_KEYS = tuple(consent.key for consent in CONSENTS)
_BY_KEY = {consent.key: consent for consent in CONSENTS}


def consent_text(key: str, language: str = 'ro', version: str = TERMS_VERSION) -> str:
    consent = _BY_KEY[key]
    return getattr(consent, language).format(version=version)


def english_text(key: str, shown_text: str, version: str) -> str:
    """The English translation of a stored confirmation, if its Romanian text is still the one shown."""
    if key in _BY_KEY and consent_text(key, 'ro', version) == shown_text:
        return consent_text(key, 'en', version)
    return ''


def public_consents() -> list[dict]:
    return [{'key': consent.key, 'text': consent_text(consent.key)} for consent in CONSENTS]

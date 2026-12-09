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


CONSENTS = (
    Consent(
        'authority',
        'Sunt reprezentantul legal al stației sau sunt împuternicit de aceasta să accept acest acord în numele ei.',
        "I am the station's legal representative, or I am authorised by it to accept this agreement on its behalf.",
    ),
    Consent(
        'rights',
        'Stația deține sau are licențe pentru tot ce difuzează (muzică, emisiuni, nume, siglă, imagini), inclusiv '
        'licențele organismelor de gestiune colectivă (de ex. UCMR-ADA, CREDIDAM, UPFR sau echivalentele lor din alte '
        'țări), pentru toate țările în care fluxul ei este disponibil public.',
        'The station owns or holds licences for everything it broadcasts (music, programmes, name, logo, images), '
        'including the licences of collective management organisations (e.g. UCMR-ADA, CREDIDAM, UPFR or their '
        'equivalents in other countries), for every country where its stream is publicly available.',
    ),
    Consent(
        'stream',
        'Permitem Radio Creștin să includă stația, gratuit, pe site și în aplicațiile sale (telefon, tabletă, Apple TV, '
        'Android TV, CarPlay, Android Auto, calculator și altele) și să redea fluxul ei live ascultătorilor, inclusiv '
        'retransmis prin serverele Radio Creștin.',
        "We allow Radio Creștin to include the station, free of charge, on its website and in its apps (phone, "
        "tablet, Apple TV, Android TV, CarPlay, Android Auto, desktop and others) and to play its live stream to "
        "listeners, including relayed through Radio Creștin's servers.",
    ),
    Consent(
        'processing',
        'Permitem prelucrările tehnice necesare redării, fără a schimba programul: memorarea temporară, conversia în '
        'alte formate (de ex. HLS), egalizarea volumului și identificarea melodiei difuzate (din informațiile '
        'fluxului sau după sunet).',
        'We allow the technical processing needed for playback, without changing the programme: temporary caching, '
        'conversion to other formats (e.g. HLS), volume levelling and identifying the song being played (from the '
        "stream's information or by its sound).",
    ),
    Consent(
        'materials',
        'Permitem folosirea numelui, siglei, descrierii și imaginilor stației pe site, în aplicații și în prezentarea '
        'lor, precum și păstrarea de copii ale acestora (sigle, miniaturi, imagini), redimensionate sau comprimate, '
        'pe serverele Radio Creștin și în rețeaua sa de distribuție (CDN).',
        "We allow the station's name, logo, description and images to be used on the website, in the apps and in "
        "their promotion, and copies of them (logos, thumbnails, images), resized or compressed, to be stored on "
        "Radio Creștin's servers and content delivery network (CDN).",
    ),
    Consent(
        'responsibility',
        'Stația răspunde singură pentru conținutul pe care îl difuzează și despăgubește Radio Creștin pentru orice '
        'pretenție a unui terț legată de acest conținut sau de încălcarea acestor confirmări.',
        'The station alone is responsible for the content it broadcasts and will indemnify Radio Creștin against '
        'any third-party claim related to that content or to a breach of these confirmations.',
    ),
    Consent(
        'stores',
        'Suntem de acord ca acest acord și datele din el să fie arătate Apple, Google și altor platforme de aplicații, '
        'ca dovadă a permisiunii.',
        'We agree that this agreement and its details may be shown to Apple, Google and other app platforms as '
        'proof of permission.',
    ),
    Consent(
        'terms',
        'Am citit și accept Termenii pentru stații (versiunea {version}) și Politica de confidențialitate.',
        'I have read and accept the Station Terms (version {version}) and the Privacy Policy.',
    ),
)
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

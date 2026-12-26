"""Builders for the partners' tests: synthetic owners, stations, agreements and accounts (never real people)."""
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Agreement, AgreementKind, Stations
from superapp.apps.radio_crestin.services import agreements

from ..models import TermsVersion
from ..services import accounts, station_reviews, terms
from ..services.evidence import Evidence

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
PASSWORD = 'Ceva-lung-si-greu-42'  # a test value only  gitleaks:allow
OWNER = {
    'owner_type': 'organization', 'legal_name': 'Asociația Exemplu', 'tax_id': 'RO123456',
    'registration_number': '', 'address': 'Str. Exemplu 1, Cluj-Napoca', 'country': 'România',
    'rights_info': 'upfr', 'rights_info-upfr': 'nr. 12/2024',  # the boxes ticked, and each licence's number
    'representative_phone': '0712 345 678',
}
PRODUCER_RIGHTS = {'rights_info': 'own_rights'}  # a producer's own choices (radio_crestin widgets/rights.py)
REPRESENTATIVE = {'representative_name': 'Ana Exemplu', 'representative_role': 'Președinte'}
ORGANIZATION = {**OWNER, **REPRESENTATIVE}  # "My account › Owner": both on one page


def make_station(slug: str, title: str = '', **extra) -> Stations:
    extra.setdefault('station_order', 0.0)
    return Stations.objects.create(slug=slug, title=title or slug, order=0, website='https://exemplu.test',
                                   stream_url=f'https://stream.exemplu.test/{slug}', **extra)


def station_agreement(*slugs: str, email: str = 'radio@exemplu.test') -> Agreement:
    stations = [make_station(slug, slug.replace('-', ' ').title(), email=email) for slug in slugs]
    return agreements.for_station(stations[0])


def sign_up(code: str, email: str = '', password: str = PASSWORD, again: str = '') -> dict:
    """The link's form as a partner fills it: the address we wrote to unless `email`, the password twice."""
    agreement = Agreement.objects.filter(code=code).first()  # none for a dead code
    email = email or (accounts.link_email(agreement) if agreement else '')
    return {'email': email, 'new_password1': password, 'new_password2': again or password}


def producer_agreement(email: str = 'producator@exemplu.test') -> Agreement:
    return Agreement.objects.create(kind=AgreementKind.PRODUCER, title='Grupul Exemplu', send_to=email)


def first_version(kind: str = AgreementKind.STATION) -> TermsVersion:
    return TermsVersion.objects.get(kind=kind, version='2026-12-09')


@override_settings(CACHES=LOCMEM, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
                   PARTNER_PORTAL_URL='https://admin.exemplu.test')
class PortalTestCase(TestCase):
    def setUp(self):
        cache.clear()

    def account(self, agreement: Agreement):
        return accounts.activate(agreement, PASSWORD)

    def ready_account(self, agreement: Agreement, checked: bool = False):
        """A partner's account past the first steps (marked done; the steps themselves are tested apart); `checked`:
        its stations reviewed too, so My stations and Home are the list and the statistics, not the checklist."""
        account = self.account(agreement)
        account.onboarded_at = timezone.now()
        account.save(update_fields=['onboarded_at'])
        if checked:
            self.check_stations(account)
        return account

    def check_stations(self, account):
        """Each of the owner's stations confirmed in its review (services/station_reviews.py)."""
        if account.agreement.owner_id is None:
            return
        for station in account.agreement.owner.stations.all():
            station_reviews.confirm(account, station, Evidence())

    def sign_in(self, agreement: Agreement):
        account = self.account(agreement)
        self.client.force_login(account.user)
        return account

    def name_owner(self, **overrides):
        rights = PRODUCER_RIGHTS if self.agreement.kind == AgreementKind.PRODUCER else {}
        return self.client.post(reverse('admin:partners_start_owner'), {**OWNER, **rights, **overrides})

    def name_representative(self, **overrides):
        return self.client.post(reverse('admin:partners_start_representative'), {**REPRESENTATIVE, **overrides})

    def accept_terms(self):
        version = terms.current(self.agreement.kind)
        form = {f'consent_{item["key"]}': 'on' for item in version.consents}
        return self.client.post(reverse('admin:partners_start_terms'), form)

    def onboard(self, agreement: Agreement):
        """A signed-in partner past the first steps: an organization, its representative, the terms."""
        self.agreement = agreement
        account = self.sign_in(agreement)
        self.name_owner()
        self.name_representative()
        self.accept_terms()
        agreement.refresh_from_db()
        account.refresh_from_db()
        return account

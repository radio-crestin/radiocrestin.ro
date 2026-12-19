"""Station owners (docs/station-owner-agreements.md): the owner's page in the API (its new format and the old
one), what an answer does, the owner's public contacts in /api/v1/stations, the website Worker's visitor IP, and
the migration that made the owners from prod's stations."""
import os
from unittest.mock import patch

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, override_settings

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import (
    AgreementAnswer, AgreementAnswerStation, AgreementStatus, ContactKind, ContactMessage, Platform,
    StationOwner, StationPlatformSettings, Stations,
)
from ..services import agreement_changes, agreements, contact_drafts, station_owners
from ..views import agreements_api
from .test_agreement_changes import picture
from .test_agreements import ANSWER_EMAILS, LOCMEM_CACHE, STATION, accept, decline, titled_station, url

OWNER_FIELDS = {
    'owner_type': 'organization', 'legal_name': 'Asociația Elim', 'tax_id': 'RO123', 'address': 'Str. Mare 1',
    'country': 'România', 'representative_name': 'Ana Pop', 'representative_role': 'Director',
    'representative_email': 'ana@radioelim.ro', 'representative_phone': '0711 111 111',
}


class OwnerTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.elim = titled_station('radio-elim', 'Radio Elim', email='contact@radioelim.ro', phone='0264 000 000',
                                   station_order=1)
        self.kids = titled_station('radio-elim-kids', 'Radio Elim Kids', email='contact@radioelim.ro',
                                   phone='0264 000 000', whatsapp='0700 000 000', station_order=2)
        self.agreement = agreements.for_station(self.elim)
        self.owner = self.agreement.owner
        patcher = patch(ANSWER_EMAILS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def station_fields(self, station, **overrides):
        values = {'name': station.title, 'website': 'radioelim.ro', 'stream_url': f'https://stream.example/{station.slug}',
                  **overrides}
        return {f'station-{station.pk}-{name}': value for name, value in values.items()}

    def owner_page(self, **overrides):
        data = {
            'decision': 'accept', 'consents': list(STATION.consent_keys), 'stations': f'{self.elim.pk},{self.kids.pk}',
            **OWNER_FIELDS, 'owner-public_email': 'contact@radioelim.ro', 'owner-phone': '0264 000 000',
            **self.station_fields(self.elim), **self.station_fields(self.kids, whatsapp='0700 000 000'),
        }
        data.update(overrides)
        return data

    def post(self, data):
        return self.client.post(url(self.agreement.code), data, REMOTE_ADDR='10.0.0.1',
                                HTTP_CF_CONNECTING_IP='203.0.113.9')


@override_settings(CACHES=LOCMEM_CACHE)
class PageTests(OwnerTestCase):
    def test_one_owner_one_agreement_for_its_stations(self):
        self.assertEqual(agreements.for_station(self.kids), self.agreement)
        self.assertEqual((self.owner.name, self.owner.email), ('Radio Elim', 'contact@radioelim.ro'))
        self.assertEqual(agreements.stations_of(self.agreement), [self.elim, self.kids])

    def test_get_lists_the_owner_and_its_stations_and_keeps_the_old_fields(self):
        data = self.client.get(url(self.agreement.code)).json()
        self.assertEqual(data['owner'], {'name': 'Radio Elim', 'values': {
            'public_email': 'contact@radioelim.ro', 'phone': '0264 000 000', 'whatsapp': '0700 000 000'}})
        self.assertEqual([s['slug'] for s in data['stations']], ['radio-elim', 'radio-elim-kids'])
        # A contact that is the owner's anyway starts empty: the station uses the owner's.
        self.assertEqual(data['stations'][1]['values']['phone'], '')
        self.assertEqual(data['max_new_stations'], agreements.MAX_NEW_STATIONS)
        # The page before owners: the primary station's details, as before.
        self.assertEqual((data['values']['name'], data['values']['phone']), ('Radio Elim', '0264 000 000'))
        self.assertEqual(data['subject']['title'], 'Radio Elim')

    def test_the_new_format_stores_the_owner_each_station_and_the_stations_to_add(self):
        logo = SimpleUploadedFile('logo.png', picture(400, 400, fmt='PNG'), 'image/png')
        response = self.post(self.owner_page(**{
            f'station-{self.kids.pk}-phone': '0722 222 222',
            'new-0-station_name': 'Radio Elim Plus', 'new-0-listen_url': 'elimplus.ro/live',
            'new-0-denomination': 'pentecostal', 'new-0-logo': logo,
        }))
        self.assertEqual(response.status_code, 200, response.content)

        answer = AgreementAnswer.objects.get()
        self.assertEqual(answer.owner_contacts, {'public_email': 'contact@radioelim.ro', 'phone': '0264 000 000',
                                                 'whatsapp': ''})
        rows = {row.station: row for row in answer.stations.all()}
        self.assertEqual(rows[self.kids].phone, '0722 222 222')
        self.assertEqual(rows[self.elim].stream_url, 'https://stream.example/radio-elim')
        self.assertEqual(answer.new_stations[0]['station_name'], 'Radio Elim Plus')

        message = ContactMessage.objects.get(kind=ContactKind.STATION)
        self.assertEqual((message.station_owner, message.email, message.source),
                         (self.owner, 'ana@radioelim.ro', 'update_page'))
        self.assertEqual(message.details['listen_url'], 'https://elimplus.ro/live')
        self.assertEqual(message.images.count(), 1)
        self.addCleanup(lambda: [image.image.delete(save=False) for image in message.images.all()])
        draft = contact_drafts.create_station(message)
        self.addCleanup(lambda: draft.thumbnail.delete(save=False))
        self.assertEqual(draft.owner, self.owner)  # its next update email lists it too

        self.owner.refresh_from_db()
        self.assertEqual((self.owner.legal_name, self.owner.representative_name), ('Asociația Elim', 'Ana Pop'))
        # The old page's representative email stays in its answer (evidence); the owner keeps none.
        self.assertEqual(AgreementAnswer.objects.latest('created_at').representative_email, 'ana@radioelim.ro')
        self.assertEqual(self.owner.phone, '')  # public contacts wait for the review

    def test_a_company_signed_on_an_old_page_stays_in_its_answer_and_makes_an_organization(self):
        self.assertEqual(self.post(self.owner_page(owner_type='company')).status_code, 200)
        answer = AgreementAnswer.objects.get()
        self.assertEqual((answer.owner_type, answer.get_owner_type_display()), ('company', 'Organization (company)'))
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.owner_type, 'organization')

    def test_the_owners_that_were_companies_become_organizations(self):
        from importlib import import_module

        from django.apps import apps

        migration = import_module('superapp.apps.radio_crestin.migrations.0094_owner_organization_or_individual')
        kinds = {'company': 'organization', 'organization': 'organization', 'individual': 'individual', '': ''}
        owners = {StationOwner.objects.create(name=f'Titular {kind or "nou"}', owner_type=kind): want
                  for kind, want in kinds.items()}
        migration.owners_become_organizations(apps, None)
        for owner, want in owners.items():
            owner.refresh_from_db()
            self.assertEqual(owner.owner_type, want, owner.name)

    def test_an_owner_of_several_stations_confirms_for_all_of_them(self):
        from ..services import agreement_terms as terms
        texts = {c['key']: c['text'] for c in self.client.get(url(self.agreement.code)).json()['consents']}
        self.assertIn('titularul stațiilor', texts['rights'])
        self.post(self.owner_page())
        stored = AgreementAnswer.objects.get().consents[0]
        self.assertIn('stations', terms.english_text('station', stored['key'], stored['text']))
        self.kids.disabled = True
        self.kids.save()
        self.assertEqual(terms.consents_shown(self.agreement)[0]['text'], STATION.consents[0].ro)

    def test_a_station_to_take_out_needs_nothing_else_and_waits_for_review(self):
        data = self.owner_page(**{f'station-{self.kids.pk}-remove': '1', f'station-{self.kids.pk}-stream_url': '',
                                  f'station-{self.kids.pk}-name': ''})
        self.assertEqual(self.post(data).status_code, 200)
        row = AgreementAnswer.objects.get().stations.get(station=self.kids)
        self.assertTrue(row.remove)
        self.assertEqual(row.name, self.kids.title)  # kept as it was, as evidence
        page = {item['id']: item for item in self.client.get(url(self.agreement.code)).json()['stations']}
        self.assertEqual((page[self.kids.pk]['remove'], page[self.elim.pk]['remove']), (True, False))

        answer = AgreementAnswer.objects.get()
        keys = [change.key for change in agreement_changes.changes(answer) if change.group == self.kids.title]
        self.assertEqual(keys, [f'{self.kids.pk}:remove'])
        self.kids.refresh_from_db()
        self.assertFalse(self.kids.disabled)
        agreement_changes.apply(answer, {f'{self.kids.pk}:remove'}, None)
        self.kids.refresh_from_db()
        self.assertTrue(self.kids.disabled)

    def test_the_body_limit_lets_the_logos_through(self):
        import re
        from django.conf import settings
        limit = next(size for pattern, size in settings.SUPERAPP_BODY_LIMITS['api']
                     if re.match(pattern, f'/api/v1/agreements/{self.agreement.code}/'))
        self.assertGreaterEqual(limit, agreements_api.MAX_UPLOAD_BODY_BYTES)

    def test_errors_name_the_station_and_the_field(self):
        errors = self.post(self.owner_page(**{
            f'station-{self.kids.pk}-stream_url': '', 'owner-phone': 'call me', 'new-1-station_name': 'Radio X',
        })).json()['errors']
        self.assertEqual(errors, {
            f'station-{self.kids.pk}-stream_url': 'required', 'owner-phone': 'invalid_phone',
            'new-1-denomination': 'required', 'new-1-listen_url': 'need_website_or_listen_url',
        })
        self.assertFalse(AgreementAnswer.objects.exists())

    def test_ignores_stations_that_are_not_the_owners(self):
        other = titled_station('radio-other', 'Radio Other', email='other@example.com')
        self.post(self.owner_page(stations=f'{self.elim.pk},{other.pk}', **self.station_fields(other, name='Taken')))
        self.assertEqual([row.station for row in AgreementAnswerStation.objects.all()], [self.elim])

    def test_the_page_never_sends_back_the_owners_private_details(self):
        self.post(self.owner_page())
        body = self.client.get(url(self.agreement.code)).content.decode()
        for secret in ('Asociația Elim', 'RO123', 'Str. Mare', 'Ana Pop', 'ana@radioelim.ro', '0711 111 111'):
            self.assertNotIn(secret, body)

    def test_the_old_page_answers_for_the_primary_station(self):
        response = self.post(accept(name='Radio Elim', phone='0264 000 000', stream_url='https://stream.example/e'))
        self.assertEqual(response.status_code, 200, response.content)
        row = AgreementAnswer.objects.get().stations.get()
        self.assertEqual((row.station, row.name, row.stream_url), (self.elim, 'Radio Elim', 'https://stream.example/e'))

    def test_decline_takes_every_station_of_the_owner_off(self):
        self.post(decline())
        for station in (self.elim, self.kids):
            station.refresh_from_db()
            self.assertEqual(station.platforms, [])
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.DECLINED)

    def test_accepting_shows_every_station_where_permission_is_needed(self):
        settings = StationPlatformSettings.load()
        settings.permission_required_platforms = [Platform.APPLE_TV]
        settings.save()
        self.kids.refresh_from_db()
        self.assertNotIn(Platform.APPLE_TV, self.kids.platforms)
        self.post(self.owner_page())
        self.kids.refresh_from_db()
        self.assertIn(Platform.APPLE_TV, self.kids.platforms)


class ReviewTests(OwnerTestCase):
    def test_the_owners_contacts_and_a_stations_own_are_reviewed_then_applied(self):
        self.post(self.owner_page(**{'owner-whatsapp': '0733 333 333', f'station-{self.kids.pk}-whatsapp': ''}))
        answer = AgreementAnswer.objects.get()
        changes = {change.key: change for change in agreement_changes.changes(answer)}
        self.assertIn('owner:whatsapp', changes)
        # The kids station drops its own WhatsApp: it uses the owner's.
        self.assertEqual(changes[f'{self.kids.pk}:whatsapp'].current, '0700 000 000')
        self.assertIn('0733 333 333', changes[f'{self.kids.pk}:whatsapp'].proposed)

        agreement_changes.apply(answer, set(changes), None)

        self.owner.refresh_from_db()
        self.kids.refresh_from_db()
        self.assertEqual((self.owner.whatsapp, self.kids.whatsapp), ('0733 333 333', ''))
        self.assertEqual(station_owners.shown_contact(self.kids, 'whatsapp'), '0733 333 333')

    def test_dropping_its_own_contact_for_the_same_owners_is_no_change_to_review(self):
        # Both stations' email is the owner's; the page sends it once, as the owner's.
        self.post(self.owner_page())
        keys = {change.key for change in agreement_changes.changes(AgreementAnswer.objects.get())}
        self.assertNotIn(f'{self.elim.pk}:public_email', keys)
        self.assertNotIn(f'{self.kids.pk}:public_email', keys)
        self.assertIn('owner:public_email', keys)

    def test_the_owner_and_a_station_of_the_same_name_are_reviewed_apart(self):
        self.post(self.owner_page(**{f'station-{self.elim.pk}-website': 'elim-nou.ro'}))
        changes = agreement_changes.changes(AgreementAnswer.objects.get())
        self.assertEqual({change.target for change in changes if change.group == 'Radio Elim'},
                         {'owner', str(self.elim.pk)})


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class StationsApiTests(TestCase):
    def setUp(self):
        cache.clear()  # another test's /api/v1/stations of the same 10-second timestamp may be kept

    def test_a_station_without_its_own_contacts_shows_its_owners(self):
        own = titled_station('own', 'Own', email='own@example.com', phone='0264 1')
        bare = titled_station('bare', 'Bare', email='')
        owner = StationOwner.objects.create(name='Owner', public_email='owner@example.com', phone='0264 2',
                                            whatsapp='0700 2')
        Stations.objects.filter(pk__in=[own.pk, bare.pk]).update(owner=owner)

        stations = self.client.get('/api/v1/stations', {'timestamp': rounded_timestamp()}).json()['data']['stations']
        shown = {s['slug']: (s['email'], s['phone'], s['whatsapp']) for s in stations}
        self.assertEqual(shown['own'], ('own@example.com', '0264 1', '0700 2'))
        self.assertEqual(shown['bare'], ('owner@example.com', '0264 2', '0700 2'))
        self.assertNotIn('owner', stations[0])
        graphql = self.client.get('/graphql', {'query': '{ stations { slug email } }'}).json()['data']['stations']
        self.assertIn({'slug': 'bare', 'email': 'owner@example.com'}, graphql)


@override_settings(CACHES=LOCMEM_CACHE)
class WorkerTests(OwnerTestCase):
    """The website's Worker renders the page: with the key, it names the visitor's IP for the limits."""

    def get_through_worker(self, key, client_ip):
        return self.client.get(url('zzzzzzzzzz'), REMOTE_ADDR='10.0.0.1', HTTP_CF_CONNECTING_IP='198.51.100.1',
                               HTTP_X_AGREEMENT_PROXY_KEY=key, HTTP_X_AGREEMENT_CLIENT_IP=client_ip)

    def test_with_the_key_each_visitor_has_its_own_limit(self):
        with patch.dict(os.environ, {agreements_api.PROXY_KEY_ENV: 'secret'}):
            for _ in range(20):
                self.get_through_worker('secret', '203.0.113.1')
            self.assertEqual(self.get_through_worker('secret', '203.0.113.1').status_code, 429)
            self.assertEqual(self.get_through_worker('secret', '203.0.113.2').status_code, 404)

    def test_without_the_right_key_the_named_ip_is_ignored(self):
        with patch.dict(os.environ, {agreements_api.PROXY_KEY_ENV: 'secret'}):
            for visitor in range(20):
                self.get_through_worker('wrong', f'203.0.113.{visitor}')
            self.assertEqual(self.get_through_worker('wrong', '203.0.113.99').status_code, 429)


@override_settings(CACHES=LOCMEM_CACHE)
class SeedMigrationTests(TestCase):
    """0086 groups prod's stations by email into owners and moves the agreement (and its link) to the owner.

    It migrates inside the test's transaction, which Postgres rolls back schema and all: no flush after, and the
    database's rows stay for the other tests. Constraints are checked at once, so 0087 can alter the table 0086
    changed rows of (each runs in its own transaction in a real migrate)."""

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def setUp(self):
        with connection.cursor() as cursor:
            cursor.execute('SET CONSTRAINTS ALL IMMEDIATE')

    def test_owners_from_emails_and_the_agreement_keeps_its_code(self):
        apps = self.migrate([('radio_crestin', '0085_agreements_and_platforms')])
        Stations_ = apps.get_model('radio_crestin', 'Stations')
        Agreement = apps.get_model('radio_crestin', 'Agreement')
        Stations_.objects.all().delete()

        def station(slug, title, email, **extra):
            return Stations_.objects.create(slug=slug, title=title, email=email, station_order=len(slug),
                                            website='https://x.ro', stream_url='https://x.ro/live', **extra)

        main = station('aripi-spre-cer', 'Aripi Spre Cer', 'contact@aripisprecer.ro')
        station('aripi-spre-cer-popular', 'Aripi Spre Cer Popular', 'Contact@AripiSpreCer.ro ')
        station('rve-oradea', 'RVE Oradea', 'comenzi@rve-oradea.ro')
        station('rve-satu-mare', 'RVE Satu Mare', 'comenzi@rve-oradea.ro')
        station('no-email', 'No Email', '')
        station('off', 'Off', 'contact@aripisprecer.ro', disabled=True)
        Agreement.objects.create(kind='station', station=main, title='Aripi Spre Cer', code='fpqmtbwt8z',
                                 send_to='contact@aripisprecer.ro', status='opened')

        apps = self.migrate([('radio_crestin', '0087_agreements_without_station')])
        Owner = apps.get_model('radio_crestin', 'StationOwner')
        Stations_ = apps.get_model('radio_crestin', 'Stations')
        owners = {owner.name: sorted(owner.stations.values_list('slug', flat=True)) for owner in Owner.objects.all()}
        self.assertEqual(owners, {
            'Aripi Spre Cer': ['aripi-spre-cer', 'aripi-spre-cer-popular'],
            'RVE Oradea': ['rve-oradea', 'rve-satu-mare'],
            'No Email': ['no-email'],
        })
        self.assertIsNone(Stations_.objects.get(slug='off').owner_id)
        agreement = apps.get_model('radio_crestin', 'Agreement').objects.get(code='fpqmtbwt8z')
        self.assertEqual((agreement.owner.name, agreement.owner.email, agreement.status),
                         ('Aripi Spre Cer', 'contact@aripisprecer.ro', 'opened'))

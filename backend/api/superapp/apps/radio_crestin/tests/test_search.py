"""⌘K's records (radio_crestin/search.py): staff find stations, groups, owners, songs, artists and app users, each
"Kind · name", at most five of a kind, those starting with the words first, only in admins they may view; a partner
finds only their own stations."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone

from superapp.apps.partners.tests.helpers import PortalTestCase, make_station, station_agreement

from .. import search
from ..models import AppUsers, Artists, Songs, StationGroups, StationOwner


def titles(results):
    return [result.title for result in results]


class SearchTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        get_user_model().objects.filter(pk=self.staff.pk).update(email_verified=timezone.now())

    def find(self, user, term):
        request = RequestFactory().get('/portal/search/', {'s': term})
        request.user = user
        return search.search_callback(request, term)


class StaffSearchTests(SearchTestCase):
    def setUp(self):
        super().setUp()
        make_station('aripi-spre-cer', title='Aripi Spre Cer')
        make_station('vocea-aripilor', title='Vocea Aripilor')
        StationGroups.objects.create(name='Aripi', slug='aripi')
        StationOwner.objects.create(name='Asociația Aripi', email='aripi@exemplu.test')
        artist = Artists.objects.create(name='Corul Aripi')
        Songs.objects.create(name='Aripi de lumină', artist=artist)
        self.listener = AppUsers.objects.create(email='ascultator@exemplu.test', anonymous_id='dispozitiv-1')

    def test_every_kind_is_named_and_links_to_its_page(self):
        found = self.find(self.staff, 'aripi')
        self.assertEqual([title for title in titles(found) if ' · ' in title], [
            'Station · Aripi Spre Cer',  # its name starts with the words: first
            'Station · Vocea Aripilor',
            'Station group · Aripi',
            'Station owner · Asociația Aripi',
            'Song · Aripi de lumină',
            'Artist · Corul Aripi',
        ])
        song = next(result for result in found if result.title.startswith('Song'))
        self.assertEqual((song.description, song.sub), ('Songs', 'Corul Aripi'))  # its group, its line
        station = found[0]
        self.assertTrue(station.link.startswith(reverse('admin:radio_crestin_stations_changelist')))

    def test_romanian_words_with_or_without_diacritics(self):
        make_station('radio-crestin-exemplu', title='Radio Creștin Exemplu')
        artist = Artists.objects.create(name='Corul Exemplu')
        Songs.objects.create(name='Isus s-a născut', artist=artist)
        self.assertIn('Station · Radio Creștin Exemplu', titles(self.find(self.staff, 'crestin')))
        self.assertIn('Station · Radio Creștin Exemplu', titles(self.find(self.staff, 'CREȘTIN')))
        self.assertIn('Song · Isus s-a născut', titles(self.find(self.staff, 's-a nascut')))
        self.assertEqual([title for title in titles(self.find(self.staff, 'a.b(')) if ' · ' in title], [])  # as typed

    def test_an_app_user_by_email_or_id_only(self):
        self.assertIn('App user · ascultator@exemplu.test', titles(self.find(self.staff, 'ascultator@')))
        self.assertIn('App user · ascultator@exemplu.test', titles(self.find(self.staff, str(self.listener.pk))))
        self.assertNotIn('App user · ascultator@exemplu.test', titles(self.find(self.staff, 'ascultator')))

    def test_at_most_five_of_a_kind(self):
        for index in range(8):
            make_station(f'radio-lumina-{index}', title=f'Radio Lumina {index}')
        stations = [title for title in titles(self.find(self.staff, 'lumina')) if title.startswith('Station ·')]
        self.assertEqual(len(stations), search.LIMIT)

    def test_two_letters_find_stations_not_songs(self):
        found = titles(self.find(self.staff, 'ar'))
        self.assertIn('Station · Aripi Spre Cer', found)
        self.assertFalse([title for title in found if title.startswith(('Song ·', 'Artist ·', 'App user ·'))])

    def test_only_what_the_person_may_view(self):
        viewer = get_user_model().objects.create_user(email='vizitator@exemplu.test', password='x')
        get_user_model().objects.filter(pk=viewer.pk).update(is_staff=True, email_verified=timezone.now())
        viewer.user_permissions.add(Permission.objects.get(codename='view_artists'))
        viewer = get_user_model().objects.get(pk=viewer.pk)
        found = [title for title in titles(self.find(viewer, 'aripi')) if ' · ' in title]
        self.assertEqual(found, ['Artist · Corul Aripi'])

    def test_nobody_signed_out_or_not_staff(self):
        listener = get_user_model().objects.create_user(email='public@exemplu.test', password='x')
        self.assertEqual(self.find(listener, 'aripi'), [])


class PartnerSearchTests(SearchTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-unu', 'radio-unu-copii')
        self.partner = self.ready_account(self.agreement).user  # past the first steps: else the guard holds the palette
        other = station_agreement('radio-unu-altul', email='altul@exemplu.test')
        self.account(other)
        Artists.objects.create(name='Radio Unu Band')
        AppUsers.objects.create(email='radio-unu@exemplu.test')

    def test_a_partner_finds_only_their_own_stations(self):
        found = self.find(self.partner, 'radio unu')
        records = [result for result in found if ' · ' in result.title]
        self.assertEqual(sorted(titles(records)), ['Station · Radio Unu', 'Station · Radio Unu Copii'])
        for result in records:
            self.assertIn(reverse('admin:partners_partnerstation_changelist'), result.link)

    def test_the_search_page_answers_a_partner(self):
        self.client.force_login(self.partner)
        response = self.client.get(reverse('admin:search'), {'s': 'radio unu'}, HTTP_HX_REQUEST='true')
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Station · Radio Unu')
        self.assertNotContains(response, 'Radio Unu Altul')
        self.assertNotContains(response, 'Radio Unu Band')
        self.assertEqual([title for title in titles(self.find(self.partner, 'radio-unu@')) if ' · ' in title], [])

    def test_staff_see_the_staff_station_not_the_partner_one(self):
        found = [result for result in self.find(self.staff, 'radio unu') if result.title.startswith('Station ·')]
        self.assertEqual(len(found), 3)
        for result in found:
            self.assertIn(reverse('admin:radio_crestin_stations_changelist'), result.link)

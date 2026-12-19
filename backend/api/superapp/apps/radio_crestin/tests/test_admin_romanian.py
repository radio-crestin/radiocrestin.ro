"""The admin in Romanian (docs/admin-romanian.md): pages render the catalogue's Romanian for everyone, whatever the
browser asks for or a person once saved; plurals and dates follow Romanian; the public API answers as it did, in the
client's language, English by default. The rest of the suite runs in English (superapp/test_runner.py): these tests
use the site's own languages (site_language).

They need the compiled catalogue (locale/ro/LC_MESSAGES/django.mo, git-ignored): the test runner builds it before
the tests start when it is missing or older than the .po and GNU gettext is installed, else run
`make compilemessages`."""
import datetime as dt
import json

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import formats, translation
from django.utils.translation import ngettext

from superapp.apps.admin_portal.ui.models import UserPreference
from superapp.test_runner import romanian_catalogue, site_language

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import StationGroups, StationToStationGroup
from .helpers import make_station

ENGLISH_BROWSER = {'HTTP_ACCEPT_LANGUAGE': 'en-US,en;q=0.9'}


def setUpModule():
    romanian_catalogue()


@site_language()
class AdminPagesInRomanianTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        cls.station = make_station('radio-test')

    def setUp(self):
        self.client.force_login(self.admin)

    def test_a_list_page_is_romanian_for_an_english_browser(self):
        response = self.client.get(reverse('admin:radio_crestin_stations_changelist'), **ENGLISH_BROWSER)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Language'], 'ro')
        self.assertContains(response, '<html lang="ro"')
        self.assertContains(response, 'Adaugă stație')
        self.assertContains(response, 'Prezentare generală')
        self.assertNotContains(response, 'Add station')

    def test_a_record_page_is_romanian(self):
        response = self.client.get(
            reverse('admin:radio_crestin_stations_change', args=(self.station.pk,)), **ENGLISH_BROWSER)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Modifică stație')
        self.assertContains(response, 'Adresa fluxului')
        self.assertNotContains(response, 'Edit station')

    def test_a_reorder_reads_right_in_the_records_events(self):
        """Django's own Romanian, "{fields} schimbat pentru …", can't agree with a feminine field: ours overrides it."""
        group = StationGroups.objects.create(name='Predici', slug='predici')
        second = make_station('radio-doi')
        rows = [StationToStationGroup.objects.create(station=station, group=group, station_to_station_group_order=at)
                for at, station in enumerate((self.station, second), start=1)]
        reorder = reverse('admin:radio_crestin_stationgroups_related_order',
                          args=(group.pk, 'station_to_station_groups'))
        saved = self.client.post(reorder, {'order': json.dumps([str(rows[1].pk), str(rows[0].pk)])})
        self.assertLess(saved.status_code, 400)

        response = self.client.get(reverse('admin:radio_crestin_stationgroups_change', args=(group.pk,)),
                                   **ENGLISH_BROWSER)

        self.assertContains(response, 'Câmpuri modificate pentru stație în grup „radio-doi · Predici”: Ordinea în grup.')
        self.assertNotContains(response, 'schimbat pentru')

    def test_djangos_other_change_messages_agree_too(self):
        entry = LogEntry(change_message=json.dumps([
            {'added': {'name': 'group membership', 'object': 'A · B'}},
            {'changed': {'fields': ['Station to Station Group Order']}},
            {'deleted': {'name': 'group membership', 'object': 'C · D'}},
        ]))
        with translation.override('ro'):
            self.assertEqual(entry.get_change_message(), 'Adăugare: stație în grup „A · B”. '
                             'Câmpuri modificate: Ordinea în grup. Ștergere: stație în grup „C · D”.')

    def test_a_language_saved_before_no_longer_applies(self):
        UserPreference.objects.update_or_create(user=self.admin, defaults={'language': 'en'})

        response = self.client.get(reverse('admin:radio_crestin_stations_changelist'), **ENGLISH_BROWSER)

        self.assertContains(response, 'Adaugă stație')

    def test_the_search_palette_finds_pages_typed_without_diacritics(self):
        from django.test import RequestFactory

        from superapp.apps.admin_portal.ui.search import search_callback

        request = RequestFactory().get('/portal/')
        request.user = self.admin
        with translation.override('ro'):
            titles = [result.title for result in search_callback(request, 'statii')]

        self.assertIn('Stații', titles)

    def test_a_missing_page_is_the_admins_page_in_romanian(self):
        response = self.client.get('/portal/nu-exista/', **ENGLISH_BROWSER)

        self.assertEqual(response.status_code, 404)
        self.assertContains(response, 'Pagina nu a fost găsită', status_code=404)
        self.assertNotContains(response, 'Not Found', status_code=404)

    def test_permissions_and_other_apps_labels_read_in_romanian(self):
        from django.contrib.auth.models import Permission

        from superapp.apps.authentication.models import User

        permission = Permission.objects.get(codename='add_stations')

        with translation.override('ro'):
            self.assertEqual(str(permission).rsplit(' | ', 1)[1], 'Poate adăuga stație')
            self.assertEqual(str(User._meta.get_field('photo_url').verbose_name), 'URL-ul fotografiei')
            # Apps and models that name nothing themselves: "Guardian | group object permission | …" before
            guardian = str(Permission.objects.get(codename='add_groupobjectpermission'))
            self.assertEqual(guardian.split(' | ')[:2],
                             ['Permisiuni pentru înregistrare', 'permisiune de grup pentru o înregistrare'])
        self.assertEqual(permission.name, 'Can add station')  # the database keeps Django's name

    def test_a_review_without_a_reply_shows_no_none(self):
        from ..models import Reviews

        review = Reviews.objects.create(station=self.station, ip_address='127.0.0.1', stars=5, message='Frumos')

        response = self.client.get(reverse('admin:radio_crestin_reviews_change', args=(review.pk,)), **ENGLISH_BROWSER)

        self.assertContains(response, 'Răspunsul stației')
        self.assertNotContains(response, '<dd>None</dd>')

    def test_our_wording_wins_over_djangos_own_romanian(self):
        from django.contrib.auth import password_validation

        with translation.override('ro'):
            hints = ' '.join(str(hint) for hint in password_validation.password_validators_help_texts())
        self.assertIn('Parola nu trebuie să semene prea mult cu datele dumneavoastră personale.', hints)
        self.assertNotIn('parola sa fie', hints)  # Django's own, without its ă

    def test_the_admins_javascript_is_romanian(self):
        response = self.client.get(reverse('admin:jsi18n'), **ENGLISH_BROWSER)

        self.assertContains(response, 'Alege toate (%s)')  # the permission picker
        self.assertContains(response, 'ian.')  # the calendar's months
        # Our overrides of Django's own Romanian: its "%s disponibil" doesn't agree with the plural lists.
        self.assertContains(response, '"%s disponibile"')
        self.assertNotContains(response, '"%s disponibil"')
        self.assertNotContains(response, 'Te rug\\u0103m')  # familiar
        self.assertNotContains(response, '\\u0163')  # ţ, with the cedilla

    def test_the_sign_in_page_is_romanian(self):
        self.client.logout()

        response = self.client.get(reverse('account_login'), **ENGLISH_BROWSER)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '<html lang="ro"')
        self.assertContains(response, 'Intră în cont')
        self.assertContains(response, 'Ați uitat parola?')


@site_language()
class RomanianRulesTests(TestCase):
    def test_plurals_have_romanian_three_forms(self):
        with translation.override('ro'):
            forms = [ngettext('%(count)d station', '%(count)d stations', n) % {'count': n} for n in (1, 3, 20, 101)]

        self.assertEqual(forms, ['1 stație', '3 stații', '20 de stații', '101 stații'])

    def test_dates_and_numbers_are_romanian(self):
        when = dt.datetime(2026, 10, 15, 11, 21)
        with translation.override('ro'):
            self.assertEqual(formats.date_format(when, 'DATETIME_FORMAT'), '15 oct 2026, 11:21')
            self.assertEqual(formats.date_format(when, 'SHORT_DATE_FORMAT'), '15.10.2026')
            self.assertEqual(formats.number_format(1234.5, decimal_pos=1, force_grouping=True), '1.234,5')

    def test_relative_times_are_romanian(self):
        from superapp.apps.admin_portal.templatetags.ui import relative

        now = dt.datetime(2026, 10, 15, 11, 21, tzinfo=dt.UTC)
        with translation.override('ro'):
            self.assertEqual(relative(now - dt.timedelta(minutes=5), now), 'acum 5 min.')
            self.assertEqual(relative(now - dt.timedelta(days=1), now), 'ieri')


@site_language()
class PublicApiLanguageTests(TestCase):
    """The apps and the website read the public API: it answers as before the admin went Romanian."""

    def test_the_api_answers_in_english_unless_the_client_asks_otherwise(self):
        for asked, answered in ((None, 'en'), ('ro-RO,ro;q=0.9', 'ro'), ('de', 'de'), ('fr-FR,fr', 'en'),
                                ('fr, ro;q=0.5', 'ro')):
            with self.subTest(asked=asked):
                headers = {'HTTP_ACCEPT_LANGUAGE': asked} if asked else {}
                response = self.client.get('/api/v1/stations', {'timestamp': rounded_timestamp()}, **headers)
                self.assertEqual(response['Content-Language'], answered)

    def test_the_api_answer_is_the_one_an_english_site_gave(self):
        make_station('radio-test')
        romanian = self.client.get('/api/v1/stations', {'timestamp': rounded_timestamp()})
        cache.clear()
        with self.settings(LANGUAGE_CODE='en', LANGUAGES=[('en', 'English')]):
            english = self.client.get('/api/v1/stations', {'timestamp': rounded_timestamp()})

        self.assertEqual(romanian.status_code, 200)
        self.assertEqual(romanian.json(), english.json())

    def test_people_pages_stay_romanian_whatever_the_browser(self):
        response = self.client.get(reverse('account_login'), HTTP_ACCEPT_LANGUAGE='de')

        self.assertEqual(response['Content-Language'], 'ro')

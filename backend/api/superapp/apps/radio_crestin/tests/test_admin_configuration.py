"""Configuration in the admin: "Station platforms" is one settings page (not a list of one row), metadata scraper
categories are code only (no admin pages; the scrapers' select and filter keep them), and the API reference is public at
/api/v1/docs/ (Scalar from our own static files, reading the public /api/v1/schema/), as the admin's is."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.templatetags.static import static
from django.test import TestCase, override_settings
from django.urls import NoReverseMatch, reverse
from django.utils import timezone

from superapp.apps.api_docs.documents import all_documents

from ..models import Platform, StationMetadataFetchCategories, StationPlatformSettings, Stations, StationsMetadataFetch
from ..sidebar import STAFF
from .helpers import make_station

PAGE = reverse('admin:radio_crestin_stationplatformsettings_changelist')
LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def staff(email, *codenames):
    user = get_user_model().objects.create_user(email=email, password='x')
    user.is_staff = True
    user.email_verified = timezone.now()
    user.save()
    user.user_permissions.set(Permission.objects.filter(content_type__app_label='radio_crestin', codename__in=codenames))
    return user


def sidebar_lists():
    def walk(pages):
        for page in pages:
            yield from page.lists
            yield from walk(page.pages)
    return {name for _group, pages in STAFF for name in walk(pages)}


@override_settings(CACHES=LOCMEM)
class StationPlatformsPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.waiting = make_station('radio-asteapta')
        make_station('radio-oprit', disabled=True)
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))

    def test_the_list_is_the_settings_page(self):
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'admin/radio_crestin/stationplatformsettings/page.html')
        self.assertContains(response, 'appears only on unselected platforms')
        for key, label in Platform.choices:
            self.assertContains(response, f'value="{key}"')
        # Only enabled stations count; none of them has an owner who answered.
        self.assertContains(response, '1 enabled station is waiting for its owner; it shows everywhere its page allows.')
        self.assertNotContains(response, 'Station Platform Settings')  # no list of one row naming the record

    def test_saving_keeps_waiting_stations_off_and_says_how_many_changed(self):
        response = self.client.post(PAGE, {'permission_required_platforms': [Platform.APPLE_TV]}, follow=True)
        self.assertRedirects(response, PAGE)
        self.assertEqual(StationPlatformSettings.load().permission_required_platforms, [Platform.APPLE_TV])
        self.waiting.refresh_from_db()
        self.assertNotIn(Platform.APPLE_TV, self.waiting.platforms)
        self.assertContains(response, 'Saved: 2 stations changed where they show.')
        self.assertContains(response, '1 enabled station is waiting for its owner: it is off Apple TV until then.')

    def test_the_records_own_urls_lead_to_the_page(self):
        settings = StationPlatformSettings.load()
        change = reverse('admin:radio_crestin_stationplatformsettings_change', args=(settings.pk,))
        self.assertRedirects(self.client.get(change), PAGE, fetch_redirect_response=False)
        add = self.client.get(reverse('admin:radio_crestin_stationplatformsettings_add'))
        self.assertEqual(add.status_code, 403)

    def test_staff_without_its_permission_are_refused(self):
        self.client.force_login(staff('other@example.com', 'view_stations'))
        settings = StationPlatformSettings.load()
        self.assertEqual(self.client.get(PAGE).status_code, 403)
        self.assertEqual(self.client.post(PAGE, {'permission_required_platforms': ['web']}).status_code, 403)
        change = reverse('admin:radio_crestin_stationplatformsettings_change', args=(settings.pk,))
        self.assertEqual(self.client.get(change).status_code, 403)
        self.assertEqual(StationPlatformSettings.load().permission_required_platforms, [])

    def test_who_may_only_view_it_sees_it_read_only(self):
        self.client.force_login(staff('viewer@example.com', 'view_stationplatformsettings'))
        response = self.client.get(PAGE)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'data-dirty-save')
        self.assertIn('disabled', re.search(r'<input[^>]*value="web"[^>]*>', response.content.decode()).group())
        self.assertEqual(self.client.post(PAGE, {'permission_required_platforms': ['web']}).status_code, 403)
        self.assertEqual(StationPlatformSettings.load().permission_required_platforms, [])

    def test_a_waiting_station_says_where_it_waits_and_links_here(self):
        StationPlatformSettings.objects.update_or_create(pk=StationPlatformSettings.load().pk, defaults={
            'permission_required_platforms': [Platform.APPLE_TV]})
        Stations.objects.filter(pk=self.waiting.pk).update(platforms=[p for p in Platform.values if p != 'apple_tv'])
        response = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.waiting.pk,)))
        self.assertContains(response, 'Waiting for its owner')
        self.assertContains(response, f'href="{PAGE}"')

    def test_it_stays_in_the_sidebar(self):
        self.assertIn('stationplatformsettings', sidebar_lists())


class MetadataCategoriesTests(TestCase):
    def setUp(self):
        self.category = StationMetadataFetchCategories.objects.create(slug='shoutcast')
        self.station = make_station('radio-scraper')
        self.scraper = StationsMetadataFetch.objects.create(
            station=self.station, station_metadata_fetch_category=self.category, url='https://example.com/stats')
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))

    def test_no_admin_pages_and_no_sidebar_entry(self):
        for name in ('changelist', 'add'):
            with self.subTest(name), self.assertRaises(NoReverseMatch):
                reverse(f'admin:radio_crestin_stationmetadatafetchcategories_{name}')
        self.assertEqual(self.client.get('/portal/radio_crestin/stationmetadatafetchcategories/').status_code, 404)
        self.assertNotIn('stationmetadatafetchcategories', sidebar_lists())
        self.assertTrue(StationMetadataFetchCategories.objects.filter(slug='shoutcast').exists())  # the data stays

    def test_the_scrapers_list_filters_by_category(self):
        StationsMetadataFetch.objects.create(station=self.station, url='https://example.com/other',
                                             station_metadata_fetch_category=StationMetadataFetchCategories.objects
                                             .create(slug='icecast'))
        listed = self.client.get(reverse('admin:radio_crestin_stationsmetadatafetch_changelist'),
                                 {'station_metadata_fetch_category__id__exact': self.category.pk})
        self.assertEqual([scraper.pk for scraper in listed.context['cl'].result_list], [self.scraper.pk])
        spec = next(spec for spec in listed.context['cl'].filter_specs if str(spec.title) == 'Scraper')
        names = [name for _pk, name in spec.lookup_choices]  # the migrations' categories too, by name
        self.assertEqual(names, sorted(names))
        self.assertTrue({'icecast', 'shoutcast'} <= set(names))

    def test_the_scrapers_still_choose_one(self):
        change = reverse('admin:radio_crestin_stationsmetadatafetch_change', args=(self.scraper.pk,))
        self.assertContains(self.client.get(change), 'shoutcast')
        form = self.client.get(change, {'_edit': '1'})
        self.assertContains(form, f'<option value="{self.category.pk}" selected>shoutcast</option>', html=True)
        other = StationMetadataFetchCategories.objects.create(slug='icecast')
        response = self.client.post(change, {
            'station': self.station.pk, 'station_metadata_fetch_category': other.pk, 'url': 'https://example.com/7.html',
            'priority': 0, 'split_character': ' - ', 'station_name_regex': '', 'artist_regex': '', 'title_regex': '',
        })
        self.assertEqual(response.status_code, 302)
        self.scraper.refresh_from_db()
        self.assertEqual(self.scraper.station_metadata_fetch_category, other)


@override_settings(CACHES=LOCMEM)
class PublicApiDocsTests(TestCase):
    """https://api.radiocrestin.ro/api/v1/docs/#description/introduction: the ingress sends /api to the backend; no
    sign-in, the same document as the admin's API documentation."""

    def test_the_reference_is_public_and_draws_our_schema_with_our_scalar(self):
        response = self.client.get('/api/v1/docs/')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Language'], 'en')
        html = response.content.decode()
        self.assertIn(f'data-url="{reverse("api_schema")}"', html)
        nonce = re.search(r"'nonce-([^']+)'", response['Content-Security-Policy']).group(1)
        self.assertIn(f'<script src="{static("api_docs/vendor/scalar/standalone.js")}" defer nonce="{nonce}">', html)
        self.assertNotRegex(html, r'jsdelivr|unpkg|cdn\.')

    def test_the_schema_is_public(self):
        response = self.client.get(reverse('api_schema'))
        self.assertEqual(response.status_code, 200)
        info = response.json()['info']
        self.assertEqual(info['title'], 'Radio Crestin API')
        self.assertTrue(info['description'])  # Scalar's #description/introduction

    def test_the_admins_api_documentation_reads_the_same_schema(self):
        self.assertEqual([document.url() for document in all_documents()], [reverse('api_schema')])

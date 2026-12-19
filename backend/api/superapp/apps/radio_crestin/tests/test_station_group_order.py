"""A station group's page orders its stations (admin_portal's ordered list: drag or keys, "Save order", "Add station",
"Remove"), and the apps follow every reorder: the `order` column they sort by keeps up with the order people edit,
for a group's stations, a station's streams and its playlist items (utils/apps_order.py)."""
import json

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import StationGroups, StationPlaylistItems, Stations, StationStreams, StationToStationGroup
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                            'LOCATION': 'station-group-order'}}
DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}
STATIONS_IN = 12  # more than a record page's other tables show


def titled(slug, title, **extra):
    station = make_station(slug, **extra)
    Stations.objects.filter(pk=station.pk).update(title=title)
    station.title = title
    return station


def graphql(client, query):
    response = client.get('/graphql', {'query': query})
    return response.json()['data']


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG={'SHOW_TOOLBAR_CALLBACK': lambda request: False})
class StationGroupOrderTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        cls.group = StationGroups.objects.create(name='Muzică', slug='muzica')
        cls.other_group = StationGroups.objects.create(name='Predici', slug='predici')
        cls.stations = [titled(f'grup-{index:02d}', f'Stația {index:02d}') for index in range(STATIONS_IN)]
        cls.rows = [StationToStationGroup.objects.create(station=station, group=cls.group,
                                                         station_to_station_group_order=index)
                    for index, station in enumerate(cls.stations, start=1)]
        cls.elsewhere = StationToStationGroup.objects.create(station=cls.stations[0], group=cls.other_group)
        cls.outside = titled('in-afara', 'În afara grupului')

    def setUp(self):
        cache.clear()
        self.client.force_login(self.admin)

    def page(self):
        return self.client.get(reverse('admin:radio_crestin_stationgroups_change', args=(self.group.pk,)))

    def reorder_url(self):
        return reverse('admin:radio_crestin_stationgroups_related_order',
                       args=(self.group.pk, 'station_to_station_groups'))

    def apps_order(self):
        """A group's stations as the website lists them: by each membership's `order` (web stationsInGroup)."""
        cache.clear()
        data = graphql(self.client, '{ station_groups { slug station_to_station_groups { station_id order } } }')
        group = next(found for found in data['station_groups'] if found['slug'] == 'muzica')
        return [row['station_id'] for row in sorted(group['station_to_station_groups'], key=lambda row: row['order'])]

    def test_the_group_page_lists_every_station_in_order_to_drag(self):
        html = self.page().content.decode()
        places = [html.index(f'Stația {index:02d}') for index in range(STATIONS_IN)]
        self.assertEqual(places, sorted(places))  # all of them, in their order
        self.assertIn(self.reorder_url(), html)  # "Save order" posts there
        self.assertIn('el-ordered', html)
        self.assertNotIn('În afara grupului', html)

    def test_who_may_only_view_gets_no_handles_add_or_remove(self):
        viewer = get_user_model().objects.create_user(email='viewer@example.com', password='x')
        get_user_model().objects.filter(pk=viewer.pk).update(is_staff=True, email_verified=timezone.now())
        viewer.user_permissions.set(Permission.objects.filter(
            content_type__app_label='radio_crestin', codename__in=('view_stationgroups', 'view_stationtostationgroup')))
        self.client.force_login(viewer)
        html = self.page().content.decode()
        self.assertIn('Stația 00', html)
        self.assertNotIn(self.reorder_url(), html)
        self.assertNotIn(reverse('admin:radio_crestin_stationtostationgroup_add'), html)
        self.assertNotIn('related/station_to_station_groups/remove/', html)

    def test_save_order_numbers_them_again_and_the_apps_follow(self):
        wanted = [self.rows[2], self.rows[0], self.rows[1], *self.rows[3:]]
        response = self.client.post(self.reorder_url(), {'order': json.dumps([str(row.pk) for row in wanted])})
        self.assertIn(response.status_code, (200, 204, 302))
        saved = StationToStationGroup.objects.filter(group=self.group).order_by('station_to_station_group_order')
        self.assertEqual([row.pk for row in saved], [row.pk for row in wanted])
        self.assertEqual([(row.station_to_station_group_order, row.order) for row in saved][:3],
                         [(1.0, 1), (2.0, 2), (3.0, 3)])  # the apps' column with it
        self.assertEqual(self.apps_order()[:3], [self.stations[2].pk, self.stations[0].pk, self.stations[1].pk])

    def test_another_groups_row_is_refused(self):
        response = self.client.post(self.reorder_url(), {'order': json.dumps([str(self.elsewhere.pk)])})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(StationToStationGroup.objects.get(pk=self.elsewhere.pk).station_to_station_group_order, 0)

    def test_add_station_offers_the_others_and_puts_it_last(self):
        add = reverse('admin:radio_crestin_stationtostationgroup_add') + f'?group={self.group.pk}'
        form = self.client.get(add, **DIALOG).context['adminform'].form
        self.assertEqual(set(form.fields['station'].queryset.values_list('pk', flat=True)),
                         set(Stations.objects.exclude(pk__in=[s.pk for s in self.stations])
                             .values_list('pk', flat=True)))  # a station already in the group isn't offered
        self.client.post(add, {'station': self.outside.pk, 'group': self.group.pk}, **DIALOG)
        added = StationToStationGroup.objects.get(group=self.group, station=self.outside)
        self.assertEqual((added.station_to_station_group_order, added.order), (STATIONS_IN + 1, STATIONS_IN + 1))
        self.assertEqual(self.apps_order()[-1], self.outside.pk)

    def test_remove_takes_them_out_and_the_stations_stay(self):
        remove = reverse('admin:radio_crestin_stationgroups_related_remove',
                         args=(self.group.pk, 'station_to_station_groups'))
        dialog = self.client.get(remove, {'rows': [self.rows[0].pk, self.rows[1].pk]}, **DIALOG)
        self.assertContains(dialog, 'Remove 2 stations?')
        self.client.post(remove, {'rows': [self.rows[0].pk, self.rows[1].pk]}, **DIALOG)
        self.assertFalse(StationToStationGroup.objects.filter(pk__in=[self.rows[0].pk, self.rows[1].pk]).exists())
        self.assertTrue(Stations.objects.filter(pk__in=[self.stations[0].pk, self.stations[1].pk]).count() == 2)
        self.assertTrue(StationToStationGroup.objects.filter(pk=self.elsewhere.pk).exists())  # its other group


@override_settings(CACHES=LOCMEM_CACHE, DEBUG_TOOLBAR_CONFIG={'SHOW_TOOLBAR_CALLBACK': lambda request: False})
class AppsFollowThePartialSavesTests(TestCase):
    """A save that names only the edited order (an ordered list's "Save order") writes the apps' `order` too."""

    def setUp(self):
        cache.clear()
        self.station = make_station('ordine', station_type='playlist')
        self.first = StationStreams.objects.create(station=self.station, stream_url='https://example.com/1.mp3',
                                                   type='direct_stream', station_stream_order=1)
        self.second = StationStreams.objects.create(station=self.station, stream_url='https://example.com/2.mp3',
                                                    type='direct_stream', station_stream_order=2)
        self.old = StationPlaylistItems.objects.create(station=self.station, url='https://example.com/a.mp3',
                                                       playlist_item_order=1)
        self.new = StationPlaylistItems.objects.create(station=self.station, url='https://example.com/b.mp3',
                                                       playlist_item_order=2)

    def apps(self):
        """What the app reads: each stream's and playlist item's `order` (it tries streams by it, lowest first)."""
        cache.clear()
        query = '{ stations { slug station_streams { stream_url order } playlist_items { url order } } }'
        data = graphql(self.client, query)
        station = next(found for found in data['stations'] if found['slug'] == 'ordine')
        return ({row['stream_url']: row['order'] for row in station['station_streams']},
                {row['url']: row['order'] for row in station['playlist_items']})

    def test_streams_and_playlist_items(self):
        self.assertEqual(self.apps(), ({'https://example.com/1.mp3': 1, 'https://example.com/2.mp3': 2},
                                       {'https://example.com/a.mp3': 1, 'https://example.com/b.mp3': 2}))
        self.first.station_stream_order = 3
        self.first.save(update_fields=['station_stream_order'])
        self.old.playlist_item_order = 3
        self.old.save(update_fields=['playlist_item_order'])
        self.assertEqual(self.apps(), ({'https://example.com/1.mp3': 3, 'https://example.com/2.mp3': 2},
                                       {'https://example.com/a.mp3': 3, 'https://example.com/b.mp3': 2}))

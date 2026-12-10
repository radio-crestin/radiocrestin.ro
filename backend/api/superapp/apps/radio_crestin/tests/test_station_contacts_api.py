"""A station's public phone and WhatsApp, both optional, reach /api/v1/stations and GraphQL, and a change
rebuilds the website, which shows them on the station's page."""
import os
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase, override_settings

from ..graphql.rest_endpoints import rounded_timestamp
from ..models import Stations
from ..services import web_deploy
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
APPLY_ASYNC = 'superapp.apps.radio_crestin.tasks.trigger_web_deploy.trigger_web_deploy.apply_async'


@override_settings(CACHES=LOCMEM_CACHE,
                   DEBUG_TOOLBAR_CONFIG={"SHOW_TOOLBAR_CALLBACK": lambda request: False})
class StationContactsApiTests(TestCase):
    def setUp(self):
        cache.clear()
        self.reachable = make_station('reachable', phone='0264 123 456', whatsapp='+40 712 345 678')
        self.quiet = make_station('quiet')

    def contacts(self, stations):
        return {s['slug']: (s['phone'], s['whatsapp']) for s in stations}

    def test_rest_stations_carry_them_empty_when_not_given(self):
        response = self.client.get('/api/v1/stations', {'timestamp': rounded_timestamp()})
        self.assertEqual(self.contacts(response.json()['data']['stations']),
                         {'reachable': ('0264 123 456', '+40 712 345 678'), 'quiet': ('', '')})

    def test_graphql_carries_them(self):
        response = self.client.get('/graphql', {'query': '{ stations { slug phone whatsapp } }'})
        self.assertEqual(self.contacts(response.json()['data']['stations'])['reachable'],
                         ('0264 123 456', '+40 712 345 678'))

    def test_a_new_number_rebuilds_the_website(self):
        with patch.dict(os.environ, {web_deploy.HOOK_URL_ENV: 'https://hook.example/x'}), \
                patch(APPLY_ASYNC) as apply_async, self.captureOnCommitCallbacks(execute=True):
            station = Stations.objects.get(pk=self.quiet.pk)
            station.whatsapp = '0712 345 678'
            station.save()
        self.assertTrue(apply_async.called)

"""Station 0 (Aripi Spre Cer) takes reviews by its id, as every other station does."""

import json

from django.core.cache import cache
from django.test import TestCase, override_settings

from ..models import Reviews
from .helpers import make_station

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'station-zero'}}


@override_settings(CACHES=LOCMEM)
class StationZeroReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = make_station('aripi-spre-cer', id=0)

    def setUp(self):
        cache.clear()

    def post(self, path, body):
        return self.client.post(path, json.dumps(body), content_type='application/json',
                                HTTP_CF_CONNECTING_IP='203.0.113.9')

    def test_a_review_by_station_id_0_is_kept(self):
        response = self.post('/api/v1/reviews/', {'station_id': 0, 'stars': 5, 'user_identifier': 'tv-1'})

        self.assertEqual(response.status_code, 200, response.content)
        self.assertTrue(response.json()['data']['submit_review']['success'])
        self.assertEqual(Reviews.objects.get().station_id, 0)

    def test_a_review_by_station_id_0_is_taken_back(self):
        self.post('/api/v1/reviews/', {'station_id': 0, 'stars': 1, 'user_identifier': 'tv-1'})

        response = self.post('/api/v1/reviews/delete/', {'station_id': 0})

        self.assertTrue(response.json()['data']['delete_review']['success'], response.content)
        self.assertFalse(Reviews.objects.exists())

    def test_neither_an_id_nor_a_slug_is_still_refused(self):
        response = self.post('/api/v1/reviews/', {'stars': 5})

        self.assertFalse(response.json()['data']['submit_review']['success'])

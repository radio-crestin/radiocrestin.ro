"""The share host (asculta.radiocrestin.ro): a station's link sends phones to the stores, a song's link
(`<slug>/melodie/<id>`, shared from the apps) opens the song's page on the website on every device."""
from unittest import mock

from django.test import RequestFactory, SimpleTestCase

from ..views import ShareLinkRedirectView

IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)'
ANDROID = 'Mozilla/5.0 (Linux; Android 14)'
MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'

SERVICE = 'superapp.apps.radio_crestin.views.legacy_views.ShareLinkService'


class ShareLinkRedirectTests(SimpleTestCase):
    def open(self, path, user_agent, share_id='abc'):
        request = RequestFactory().get(f'/{path}', {'s': share_id}, HTTP_USER_AGENT=user_agent)
        with mock.patch(SERVICE) as service:
            service.get_share_link_by_id.return_value = mock.Mock(user=mock.Mock(anonymous_id='owner'))
            response = ShareLinkRedirectView.as_view()(request, station_path=path)
        return response, service

    def test_a_song_opens_its_page_on_every_device_and_counts_the_visit(self):
        for user_agent in (IPHONE, ANDROID, MAC):
            response, service = self.open('radio-gosen/melodie/2558', user_agent)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response['Location'], 'https://www.radiocrestin.ro/radio-gosen/melodie/2558?ref=share')
            service.track_visit.assert_called_once()

    def test_a_station_still_sends_phones_to_the_stores(self):
        response, _ = self.open('radio-gosen', IPHONE)
        self.assertEqual(response['Location'], 'https://apps.apple.com/app/6451270471')
        response, _ = self.open('radio-gosen', ANDROID)
        self.assertEqual(response.status_code, 200)
        response, _ = self.open('radio-gosen', MAC)
        self.assertEqual(response['Location'], 'https://www.radiocrestin.ro/radio-gosen?ref=share')

    def test_a_station_named_like_the_segment_is_no_song(self):
        response, _ = self.open('melodie', IPHONE)
        self.assertEqual(response['Location'], 'https://apps.apple.com/app/6451270471')

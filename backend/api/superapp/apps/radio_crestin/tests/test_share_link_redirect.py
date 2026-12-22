"""The share host (asculta.radiocrestin.ro): a station's link sends phones to the stores, a song's link
(`<slug>/melodie/<id>`, shared from the apps) opens the song's page on the website on every device."""
from html.parser import HTMLParser
from unittest import mock
from urllib.parse import quote, quote_plus

from django.test import RequestFactory, SimpleTestCase
from django.utils.html import escapejs

from ..views import ShareLinkRedirectView

IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)'
ANDROID = 'Mozilla/5.0 (Linux; Android 14)'
MAC = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)'

SERVICE = 'superapp.apps.radio_crestin.views.legacy_views.ShareLinkService'


# What a link can carry to leave an attribute, the script's string or the script itself.
CODE = (
    '"><script>alert(1)</script>',
    '";alert(1);//',
    "';alert(1);//",
    '</script><script>alert(1)</script>',
    '" onclick="alert(1)',
)


class Page(HTMLParser):
    """The page's scripts, its links and every attribute name, as a browser reads them."""

    def __init__(self, response):
        super().__init__()
        self.scripts, self.links, self.attributes, self.in_script = [], [], set(), False
        self.feed(response.content.decode())

    def handle_starttag(self, tag, attrs):
        self.attributes.update(name for name, _ in attrs)
        if tag == 'a':
            self.links.append(dict(attrs)['href'])
        if tag == 'script':
            self.scripts.append('')
            self.in_script = True

    def handle_endtag(self, tag):
        self.in_script = self.in_script and tag != 'script'

    def handle_data(self, data):
        if self.in_script:
            self.scripts[-1] += data


class ShareLinkRedirectTests(SimpleTestCase):
    def open(self, path, user_agent, share_id='abc', **params):
        request = RequestFactory().get(f'/{quote(path)}', {'s': share_id, **params}, HTTP_USER_AGENT=user_agent)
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

    def test_android_gets_the_store_and_the_website(self):
        response, _ = self.open('radio-gosen', ANDROID)
        page = Page(response)
        store = ('market://details?id=com.radiocrestin.radio_crestin&url=radiocrestin%3A%2F%2Fradio-gosen'
                 '&referrer=share')
        self.assertEqual(page.links, [store, 'https://www.radiocrestin.ro/radio-gosen?ref=share'])
        self.assertEqual(len(page.scripts), 1)
        self.assertIn(f'window.location = "{escapejs(store)}"', page.scripts[0])

    def test_code_in_the_link_stays_text_on_the_android_page(self):
        plain = Page(self.open('radio-gosen', ANDROID)[0])
        for code in CODE:
            for path, params in (('radio-gosen', {'ref': code}), (f'radio-gosen{code}', {})):
                with self.subTest(path=path, **params):
                    response, _ = self.open(path, ANDROID, **params)
                    page = Page(response)
                    self.assertEqual(len(page.scripts), 1)
                    self.assertEqual(page.attributes, plain.attributes)
                    self.assertEqual(len(page.links), 2)
                    self.assertNotIn('alert(1)', response.content.decode())

    def test_code_in_the_link_stays_in_the_redirect(self):
        for code in CODE:
            response, _ = self.open(f'radio-gosen{code}', MAC, ref=code)
            self.assertEqual(
                response['Location'], f'https://www.radiocrestin.ro/{quote("radio-gosen" + code)}?ref={quote_plus(code)}')

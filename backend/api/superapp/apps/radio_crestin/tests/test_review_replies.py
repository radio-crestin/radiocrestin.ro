"""Reviews: the reviewer's optional, private email (taken, checked, never served) and the station's public reply (served
by REST and GraphQL, null when staff hid it), the signal for a new written review, and the staff admin."""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from ..models import Reviews
from ..services import review_replies
from ..services.review_service import INVALID_EMAIL_MESSAGE, ReviewService, review_written
from .helpers import make_station

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'review-replies'}}
EMAIL = 'ascultator@exemplu.test'
SUBMIT = '''mutation($input: SubmitReviewInput!) { submit_review(input: $input) {
  ... on SubmitReviewResponse { success message review { id station_reply station_reply_at } } } }'''
LIST = '''query { reviews(station_slug: "reviewed") { id message station_reply station_reply_at } }'''


def now_timestamp() -> int:
    return int(timezone.now().timestamp() // 10) * 10


@override_settings(CACHES=LOCMEM)
class ReviewApiTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.station = make_station('reviewed')
        cls.owner_login = get_user_model().objects.create_user(email='proprietar@exemplu.test', password='x')

    def setUp(self):
        cache.clear()

    def post_review(self, ip='203.0.113.7', **body):
        return self.client.post('/api/v1/reviews/', json.dumps({'station_slug': 'reviewed', 'stars': 5, **body}),
                                content_type='application/json', HTTP_CF_CONNECTING_IP=ip)

    def graphql(self, query, variables=None, ip='203.0.113.7'):
        response = self.client.post('/graphql', json.dumps({'query': query, 'variables': variables or {}}),
                                    content_type='application/json', HTTP_CF_CONNECTING_IP=ip)
        if response.status_code == 302:  # queries are redirected to GET for the CDN
            cache.clear()
            response = self.client.get(response['Location'])
        return response.json()['data']

    def review(self, **fields) -> Reviews:
        fields.setdefault('ip_address', '198.51.100.9')
        return Reviews.objects.create(station=self.station, stars=fields.pop('stars', 4), **fields)

    def list_reviews(self):
        response = self.client.get('/api/v1/reviews', {'station_slug': 'reviewed', 'timestamp': now_timestamp()})
        self.assertEqual(response.status_code, 200)
        return response


class ReviewerEmailTests(ReviewApiTestCase):
    def test_an_old_client_without_email_still_reviews(self):
        response = self.post_review(message='Frumos')
        self.assertEqual(response.status_code, 200)
        result = response.json()['data']['submit_review']
        self.assertTrue(result['success'])
        self.assertIsNone(result['review']['station_reply'])
        self.assertEqual(Reviews.objects.get().email, '')

    def test_the_email_is_kept_and_never_served(self):
        response = self.post_review(message='Frumos', email=f'  {EMAIL} ')
        self.assertTrue(response.json()['data']['submit_review']['success'])
        self.assertNotIn(EMAIL, response.content.decode())
        review = Reviews.objects.get()
        self.assertEqual(review.email, EMAIL)
        review_replies.upsert(review, 'Mulțumim!', self.owner_login)

        self.assertNotIn(EMAIL, self.list_reviews().content.decode())
        stations = self.client.get('/api/v1/stations', {'timestamp': now_timestamp(), 'include_reviews': 'true'})
        self.assertEqual(stations.json()['data']['stations'][0]['reviews'][0]['station_reply'], 'Mulțumim!')
        self.assertNotIn(EMAIL, stations.content.decode())
        self.assertNotIn(EMAIL, json.dumps(self.graphql(LIST)))

    def test_an_update_without_email_keeps_the_one_given_before(self):
        self.post_review(message='Frumos', email=EMAIL)
        self.post_review(message='Foarte frumos')
        self.post_review(message='Foarte frumos!', email='')
        self.assertEqual(Reviews.objects.get().email, EMAIL)

    def test_only_the_device_that_wrote_the_review_replaces_its_address(self):
        self.post_review(message='Frumos', email=EMAIL, user_identifier='device-a')
        # Someone else behind the same IP: no device, another device, or first taking the device's place.
        self.post_review(message='Frumos', email='intrus@exemplu.test')
        self.post_review(message='Frumos', email='intrus@exemplu.test', user_identifier='device-b')
        self.assertEqual(Reviews.objects.get().user_identifier, 'device-a')
        self.post_review(message='Frumos', email='intrus@exemplu.test', user_identifier='device-b')
        self.assertEqual(Reviews.objects.get().email, EMAIL)
        # The reviewer's own device may change it.
        self.post_review(message='Frumos', email='nou@exemplu.test', user_identifier='device-a')
        self.assertEqual(Reviews.objects.get().email, 'nou@exemplu.test')

    def test_the_device_id_is_never_served(self):
        response = self.post_review(message='Frumos', email=EMAIL, user_identifier='device-secret')
        self.assertNotIn('device-secret', response.content.decode())
        self.assertIsNone(response.json()['data']['submit_review']['review']['user_identifier'])
        self.assertEqual(Reviews.objects.get().user_identifier, 'device-secret')
        # Someone else behind the same IP gets no echo of the stored id either.
        other = self.post_review(message='Frumos', user_identifier='device-b')
        self.assertNotIn('device-secret', other.content.decode())
        self.assertNotIn('device-secret', self.list_reviews().content.decode())
        listed = self.graphql('''query { reviews(station_slug: "reviewed") { id user_identifier } }''')
        self.assertEqual(listed['reviews'][0]['user_identifier'], None)
        stations = self.client.get('/api/v1/stations', {'timestamp': now_timestamp(), 'include_reviews': 'true'})
        self.assertNotIn('device-secret', stations.content.decode())

    def test_reviews_with_an_email_are_limited_per_ip(self):
        answers = [self.post_review(message=f'Mesaj {index}', email=EMAIL, ip='198.51.100.50')
                   for index in range(11)]
        results = [answer.json()['data']['submit_review'] for answer in answers]
        self.assertEqual([result['success'] for result in results], [True] * 10 + [False])
        self.assertEqual(results[-1]['message'], 'Too many requests; try again later.')
        # Without an email the same IP still reviews.
        self.assertTrue(self.post_review(message='Fără adresă', ip='198.51.100.50').json()['data']['submit_review'][
            'success'])

    def test_a_review_without_an_address_takes_one(self):
        self.post_review(message='Frumos', user_identifier='device-a')
        self.post_review(message='Frumos', email=EMAIL)
        self.assertEqual(Reviews.objects.get().email, EMAIL)

    def test_an_address_that_is_not_one_is_refused_with_400_and_nothing_is_saved(self):
        for wrong in ('nu-e-adresa', 'a@b', f'{"x" * 250}@exemplu.test', 42):
            response = self.post_review(message='Frumos', email=wrong)
            self.assertEqual(response.status_code, 400, wrong)
            self.assertEqual(response.json(), {'error': INVALID_EMAIL_MESSAGE, 'field': 'email'})
            # A browser on the website (another origin) can read why.
            self.assertEqual(response['Access-Control-Allow-Origin'], '*')
        self.assertFalse(Reviews.objects.exists())

    def test_graphql_refuses_an_address_that_is_not_one(self):
        result = self.graphql(SUBMIT, {'input': {'station_slug': 'reviewed', 'stars': 5, 'email': 'nu-e-adresa'}})
        self.assertEqual(result['submit_review']['success'], False)
        self.assertEqual(result['submit_review']['message'], INVALID_EMAIL_MESSAGE)
        self.assertFalse(Reviews.objects.exists())
        result = self.graphql(SUBMIT, {'input': {'station_slug': 'reviewed', 'stars': 5, 'email': EMAIL}})
        self.assertTrue(result['submit_review']['success'])
        self.assertEqual(Reviews.objects.get().email, EMAIL)


class ReviewPagesTests(ReviewApiTestCase):
    def test_a_station_s_reviews_come_in_pages_newest_first_with_their_replies(self):
        made = [self.review(message=f'Recenzia {index}', ip_address=f'198.51.100.{index + 1}') for index in range(5)]
        review_replies.upsert(made[4], 'Mulțumim!', self.owner_login)

        def page(**params):
            response = self.client.get('/api/v1/reviews', {'station_id': self.station.pk, 'timestamp': now_timestamp(),
                                                           **params})
            return response.json()['data']['reviews']

        first = page(limit=2, offset=0)
        self.assertEqual([review['message'] for review in first], ['Recenzia 4', 'Recenzia 3'])
        self.assertEqual(first[0]['station_reply'], 'Mulțumim!')
        self.assertEqual([review['message'] for review in page(limit=2, offset=4)], ['Recenzia 0'])
        self.assertEqual(len(page(limit='x', offset='-1')), 5)  # not numbers: ignored
        self.assertEqual(len(page()), 5)


class StationReplyApiTests(ReviewApiTestCase):
    def test_the_reply_is_served_and_null_once_hidden(self):
        review = self.review(message='Frumos')
        self.assertEqual(self.list_reviews().json()['data']['reviews'][0]['station_reply'], None)
        review_replies.upsert(review, 'Mulțumim!\nVă așteptăm.', self.owner_login)
        review.refresh_from_db()

        cache.clear()  # the 10-second window's Redis copy
        served = self.list_reviews().json()['data']['reviews'][0]
        self.assertEqual(served['station_reply'], 'Mulțumim!\nVă așteptăm.')
        self.assertEqual(served['station_reply_at'], review.station_reply_at.isoformat())
        self.assertEqual(self.graphql(LIST)['reviews'][0]['station_reply'], 'Mulțumim!\nVă așteptăm.')

        review_replies.hide(review)
        cache.clear()
        served = self.list_reviews().json()['data']['reviews'][0]
        self.assertEqual((served['station_reply'], served['station_reply_at']), (None, None))
        self.assertEqual(self.graphql(LIST)['reviews'][0]['station_reply'], None)
        review_replies.show(review)
        self.assertEqual(self.graphql(LIST)['reviews'][0]['station_reply'], 'Mulțumim!\nVă așteptăm.')

    def test_the_reviewer_editing_keeps_the_reply_and_the_reply_keeps_the_review_s_edit_time(self):
        self.post_review(message='Frumos')
        review = Reviews.objects.get()
        edited = review.updated_at
        review_replies.upsert(review, 'Mulțumim!', self.owner_login)
        review.refresh_from_db()
        self.assertEqual(review.updated_at, edited)

        response = self.post_review(message='Foarte frumos', stars=4)
        self.assertEqual(response.json()['data']['submit_review']['review']['station_reply'], 'Mulțumim!')
        review.refresh_from_db()
        self.assertEqual((review.message, review.station_reply), ('Foarte frumos', 'Mulțumim!'))

    def test_replies_are_checked(self):
        review = self.review(message='Frumos')
        for text, code in (('   ', 'empty'), ('x' * 2001, 'too_long')):
            with self.assertRaises(review_replies.ReplyRefused) as refused:
                review_replies.upsert(review, text, self.owner_login)
            self.assertEqual(refused.exception.code, code)
        self.assertTrue(review_replies.upsert(review, ' Mulțumim!\r\nPe curând ', self.owner_login))
        self.assertEqual(review.station_reply, 'Mulțumim!\nPe curând')
        self.assertFalse(review_replies.upsert(review, 'Mulțumim!\nPe curând', self.owner_login))
        review_replies.hide(review)
        with self.assertRaises(review_replies.ReplyRefused):
            review_replies.upsert(review, 'Altceva', self.owner_login)
        with self.assertRaises(review_replies.ReplyRefused):
            review_replies.delete(review)
        review_replies.show(review)
        self.assertTrue(review_replies.delete(review))
        review.refresh_from_db()
        self.assertEqual((review.station_reply, review.station_reply_at, review.station_reply_by), ('', None, None))


class ReviewWrittenSignalTests(ReviewApiTestCase):
    def setUp(self):
        super().setUp()
        self.written = []
        review_written.connect(self.record, dispatch_uid='test-review-written')
        self.addCleanup(review_written.disconnect, dispatch_uid='test-review-written')

    def record(self, sender, review, **kwargs):
        self.written.append(review.message)

    def upsert(self, **fields):
        ReviewService.upsert(station_id=self.station.pk, ip_address='203.0.113.7', stars=fields.pop('stars', 5),
                             **fields)

    def test_only_a_review_s_first_message_counts(self):
        self.upsert()  # stars only
        self.upsert(message='Frumos')  # its first message
        self.upsert(message='Foarte frumos')  # an edit
        self.upsert(message='Altul', song_id=None, stars=3)
        ReviewService.upsert(station_id=self.station.pk, ip_address='198.51.100.1', stars=5, message='Nou')
        self.assertEqual(self.written, ['Frumos', 'Nou'])


class ReviewAdminTests(ReviewApiTestCase):
    def setUp(self):
        super().setUp()
        self.staff = get_user_model().objects.create_superuser(email='staff@exemplu.test', password='x')
        self.client.force_login(self.staff)
        self.reviewed = self.review(message='Frumos', email=EMAIL)
        review_replies.upsert(self.reviewed, 'Mulțumim pentru ascultare!', self.owner_login)
        self.url = reverse('admin:radio_crestin_reviews_change', args=(self.reviewed.pk,))

    def test_the_record_page_shows_the_reply_who_wrote_it_and_the_email(self):
        page = self.client.get(self.url).content.decode()
        self.assertIn('Mulțumim pentru ascultare!', page)
        self.assertNotIn('&lt;p&gt;', page)
        self.assertIn('proprietar@exemplu.test', page)
        self.assertIn(EMAIL, page)
        self.assertIn(reverse('admin:radio_crestin_reviews_hide_station_reply', args=(self.reviewed.pk,)), page)

    def test_people_who_only_view_reviews_never_see_the_email(self):
        viewer = get_user_model().objects.create_user(email='viewer@exemplu.test', password='x')
        viewer.is_staff = True
        viewer.save()
        viewer.user_permissions.add(Permission.objects.get(codename='view_reviews'))
        self.client.force_login(viewer)
        page = self.client.get(self.url)
        self.assertEqual(page.status_code, 200)
        self.assertNotIn(EMAIL, page.content.decode())
        self.assertNotContains(page, reverse('admin:radio_crestin_reviews_hide_station_reply',
                                             args=(self.reviewed.pk,)))
        listing = self.client.get(reverse('admin:radio_crestin_reviews_changelist'))
        self.assertNotIn(EMAIL, listing.content.decode())

    def test_exports_leave_the_email_out(self):
        from ..admin.reviews import ReviewResource

        self.assertNotIn('email', [field.column_name for field in ReviewResource().get_export_fields()])
        self.assertIn('station_reply', [field.column_name for field in ReviewResource().get_export_fields()])

    def test_hide_and_show_the_reply(self):
        hide = reverse('admin:radio_crestin_reviews_hide_station_reply', args=(self.reviewed.pk,))
        show = reverse('admin:radio_crestin_reviews_show_station_reply', args=(self.reviewed.pk,))
        self.assertContains(self.client.get(hide), 'Hide reply?')
        self.client.post(hide, {'confirm': 'yes'})
        self.reviewed.refresh_from_db()
        self.assertIsNotNone(self.reviewed.station_reply_hidden_at)
        page = self.client.get(self.url).content.decode()
        self.assertIn(show, page)
        self.assertNotIn(hide, page)

        self.client.post(show, {'confirm': 'yes'})
        self.reviewed.refresh_from_db()
        self.assertIsNone(self.reviewed.station_reply_hidden_at)
        # Nothing to show: refused, nothing changes.
        self.client.post(show, {'confirm': 'yes'})
        self.reviewed.refresh_from_db()
        self.assertIsNone(self.reviewed.station_reply_hidden_at)

    def test_the_replied_and_not_replied_tabs(self):
        self.review(message='Fără răspuns', ip_address='198.51.100.10')
        changelist = reverse('admin:radio_crestin_reviews_changelist')
        replied = self.client.get(changelist, {'view': 'replied'}).content.decode()
        self.assertIn('Frumos', replied)
        self.assertNotIn('Fără răspuns', replied)
        not_replied = self.client.get(changelist, {'view': 'not-replied'}).content.decode()
        self.assertIn('Fără răspuns', not_replied)
        self.assertNotIn('>Frumos<', not_replied)

    def test_a_review_without_a_reply_offers_no_reply_action(self):
        other = self.review(message='Fără răspuns', ip_address='198.51.100.10')
        page = self.client.get(reverse('admin:radio_crestin_reviews_change', args=(other.pk,))).content.decode()
        self.assertNotIn(reverse('admin:radio_crestin_reviews_hide_station_reply', args=(other.pk,)), page)
        self.assertIn('No reply yet.', page)

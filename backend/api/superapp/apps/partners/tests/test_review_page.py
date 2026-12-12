"""A review's page as one conversation (radio_crestin admin/review_page.py), the station owner's and staff's: the card
(who, the station and song chips, the stars, the message, the reply's band or the mail composer) and the rail (the
next unopened review, newer and older keeping the list, the station's rating, the listener's other reviews by its
device, never shown). The user, of the review page: "design this better"."""
import re
from datetime import timedelta
from urllib.parse import quote

from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Reviews
from superapp.apps.radio_crestin.services import review_replies

from .test_reviews import ReviewsTestCase, change, changelist

DEVICE = 'device-secret-t6'


class ReviewPageTestCase(ReviewsTestCase):
    def dated(self, hours_ago, **fields) -> Reviews:
        review = self.review(**fields)
        Reviews.objects.filter(pk=review.pk).update(created_at=timezone.now() - timedelta(hours=hours_ago))
        review.refresh_from_db()
        return review

    def page(self, review, query='') -> str:
        response = self.client.get(change(review) + query)
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def rail(self, page) -> str:
        return page[page.index('class="review-nav"'):]


class CardTests(ReviewPageTestCase):
    def test_the_card_names_who_the_station_the_song_and_the_stars(self):
        review = self.review(message='Mesajul ascultătorului', song=self.song, stars=4)
        page = self.page(review)
        card = page[page.index('class="review-card"'):page.index('id="review-reply"')]
        for text in ('Anonymous listener', 'Radio Exemplu', 'Cântarea nouă', 'Grupul Exemplu', '★★★★', '4 of 5',
                     'Mesajul ascultătorului'):
            self.assertIn(text, card)
        self.assertNotIn('review-chip-sub', self.page(self.review(message='Fără melodie', ip='198.51.100.2')))

    def test_stars_only_say_so(self):
        self.assertIn('Stars only, no message', self.page(self.review(stars=3)))

    def test_the_box_is_a_mail_composer(self):
        page = self.page(self.review(message='Frumos'))
        composer = page[page.index('data-partner-reply'):]
        self.assertIn('data-partner-grow', composer)
        self.assertIn('Reply as <strong>Radio Exemplu</strong>', page)
        bar = composer[composer.index('partner-composer-bar'):]
        self.assertLess(bar.index('Your reply will appear publicly'), bar.index('Publish reply'))  # the note left, the button
        self.assertIn('data-partner-count', bar)


class NavigationTests(ReviewPageTestCase):
    def test_newer_and_older_follow_the_list_and_keep_its_filters(self):
        newest, middle, oldest = (self.dated(hours, message=f'Mesaj {hours}', ip=f'198.51.100.{hours}')
                                  for hours in (1, 2, 3))
        self.dated(0, message='Al altcuiva', station=self.other)  # another owner's: never a neighbour
        filters = 'view=unanswered&station=%d' % self.station.pk
        rail = self.rail(self.page(middle, f'?_changelist_filters={quote(filters)}'))
        kept = f'?_changelist_filters={quote(filters, safe="")}'
        self.assertIn(f'href="{change(newest)}{kept}"', rail.replace('&amp;', '&'))
        self.assertIn(f'href="{change(oldest)}{kept}"', rail.replace('&amp;', '&'))
        self.assertIn(f'href="{changelist()}?{filters}"', rail.replace('&amp;', '&'))  # back to the list as it was
        ends = self.rail(self.page(newest))
        self.assertIn('aria-disabled="true"', ends)
        self.assertIn(change(middle), ends)

    def test_the_next_unopened_review_comes_first(self):
        unopened = self.dated(5, message='Nedeschisă', ip='198.51.100.5')
        self.dated(4, stars=2, ip='198.51.100.4')  # stars only: nothing to open
        here = self.dated(1, message='Aici', ip='198.51.100.1')
        rail = self.rail(self.page(here))
        self.assertIn('Next unopened', rail)
        self.assertIn(f'href="{change(unopened)}"', rail)
        self.assertIn('One more unopened review', rail)
        self.page(unopened)
        done = self.rail(self.page(here))
        self.assertIn('No unopened reviews left.', done)
        self.assertNotIn('Next unopened', done)


    def test_the_rail_costs_the_same_with_more_reviews(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        here = self.dated(5, message='Aici', user_identifier=DEVICE)

        def queries():
            self.page(here)  # warm: the sidebar's counts are cached
            with CaptureQueriesContext(connection) as found:
                self.page(here)
            return len(found)

        few = queries()
        for hours in range(10):
            self.dated(hours, message=f'Mesaj {hours}', ip=f'198.51.100.{hours + 10}', user_identifier=DEVICE)
        self.assertEqual(queries(), few)


class StationAndListenerTests(ReviewPageTestCase):
    def test_the_station_s_average_and_its_reviews(self):
        here = self.review(message='Frumos', stars=5)
        self.review(stars=3, ip='198.51.100.2')
        self.review(stars=1, ip='198.51.100.3', verified=False)  # not public: not counted
        self.review(self.kids, stars=1, ip='198.51.100.4')  # another station
        rail = self.rail(self.page(here))
        station = rail[rail.index('review-rail-station'):]
        self.assertIn('<strong>4.0</strong>', station)
        self.assertIn('2 reviews', station)
        self.assertIn(f'{changelist()}?station={self.station.pk}&amp;view=all', station)

    def test_the_owner_is_never_offered_the_listener_s_other_reviews(self):
        """The user: the listener's other reviews are staff's only."""
        here = self.review(message='Frumos', user_identifier=DEVICE)
        self.review(self.kids, message='Tot eu', ip='198.51.100.2', user_identifier=DEVICE)
        page = self.page(here)
        for absent in (DEVICE, 'review-rail-listener', 'other review', 'listener='):
            self.assertNotIn(absent, page)

    def test_the_owner_s_list_ignores_a_listener_filter(self):
        here = self.review(message='Frumos', user_identifier=DEVICE)
        self.review(message='Altcineva', ip='198.51.100.2', user_identifier='another-device')
        response = self.client.get(changelist(listener=here.pk, view='all'), follow=True)
        self.assertEqual(response.status_code, 200)
        listed = response.content.decode()
        self.assertIn('Altcineva', listed)  # not filtered by the listener: the parameter means nothing here
        self.assertNotIn(DEVICE, listed)


class StaffPageTests(ReviewPageTestCase):
    """Staff's review page: the same card (the reply read only) and rail, their own fields in the rail."""

    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x'))

    def staff_page(self, review) -> str:
        response = self.client.get(reverse('admin:radio_crestin_reviews_change', args=(review.pk,)))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_the_card_then_the_rail_with_staff_s_fields(self):
        older = self.dated(3, message='Mai veche', ip='198.51.100.3')
        review = self.dated(1, message='Mesajul ascultătorului', email='ascultator@exemplu.test',
                            user_identifier=DEVICE, ip='198.51.100.77')
        review_replies.upsert(review, 'Răspunsul stației', self.partner.user)
        page = self.staff_page(review)
        main = page[page.index('class="el-record-main"'):page.index('class="el-record-rail"')]
        rail = page[page.index('class="el-record-rail"'):]
        self.assertEqual(page.count('Mesajul ascultătorului'), 1)  # in the card only, not again as a field
        for text in ('review-card', 'Răspunsul stației'):
            self.assertIn(text, main)
        self.assertNotIn('data-partner-reply', page)  # staff never write the station's reply
        for text in ('review-nav', reverse('admin:radio_crestin_reviews_change', args=(older.pk,)),
                     f'station__id__exact={self.station.pk}', '198.51.100.77', 'ascultator@exemplu.test', DEVICE,
                     self.partner.user.email):
            self.assertIn(text, rail)
        self.assertLess(rail.index('review-nav'), rail.index('198.51.100.77'))  # where to go first, the fields after

    def test_staff_see_the_listener_s_other_reviews(self):
        review = self.review(message='Frumos', user_identifier=DEVICE)
        self.review(self.kids, message='Tot eu', ip='198.51.100.2', user_identifier=DEVICE)
        self.review(self.other, message='Tot eu, la alt radio', ip='198.51.100.3', user_identifier=DEVICE)
        self.review(message='Altcineva', ip='198.51.100.4', user_identifier='another-device')
        rail = self.staff_page(review)
        rail = rail[rail.index('class="el-record-rail"'):]
        self.assertIn('2 other reviews by this listener', rail)  # every station's, for staff
        url = reverse('admin:radio_crestin_reviews_changelist') + f'?q={DEVICE}'
        self.assertIn(f'href="{url}"', rail)
        listed = self.client.get(url).content.decode()
        for text in ('Tot eu', 'la alt radio'):
            self.assertIn(text, listed)
        self.assertNotIn('Altcineva', listed)
        first = self.review(message='Prima', ip='198.51.100.5', user_identifier='new-device')
        self.assertIn("This listener&#x27;s first review.", self.staff_page(first))
        self.assertNotIn('review-rail-listener', self.staff_page(self.review(message='Fără', ip='198.51.100.6')))

    def test_no_reply_yet_and_the_edit_form_keeps_the_message(self):
        review = self.review(message='Fără răspuns')
        self.assertIn('No reply yet.', self.staff_page(review))
        form = self.client.get(reverse('admin:radio_crestin_reviews_change', args=(review.pk,)) + '?_edit=1')
        self.assertTrue(re.search(r'name="message"', form.content.decode()))

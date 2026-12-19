"""A station owner's unopened reviews: opening a review's page in the admin marks it (once; not staff, not the
list, not the browser's prefetch), the count per owner behind the sidebar's "Reviews" badge (cached, counted again
when a review arrives or is opened), the "Unopened" view first while there are any, the marked rows, and the
migration that leaves the earlier reviews unopened (they count from day one)."""
import importlib
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Reviews, Stations

from .. import badges
from ..services import reviews
from .helpers import producer_agreement
from .test_reviews import ReviewsTestCase, change, changelist


class UnopenedTestCase(ReviewsTestCase):
    def written(self, station=None, ip=None, **fields):
        self.ips = getattr(self, 'ips', 0) + 1
        return self.review(station, ip=ip or f'198.51.100.{self.ips}', message=fields.pop('message', 'Frumos'),
                           **fields)

    def badge(self, user=None) -> int:
        request = RequestFactory().get('/portal/')
        request.user = user or self.partner.user
        return badges.unopened_reviews(request)


class OpeningTests(UnopenedTestCase):
    def test_opening_the_page_marks_it_once(self):
        review = self.written()
        self.assertEqual(self.client.get(change(review)).status_code, 200)
        review.refresh_from_db()
        first = review.owner_opened_at
        self.assertIsNotNone(first)
        with CaptureQueriesContext(connection) as queries:
            self.client.get(change(review))
        self.assertFalse([q for q in queries.captured_queries if q['sql'].startswith('UPDATE "reviews"')])
        review.refresh_from_db()
        self.assertEqual(review.owner_opened_at, first)

    def test_staff_opening_it_dont(self):
        review = self.written()
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_reviews_change', args=(review.pk,))).status_code,
                         200)
        self.assertEqual(self.client.get(change(review)).status_code, 403)
        review.refresh_from_db()
        self.assertIsNone(review.owner_opened_at)

    def test_the_list_and_the_browser_s_prefetch_dont(self):
        review = self.written()
        self.client.get(changelist())
        self.assertEqual(self.client.get(change(review), HTTP_SEC_PURPOSE='prefetch').status_code, 503)
        review.refresh_from_db()
        self.assertIsNone(review.owner_opened_at)
        self.client.get(change(review))
        self.assertEqual(self.client.get(change(review), HTTP_SEC_PURPOSE='prefetch').status_code, 200)

    def test_another_owner_s_review_stays_unopened(self):
        theirs = self.written(self.other)
        self.assertEqual(self.client.get(change(theirs)).status_code, 404)
        theirs.refresh_from_db()
        self.assertIsNone(theirs.owner_opened_at)


class CountTests(UnopenedTestCase):
    def test_the_count_is_the_owner_s_public_written_unopened_reviews(self):
        self.written()
        self.written(self.kids)
        self.written(message='')  # stars only: nothing to open
        self.written(message='Neverificat', verified=False)
        self.written(self.other)
        opened = self.written()
        self.client.get(change(opened))
        disabled = Stations.objects.get(pk=self.kids.pk)
        self.assertEqual(self.badge(), 2)
        reviews.forget_unopened(self.agreement.owner_id)
        Stations.objects.filter(pk=disabled.pk).update(disabled=True)
        self.assertEqual(self.badge(), 1)
        self.assertEqual(reviews.unopened_count(self.other.owner), 1)

    def test_no_count_for_producers_and_staff(self):
        self.written()
        producer = self.ready_partner(producer_agreement())
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.assertEqual((self.badge(producer.user), self.badge(staff)), (0, 0))

    def test_counted_once_then_kept_until_a_review_arrives_or_is_opened(self):
        first = self.written()
        self.assertEqual(self.badge(), 1)
        with self.assertNumQueries(0):
            self.assertEqual(self.badge(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            self.written(self.kids)
        self.assertEqual(self.badge(), 2)
        self.client.get(change(first))
        self.assertEqual(self.badge(), 1)
        with self.captureOnCommitCallbacks(execute=True):
            Reviews.objects.get(pk=first.pk).delete()
            Reviews.objects.filter(station=self.kids).delete()
        self.assertEqual(self.badge(), 0)

    def test_a_reply_doesn_t_count_again(self):
        review = self.written()
        self.badge()
        from superapp.apps.radio_crestin.services import review_replies

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        self.assertEqual(callbacks, [])


class ListTests(UnopenedTestCase):
    def test_unopened_first_while_there_are_any_then_all(self):
        unopened = self.written(message='Necitită')
        self.written(message='')
        page = self.client.get(changelist()).content.decode()
        self.assertIn('Necitită', page)
        self.assertNotIn('Stars only', page)
        self.assertIn('el-notif-dot', page)
        self.assertIn('?view=all', page)  # "All" stays a click away
        self.assertIn('Stars only', self.client.get(changelist(view='all')).content.decode())

        self.client.get(change(unopened))
        page = self.client.get(changelist()).content.decode()
        self.assertIn('Necitită', page)
        self.assertIn('Stars only', page)
        self.assertNotIn('el-notif-dot', page)

    def test_the_list_s_queries_don_t_grow_with_its_rows(self):
        self.written()
        self.client.get(changelist(view='all'))  # the settings' caches warm up
        with CaptureQueriesContext(connection) as few:
            self.client.get(changelist(view='all'))
        for _ in range(8):
            self.written(self.kids)
        self.client.get(changelist(view='all'))  # the sidebar's counts, kept a while, count the new rows once
        with CaptureQueriesContext(connection) as many:
            self.client.get(changelist(view='all'))
        self.assertEqual(len(many), len(few))


class ReviewColumnTests(UnopenedTestCase):
    """The user: "make sure that the recenzie column width is a bit bigger"."""

    def test_the_review_column_takes_the_room_and_wraps_its_text(self):
        long = 'Un mesaj lung despre stație. ' * 12
        self.written(message=long.strip(), song=self.song)
        page = self.client.get(changelist(view='all')).content.decode()
        self.assertNotIn('column-song_name', page)  # the song is in the review's cell
        self.assertIn('Cântarea nouă', page)
        self.assertIn('partners/reviews.css', page)
        self.assertIn('column-review_cell', page)
        self.assertIn('class="partner-review-text', page)
        self.assertIn(long.strip(), page)  # whole: the stylesheet stops it at 3 lines
        from django.contrib.staticfiles import finders

        with open(finders.find('partners/reviews.css')) as stylesheet:
            css = stylesheet.read()
        for rule in ('.field-review_cell', '-webkit-line-clamp: 3', 'white-space: normal'):
            self.assertIn(rule, css)
        # The room: the theme's primary column (admin_portal ui/table.py), the stars line and 3 lines of message.
        self.assertIn('has-primary el-dt-lines-4', page)
        self.assertRegex(page, r'<th[^>]*class="[^"]*column-review_cell[^"]*is-primary')

    def test_the_list_loads_in_full_for_its_stylesheet(self):
        from ..admin.partner_reviews import PartnerReviewAdmin

        self.assertFalse(PartnerReviewAdmin.ui_boost)


class MigrationTests(UnopenedTestCase):
    def test_the_migration_leaves_every_existing_review_unopened(self):
        """The user's choice: the earlier written reviews count from day one (no backfill)."""
        migration = importlib.import_module('superapp.apps.radio_crestin.migrations.0095_review_owner_opened_at')
        self.assertEqual([type(operation).__name__ for operation in migration.Migration.operations],
                         ['AddField', 'AlterField'])
        old = self.written()
        Reviews.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=400))
        self.written()
        self.assertEqual(self.badge(), 2)

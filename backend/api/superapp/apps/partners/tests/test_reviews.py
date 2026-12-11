"""The portal's reviews: the owner sees its stations' public reviews (and only those), filters them, replies, edits and
deletes the reply; the reviewer gets the reply by email at most every 10 minutes; the owner gets each new written
review by email (switch in "Contul meu", 20 a day at most)."""
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Artists, Reviews, Songs
from superapp.apps.radio_crestin.services import review_replies
from superapp.apps.radio_crestin.services.review_service import ReviewService

from ..models import PartnerAccount
from ..services import reviews
from .helpers import PortalTestCase, producer_agreement, station_agreement

EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
REPLY_EMAIL = 'superapp.apps.partners.tasks.reviews.send_reply_email.apply_async'
OWNER_EMAIL = 'superapp.apps.partners.tasks.reviews.send_new_review_email.delay'
LISTENER = 'ascultator@exemplu.test'


class ReviewsTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        with patch(EMAILS):
            self.partner = self.onboard(station_agreement('radio-exemplu', 'radio-exemplu-kids'))
        self.client.get(reverse('partners:home'))  # the first page after the steps marks them done
        self.partner.refresh_from_db()
        self.station, self.kids = sorted(self.agreement.owner.stations.all(), key=lambda station: station.slug)
        self.other = station_agreement('alt-radio', email='alt@exemplu.test').owner.stations.get()
        artist = Artists.objects.create(name='Grupul Exemplu')
        self.song = Songs.objects.create(name='Cântarea nouă', artist=artist)

    def review(self, station=None, ip='198.51.100.1', **fields) -> Reviews:
        fields.setdefault('stars', 5)
        return Reviews.objects.create(station=station or self.station, ip_address=ip, **fields)


class ReviewsPageTests(ReviewsTestCase):
    def test_the_owner_sees_its_stations_public_reviews_only(self):
        self.review(message='Mesaj de pe stația mea')
        self.review(self.kids, message='Mesaj pentru copii', song=self.song)
        self.review(message='Neverificat', ip='198.51.100.2', verified=False)
        self.review(self.other, message='Al altcuiva')
        page = self.client.get(reverse('partners:reviews'))
        self.assertContains(page, 'Mesaj de pe stația mea')
        self.assertContains(page, 'Mesaj pentru copii')
        self.assertContains(page, 'Despre melodia „Cântarea nouă” – Grupul Exemplu')
        self.assertNotContains(page, 'Neverificat')
        self.assertNotContains(page, 'Al altcuiva')
        self.assertContains(page, 'aria-label="5 din 5 stele"')

    def test_another_owner_s_review_or_station_is_a_404(self):
        foreign = self.review(self.other, message='Al altcuiva')
        unverified = self.review(message='Neverificat', ip='198.51.100.2', verified=False)
        for pk in (foreign.pk, unverified.pk):
            self.assertEqual(self.client.get(reverse('partners:review', args=(pk,))).status_code, 404)
            self.assertEqual(self.client.post(reverse('partners:review', args=(pk,)), {'reply': 'Hei'}).status_code,
                             404)
            self.assertEqual(self.client.post(reverse('partners:review_reply_delete', args=(pk,))).status_code, 404)
        self.assertEqual(self.client.get(reverse('partners:reviews'), {'station': self.other.pk}).status_code, 404)
        self.assertEqual(self.client.get(reverse('partners:reviews'), {'song': 999999}).status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.station_reply, '')

    def test_filters_by_station_song_and_without_a_reply(self):
        self.review(message='Despre melodie', song=self.song)
        self.review(self.kids, message='Copiii')
        answered = self.review(message='Cu răspuns', ip='198.51.100.3')
        review_replies.upsert(answered, 'Mulțumim!', self.partner.user)
        self.review(ip='198.51.100.4', stars=3)  # stars only: waits for nothing

        by_song = self.client.get(reverse('partners:reviews'), {'song': self.song.pk})
        self.assertContains(by_song, 'Despre melodie')
        self.assertNotContains(by_song, 'Copiii')
        self.assertContains(by_song, 'Recenziile despre melodia „Cântarea nouă”')

        by_station = self.client.get(reverse('partners:reviews'), {'station': self.kids.pk})
        self.assertContains(by_station, 'Copiii')
        self.assertNotContains(by_station, 'Despre melodie')

        waiting = self.client.get(reverse('partners:reviews'), {'unanswered': '1'})
        self.assertContains(waiting, 'Despre melodie')
        self.assertContains(waiting, 'Copiii')
        self.assertNotContains(waiting, 'Cu răspuns')
        self.assertNotContains(waiting, 'Doar stele')
        self.assertEqual([tab['count'] for tab in waiting.context['tabs']], [4, 2])

    def test_twenty_a_page(self):
        for index in range(23):
            self.review(message=f'Recenzia {index}', ip=f'198.51.100.{index + 10}')
        first = self.client.get(reverse('partners:reviews'))
        self.assertEqual(len(first.context['page'].object_list), 20)
        self.assertContains(first, '1 – 20 din 23')
        second = self.client.get(first.context['next_url'])
        self.assertContains(second, 'Recenzia 0')
        self.assertContains(second, '21 – 23 din 23')

    def test_home_counts_the_written_reviews_waiting(self):
        self.assertContains(self.client.get(reverse('partners:home')), 'Nicio recenzie cu mesaj nu așteaptă')
        self.review(message='Unu')
        self.review(message='Doi', ip='198.51.100.2')
        self.review(ip='198.51.100.3')
        home = self.client.get(reverse('partners:home'))
        self.assertContains(home, 'recenzii cu mesaj așteaptă răspunsul dumneavoastră')
        self.assertContains(home, f'{reverse("partners:reviews")}?unanswered=1')
        self.assertContains(home, reverse('partners:reviews'))

    def test_a_producer_has_no_reviews(self):
        self.client.logout()
        with patch(EMAILS):
            self.onboard(producer_agreement())
        self.assertEqual(self.client.get(reverse('partners:reviews')).status_code, 404)
        self.assertNotContains(self.client.get(reverse('partners:home')), reverse('partners:reviews'))


class ReplyTests(ReviewsTestCase):
    def test_reply_edit_and_delete(self):
        review = self.review(message='Frumos', email=LISTENER)
        url = reverse('partners:review', args=(review.pk,))
        back = f'{reverse("partners:reviews")}?unanswered=1'
        page = self.client.get(url, {'next': back})
        self.assertContains(page, 'Răspundeți la recenzie')
        self.assertContains(page, 'adresa lui nu o vedeți')
        self.assertNotContains(page, LISTENER)

        with patch(REPLY_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(url, {'reply': 'Mulțumim!\r\nVă așteptăm.', 'next': back})
        self.assertRedirects(response, f'{back}#recenzie-{review.pk}', fetch_redirect_response=False)
        queued.assert_called_once_with((review.pk,), countdown=0)
        review.refresh_from_db()
        self.assertEqual((review.station_reply, review.station_reply_by), ('Mulțumim!\nVă așteptăm.',
                                                                            self.partner.user))

        self.assertContains(self.client.get(url), 'Modificați răspunsul')
        with patch(REPLY_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            self.client.post(url, {'reply': 'Mulțumim mult!'})
        queued.assert_called_once()

        delete = reverse('partners:review_reply_delete', args=(review.pk,))
        self.assertContains(self.client.get(delete), 'Ștergeți răspunsul?')
        response = self.client.post(delete, {'next': 'https://rau.exemplu.test/'})
        self.assertRedirects(response, f'{reverse("partners:reviews")}#recenzie-{review.pk}',
                             fetch_redirect_response=False)
        review.refresh_from_db()
        self.assertEqual(review.station_reply, '')

    def test_no_email_without_the_reviewer_s_address(self):
        review = self.review(message='Frumos')
        with patch(REPLY_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse('partners:review', args=(review.pk,)), {'reply': 'Mulțumim!'})
        queued.assert_not_called()
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Mulțumim!')

    def test_an_empty_or_long_reply_is_refused(self):
        review = self.review(message='Frumos')
        url = reverse('partners:review', args=(review.pk,))
        self.assertContains(self.client.post(url, {'reply': '   '}), 'Scrieți răspunsul.', status_code=422)
        self.assertContains(self.client.post(url, {'reply': 'x' * 2001}), 'cel mult 2000', status_code=422)
        review.refresh_from_db()
        self.assertEqual(review.station_reply, '')

    def test_a_reply_staff_hid_only_shows(self):
        review = self.review(message='Frumos')
        review_replies.upsert(review, 'Ceva nepotrivit', self.partner.user)
        review_replies.hide(review)
        url = reverse('partners:review', args=(review.pk,))
        page = self.client.get(url)
        self.assertContains(page, 'a ascuns acest răspuns')
        self.assertNotContains(page, 'name="reply"')
        self.assertEqual(self.client.post(url, {'reply': 'Altceva'}).status_code, 422)
        self.client.post(reverse('partners:review_reply_delete', args=(review.pk,)))
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Ceva nepotrivit')
        self.assertContains(self.client.get(reverse('partners:reviews')), 'Ascuns de echipa Radio Creștin')

    def test_the_review_emails_switch(self):
        account = self.client.get(reverse('partners:account'))
        self.assertContains(account, 'name="review_emails"')
        self.client.post(reverse('partners:review_emails'), {})
        self.assertFalse(PartnerAccount.objects.get(pk=self.partner.pk).review_emails)
        self.client.post(reverse('partners:review_emails'), {'review_emails': 'on'})
        self.assertTrue(PartnerAccount.objects.get(pk=self.partner.pk).review_emails)


class ReplyEmailTests(ReviewsTestCase):
    def test_the_reviewer_gets_the_reply_with_our_address_only(self):
        review = self.review(message='Frumos', email=LISTENER, song=self.song)
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        self.assertEqual(reviews.email_reply(review.pk), ('sent', 0))
        message = mail.outbox[-1]
        self.assertEqual(message.to, [LISTENER])
        self.assertEqual(message.reply_to, ['contact@radiocrestin.ro'])
        self.assertIn('Radio Exemplu v-a răspuns', message.subject)
        for text in ('Frumos', 'Mulțumim!', 'Cântarea nouă', 'https://www.radiocrestin.ro/radio-exemplu'):
            self.assertIn(text, message.body)
        self.assertNotIn('radio@exemplu.test', message.body + ' '.join(message.to + message.reply_to))
        # The same text never twice.
        self.assertEqual(reviews.email_reply(review.pk), ('nothing', 0))

    def test_an_edit_waits_for_the_ten_minutes(self):
        review = self.review(message='Frumos', email=LISTENER)
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        reviews.email_reply(review.pk)
        review.refresh_from_db()
        review_replies.upsert(review, 'Mulțumim mult!', self.partner.user)
        outcome, wait = reviews.email_reply(review.pk)
        self.assertEqual(outcome, 'later')
        self.assertTrue(500 < wait <= 600)
        with patch(REPLY_EMAIL) as queued:
            reviews.queue_reply_email(review.pk, review.station_reply_emailed_at)
        self.assertGreater(queued.call_args.kwargs['countdown'], 500)

        Reviews.objects.filter(pk=review.pk).update(
            station_reply_emailed_at=timezone.now() - timedelta(minutes=11),
            station_reply_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(reviews.email_reply(review.pk), ('sent', 0))
        self.assertIn('Mulțumim mult!', mail.outbox[-1].body)
        self.assertEqual(len(mail.outbox), 2)

    def test_nothing_for_a_hidden_or_deleted_reply(self):
        review = self.review(message='Frumos', email=LISTENER)
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        review_replies.hide(review)
        self.assertEqual(reviews.email_reply(review.pk), ('nothing', 0))
        review_replies.show(review)
        review_replies.delete(review)
        self.assertEqual(reviews.email_reply(review.pk), ('nothing', 0))
        self.assertEqual(mail.outbox, [])


class NewReviewEmailTests(ReviewsTestCase):
    def write(self, ip='203.0.113.7', **fields):
        fields.setdefault('message', 'Frumos!')
        return ReviewService.upsert(station_id=self.station.pk, ip_address=ip, stars=4, **fields)

    def test_a_new_written_review_emails_the_owner_after_the_commit(self):
        with patch(OWNER_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            result = self.write()
        queued.assert_called_once_with(result['review']['id'])
        self.assertEqual(reviews.notify_owner(result['review']['id']), 'sent')
        message = mail.outbox[-1]
        self.assertEqual(message.to, ['radio@exemplu.test'])
        self.assertIn('Recenzie nouă pentru Radio Exemplu: 4 din 5', message.subject)
        self.assertIn('Frumos!', message.body)
        self.assertIn(f'https://admin.exemplu.test/parteneri/recenzii/{result["review"]["id"]}/', message.body)
        self.assertEqual(message.reply_to, ['contact@radiocrestin.ro'])

    def test_stars_only_are_not_emailed(self):
        with patch(OWNER_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            result = self.write(message=None)
        queued.assert_not_called()
        self.assertEqual(reviews.notify_owner(result['review']['id']), 'nothing')

    def test_the_switch_turns_them_off(self):
        reviews.set_review_emails(self.partner, False)
        self.assertEqual(reviews.notify_owner(self.write()['review']['id']), 'off')
        self.assertEqual(mail.outbox, [])

    def test_twenty_a_day_at_most(self):
        sent = [reviews.notify_owner(self.write(ip=f'203.0.113.{index}')['review']['id']) for index in range(22)]
        self.assertEqual(sent.count('sent'), 20)
        self.assertEqual(sent[-2:], ['capped', 'capped'])
        self.assertEqual(len(mail.outbox), 20)

    def test_an_owner_without_a_finished_login_gets_nothing(self):
        PartnerAccount.objects.filter(pk=self.partner.pk).update(onboarded_at=None)
        self.assertEqual(reviews.notify_owner(self.write()['review']['id']), 'off')


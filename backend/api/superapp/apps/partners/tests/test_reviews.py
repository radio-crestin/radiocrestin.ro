"""A station owner's "Reviews" in the admin: its stations' public reviews only, the views and filters, the reply
written, edited and deleted in dialogs (a hidden one only shows); the reviewer's reply email (10 minutes later, one a
day per address, never the review's text, the stop link) and the owner's email per new written review."""
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import Artists, Reviews, Songs
from superapp.apps.radio_crestin.services import review_replies, reviewer_email
from superapp.apps.radio_crestin.services.review_service import ReviewService

from ..models import PartnerAccount, TermsVersion
from ..services import accounts, answers, evidence, reviews, terms
from .helpers import ORGANIZATION, PortalTestCase, producer_agreement, station_agreement

REPLY_EMAIL = 'superapp.apps.partners.tasks.reviews.send_reply_email.apply_async'
OWNER_EMAIL = 'superapp.apps.partners.tasks.reviews.send_new_review_email.delay'
ANSWER_EMAILS = 'superapp.apps.partners.services.answers.send_agreement_answer_emails.delay'
LISTENER = 'ascultator@exemplu.test'


def changelist(**params):
    from urllib.parse import urlencode

    return reverse('admin:partners_partnerreview_changelist') + (f'?{urlencode(params)}' if params else '')


def change(review):
    return reverse('admin:partners_partnerreview_change', args=(review.pk,))


def reply_url(review):
    return reverse('admin:partners_partnerreview_reply', args=(review.pk,))


def remove_url(review):
    return reverse('admin:partners_partnerreview_remove_reply', args=(review.pk,))


class ReviewsTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-exemplu', 'radio-exemplu-kids')
        self.partner = self.ready_partner(self.agreement)
        self.station, self.kids = sorted(self.agreement.owner.stations.all(), key=lambda station: station.slug)
        self.other = station_agreement('alt-radio', email='alt@exemplu.test').owner.stations.get()
        self.song = Songs.objects.create(name='Cântarea nouă', artist=Artists.objects.create(name='Grupul Exemplu'))
        self.client.force_login(self.partner.user)

    def ready_partner(self, agreement) -> PartnerAccount:
        """A partner past its first steps (terms, owner), through the services, whatever page asks for them."""
        account = self.account(agreement)
        proof = evidence.Evidence(ip='127.0.0.1', session_id='test', email=account.user.email)
        version = TermsVersion.objects.get(kind=agreement.kind, version='2026-12-09')
        terms.accept(agreement, version, proof, terms.consents_for(agreement, version))
        if agreement.owner_id:
            with patch(ANSWER_EMAILS):
                answers.save_ownership(agreement, ORGANIZATION, proof)
        accounts.mark_onboarded(account)
        account.refresh_from_db()
        return account

    def review(self, station=None, ip='198.51.100.1', **fields) -> Reviews:
        fields.setdefault('stars', 5)
        return Reviews.objects.create(station=station or self.station, ip_address=ip, **fields)


class ReviewsListTests(ReviewsTestCase):
    def test_the_owner_sees_its_stations_public_reviews_only(self):
        self.review(message='Mesaj de pe stația mea', email=LISTENER, user_identifier='device-secret')
        self.review(self.kids, message='Mesaj pentru copii', song=self.song)
        self.review(message='Neverificat', ip='198.51.100.2', verified=False)
        self.review(self.other, message='Al altcuiva')
        page = self.client.get(changelist())
        self.assertEqual(page.status_code, 200)
        text = page.content.decode()
        for shown in ('Mesaj de pe stația mea', 'Mesaj pentru copii'):
            self.assertIn(shown, text)
        for hidden in ('Neverificat', 'Al altcuiva', LISTENER, '198.51.100.1', 'device-secret'):
            self.assertNotIn(hidden, text)

    def test_another_owner_s_review_is_a_404_and_staff_get_403(self):
        foreign = self.review(self.other, message='Al altcuiva')
        unverified = self.review(message='Neverificat', ip='198.51.100.2', verified=False)
        for review in (foreign, unverified):
            for url in (change(review), reply_url(review), remove_url(review)):
                self.assertEqual(self.client.get(url).status_code, 404, url)
            self.assertEqual(self.client.post(reply_url(review), {'reply': 'Hei'}).status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.station_reply, '')
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.client.force_login(staff)
        self.assertEqual(self.client.get(changelist()).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_reviews_changelist')).status_code, 200)

    def test_the_staff_reviews_admin_is_refused_to_partners(self):
        own = self.review(message='Frumos', email=LISTENER)
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_reviews_changelist')).status_code, 403)
        self.assertEqual(self.client.get(reverse('admin:radio_crestin_reviews_change', args=(own.pk,))).status_code,
                         403)

    def test_views_and_filters(self):
        self.review(message='Despre melodie', song=self.song)
        self.review(self.kids, message='Copiii')
        answered = self.review(message='Cu răspuns', ip='198.51.100.3')
        review_replies.upsert(answered, 'Mulțumim!', self.partner.user)
        self.review(ip='198.51.100.4', stars=2)  # stars only: waits for nothing

        waiting = self.client.get(changelist(view='unanswered')).content.decode()
        self.assertIn('Despre melodie', waiting)
        self.assertIn('Copiii', waiting)
        self.assertNotIn('Cu răspuns', waiting)
        self.assertNotIn('Stars only', waiting)

        by_song = self.client.get(changelist(song=self.song.pk, station=self.station.pk)).content.decode()
        self.assertIn('Despre melodie', by_song)
        self.assertNotIn('Copiii', by_song)
        by_station = self.client.get(changelist(station=self.kids.pk)).content.decode()
        self.assertIn('Copiii', by_station)
        self.assertNotIn('Despre melodie', by_station)
        # Another owner's station in the address shows nothing of theirs.
        self.review(self.other, message='Al altcuiva', ip='198.51.100.9')
        self.assertNotIn('Al altcuiva', self.client.get(changelist(station=self.other.pk)).content.decode())

    def test_the_sidebar_offers_reviews_to_station_owners(self):
        self.assertContains(self.client.get(reverse('admin:index')), changelist())

    def test_a_producer_sees_no_reviews(self):
        self.review(message='Frumos')
        producer = self.ready_partner(producer_agreement())
        self.client.force_login(producer.user)
        page = self.client.get(changelist())
        self.assertNotContains(page, 'Frumos', status_code=page.status_code)


HTMX = {'HTTP_HX_REQUEST': 'true'}


class ReplyTests(ReviewsTestCase):
    """The reply is written under the message, in place: the box on the page, saved with htmx (the page then shows
    it), "Edit reply" turning it back into the box."""

    def test_the_page_has_the_reply_box_under_the_message(self):
        review = self.review(message='Frumos', email=LISTENER)
        page = self.client.get(change(review)).content.decode()
        self.assertIn('data-partner-reply', page)
        self.assertIn(f'hx-post="{reply_url(review)}"', page)
        self.assertIn('Their address stays private', page)
        self.assertIn('partners/reviews.js', page)
        self.assertIn('radio_crestin/admin/review_page.css', page)
        self.assertLess(page.index('Frumos'), page.index('data-partner-reply'))  # the box right after the message
        self.assertNotIn(LISTENER, page)

    def test_publishing_saves_in_place_and_the_page_shows_the_reply(self):
        review = self.review(message='Frumos', email=LISTENER)
        with patch(REPLY_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            answer = self.client.post(reply_url(review), {'reply': 'Mulțumim!\r\nVă așteptăm.'}, **HTMX)
        queued.assert_called_once_with((review.pk,), countdown=600)
        self.assertEqual(answer.status_code, 200)
        self.assertIn('ui:saved', answer['HX-Trigger'])
        self.assertEqual(answer['HX-Reswap'], 'none')
        self.assertContains(answer, 'Reply published')  # the toast
        review.refresh_from_db()
        self.assertEqual((review.station_reply, review.station_reply_by), ('Mulțumim!\nVă așteptăm.',
                                                                            self.partner.user))
        page = self.client.get(change(review)).content.decode()
        self.assertIn('Mulțumim!\nVă așteptăm.', page)
        self.assertNotIn('data-partner-reply', page)  # the reply, no box
        self.assertIn(remove_url(review), page)
        self.assertNotIn(reverse('admin:partners_partnerreview_history', args=(review.pk,)), page)

    def test_edit_reply_turns_it_back_into_the_box(self):
        review = self.review(message='Frumos')
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        box = self.client.get(reply_url(review), **HTMX)
        self.assertContains(box, 'data-partner-reply')
        self.assertContains(box, '>Mulțumim!</textarea>')
        self.assertContains(box, 'Save reply')
        self.assertNotContains(self.client.get(reply_url(review) + '?cancel=1', **HTMX), 'data-partner-reply')
        self.assertContains(self.client.get(change(review) + '?reply=edit'), 'data-partner-reply')  # without JS
        with patch(REPLY_EMAIL), self.captureOnCommitCallbacks(execute=True):
            self.client.post(reply_url(review), {'reply': 'Mulțumim mult!'}, **HTMX)
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Mulțumim mult!')

    def test_without_javascript_the_form_posts_and_comes_back(self):
        review = self.review(message='Frumos')
        answer = self.client.post(reply_url(review), {'reply': 'Mulțumim!'})
        self.assertRedirects(answer, change(review), fetch_redirect_response=False)
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Mulțumim!')

    def test_delete_reply_asks_first(self):
        review = self.review(message='Frumos')
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        self.assertContains(self.client.get(remove_url(review)), 'Delete reply?')
        self.client.post(remove_url(review), {'confirm': 'yes'})
        review.refresh_from_db()
        self.assertEqual(review.station_reply, '')

    def test_no_email_without_the_reviewer_s_address(self):
        review = self.review(message='Frumos')
        with patch(REPLY_EMAIL) as queued, self.captureOnCommitCallbacks(execute=True):
            self.client.post(reply_url(review), {'reply': 'Mulțumim!'}, **HTMX)
        queued.assert_not_called()
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Mulțumim!')

    def test_an_empty_or_long_reply_is_refused_in_the_box(self):
        review = self.review(message='Frumos')
        empty = self.client.post(reply_url(review), {'reply': '   '}, **HTMX)
        self.assertContains(empty, 'Write the reply.')
        self.assertContains(empty, 'aria-invalid="true"')
        self.assertContains(self.client.post(reply_url(review), {'reply': 'x' * 2001}, **HTMX), 'at most 2000')
        review.refresh_from_db()
        self.assertEqual(review.station_reply, '')

    def test_a_reply_the_team_hid_only_shows(self):
        review = self.review(message='Frumos')
        review_replies.upsert(review, 'Ceva nepotrivit', self.partner.user)
        review_replies.hide(review)
        page = self.client.get(change(review)).content.decode()
        self.assertIn('Hidden by the team', page)
        self.assertIn('Ceva nepotrivit', page)
        for absent in ('data-partner-reply', remove_url(review), 'Edit reply'):
            self.assertNotIn(absent, page)
        self.assertNotContains(self.client.get(reply_url(review), **HTMX), 'data-partner-reply')
        self.client.post(reply_url(review), {'reply': 'Altceva'}, **HTMX)
        self.client.post(remove_url(review), {'confirm': 'yes'})
        review.refresh_from_db()
        self.assertEqual(review.station_reply, 'Ceva nepotrivit')


class ThreadTests(ReviewsTestCase):
    """The user: "make sure that i can see clearly the user message only, and the reply is integrated nicely like in
    gmail a reply"."""

    def test_partners_never_see_the_private_or_technical_fields(self):
        review = self.review(message='Frumos', email=LISTENER, user_identifier='device-secret', ip='198.51.100.77')
        page = self.client.get(change(review)).content.decode()
        for private in (LISTENER, 'device-secret', '198.51.100.77', 'Verified', 'IP address', 'Opened by',
                        'Reply emailed', 'User identifier'):
            self.assertNotIn(private, page)
        self.assertIn('Anonymous listener', page)

    def test_the_thread_reads_message_then_reply(self):
        review = self.review(message='Mesajul ascultătorului', song=self.song)
        review_replies.upsert(review, 'Răspunsul stației', self.partner.user)
        page = self.client.get(change(review)).content.decode()
        order = [page.index(text) for text in ('Anonymous listener', 'Cântarea nouă', 'Mesajul ascultătorului',
                                                'id="review-reply"', 'Răspunsul stației')]
        self.assertEqual(order, sorted(order))
        self.assertIn('review-message', page)
        self.assertIn('review-reply', page)

    def test_the_box_only_while_there_is_no_reply_or_it_is_being_changed(self):
        review = self.review(message='Frumos')
        self.assertContains(self.client.get(change(review)), 'data-partner-reply')
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        self.assertNotContains(self.client.get(change(review)), 'data-partner-reply')
        self.assertContains(self.client.get(reply_url(review), **HTMX), 'data-partner-reply')

    def test_the_tab_names_the_review_and_the_list(self):
        import re

        review = self.review(message='Frumos', ip='198.51.100.77')

        def tab(response):
            return re.search(r'<title>\s*(.*?)\s*</title>', response.content.decode(), re.S).group(1)

        self.assertTrue(tab(self.client.get(change(review))).startswith('Review of Radio Exemplu | Reviews | '))
        staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.client.force_login(staff)
        staff_tab = tab(self.client.get(reverse('admin:radio_crestin_reviews_change', args=(review.pk,))))
        self.assertTrue(staff_tab.startswith('Review of Radio Exemplu | Reviews | '), staff_tab)
        self.assertNotIn('198.51.100.77', staff_tab)

    def test_another_owner_s_review_is_a_404_for_the_box_too(self):
        theirs = self.review(self.other, message='Al altcuiva')
        self.assertEqual(self.client.get(reply_url(theirs), **HTMX).status_code, 404)
        self.assertEqual(self.client.post(reply_url(theirs), {'reply': 'Hei'}, **HTMX).status_code, 404)


class ReplyEmailTests(ReviewsTestCase):
    def replied(self, **fields) -> Reviews:
        review = self.review(**{'message': 'Textul meu personal', 'email': LISTENER, **fields})
        review_replies.upsert(review, 'Mulțumim!', self.partner.user)
        return review

    def test_the_email_carries_the_reply_and_the_stop_link_never_the_review_s_text(self):
        review = self.replied(song=self.song)
        self.assertEqual(reviews.email_reply(review.pk), 'sent')
        message = mail.outbox[-1]
        self.assertEqual(message.to, [LISTENER])
        self.assertEqual(message.reply_to, ['contact@radiocrestin.ro'])
        self.assertIn('Radio Exemplu a răspuns', message.subject)
        for text in ('Mulțumim!', 'https://www.radiocrestin.ro/radio-exemplu#reviews', '5 din 5',
                     '/api/v1/reviews/email/'):
            self.assertIn(text, message.body)
        for secret in ('Textul meu personal', 'Cântarea nouă', 'radio@exemplu.test'):
            self.assertNotIn(secret, message.body + message.subject)
        self.assertEqual(reviews.email_reply(review.pk), 'sent already')

    def test_one_reply_email_a_day_per_address(self):
        first, second = self.replied(), self.replied(station=self.kids, ip='198.51.100.2')
        self.assertEqual(reviews.email_reply(first.pk), 'sent')
        self.assertEqual(reviews.email_reply(second.pk), 'address emailed today')
        # An edit the same day isn't sent either.
        first.refresh_from_db()
        review_replies.upsert(first, 'Mulțumim mult!', self.partner.user)
        self.assertEqual(reviews.email_reply(first.pk), 'address emailed today')
        # The next day it goes.
        Reviews.objects.filter(pk=first.pk).update(station_reply_emailed_at=timezone.now() - timedelta(days=2),
                                                   station_reply_at=timezone.now() - timedelta(days=1))
        self.assertEqual(reviews.email_reply(second.pk), 'sent')
        self.assertEqual(len(mail.outbox), 2)

    def test_nothing_for_a_hidden_or_deleted_reply(self):
        review = self.replied()
        review_replies.hide(review)
        self.assertEqual(reviews.email_reply(review.pk), 'nothing')
        review_replies.show(review)
        review_replies.delete(review)
        self.assertEqual(reviews.email_reply(review.pk), 'nothing')
        self.assertEqual(mail.outbox, [])

    def test_the_stop_link_takes_the_address_off(self):
        review = self.replied()
        reviews.email_reply(review.pk)
        link = reviewer_email.stop_url(review).split('radiocrestin.ro', 1)[1]
        self.client.logout()
        page = self.client.get(link)
        self.assertContains(page, 'Ștergeți adresa de e-mail')
        self.assertNotContains(page, LISTENER)
        self.assertEqual(page['Cache-Control'], 'private, no-store')
        self.assertContains(self.client.post(link), 'Am șters adresa')
        review.refresh_from_db()
        self.assertEqual(review.email, '')
        self.assertContains(self.client.get(link), 'Linkul nu mai este valabil', status_code=404)
        self.assertContains(self.client.get(link[:-3] + 'abc/'), 'Linkul nu mai este valabil', status_code=404)

    def test_a_new_address_makes_the_old_link_stop(self):
        review = self.replied()
        link = reviewer_email.stop_url(review).split('radiocrestin.ro', 1)[1]
        Reviews.objects.filter(pk=review.pk).update(email='altcineva@exemplu.test')
        self.client.post(link)
        review.refresh_from_db()
        self.assertEqual(review.email, 'altcineva@exemplu.test')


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
        self.assertIn(f'https://admin.exemplu.test/portal/partners/partnerreview/{result["review"]["id"]}/change/',
                      message.body)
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

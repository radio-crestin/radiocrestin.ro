"""A station owner's articles and announcements: what it sends waits for staff's approval, an approved article keeps
its owner's version against the feed, and the emails each step sends."""
from datetime import timedelta
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from superapp.apps.radio_crestin.models import (
    Announcement, AnnouncementStatus, HiddenBy, Placement, PostSource, Posts, Stations,
)
from superapp.apps.radio_crestin_scraping.services.station_service import StationService
from superapp.apps.radio_crestin_scraping.utils.data_types import RssFeedPost, StationRssFeedData

from ..models import ContentAction, ContentChange, ContentChangeStatus
from ..services import content_changes
from .helpers import PortalTestCase, station_agreement

TEAM_EMAIL = 'superapp.apps.partners.tasks.content_changes.send_team_email.apply_async'
DECISION_EMAIL = 'superapp.apps.partners.tasks.content_changes.send_decision_email.delay'
DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}
PUBLISHED = timezone.now().replace(second=0, microsecond=0) - timedelta(days=2)


def feed_post(station, title='Emisiune nouă', link='https://exemplu.test/emisiune'):
    return Posts.objects.create(station=station, title=title, link=link, description='Din feed', published=PUBLISHED)


class ContentTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.team_email = self.patched(TEAM_EMAIL)
        self.decision_email = self.patched(DECISION_EMAIL)
        self.agreement = station_agreement('radio-unu', 'radio-unu-copii')
        self.account = self.ready_account(self.agreement)
        self.partner = self.account.user
        self.owner = self.agreement.owner
        self.station = self.owner.stations.get(slug='radio-unu')
        self.other = station_agreement('radio-doi', email='doi@exemplu.test')
        self.other_station = self.other.owner.stations.get()
        self.staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        get_user_model().objects.filter(pk=self.staff.pk).update(email_verified=timezone.now())

    def patched(self, target):
        patcher = mock.patch(target)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def post_values(self, post, **changes):
        return {**content_changes.readable('post', content_changes.values_of(post)), **changes}


class ArticleServiceTests(ContentTestCase):
    def test_changes_to_a_feed_article_wait_and_listeners_keep_the_old_version(self):
        post = feed_post(self.station)
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Titlu corectat'))
        post.refresh_from_db()
        self.assertEqual(change.action, ContentAction.CHANGE)
        self.assertEqual(post.title, 'Emisiune nouă')
        self.assertEqual(change.before['title'], 'Emisiune nouă')
        self.assertEqual(content_changes.changed_fields(change), ['title'])

    def test_approving_applies_it_and_the_feed_no_longer_overwrites_it(self):
        post = feed_post(self.station)
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Titlu corectat'))
        content_changes.approve(change, self.staff)
        StationService.upsert_station_posts(self.station.pk, StationRssFeedData(posts=[RssFeedPost(
            title='Titlul din feed', link=post.link, description='Alt text', published=timezone.now())]))
        post.refresh_from_db()
        self.assertEqual(post.title, 'Titlu corectat')
        self.assertIsNotNone(post.owner_edited_at)

    def test_the_cleanup_keeps_what_the_owner_changed_hid_or_has_waiting(self):
        edited, hidden, waiting, plain = (feed_post(self.station, link=f'https://exemplu.test/{n}') for n in range(4))
        Posts.objects.filter(pk__in=[edited.pk, hidden.pk, waiting.pk, plain.pk]).update(
            created_at=timezone.now() - timedelta(days=40))
        Posts.objects.filter(pk=edited.pk).update(owner_edited_at=timezone.now())
        content_changes.hide(hidden)
        content_changes.submit(self.owner, self.partner, waiting, self.post_values(waiting, title='Altul'))
        StationService.delete_old_data(30)
        self.assertEqual(set(Posts.objects.values_list('pk', flat=True)), {edited.pk, hidden.pk, waiting.pk})

    def test_saving_nothing_new_sends_nothing_and_withdraws_what_waited(self):
        post = feed_post(self.station)
        first = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
        self.assertIsNone(content_changes.submit(self.owner, self.partner, post, self.post_values(post)))
        first.refresh_from_db()
        self.assertEqual(first.status, ContentChangeStatus.REPLACED)

    def test_a_newer_version_replaces_the_one_waiting(self):
        post = feed_post(self.station)
        first = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Unu'))
        second = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Doi'))
        first.refresh_from_db()
        self.assertEqual(first.status, ContentChangeStatus.REPLACED)
        self.assertEqual(content_changes.pending_for(post), second)

    def test_rejecting_keeps_what_listeners_see_and_says_why(self):
        post = feed_post(self.station)
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
        content_changes.reject(change, self.staff, ' Titlul nu se potrivește. ')
        post.refresh_from_db()
        change.refresh_from_db()
        self.assertEqual(post.title, 'Emisiune nouă')
        self.assertEqual(change.reason, 'Titlul nu se potrivește.')
        with self.assertRaises(content_changes.AlreadyDecided):
            content_changes.approve(change, self.staff)

    def test_a_new_article_stays_hidden_from_the_api_until_approved(self):
        post = Posts(station=self.station, title='Articol nou', link='https://exemplu.test/nou', published=PUBLISHED)
        content_changes.prepare_post(post)
        post.save()
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post))
        self.assertEqual(change.action, ContentAction.CREATE)
        self.assertNotIn(post.pk, self.served_post_ids())
        self.assertFalse(content_changes.can_show_again(post))
        content_changes.approve(change, self.staff)
        self.assertIn(post.pk, self.served_post_ids())

    def served_post_ids(self):
        """The articles the API serves: on their own, and in their stations' latest (every public station)."""
        Stations.objects.filter(pk=self.station.pk).update(platforms=['android', 'ios', 'web'])
        response = self.client.get('/graphql', {'query': '{ posts(limit: 50) { id } stations { posts(limit: 5) { id } } }'})
        data = response.json()['data']
        own = {post['id'] for post in data['posts']}
        in_stations = {post['id'] for station in data['stations'] for post in station['posts']}
        self.assertEqual(own, in_stations)
        return own

    def test_hiding_needs_no_approval_and_showing_again_only_what_was_approved(self):
        post = feed_post(self.station)
        content_changes.hide(post)
        self.assertNotIn(post.pk, self.served_post_ids())
        content_changes.show_again(post)
        post.refresh_from_db()
        self.assertFalse(post.hidden)

    def test_what_the_team_hid_the_owner_cant_show_again(self):
        post = feed_post(self.station)
        Posts.objects.filter(pk=post.pk).update(hidden=True, hidden_by=HiddenBy.STAFF)
        post.refresh_from_db()
        self.assertFalse(content_changes.can_show_again(post))
        content_changes.show_again(post)
        content_changes.hide(post)
        post.refresh_from_db()
        self.assertEqual((post.hidden, post.hidden_by), (True, HiddenBy.STAFF))

    def test_at_most_max_pending_versions_wait_per_owner(self):
        posts = [feed_post(self.station, link=f'https://exemplu.test/{n}') for n in range(3)]
        with mock.patch.object(content_changes, 'MAX_PENDING', 2):
            for post in posts[:2]:
                content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
            with self.assertRaises(content_changes.TooManyPending):
                content_changes.submit(self.owner, self.partner, posts[2], self.post_values(posts[2], title='Altul'))


class AnnouncementServiceTests(ContentTestCase):
    def new_announcement(self, **values):
        values = {'title': 'Concert de Crăciun', 'body_markdown': 'Vă așteptăm!', 'action_label': '',
                  'action_url': '', 'starts_at': timezone.now(), 'ends_at': None, 'stations': [self.station], **values}
        announcement = Announcement(**{k: v for k, v in values.items() if k != 'stations'})
        content_changes.prepare_announcement(announcement, self.owner, values['stations'])
        announcement.save()
        announcement.stations.set(values['stations'])
        return announcement, content_changes.submit(self.owner, self.partner, announcement, values)

    def test_a_new_one_is_a_draft_inside_the_owners_stations_until_approved(self):
        announcement, change = self.new_announcement(action_url='https://exemplu.test/concert', action_label='Detalii')
        self.assertEqual((announcement.status, announcement.placement), (AnnouncementStatus.DRAFT, Placement.STATION))
        self.assertTrue(announcement.slug.startswith('radio-unu-'))
        content_changes.approve(change, self.staff)
        announcement.refresh_from_db()
        self.assertEqual(announcement.status, AnnouncementStatus.ACTIVE)
        self.assertEqual(announcement.action_type, 'external')
        self.assertEqual(list(announcement.stations.all()), [self.station])

    def test_changes_to_an_active_one_wait_and_stop_ends_it_at_once(self):
        announcement, change = self.new_announcement()
        content_changes.approve(change, self.staff)
        values = {**content_changes.readable('announcement', content_changes.values_of(announcement)),
                  'title': 'Concert mutat'}
        waiting = content_changes.submit(self.owner, self.partner, announcement, values)
        announcement.refresh_from_db()
        self.assertEqual((waiting.action, announcement.title), (ContentAction.CHANGE, 'Concert de Crăciun'))
        content_changes.stop(announcement)
        self.assertFalse(announcement.is_live())


@override_settings(CELERY_TASK_ALWAYS_EAGER=True)
class EmailTests(ContentTestCase):
    @mock.patch.dict('os.environ', {'CONTACT_NOTIFY_EMAILS': 'echipa@exemplu.test'})
    def test_the_team_gets_one_email_per_version_still_waiting(self):
        post = feed_post(self.station)
        first = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Unu'))
        second = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Doi'))
        self.assertEqual(content_changes.email_team(first.pk), 'nothing')  # replaced meanwhile
        self.assertEqual(content_changes.email_team(second.pk), 'sent')
        self.assertEqual(content_changes.email_team(second.pk), 'sent already')
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertEqual(message.to, ['echipa@exemplu.test'])
        self.assertIn('Doi', message.body)
        self.assertIn(reverse('admin:partners_contentchange_change', args=(second.pk,)), message.body)

    def test_the_owner_hears_of_each_decision_with_the_reason(self):
        post = feed_post(self.station)
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
        content_changes.reject(change, self.staff, 'Titlul e prea lung.')
        self.assertEqual(content_changes.email_decision(change.pk), 'sent')
        message = mail.outbox[-1]
        self.assertEqual(message.to, [self.partner.email])
        self.assertIn('Nu am aprobat', message.subject)
        self.assertIn('Titlul e prea lung.', message.body)

    def test_submitting_and_deciding_queue_their_emails_after_the_commit(self):
        post = feed_post(self.station)
        with self.captureOnCommitCallbacks(execute=True):
            change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
        self.team_email.assert_called_once_with((change.pk,), countdown=300)
        with self.captureOnCommitCallbacks(execute=True):
            content_changes.approve(change, self.staff)
        self.decision_email.assert_called_once_with(change.pk)


class PartnerAdminTests(ContentTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.partner)

    def article_form(self, **values):
        return {'title': 'Titlu corectat', 'description': 'Text nou', 'published_0': PUBLISHED.strftime('%Y-%m-%d'),
                'published_1': PUBLISHED.strftime('%H:%M'), **values}

    def test_the_list_shows_only_its_stations_articles(self):
        own, theirs = feed_post(self.station), feed_post(self.other_station)
        response = self.client.get(reverse('admin:partners_partnerpost_changelist'))
        self.assertContains(response, own.title)
        self.assertEqual(self.client.get(reverse('admin:partners_partnerpost_change', args=(theirs.pk,))).status_code,
                         404)

    def test_editing_an_article_sends_it_for_approval(self):
        post = feed_post(self.station)
        url = reverse('admin:partners_partnerpost_change', args=(post.pk,)) + '?_edit=1'
        response = self.client.post(url, self.article_form(link='https://altundeva.test/'), **DIALOG)
        self.assertEqual(response.status_code, 204)
        post.refresh_from_db()
        change = content_changes.pending_for(post)
        self.assertEqual(post.title, 'Emisiune nouă')
        self.assertEqual(change.data['title'], 'Titlu corectat')
        self.assertEqual(change.data['link'], post.link)  # a feed article's link isn't the owner's to change
        page = self.client.get(reverse('admin:partners_partnerpost_change', args=(post.pk,)))
        self.assertContains(page, 'Waiting for approval')
        self.assertContains(page, 'Changes waiting for approval')

    def test_adding_an_article_keeps_it_hidden_until_approved(self):
        response = self.client.post(reverse('admin:partners_partnerpost_add'), self.article_form(
            station=self.station.pk, link='https://exemplu.test/nou'), **DIALOG)
        self.assertEqual(response.status_code, 204)
        post = Posts.objects.get(link='https://exemplu.test/nou')
        self.assertEqual((post.source, post.hidden), (PostSource.OWNER, True))
        self.assertEqual(content_changes.pending_for(post).action, ContentAction.CREATE)

    def test_an_article_for_another_owners_station_is_refused(self):
        response = self.client.post(reverse('admin:partners_partnerpost_add'), self.article_form(
            station=self.other_station.pk, link='https://exemplu.test/nou'), **DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertFalse(Posts.objects.filter(link='https://exemplu.test/nou').exists())

    def test_hide_asks_then_hides_at_once(self):
        post = feed_post(self.station)
        url = reverse('admin:partners_partnerpost_hide', args=(post.pk,))
        self.assertEqual(self.client.get(url, **DIALOG).status_code, 200)
        self.client.post(url, **DIALOG)
        post.refresh_from_db()
        self.assertTrue(post.hidden)

    def test_adding_an_announcement_makes_a_draft_for_its_own_stations(self):
        starts = timezone.localtime() + timedelta(days=1)
        form = {'title': 'Concert', 'body_markdown': 'Vă așteptăm', 'action_label': '', 'action_url': '',
                'stations': [self.station.pk], 'starts_at_0': starts.strftime('%Y-%m-%d'),
                'starts_at_1': starts.strftime('%H:%M'), 'ends_at_0': '', 'ends_at_1': ''}
        refused = self.client.post(reverse('admin:partners_partnerannouncement_add'),
                                   {**form, 'stations': [self.other_station.pk]}, **DIALOG)
        self.assertEqual(refused.status_code, 422)
        response = self.client.post(reverse('admin:partners_partnerannouncement_add'), form, **DIALOG)
        self.assertEqual(response.status_code, 204)
        announcement = Announcement.objects.get(title='Concert')
        self.assertEqual((announcement.owner, announcement.status), (self.owner, AnnouncementStatus.DRAFT))
        self.assertEqual(content_changes.pending_for(announcement).action, ContentAction.CREATE)

    def test_an_announcements_button_needs_both_its_text_and_its_link(self):
        starts = timezone.localtime() + timedelta(days=1)
        form = {'title': 'Concert', 'body_markdown': 'Vă așteptăm', 'stations': [self.station.pk],
                'starts_at_0': starts.strftime('%Y-%m-%d'), 'starts_at_1': starts.strftime('%H:%M'),
                'ends_at_0': '', 'ends_at_1': ''}
        url = reverse('admin:partners_partnerannouncement_add')
        for label, link in (('Vezi detalii', ''), ('', 'https://exemplu.test/concert')):
            with self.subTest(label=label, link=link):
                response = self.client.post(url, {**form, 'action_label': label, 'action_url': link}, **DIALOG)
                self.assertEqual(response.status_code, 422)
                self.assertFalse(Announcement.objects.filter(title='Concert').exists())
        both = {**form, 'action_label': 'Vezi detalii', 'action_url': 'https://exemplu.test/concert'}
        self.assertEqual(self.client.post(url, both, **DIALOG).status_code, 204)

    def test_the_station_page_shows_its_articles_and_announcements(self):
        post = feed_post(self.station)
        page = self.client.get(reverse('admin:partners_partnerstation_change', args=(self.station.pk,)))
        self.assertContains(page, 'Articles and announcements')
        self.assertContains(page, post.title)
        self.assertContains(page, reverse('admin:partners_partnerpost_add') + f'?station={self.station.pk}')

    def test_a_rejected_version_says_why_and_listeners_keep_the_old_one(self):
        post = feed_post(self.station)
        change = content_changes.submit(self.owner, self.partner, post, self.post_values(post, title='Altul'))
        content_changes.reject(change, self.staff, 'Titlul nu se potrivește.')
        page = self.client.get(reverse('admin:partners_partnerpost_change', args=(post.pk,)))
        self.assertContains(page, 'Titlul nu se potrivește.')
        self.assertContains(page, 'Listeners still see the version approved before.')

    def test_partners_never_open_staffs_approvals(self):
        self.assertEqual(self.client.get(reverse('admin:partners_contentchange_changelist')).status_code, 403)


class StaffAdminTests(ContentTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.staff)
        self.post = feed_post(self.station)
        self.change = content_changes.submit(self.owner, self.partner, self.post,
                                             self.post_values(self.post, title='Titlu corectat'))

    def test_the_page_shows_before_and_after(self):
        page = self.client.get(reverse('admin:partners_contentchange_change', args=(self.change.pk,)))
        self.assertContains(page, 'Emisiune nouă')
        self.assertContains(page, 'Titlu corectat')

    def test_approve_applies_it(self):
        self.client.post(reverse('admin:partners_contentchange_approve', args=(self.change.pk,)), **DIALOG)
        self.post.refresh_from_db()
        self.assertEqual(self.post.title, 'Titlu corectat')

    def test_reject_needs_a_reason(self):
        url = reverse('admin:partners_contentchange_reject', args=(self.change.pk,))
        self.assertNotEqual(self.client.post(url, {'reason': ''}, **DIALOG).status_code, 204)
        self.change.refresh_from_db()
        self.assertTrue(self.change.is_pending)
        self.client.post(url, {'reason': 'Nu e despre stație.'}, **DIALOG)
        self.change.refresh_from_db()
        self.assertEqual(self.change.status, ContentChangeStatus.REJECTED)

    def test_hiding_an_article_in_staffs_admin_keeps_it_from_its_owner(self):
        url = reverse('admin:radio_crestin_posts_change', args=(self.post.pk,)) + '?_edit=1'
        form = {'title': self.post.title, 'description': self.post.description, 'link': self.post.link,
                'published_0': PUBLISHED.strftime('%Y-%m-%d'), 'published_1': PUBLISHED.strftime('%H:%M'),
                'station': self.station.pk, 'hidden': 'on', 'source': PostSource.FEED}
        self.client.post(url, form, **DIALOG)
        self.post.refresh_from_db()
        self.assertEqual((self.post.hidden, self.post.hidden_by), (True, HiddenBy.STAFF))
        self.client.force_login(self.partner)
        page = self.client.get(reverse('admin:partners_partnerpost_change', args=(self.post.pk,)))
        self.assertContains(page, 'Hidden by the team')
        self.assertNotContains(page, reverse('admin:partners_partnerpost_show', args=(self.post.pk,)))

    def test_staff_never_open_the_partners_lists(self):
        self.assertEqual(self.client.get(reverse('admin:partners_partnerpost_changelist')).status_code, 403)

    def test_the_sidebar_counts_what_waits(self):
        from superapp.apps.radio_crestin import sidebar

        self.assertEqual(sidebar.content_to_approve(None), 1)
        with self.captureOnCommitCallbacks(execute=True):
            content_changes.approve(self.change, self.staff)
        self.assertEqual(sidebar.content_to_approve(None), 0)

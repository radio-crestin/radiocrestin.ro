"""The A/B test of an announcement's notification: the split, no phone twice, opens per variant, and the winner."""
import os
import random
from collections import Counter
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from firebase_admin import credentials, delete_app, initialize_app, messaging
from google.auth import credentials as google_credentials
from google.auth.exceptions import TransportError

from ..admin import announcement_push_test as push_test_admin
from ..models import (
    Announcement, AnnouncementPushRecipient, AnnouncementPushTest, AnnouncementPushVariant, AppUsers,
)
from ..services import announcement_events, announcement_push, announcement_push_test
from ..services.announcement_push import Device
from ..services.listening_days import DAY_TIME_ZONE
from ..tasks.delete_old_announcement_events import delete_old_announcement_events
from ..tasks.send_announcement_push import (
    advance_announcement_push_tests, send_announcement_push, send_announcement_push_winner,
    send_scheduled_announcement_pushes,
)
from .test_announcement_admin import form_data
from .test_announcement_push import CONFIGURED, LOCMEM_CACHE, FakeFcm, make_announcement, make_user

TASKS = 'superapp.apps.radio_crestin.tasks.send_announcement_push'
real_send = messaging.send_each_for_multicast  # the SDK's own: PushTestCase puts a fake in its place


class NoSignIn(credentials.Base):
    def get_credential(self):
        return google_credentials.AnonymousCredentials()


def phones(android, ios):
    return ([Device(id=i, platform='android', token=f'a{i}', device_id=f'a{i}') for i in range(android)]
            + [Device(id=i, platform='ios', token=f'i{i}', device_id=f'i{i}') for i in range(ios)])


class SplitTests(SimpleTestCase):
    def test_every_split_is_even_within_each_platform_and_takes_no_phone_twice(self):
        for android, ios, percent, groups in (
                (70, 30, 50, 2), (701, 299, 25, 3), (5, 0, 100, 2), (40, 60, 10, 5), (1, 1, 1, 2), (997, 3, 33, 10)):
            with self.subTest(android=android, ios=ios, percent=percent, groups=groups):
                dealt = announcement_push_test.split(phones(android, ios), percent, groups)
                everyone = [phone.token for group in dealt for phone in group]
                self.assertEqual(len(dealt), groups)
                self.assertEqual(len(everyone), len(set(everyone)))
                self.assertEqual(len(everyone), max(groups, round((android + ios) * percent / 100)))
                sizes = [len(group) for group in dealt]
                self.assertLessEqual(max(sizes) - min(sizes), 1)
                for platform, total in (('android', android), ('ios', ios)):
                    share = [sum(phone.platform == platform for phone in group) for group in dealt]
                    self.assertLessEqual(max(share) - min(share), 1)
                    self.assertLessEqual(abs(sum(share) - total * len(everyone) / (android + ios)), 1)

    def test_who_is_picked_and_which_variant_they_get_is_random(self):
        seen = Counter()
        for seed in range(400):
            dealt = announcement_push_test.split(phones(6, 4), 50, 2, shuffle=random.Random(seed).shuffle)
            seen.update((phone.token, group) for group, members in enumerate(dealt) for phone in members)
        # 20 phone and variant pairs, each expected 400 * 1/2 * 1/2 = 100 times.
        self.assertEqual(len(seen), 20)
        self.assertTrue(all(60 <= count <= 140 for count in seen.values()), seen)


class ResultTests(SimpleTestCase):
    def variant(self, letter, sent, opened):
        return AnnouncementPushVariant(pk=ord(letter), letter=letter, sent_count=sent, open_count=opened)

    def test_the_best_open_rate_leads_not_the_most_opens(self):
        variants = [self.variant('A', 1000, 60), self.variant('B', 500, 50), self.variant('C', 0, 0)]
        self.assertEqual(announcement_push_test.best(variants).letter, 'B')

    def test_without_opens_or_with_equals_the_notification_itself_leads(self):
        self.assertEqual(announcement_push_test.best([self.variant('B', 10, 0), self.variant('A', 10, 0)]).letter, 'A')
        self.assertEqual(announcement_push_test.best([self.variant('B', 10, 1), self.variant('A', 10, 1)]).letter, 'A')

    def test_a_difference_is_clear_only_with_95_percent_confidence(self):
        clear = announcement_push_test.is_clear
        self.assertTrue(clear([self.variant('A', 2000, 100), self.variant('B', 2000, 150)]))  # p = 0.001
        self.assertFalse(clear([self.variant('A', 2000, 100), self.variant('B', 2000, 115)]))  # p = 0.29
        self.assertFalse(clear([self.variant('A', 20, 0), self.variant('B', 20, 4)]))  # too few opens to tell
        self.assertFalse(clear([self.variant('A', 0, 0), self.variant('B', 0, 0)]))
        # Clear against one variant, not against the other.
        self.assertFalse(clear([
            self.variant('A', 2000, 100), self.variant('B', 2000, 150), self.variant('C', 2000, 145)]))

    def test_a_known_p_value(self):
        # 100 of 2000 against 130 of 2000: chi-squared 4.152, p = 0.0416.
        chance = announcement_push_test.chance(self.variant('A', 2000, 100), self.variant('B', 2000, 130))
        self.assertAlmostEqual(chance, 0.0416, places=4)

    def test_a_rate_is_rounded(self):
        self.assertEqual(push_test_admin._rate(65 / 1067), '6.1%')  # 6.09
        self.assertEqual(push_test_admin._rate(None), '—')

    def test_the_winner_waits_for_the_morning(self):
        for sent, hours, due in (
                ((2027, 1, 5, 10, 0), 4, (2027, 1, 5, 14, 0)),
                ((2027, 1, 5, 17, 59), 4, (2027, 1, 5, 21, 59)),
                ((2027, 1, 5, 18, 0), 4, (2027, 1, 6, 8, 0)),
                ((2027, 1, 5, 23, 30), 4, (2027, 1, 6, 8, 0)),
                ((2027, 1, 5, 4, 0), 4, (2027, 1, 5, 8, 0))):
            sent, due = (datetime(*moment, tzinfo=DAY_TIME_ZONE) for moment in (sent, due))
            self.assertEqual(announcement_push_test.winner_due_at(sent, hours), due)


    def test_an_overdue_winner_goes_at_once_by_day_in_the_morning_at_night_and_never_a_day_late(self):
        test = AnnouncementPushTest(
            announcement=Announcement(push_ab_hours=4), sent_at=datetime(2027, 1, 5, 18, 0, tzinfo=DAY_TIME_ZONE))
        for now, goes_at in (  # due on the 6th at 8:00
                ((5, 20, 0), (6, 8, 0)), ((6, 12, 30), (6, 12, 30)), ((6, 21, 59), (6, 21, 59)),
                ((6, 23, 0), None), ((7, 2, 0), None), ((7, 8, 0), None)):
            now = datetime(2027, 1, *now, tzinfo=DAY_TIME_ZONE)
            goes_at = goes_at and datetime(2027, 1, *goes_at, tzinfo=DAY_TIME_ZONE)
            self.assertEqual(announcement_push_test.winner_goes_at(test, now), goes_at, now)


class SignInTests(SimpleTestCase):
    def test_it_signs_in_only_when_the_last_sign_in_ran_out_and_says_when_it_is_refused(self):
        credential = MagicMock(valid=True)
        app = SimpleNamespace(credential=SimpleNamespace(get_credential=lambda: credential))
        announcement_push.sign_in(app)
        credential.refresh.assert_not_called()
        credential.valid, credential.refresh.side_effect = False, TransportError('no network')
        with self.assertRaises(TransportError):
            announcement_push.sign_in(app)


@override_settings(CACHES=LOCMEM_CACHE)
class PushTestCase(TestCase):
    def setUp(self):
        self.fcm, self.sign_in = FakeFcm(), lambda app: None
        for context in (
                patch.dict(os.environ, CONFIGURED),
                patch.object(announcement_push, '_firebase_app', return_value=object()),
                patch.object(announcement_push, 'sign_in', side_effect=lambda app: self.sign_in(app)),
                patch.object(messaging, 'send_each_for_multicast', side_effect=lambda *a, **k: self.fcm(*a, **k))):
            context.start()
            self.addCleanup(context.stop)
        track = patch.object(announcement_push, 'track_event')
        self.track_event = track.start()
        self.addCleanup(track.stop)

    def make_users(self, count, prefix='p', start=0):
        AppUsers.objects.bulk_create([
            AppUsers(anonymous_id=f'{prefix}{i}', device_platform='ios' if i % 4 == 0 else 'android',
                     device_fcm_token=f'token-{prefix}{i}') for i in range(start, start + count)])

    def make_test(self, *variants, **fields):
        announcement = make_announcement(**{
            'push_enabled': True, 'push_ab_test': True, 'push_title': 'Tonight', 'push_body': 'At 19:00', **fields})
        for variant in variants or ({'title': 'Starts at 19:00'},):
            AnnouncementPushVariant.objects.create(announcement=announcement, **variant)
        announcement_push_test.name_variants(announcement)
        return announcement

    def received(self):
        """token -> the titles it was sent."""
        got = {}
        for message in self.fcm.messages:
            for token in message.tokens:
                got.setdefault(token, []).append(message.notification.title)
        return got

    def sent_test(self, announcement):
        return AnnouncementPushTest.objects.get(announcement=announcement)

    def variant(self, announcement, letter):
        return announcement.push_variants.get(letter=letter)

    def open(self, announcement, device_id):
        return announcement_events.ingest({
            'device_id': device_id, 'platform': 'android',
            'events': [{'type': 'push_opened', 'slug': announcement.slug}]})


class SendTests(PushTestCase):
    def test_half_the_phones_get_the_variants_evenly_and_the_rest_wait(self):
        self.make_users(40)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)

        self.assertEqual(Counter(title for titles in self.received().values() for title in titles),
                         {'Tonight': 10, 'Starts at 19:00': 10})
        self.assertEqual([self.variant(announcement, letter).sent_count for letter in 'AB'], [10, 10])
        announcement.refresh_from_db()
        self.assertEqual(announcement.push_sent_count, 20)
        self.assertIsNotNone(announcement.push_sent_at)
        self.assertIsNotNone(self.sent_test(announcement).sent_at)
        self.assertEqual({call.args[2]['ab_variant']: call.args[2]['sent_count']
                          for call in self.track_event.call_args_list}, {'A': 10, 'B': 10})

    def test_each_variant_shows_its_own_look_and_takes_the_rest_from_a(self):
        self.make_users(8)
        announcement = self.make_test(
            {'color': '#0F6E63', 'subtitle': 'Live'}, {'no_image': True, 'body': 'Do not miss it'},
            push_image='announcements/push/a.png', push_ab_percent=100)
        with patch.object(announcement_push, 'image_url', side_effect=lambda image: f'https://cdn/{image}' if image else ''):
            send_announcement_push(announcement.pk)
        sent = {(m.notification.title, m.notification.body): m for m in self.fcm.messages}
        self.assertEqual(len(self.fcm.messages), 3)
        b = next(m for m in self.fcm.messages if m.android.notification.color)
        self.assertEqual((b.notification.title, b.notification.body), ('Tonight', 'At 19:00'))
        self.assertEqual(b.notification.image, 'https://cdn/announcements/push/a.png')
        self.assertEqual(b.android.notification.color, '#0F6E63')
        alert = b.apns.payload.aps.alert
        self.assertEqual((alert.title, alert.subtitle, alert.body), ('Tonight', 'Live', 'At 19:00'))
        c = sent[('Tonight', 'Do not miss it')]
        self.assertIsNone(c.notification.image)
        self.assertIsNone(c.apns.payload.aps.alert)
        self.assertEqual(c.data, {'type': 'announcement', 'slug': 'concert'})  # what the apps in the stores read

    def test_sending_again_reaches_nobody_twice(self):
        self.make_users(20)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        send_announcement_push(announcement.pk)
        self.assertTrue(all(len(titles) == 1 for titles in self.received().values()))
        self.assertEqual(len(self.received()), 10)

    def test_a_send_that_stops_halfway_goes_on_with_the_phones_left(self):
        self.make_users(40)
        announcement = self.make_test()
        calls = []

        def breaks(app):
            calls.append(app)
            if len(calls) == 2:
                raise ConnectionError('no network')

        with patch.object(announcement_push_test, 'BATCH_SIZE', 4):
            self.sign_in = breaks
            with self.assertRaises(ConnectionError):
                send_announcement_push(announcement.pk)
            self.assertIsNone(self.sent_test(announcement).sent_at)
            self.assertEqual(len(self.received()), 4)
            self.assertEqual(AnnouncementPushRecipient.objects.filter(sent_at=None, failed=False).count(), 16)
            self.sign_in = lambda app: None
            send_announcement_push(announcement.pk)
        self.assertEqual(len(self.received()), 20)
        self.assertTrue(all(len(titles) == 1 for titles in self.received().values()))
        self.assertEqual([self.variant(announcement, letter).sent_count for letter in 'AB'], [10, 10])

    def test_phones_a_broken_batch_did_reach_do_not_get_it_again(self):
        """The SDK sends a batch's messages apart and raises when Google's sign-in fails for one: the others went."""
        self.make_users(20)
        announcement = self.make_test(push_ab_percent=100)
        sdk = initialize_app(NoSignIn(), {'projectId': 'test'}, name='test-broken-batch')
        self.addCleanup(delete_app, sdk)
        reached, failures = [], ['token-p7']

        def post(client, method, url, headers=None, json=None):
            token = json['message']['token']
            if token in failures:
                failures.remove(token)
                raise TransportError('connection dropped')
            reached.append(token)
            return {'name': 'projects/test/messages/1'}

        self.fcm = lambda message, app=None: real_send(message, app=sdk)
        with patch('firebase_admin._http_client.JsonHttpClient.body', autospec=True, side_effect=post):
            for _run in range(2):  # the second as the beat task hands it on
                try:
                    send_announcement_push(announcement.pk)
                except Exception as error:
                    self.assertIn('connection dropped', str(error))
        self.assertEqual(failures, [])
        self.assertEqual({token: count for token, count in Counter(reached).items() if count > 1}, {})
        # The other variant went on; who of the broken batch got it isn't known, so its variant counts none of them.
        self.assertIsNotNone(self.sent_test(announcement).sent_at)
        self.assertEqual(sorted(self.variant(announcement, letter).sent_count for letter in 'AB'), [0, 10])

    def test_a_phone_with_two_rows_gets_one_notification(self):
        self.make_users(10)
        make_user('again', token='token-p1')
        announcement = self.make_test(push_ab_percent=100)
        send_announcement_push(announcement.pk)
        self.assertEqual(len(self.received()['token-p1']), 1)
        self.assertFalse(AnnouncementPushRecipient.objects.filter(device_id='p1').exists())  # the newest row's

    def test_phones_that_refuse_it_are_not_counted_as_sent(self):
        self.make_users(10)
        self.fcm = FakeFcm(unregistered={'token-p1'}, other_failures={'token-p2'})
        announcement = self.make_test(push_ab_percent=100)
        send_announcement_push(announcement.pk)
        self.assertEqual(sum(v.sent_count for v in announcement.push_variants.all()), 8)
        self.assertIsNone(AppUsers.objects.get(anonymous_id='p1').device_fcm_token)
        self.assertEqual(self.open(announcement, 'p2'), 1)
        self.assertEqual(sum(v.open_count for v in announcement.push_variants.all()), 0)

    def test_fewer_phones_than_variants_sends_nothing_and_can_be_tried_again(self):
        self.make_users(1)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        self.assertEqual(self.fcm.messages, [])
        self.assertFalse(AnnouncementPushTest.objects.exists())
        self.make_users(5, prefix='new')
        send_announcement_push(announcement.pk)
        self.assertEqual(len(self.received()), 3)

    def test_without_variants_or_with_the_switch_off_everyone_gets_the_notification(self):
        self.make_users(6)
        off = self.make_test(push_ab_test=False)
        send_announcement_push(off.pk)
        bare = make_announcement(slug='bare', push_enabled=True, push_ab_test=True, push_title='Plain')
        send_announcement_push(bare.pk)
        self.assertEqual({tuple(titles) for titles in self.received().values()}, {('Tonight', 'Plain')})
        self.assertEqual(len(self.received()), 6)
        self.assertFalse(AnnouncementPushTest.objects.exists())


class OpenTests(PushTestCase):
    def test_an_open_counts_once_for_the_variant_the_phone_got(self):
        self.make_users(20)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        # The id the app reports is its own (anonymous_id): the phone that token-p7 reaches says "p7".
        got_b = next(token for token, titles in self.received().items() if titles == ['Starts at 19:00'])
        device_id = got_b.removeprefix('token-')
        self.open(announcement, device_id)
        with patch.object(announcement_events, '_first_in_window', return_value=True):  # a minute later
            self.open(announcement, device_id)
        self.assertEqual([self.variant(announcement, letter).open_count for letter in 'AB'], [0, 1])
        announcement.refresh_from_db()
        self.assertEqual(announcement.push_opens, 2)  # the announcement's own total counts as before

    def test_opens_of_phones_outside_the_test_and_other_events_change_nothing(self):
        self.make_users(20)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        tested = set(AnnouncementPushRecipient.objects.values_list('device_id', flat=True))
        self.open(announcement, next(f'p{i}' for i in range(20) if f'p{i}' not in tested))
        self.open(announcement, 'a-stranger')
        announcement_events.ingest({'device_id': next(iter(tested)), 'events': [
            {'type': 'impression', 'slug': announcement.slug}, {'type': 'clicked', 'slug': announcement.slug}]})
        self.assertEqual(sum(v.open_count for v in announcement.push_variants.all()), 0)


class WinnerTests(PushTestCase):
    def sent(self, hours_ago=5, opens=(('B', 3), ('A', 1)), **fields):
        """A test on half of 40 phones, sent some hours ago (by day), with its opens."""
        self.make_users(40)
        announcement = self.make_test(**fields)
        send_announcement_push(announcement.pk)
        for letter, count in opens:
            for row in AnnouncementPushRecipient.objects.filter(variant__letter=letter)[:count]:
                self.open(announcement, row.device_id)
        self.noon = timezone.now().astimezone(DAY_TIME_ZONE).replace(hour=12, minute=0)
        AnnouncementPushTest.objects.update(sent_at=self.noon - timedelta(hours=hours_ago))
        Announcement.objects.update(starts_at=self.noon - timedelta(days=2))
        return announcement

    def advance(self, now=None):
        """One run of the beat task at `now`, with the sends it queues run at once."""
        with patch(f'{TASKS}.send_announcement_push_winner.delay', side_effect=send_announcement_push_winner), \
                patch(f'{TASKS}.send_announcement_push.delay', side_effect=send_announcement_push), \
                self.captureOnCommitCallbacks(execute=True):
            return announcement_push_test.advance(now or self.noon)

    def test_the_best_open_rate_goes_to_every_phone_left_out_and_only_to_them(self):
        announcement = self.sent(hours_ago=4)
        before = self.received()
        self.assertEqual(self.advance(), {'picked': 1, 'resumed': 0})
        after = self.received()
        self.assertEqual(len(after), 40)
        self.assertTrue(all(len(titles) == 1 for titles in after.values()))
        self.assertEqual({titles[0] for token, titles in after.items() if token not in before}, {'Starts at 19:00'})
        test = self.sent_test(announcement)
        self.assertEqual((test.winner.letter, test.decided_by_staff, test.rest_sent_count), ('B', False, 20))
        announcement.refresh_from_db()
        self.assertEqual(announcement.push_sent_count, 40)
        # The winner's later opens are counted apart: the test's own numbers stay comparable.
        late = AnnouncementPushRecipient.objects.filter(in_rest=True).first()
        self.open(announcement, late.device_id)
        self.assertEqual(self.sent_test(announcement).rest_open_count, 1)
        self.assertEqual(self.variant(announcement, 'B').open_count, 3)
        self.assertEqual(self.advance(), {'picked': 0, 'resumed': 0})
        self.assertEqual(len(self.received()), 40)

    def test_not_before_its_time_nor_while_hidden_nor_a_day_late_nor_when_staff_pick(self):
        announcement = self.sent(hours_ago=3)
        nothing = {'picked': 0, 'resumed': 0}
        self.assertEqual(self.advance(), nothing)
        late = self.noon + timedelta(hours=1)
        for fields in ({'status': 'draft'}, {'ends_at': self.noon}, {'push_ab_winner': 'manual'}):
            Announcement.objects.update(**fields)
            self.assertEqual(self.advance(late), nothing, fields)
            Announcement.objects.update(status='active', ends_at=None, push_ab_winner='auto')
        self.assertEqual(self.advance(late + timedelta(days=1, minutes=1)), nothing)
        self.assertEqual(self.advance(late)['picked'], 1)
        self.assertEqual(self.sent_test(announcement).winner.letter, 'B')

    def test_a_test_on_everyone_has_no_winner_to_send(self):
        announcement = self.sent(push_ab_percent=100)
        self.assertEqual(self.advance(), {'picked': 0, 'resumed': 0})
        test = self.sent_test(announcement)
        self.assertFalse(announcement_push_test.can_pick(test))
        self.assertFalse(announcement_push_test.pick(test, self.variant(announcement, 'B'), by_staff=True))

    def test_staff_can_pick_any_variant_once(self):
        announcement = self.sent(hours_ago=1)
        test = self.sent_test(announcement)
        with patch(f'{TASKS}.send_announcement_push_winner.delay', side_effect=send_announcement_push_winner), \
                self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(announcement_push_test.pick(test, self.variant(announcement, 'A'), by_staff=True))
            self.assertFalse(announcement_push_test.pick(test, self.variant(announcement, 'B'), by_staff=True))
        test = self.sent_test(announcement)
        self.assertEqual((test.winner.letter, test.decided_by_staff), ('A', True))
        self.assertTrue(all(len(titles) == 1 for titles in self.received().values()))

    def test_a_phone_whose_record_was_deleted_and_made_again_is_not_notified_twice(self):
        # delete_old_anonymous_users drops a phone's row after a week; opening the app makes a new one.
        self.sent(hours_ago=4)
        tested = {token.removeprefix('token-') for token in self.received()}
        AppUsers.objects.all().delete()
        self.make_users(40)
        for user in AppUsers.objects.all():  # with a new push token too
            AppUsers.objects.filter(pk=user.pk).update(device_fcm_token=f'new-{user.anonymous_id}')
        self.advance()
        later = {token.removeprefix('new-') for token in self.received() if token.startswith('new-')}
        self.assertEqual(len(later), 20)
        self.assertEqual(later & tested, set())

    def test_phones_that_joined_since_get_the_winner_and_those_that_left_do_not(self):
        self.sent(hours_ago=4)
        left = next(f'p{i}' for i in range(40) if f'token-p{i}' not in self.received())
        AppUsers.objects.filter(anonymous_id=left).update(device_fcm_token=None)
        self.make_users(1, prefix='new')
        self.advance()
        self.assertIn('token-new0', self.received())
        self.assertNotIn(f'token-{left}', self.received())

    def test_a_stuck_send_is_handed_to_a_worker_again_once_per_wait(self):
        announcement = self.sent(hours_ago=1)
        AnnouncementPushRecipient.objects.filter(pk__in=AnnouncementPushRecipient.objects.values('pk')[:3]).update(
            sent_at=None)
        AnnouncementPushTest.objects.update(sent_at=None, queued_at=self.noon - timedelta(minutes=16))
        with patch(f'{TASKS}.send_announcement_push.delay') as delay:
            self.assertEqual(announcement_push_test.advance(self.noon), {'picked': 0, 'resumed': 1})
            self.assertEqual(announcement_push_test.advance(self.noon), {'picked': 0, 'resumed': 0})
        delay.assert_called_once_with(announcement.pk)

    def test_a_winner_overdue_at_night_waits_for_the_morning(self):
        """It was due by day but couldn't go: the announcement starts at midnight, or staff shorten the wait at night."""
        announcement = self.sent(hours_ago=0)  # at noon, so due at 16:00
        midnight = (self.noon + timedelta(days=1)).replace(hour=0, minute=0, second=0)
        Announcement.objects.filter(pk=announcement.pk).update(starts_at=midnight)
        for now in (midnight, midnight + timedelta(hours=7, minutes=59)):
            self.assertEqual(self.advance(now)['picked'], 0, now)
        self.assertEqual(len(self.received()), 20)
        self.assertEqual(self.advance(midnight + timedelta(hours=8))['picked'], 1)

    def test_a_stuck_send_does_not_go_on_once_the_announcement_is_hidden_or_over(self):
        for fields in ({'status': 'draft'}, {'ends_at': timezone.now() - timedelta(hours=1)}):
            with self.subTest(fields):
                AppUsers.objects.all().delete()
                self.make_users(10)
                announcement = self.make_test(slug=f'hidden-{next(iter(fields))}',
                                              starts_at=timezone.now() - timedelta(days=1))
                fake = self.fcm
                self.fcm = lambda *a, **k: (_ for _ in ()).throw(ConnectionError('no network'))
                with self.assertRaises(ConnectionError):
                    send_announcement_push(announcement.pk)
                self.fcm = fake
                Announcement.objects.filter(pk=announcement.pk).update(**fields)
                self.advance(timezone.now() + timedelta(days=3))
                self.assertEqual(self.received(), {})

    def test_a_stuck_winner_goes_on_by_day_while_the_announcement_shows_for_a_day(self):
        self.sent(hours_ago=4)
        test, hour = AnnouncementPushTest.objects.get(), timedelta(hours=1)
        midnight = (self.noon + timedelta(days=1)).replace(hour=0, minute=0, second=0)
        pick = {'winner': self.variant(test.announcement, 'B'), 'decided_at': self.noon, 'queued_at': self.noon}
        for by_staff, now, fields, goes_on in (
                (False, self.noon + hour, {}, True),
                (False, self.noon + hour, {'status': 'draft'}, False),
                (False, self.noon + hour, {'ends_at': self.noon}, False),
                (False, midnight, {}, False),
                (True, midnight, {}, True),  # staff sent it: what they started goes on
                (False, midnight + 8 * hour, {}, True),
                (True, self.noon + 24 * hour, {}, False)):
            with self.subTest(by_staff=by_staff, now=now, **fields):
                AnnouncementPushTest.objects.update(decided_by_staff=by_staff, **pick)
                Announcement.objects.update(**{'status': 'active', 'ends_at': None, **fields})
                with patch(f'{TASKS}.send_announcement_push_winner.delay') as delay:
                    self.assertEqual(announcement_push_test.advance(now), {'picked': 0, 'resumed': int(goes_on)})
                self.assertEqual(delay.call_count, int(goes_on))

    def test_the_phones_are_forgotten_with_the_events_and_the_numbers_stay(self):
        announcement = self.sent(hours_ago=1)
        AnnouncementPushTest.objects.update(created_at=timezone.now() - timedelta(days=181))
        delete_old_announcement_events()
        self.assertFalse(AnnouncementPushRecipient.objects.exists())
        self.assertEqual(self.variant(announcement, 'B').open_count, 3)
        # Nobody knows any more who was in the test: a winner could reach them twice.
        self.assertFalse(announcement_push_test.can_pick(self.sent_test(announcement)))

    def test_the_beat_task_does_nothing_without_push(self):
        self.sent(hours_ago=4)
        with patch.dict(os.environ, {announcement_push.CREDENTIALS_ENV: ''}):
            self.assertEqual(advance_announcement_push_tests()['picked'], 0)


class AdminTests(PushTestCase):
    """The whole test from the announcement's page: made, sent, compared, its winner sent."""

    def setUp(self):
        super().setUp()
        admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        self.client.force_login(admin)

    def url(self, name, *args):
        return reverse(f'admin:radio_crestin_announcement_{name}', args=args)

    def save(self, announcement=None, variants=(), initial=0, **fields):
        """Saves the edit form with these variant rows; returns the response."""
        data = {
            **form_data(push_enabled='on', push_title='Tonight', push_body='At 19:00', push_ab_test='on',
                        push_ab_percent='50', push_ab_winner='auto', push_ab_hours='4'),
            **{f'{prefix}-{name}': '0' for prefix in ('push_variants', 'images')
               for name in ('TOTAL_FORMS', 'INITIAL_FORMS', 'MIN_NUM_FORMS', 'MAX_NUM_FORMS')},
            'push_variants-TOTAL_FORMS': str(len(variants)), 'push_variants-INITIAL_FORMS': str(initial), **fields,
        }
        starts = data.pop('starts_at').split(' ')
        data.update({'starts_at_0': starts[0], 'starts_at_1': starts[1]})
        for index, variant in enumerate(variants):
            data.update({f'push_variants-{index}-{name}': value for name, value in variant.items()})
        url = self.url('change', announcement.pk) if announcement else self.url('add')
        return self.client.post(url, {name: value for name, value in data.items() if value is not None})

    def errors(self, response):
        self.assertEqual(response.status_code, 200)
        formset = next(item.formset for item in response.context['inline_admin_formsets']
                       if item.formset.prefix == 'push_variants')
        return ' '.join([*formset.non_form_errors(), *(
            error for form in formset.forms for errors in form.errors.values() for error in errors)])

    def test_a_notification_gets_its_variants_in_the_form(self):
        response = self.save(variants=[{'title': 'Starts at 19:00'}, {'color': '#0F6E63', 'subtitle': 'Live'}])
        self.assertEqual(response.status_code, 302)
        announcement = Announcement.objects.get(slug='concert')
        self.assertTrue(announcement.push_ab_test)
        self.assertEqual([(v.letter, v.title, v.color) for v in announcement.push_variants.all()],
                         [('B', 'Starts at 19:00', ''), ('C', '', '#0F6E63')])
        self.assertIn('"object": "C"', LogEntry.objects.latest('id').change_message)

        # B is deleted: C takes its letter.
        rows = [{'id': v.pk, 'announcement': announcement.pk, 'title': v.title, 'color': v.color}
                for v in announcement.push_variants.all()]
        rows[0]['DELETE'] = 'on'
        self.assertEqual(self.save(announcement, rows, initial=2).status_code, 302)
        self.assertEqual([(v.letter, v.color) for v in announcement.push_variants.all()], [('B', '#0F6E63')])

    def test_variants_that_look_the_same_or_none_at_all_are_refused(self):
        self.assertIn('Variant B looks the same as variant A', self.errors(self.save(variants=[{'title': 'Tonight'}])))
        self.assertIn('Variant C looks the same as variant B', self.errors(self.save(
            variants=[{'title': 'Hello'}, {'title': 'Hello', 'body': 'At 19:00'}])))
        self.assertIn('Add at least one variant', self.errors(self.save()))
        self.assertIn('Enter a hex color', self.errors(self.save(variants=[{'color': 'green'}])))
        self.assertIn('Variant C is empty', self.errors(self.save(variants=[{'title': 'Hello'}, {}])))
        self.assertFalse(Announcement.objects.filter(slug='concert').exists())
        self.assertEqual(self.save(push_ab_test=None, variants=[{}]).status_code, 302)  # off: no variants needed

    def test_what_is_wrong_with_the_variants_shows_on_the_notification_tab(self):
        for variants, says in (
                ([], 'Add at least one variant'), ([{}], 'Correct the variants below'),
                ([{'title': 'Tonight'}], 'Correct the variants below'), ([{'color': 'green'}], 'Correct the variants')):
            with self.subTest(says=says, variants=variants):
                page = self.save(variants=variants)
                self.assertContains(page, "activeFieldsetTab: 'notification'")
                self.assertIn(says, page.context['adminform'].form.errors['push_ab_test'][0])

    def test_a_zero_is_refused_and_an_empty_number_is_the_default(self):
        variants = [{'title': 'Hello'}]
        for field in ('push_ab_percent', 'push_ab_hours'):
            page = self.save(variants=variants, **{field: '0'})
            self.assertEqual(page.status_code, 200)
            self.assertIn('greater than or equal to 1', page.context['adminform'].form.errors[field][0])
        self.assertEqual(self.save(variants=variants, push_ab_percent='', push_ab_hours='').status_code, 302)
        saved = Announcement.objects.get(slug='concert')
        self.assertEqual((saved.push_ab_percent, saved.push_ab_hours), (50, 4))
        # Off, its fields are hidden: a 0 left in one doesn't hold the form.
        self.assertEqual(self.save(slug='other', push_ab_test=None, push_ab_percent='0').status_code, 302)

    def test_the_form_calls_the_button_and_the_variants_as_the_page_does(self):
        test, plain = self.make_test(), make_announcement(slug='plain', push_enabled=True)
        form = self.client.get(self.url('change', test.pk), {'_edit': 1})
        # The button, when to send it and the status, which both name it.
        self.assertContains(form, 'Start the A/B test', count=3)
        self.assertNotContains(form, 'Send push notification')
        self.assertContains(form, 'data-variant-title="Variant *"')
        self.assertContains(form, 'announcements/push_variants.js')
        self.assertNotContains(self.client.get(self.url('change', plain.pk), {'_edit': 1}), 'Start the A/B test')

    def test_the_page_is_drawn_again_when_the_test_moves_on_and_counts_opens_meanwhile(self):
        self.make_users(40)
        announcement = self.make_test()
        url, long_ago = self.url('push_test', announcement.pk), timezone.now() - timedelta(days=8)

        def moved_on(stage):
            answer = self.client.get(url, {'stage': stage})
            if answer.status_code == 204:
                self.assertIn('ui:saved', answer.headers['HX-Trigger'])
                return True
            self.assertContains(answer, 'ui-announcement-push-test')
            return False

        Announcement.objects.update(push_confirmed_at=timezone.now())
        self.assertFalse(moved_on('starting'))
        self.assertContains(self.client.get(url), 'every 5s')
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, 'aria-disabled="true" data-tip="The test is starting…"')
        send_announcement_push(announcement.pk)
        self.assertTrue(moved_on('starting'))
        self.assertFalse(moved_on('sent'))
        self.assertContains(self.client.get(url), 'every 30s')
        AnnouncementPushTest.objects.update(winner=self.variant(announcement, 'B'), decided_at=timezone.now())
        self.assertTrue(moved_on('sent'))
        self.assertContains(self.client.get(url), 'every 5s')
        AnnouncementPushTest.objects.update(rest_sent_at=timezone.now())
        self.assertTrue(moved_on('sending-winner'))
        AnnouncementPushTest.objects.update(queued_at=long_ago)
        self.assertNotContains(self.client.get(url), 'hx-get')

    def test_the_whole_test_from_the_page(self):
        self.make_users(40)
        announcement = self.make_test({'title': '<b>Starts</b> at 19:00'}, push_ab_winner='manual')
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, 'Start the A/B test')
        self.assertContains(page, '2 variants go to 50% of the phones')
        self.assertContains(page, '&lt;b&gt;Starts&lt;/b&gt; at 19:00')
        send = self.url('send_push_notification', announcement.pk)
        asks = self.client.get(send)
        self.assertContains(asks, '2 variants, each to about 10 phones')
        self.assertContains(asks, 'the other 20 phones')
        self.assertContains(asks, 'With fewer than 1,000 phones per variant')
        self.assertFalse(AnnouncementPushTest.objects.exists())

        # Until a worker takes it, the page says it is starting, and asks again by itself.
        with patch(f'{TASKS}.send_announcement_push.delay') as delay:
            self.client.post(send, {'confirm': 'yes'})
        delay.assert_called_once_with(announcement.pk)
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, 'The test is starting')
        self.assertNotContains(page, 'Not sent yet. 2 variants')
        self.assertContains(page, f'hx-get="{self.url("push_test", announcement.pk)}?stage=starting"')
        send_announcement_push(announcement.pk)
        self.assertEqual(len(self.received()), 20)
        for row in AnnouncementPushRecipient.objects.filter(variant__letter='B')[:3]:
            self.open(announcement, row.device_id)
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, '3 of 10 phones')
        self.assertContains(page, '30.0%')
        self.assertContains(page, 'Best so far', count=1)
        self.assertContains(page, 'The difference may still be chance')

        # Sent once: the button is off, and its address refuses.
        self.assertContains(page, 'It was sent as an A/B test')
        self.client.post(send, {'confirm': 'yes'})
        self.assertEqual(len(self.received()), 20)

        pick = self.url('pick_winner', announcement.pk, 'B')
        self.assertContains(page, pick)
        self.assertContains(self.client.get(pick), '3 of 10 phones opened it')
        with patch(f'{TASKS}.send_announcement_push_winner.delay', side_effect=send_announcement_push_winner), \
                self.captureOnCommitCallbacks(execute=True):
            self.client.post(pick, {'confirm': 'yes'})
        self.assertEqual(len(self.received()), 40)
        self.assertTrue(all(len(titles) == 1 for titles in self.received().values()))
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, 'Variant B won: picked by your team.')
        self.assertContains(page, 'It went to the other 20 phones')
        self.assertNotContains(page, pick)

    def test_the_page_says_when_sending_stopped_for_good(self):
        self.make_users(40)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        stopped = 'It goes on by itself only while the announcement is showing'
        long_ago = timezone.now() - timedelta(minutes=16)
        for fields in ({'sent_at': None}, {'winner': self.variant(announcement, 'B'), 'decided_at': long_ago}):
            AnnouncementPushTest.objects.update(**{'sent_at': long_ago, 'queued_at': long_ago, **fields})
            for status, says in (('active', False), ('draft', True)):
                with self.subTest(status=status, fields=list(fields)):
                    Announcement.objects.update(status=status)
                    page = self.client.get(self.url('push_test', announcement.pk))
                    (self.assertContains if says else self.assertNotContains)(page, stopped)

    def test_what_was_sent_cannot_be_edited(self):
        self.make_users(40)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        b = self.variant(announcement, 'B')
        form = self.client.get(self.url('change', announcement.pk), {'_edit': '1'})
        self.assertEqual(form.status_code, 200)
        self.assertNotContains(form, 'name="push_variants-0-title"')
        self.save(announcement, [{'id': b.pk, 'announcement': announcement.pk, 'title': 'Changed'}], initial=1,
                  push_title='Changed', push_ab_percent='90', push_ab_hours='6', title='New card title')
        announcement.refresh_from_db()
        b.refresh_from_db()
        self.assertEqual(announcement.title, 'New card title')  # the card itself can change
        self.assertEqual((announcement.push_title, announcement.push_ab_percent, b.title),
                         ('Tonight', 50, 'Starts at 19:00'))
        self.assertEqual(announcement.push_ab_hours, 6)  # until a winner is picked

    def test_a_send_at_the_start_time_is_the_test_too(self):
        self.make_users(40)
        announcement = self.make_test(push_schedule='at_start', starts_at=timezone.now() + timedelta(hours=1))
        self.client.post(self.url('send_push_notification', announcement.pk), {'confirm': 'yes'})
        self.assertEqual(self.received(), {})
        page = self.client.get(self.url('change', announcement.pk))
        self.assertContains(page, 'Confirmed: it starts by itself on')
        Announcement.objects.update(starts_at=timezone.now() - timedelta(minutes=1))
        with patch(f'{TASKS}.send_announcement_push.delay', side_effect=send_announcement_push):
            send_scheduled_announcement_pushes()
            send_scheduled_announcement_pushes()
        self.assertEqual(len(self.received()), 20)

    def test_test_devices_get_every_variant(self):
        announcement = self.make_test()
        announcement.test_devices.add(make_user('mine'))
        url = self.url('send_test_notification', announcement.pk)
        self.assertContains(self.client.get(url), 'Each device gets every variant.')
        self.client.post(url, {'confirm': 'yes'})
        self.assertEqual(self.received(), {'token-mine': ['Tonight', 'Starts at 19:00']})
        self.assertFalse(AnnouncementPushTest.objects.exists())

    def test_picking_needs_the_change_permission(self):
        self.make_users(40)
        announcement = self.make_test()
        send_announcement_push(announcement.pk)
        viewer = get_user_model().objects.create_user(email='viewer@example.com', password='x')
        get_user_model().objects.filter(pk=viewer.pk).update(is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(
            codename='view_announcement', content_type__app_label='radio_crestin'))
        self.client.force_login(viewer)
        pick = self.url('pick_winner', announcement.pk, 'B')
        self.assertEqual(self.client.post(pick, {'confirm': 'yes'}).status_code, 403)
        self.assertNotContains(self.client.get(self.url('change', announcement.pk)), pick)
        self.assertIsNone(self.sent_test(announcement).winner)

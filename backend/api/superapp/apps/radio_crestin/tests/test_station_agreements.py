import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    AgreementStatus, ContactKind, ContactMessage, Decision, Platform, StationAgreement, StationAgreementSubmission,
    StationPlatformSettings, Stations, StationStreams,
)
from ..models.station_agreements import CODE_ALPHABET, CODE_LENGTH
from ..services import contact_notify, station_agreement_emails, station_agreement_terms as terms
from ..services import station_agreements
from .helpers import make_station

LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
ANSWER_EMAILS = 'superapp.apps.radio_crestin.views.station_agreements_api.send_station_agreement_answer_emails.delay'
REQUEST_TASK = 'superapp.apps.radio_crestin.admin.station_agreements.send_station_agreement_request.delay'


def url(code):
    return f'/api/v1/station-agreements/{code}/'


def accept(**overrides):
    data = {
        'decision': 'accept',
        'station_name': 'Radio Speranța',
        'station_website': 'radiosperanta.ro',
        'station_email': 'Contact@RadioSperanta.ro',
        'stream_urls': 'https://stream.radiosperanta.ro/live',
        'owner_type': 'organization',
        'legal_name': 'Asociația Speranța',
        'tax_id': 'RO123456',
        'address': 'Str. Florilor 1, Cluj-Napoca',
        'country': 'România',
        'music_licences': 'UCMR-ADA nr. 12/2024',
        'representative_name': 'Ion Popescu',
        'representative_role': 'Președinte',
        'representative_email': 'ion@radiosperanta.ro',
        'signature': 'ion  popescu',
        'platforms': list(Platform.values),
        'consents': list(terms.CONSENT_KEYS),
    }
    data.update(overrides)
    return data


def decline(**overrides):
    data = {'decision': 'decline', 'representative_name': 'Ion Popescu', 'representative_email': 'ion@example.com',
            'decline_reason': 'Nu dorim.', 'legal_name': 'should be dropped'}
    data.update(overrides)
    return data


def titled_station(slug, title, **extra):
    station = make_station(slug, **extra)
    station.title = title
    station.save()
    return station


class AgreementTestCase(TestCase):
    def setUp(self):
        self.station = titled_station('radio-speranta', 'Radio Speranța', email='Contact@RadioSperanta.ro')
        self.agreement = station_agreements.for_station(self.station)


class CreatingTests(AgreementTestCase):
    def test_code_is_short_unambiguous_and_unique(self):
        code = self.agreement.code
        self.assertEqual(len(code), CODE_LENGTH)
        self.assertTrue(set(code) <= set(CODE_ALPHABET))
        self.assertNotEqual(station_agreements.for_station(make_station('other')).code, code)

    def test_for_station_is_created_once_and_addressed_to_the_station(self):
        self.assertEqual(station_agreements.for_station(self.station), self.agreement)
        self.assertEqual(self.agreement.send_to, 'contact@radiosperanta.ro')
        self.assertEqual(self.agreement.station_title, 'Radio Speranța')
        self.assertEqual(self.agreement.status, AgreementStatus.NOT_SENT)

    def test_first_valid_address_of_a_list(self):
        station = make_station('two', email='not-an-email; second@example.com, third@example.com')
        self.assertEqual(station_agreements.for_station(station).send_to, 'second@example.com')

    def test_create_missing_skips_disabled_private_and_existing(self):
        make_station('public-one')
        make_station('disabled', disabled=True)
        make_station('private', is_public=False)
        self.assertEqual(station_agreements.create_missing(), 1)
        self.assertEqual(station_agreements.create_missing(), 0)
        self.assertEqual(StationAgreement.objects.count(), 2)

    def test_regenerate_code_retires_the_old_link(self):
        old = self.agreement.code
        new = station_agreements.regenerate_code(self.agreement)
        self.assertNotEqual(old, new)
        self.assertFalse(StationAgreement.objects.filter(code=old).exists())


class PrefillTests(AgreementTestCase):
    def test_from_the_station_its_own_streams_and_the_contact_message(self):
        StationStreams.objects.create(station=self.station, stream_url='https://direct.example.com/a', type='direct_stream')
        StationStreams.objects.create(station=self.station, stream_url='https://hls.radiocrestin.ro/x', type='HLS')
        ContactMessage.objects.create(kind=ContactKind.STATION, email='ana@example.com', name='Ana Pop',
                                      phone='0712', created_station=self.station)
        values = station_agreements.prefill(self.agreement)
        self.assertEqual(values['station_name'], 'Radio Speranța')
        self.assertEqual(values['stream_urls'], 'https://example.com/radio-speranta\nhttps://direct.example.com/a')
        self.assertEqual(values['representative_name'], 'Ana Pop')
        self.assertEqual(values['representative_phone'], '0712')
        self.assertEqual(values['representative_email'], 'contact@radiosperanta.ro')
        self.assertEqual(values['country'], 'România')

    def test_from_the_last_answer_once_there_is_one(self):
        answer = station_agreements.validate(_post(accept()))
        station_agreements.record(self.agreement, answer)
        values = station_agreements.prefill(self.agreement)
        self.assertEqual(values['legal_name'], 'Asociația Speranța')
        self.assertEqual(values['signature'], '')


def _post(data):
    from django.http import QueryDict

    query = QueryDict(mutable=True)
    for name, value in data.items():
        query.setlist(name, value if isinstance(value, list) else [value])
    return query


@override_settings(CACHES=LOCMEM_CACHE)
class ApiTests(AgreementTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        patcher = patch(ANSWER_EMAILS)
        self.answer_emails = patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, data, code=None):
        return self.client.post(url(code or self.agreement.code), data, HTTP_USER_AGENT='Test Browser',
                                REMOTE_ADDR='10.0.0.1', HTTP_CF_CONNECTING_IP='203.0.113.9')

    def test_get_returns_the_page_and_marks_it_opened(self):
        self.agreement.status = AgreementStatus.SENT
        self.agreement.save()
        response = self.client.get(url(self.agreement.code))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')
        self.assertIn('noindex', response['X-Robots-Tag'])
        body = response.json()
        self.assertEqual(body['station']['title'], 'Radio Speranța')
        self.assertEqual([c['key'] for c in body['consents']], list(terms.CONSENT_KEYS))
        self.assertIn(terms.TERMS_VERSION, body['consents'][-1]['text'])
        self.assertEqual(body['terms']['operator'], 'Nicolae Iosif')
        self.assertIsNone(body['answer'])
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.OPENED)
        self.assertIsNotNone(self.agreement.first_opened_at)

    def test_opening_does_not_undo_an_answer(self):
        self.agreement.status = AgreementStatus.ACCEPTED
        self.agreement.save()
        self.client.get(url(self.agreement.code))
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)

    def test_unknown_and_malformed_codes_are_404(self):
        self.assertEqual(self.client.get(url('zzzzzzzzzz')).status_code, 404)
        self.assertEqual(self.client.get(url('NOT_A-CODE')).status_code, 404)

    def test_guessing_codes_locks_the_caller_out(self):
        for _ in range(20):
            self.assertEqual(self.client.get(url('zzzzzzzzzz')).status_code, 404)
        self.assertEqual(self.client.get(url(self.agreement.code)).status_code, 429)

    def test_accept_stores_the_evidence(self):
        response = self.post(accept())
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()['answer']['decision'], 'accept')
        submission = StationAgreementSubmission.objects.get()
        self.assertEqual(submission.decision, Decision.ACCEPT)
        self.assertEqual(submission.station_website, 'https://radiosperanta.ro')
        self.assertEqual(submission.station_email, 'contact@radiosperanta.ro')
        self.assertEqual(submission.signature, 'ion popescu')
        self.assertEqual(submission.terms_version, terms.TERMS_VERSION)
        self.assertEqual([c['key'] for c in submission.consents], list(terms.CONSENT_KEYS))
        self.assertEqual(submission.consents[0]['text'], terms.consent_text('rights'))
        self.assertEqual(submission.platforms, list(Platform.values))
        self.assertEqual(submission.ip, '203.0.113.9')
        self.assertEqual(submission.user_agent, 'Test Browser')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        self.assertEqual(self.agreement.latest_submission, submission)
        self.answer_emails.assert_called_once_with(submission.pk)

    def test_every_confirmation_must_be_ticked(self):
        response = self.post(accept(consents=['rights']))
        self.assertEqual(response.status_code, 400)
        errors = response.json()['errors']
        self.assertEqual(errors['consents'], 'required')
        self.assertIn('consent_terms', errors)
        self.assertNotIn('consent_rights', errors)
        self.assertFalse(StationAgreementSubmission.objects.exists())

    def test_the_signature_is_the_representatives_name(self):
        errors = self.post(accept(signature='Maria Ionescu')).json()['errors']
        self.assertEqual(errors, {'signature': 'signature_mismatch'})
        self.assertEqual(self.post(accept(signature='ION POPESCU', representative_name='Ion Popescu')).status_code, 200)

    def test_diacritics_and_hyphens_do_not_break_the_signature(self):
        response = self.post(accept(representative_name='Ștefan Țurcanu-Mîndru', signature='stefan turcanu mindru'))
        self.assertEqual(response.status_code, 200, response.content)

    def test_entities_need_a_tax_id_and_role_individuals_do_not(self):
        errors = self.post(accept(tax_id='', representative_role='')).json()['errors']
        self.assertEqual(errors, {'tax_id': 'required', 'representative_role': 'required'})
        response = self.post(accept(owner_type='individual', tax_id='', representative_role='',
                                    legal_name='Ion Popescu'))
        self.assertEqual(response.status_code, 200, response.content)

    def test_invalid_values(self):
        errors = self.post(accept(owner_type='king', representative_email='nope', station_website='http://',
                                  legal_name='x' * 201)).json()['errors']
        self.assertEqual(errors['owner_type'], 'invalid_choice')
        self.assertEqual(errors['representative_email'], 'invalid_email')
        self.assertEqual(errors['station_website'], 'invalid_url')
        self.assertEqual(errors['legal_name'], 'too_long')
        self.assertEqual(self.post({'decision': 'maybe'}).json()['errors'], {'decision': 'invalid_choice'})

    def test_decline_needs_only_a_name_and_email_and_keeps_nothing_else(self):
        self.assertEqual(self.post(decline(representative_email='')).json()['errors'],
                         {'representative_email': 'required'})
        response = self.post(decline())
        self.assertEqual(response.status_code, 200, response.content)
        submission = StationAgreementSubmission.objects.get()
        self.assertEqual(submission.decision, Decision.DECLINE)
        self.assertEqual(submission.legal_name, '')
        self.assertEqual(submission.consents, [])
        self.assertEqual(submission.decline_reason, 'Nu dorim.')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.DECLINED)

    def test_a_station_can_change_its_answer_and_every_answer_is_kept(self):
        self.post(accept())
        self.post(decline())
        self.post(accept(address='Str. Nouă 2'))
        self.assertEqual(StationAgreementSubmission.objects.count(), 3)
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        self.assertEqual(self.agreement.latest_submission.address, 'Str. Nouă 2')

    def test_answers_are_rate_limited_per_code(self):
        for _ in range(20):
            self.assertEqual(self.post(accept()).status_code, 200)
        self.assertEqual(self.post(accept()).status_code, 429)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class EmailTests(AgreementTestCase):
    def answer(self, data):
        return station_agreements.record(self.agreement, station_agreements.validate(_post(data)), ip='203.0.113.9')

    def test_request_goes_to_the_station_with_its_link(self):
        self.assertTrue(station_agreement_emails.send_request(self.agreement))
        email = mail.outbox[0]
        self.assertEqual(email.to, ['contact@radiosperanta.ro'])
        self.assertEqual(email.reply_to, [terms.CONTACT_EMAIL])
        self.assertIn(terms.page_url(self.agreement.code), email.body)
        self.assertIn(terms.page_url(self.agreement.code), email.alternatives[0][0])
        self.assertNotIn('Reamintire', email.subject)
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.SENT)
        self.assertEqual(self.agreement.sent_count, 1)

    def test_a_second_send_is_a_reminder(self):
        station_agreement_emails.send_request(self.agreement)
        station_agreement_emails.send_request(self.agreement)
        self.assertTrue(mail.outbox[1].subject.startswith('Reamintire: '))
        self.assertIn('Revenim', mail.outbox[1].body)

    def test_no_address_no_email(self):
        self.agreement.send_to = ''
        self.assertFalse(station_agreement_emails.send_request(self.agreement))
        self.assertEqual(mail.outbox, [])

    def test_signer_gets_a_copy_and_the_team_a_notice(self):
        submission = self.answer(accept())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: 'team@example.com'}):
            sent = station_agreement_emails.send_answer_emails(submission)
        self.assertEqual(sent, {'signer': True, 'team': True})
        copy, notice = mail.outbox
        self.assertEqual(copy.to, ['ion@radiosperanta.ro'])
        self.assertIn('Am primit datele', copy.subject)
        self.assertIn('Asociația Speranța', copy.body)
        self.assertIn(terms.consent_text('rights'), copy.body)
        self.assertIn('203.0.113.9', copy.body)
        self.assertIn(terms.page_url(self.agreement.code), copy.body)
        self.assertEqual(notice.to, ['team@example.com'])
        self.assertIn('ACCEPTAT', notice.subject)
        self.assertIn(reverse('admin:radio_crestin_stationagreement_change', args=(self.agreement.pk,)), notice.body)

    def test_a_decline_copy_says_the_station_will_be_removed(self):
        submission = self.answer(decline())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: ''}):
            self.assertEqual(station_agreement_emails.send_answer_emails(submission), {'signer': True})
        self.assertIn('vom scoate stația', mail.outbox[0].body.lower())

    def test_the_stations_own_address_gets_a_copy_of_answers_from_another_address(self):
        station_agreement_emails.send_answer_emails(self.answer(accept()))
        self.assertEqual(mail.outbox[0].to, ['ion@radiosperanta.ro'])
        self.assertEqual(mail.outbox[0].cc, ['contact@radiosperanta.ro'])

    def test_signer_copies_are_capped_per_day(self):
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: ''}):
            results = [station_agreement_emails.send_answer_emails(self.answer(accept())) for _ in range(7)]
        self.assertEqual([r.get('signer', False) for r in results], [True] * 5 + [False] * 2)

    def test_one_failing_email_does_not_stop_the_other(self):
        submission = self.answer(accept())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: 'team@example.com'}), \
                patch.object(station_agreement_emails, 'confirmation_email', side_effect=RuntimeError('smtp')):
            sent = station_agreement_emails.send_answer_emails(submission)
        self.assertEqual(sent, {'signer': False, 'team': True})


class AdminTests(AgreementTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.changelist = reverse('admin:radio_crestin_stationagreement_changelist')

    def test_list_change_and_station_pages_render(self):
        station_agreements.record(self.agreement, station_agreements.validate(_post(accept())))
        self.assertContains(self.client.get(self.changelist), 'Radio Speranța')
        change = self.client.get(reverse('admin:radio_crestin_stationagreement_change', args=(self.agreement.pk,)))
        self.assertContains(change, terms.page_url(self.agreement.code))
        self.assertContains(change, 'Asociația Speranța')
        stations = self.client.get(reverse('admin:radio_crestin_stations_changelist'))
        self.assertContains(stations, reverse('admin:radio_crestin_stationagreement_change', args=(self.agreement.pk,)))

    def test_send_asks_first_then_queues_one_email_per_station(self):
        no_address = station_agreements.for_station(make_station('silent', email=''))
        data = {'action': 'send_request', '_selected_action': [self.agreement.pk, no_address.pk]}
        with patch(REQUEST_TASK) as task:
            page = self.client.post(self.changelist, data)
            self.assertContains(page, 'contact@radiosperanta.ro')
            self.assertContains(page, 'Actualizați datele stației Radio Speranța în Radio Creștin')
            task.assert_not_called()
            self.client.post(self.changelist, {**data, 'confirm': 'yes'})
        task.assert_called_once_with(self.agreement.pk)

    def test_station_detail_action_opens_or_creates_the_agreement(self):
        station = make_station('new-one', email='new@example.com')
        response = self.client.get(reverse('admin:radio_crestin_stations_open_agreement', args=(station.pk,)))
        agreement = StationAgreement.objects.get(station=station)
        self.assertRedirects(response, reverse('admin:radio_crestin_stationagreement_change', args=(agreement.pk,)),
                             fetch_redirect_response=False)

    def test_evidence_report_and_csv(self):
        station_agreements.record(self.agreement, station_agreements.validate(_post(accept())), ip='203.0.113.9')
        station_agreements.for_station(make_station('waiting'))
        report = self.client.get(reverse('admin:radio_crestin_stationagreement_evidence_report'))
        self.assertContains(report, 'Asociația Speranța')
        self.assertContains(report, terms.consent_text('rights'))
        self.assertContains(report, terms.consent_text('rights', 'en'))
        self.assertContains(report, '203.0.113.9')
        self.assertContains(report, 'Stations without an accepted permission yet')
        csv = self.client.get(reverse('admin:radio_crestin_stationagreement_export_csv')).content.decode()
        self.assertIn('Asociația Speranța', csv)
        self.assertIn('waiting', csv)

    def test_csv_cells_cannot_become_formulas(self):
        station_agreements.record(self.agreement, station_agreements.validate(_post(accept(
            legal_name='=HYPERLINK("http://evil")', address='+40 Str. Mare'))))
        csv = self.client.get(reverse('admin:radio_crestin_stationagreement_export_csv')).content.decode()
        self.assertIn("'=HYPERLINK", csv)
        self.assertIn("'+40 Str. Mare", csv)

    def test_answers_cannot_be_deleted_or_edited(self):
        submission = station_agreements.record(self.agreement, station_agreements.validate(_post(accept())))
        admin = self.client
        self.assertEqual(admin.post(reverse('admin:radio_crestin_stationagreement_delete', args=(self.agreement.pk,)),
                                    {'post': 'yes'}).status_code, 403)
        self.assertTrue(StationAgreement.objects.filter(pk=self.agreement.pk).exists())
        self.assertEqual(admin.post(reverse('admin:radio_crestin_stationagreementsubmission_delete',
                                            args=(submission.pk,)), {'post': 'yes'}).status_code, 403)


class PlatformTests(AgreementTestCase):
    def answer(self, data):
        return station_agreements.record(self.agreement, station_agreements.validate(_post(data)))

    def shows_on(self):
        self.station.refresh_from_db()
        return self.station.platforms

    def test_a_new_station_shows_everywhere(self):
        self.assertEqual(self.shows_on(), list(Platform.values))

    def test_the_answer_decides_at_once(self):
        self.answer(accept(platforms=['web', 'apple_tv']))
        self.assertEqual(self.shows_on(), ['web', 'apple_tv'])
        self.answer(decline())
        self.assertEqual(self.shows_on(), [])

    def test_accepting_needs_at_least_one_platform(self):
        answer = station_agreements.validate(_post(accept(platforms=['not-a-platform'])))
        self.assertEqual(answer.errors, {'platforms': 'required'})

    def test_hidden_by_the_admin_wins_over_the_answer(self):
        self.answer(accept())
        self.station.hidden_platforms = ['carplay']
        self.station.save()
        self.assertNotIn('carplay', self.shows_on())
        self.assertIn('ios', self.shows_on())

    def test_permission_platforms_wait_for_the_answer(self):
        settings = StationPlatformSettings.load()
        settings.permission_required_platforms = ['apple_tv']
        settings.save()
        self.assertNotIn('apple_tv', self.shows_on())
        self.assertIn('android_tv', self.shows_on())
        self.answer(accept(platforms=['apple_tv', 'web']))
        self.assertEqual(self.shows_on(), ['web', 'apple_tv'])

    def test_page_ticks_what_the_station_allowed_last_time(self):
        self.assertEqual(station_agreements.page_data(self.agreement)['platforms']['selected'], list(Platform.values))
        self.answer(accept(platforms=['android']))
        self.agreement.refresh_from_db()
        self.assertEqual(station_agreements.page_data(self.agreement)['platforms']['selected'], ['android'])

    def test_the_api_sends_platforms_and_leaves_out_a_station_shown_nowhere(self):
        self.answer(accept(platforms=['web', 'ios']))
        query = '{ stations { slug platforms } }'
        stations = self.client.get('/graphql', {'query': query}).json()['data']['stations']
        self.assertIn({'slug': 'radio-speranta', 'platforms': ['web', 'ios']}, stations)
        self.answer(decline())
        stations = self.client.get('/graphql', {'query': query}).json()['data']['stations']
        self.assertNotIn('radio-speranta', [s['slug'] for s in stations])
        self.assertTrue(Stations.objects.filter(slug='radio-speranta', disabled=False).exists())

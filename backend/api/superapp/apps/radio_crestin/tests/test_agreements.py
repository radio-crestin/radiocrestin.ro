import os
from unittest.mock import patch

from django import forms
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.http import QueryDict
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import (
    Agreement, AgreementAnswer, AgreementKind, AgreementStatus, ContactKind, ContactMessage, Decision, Platform,
    StationPlatformSettings, Stations, StationStreams,
)
from ..models.agreements import CODE_ALPHABET, CODE_LENGTH
from ..services import agreement_emails, agreement_terms as terms, agreements, contact_notify
from .helpers import make_station

STATION = terms.TERMS[AgreementKind.STATION]
PRODUCER = terms.TERMS[AgreementKind.PRODUCER]
LOCMEM_CACHE = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}
ANSWER_EMAILS = 'superapp.apps.radio_crestin.views.agreements_api.send_agreement_answer_emails.delay'
REQUEST_TASK = 'superapp.apps.radio_crestin.admin.update_emails.send_agreement_request.delay'


def url(code):
    return f'/api/v1/agreements/{code}/'


def accept(**overrides):
    data = {
        'decision': 'accept',
        'name': 'Radio Speranța',
        'website': 'radiosperanta.ro',
        'public_email': 'Contact@RadioSperanta.ro',
        'stream_url': 'https://stream.radiosperanta.ro/live',
        'owner_type': 'organization',
        'legal_name': 'Asociația Speranța',
        'tax_id': 'RO123456',
        'address': 'Str. Florilor 1, Cluj-Napoca',
        'country': 'România',
        'rights_info': 'UCMR-ADA nr. 12/2024',
        'representative_name': 'Ion Popescu',
        'representative_role': 'Președinte',
        'representative_email': 'ion@radiosperanta.ro',
        'session_id': '0f8e2c1a-5b7d-4e3f-9a2b-6c1d8e4f7a90',
        'consents': list(STATION.consent_keys),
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
        self.agreement = agreements.for_station(self.station)


class CreatingTests(AgreementTestCase):
    def test_code_is_short_unambiguous_and_unique(self):
        code = self.agreement.code
        self.assertEqual(len(code), CODE_LENGTH)
        self.assertTrue(set(code) <= set(CODE_ALPHABET))
        self.assertNotEqual(agreements.for_station(make_station('other')).code, code)

    def test_for_station_is_created_once_for_its_owner_addressed_to_the_station(self):
        self.assertEqual(agreements.for_station(self.station), self.agreement)
        self.assertEqual(self.agreement.owner, Stations.objects.get(pk=self.station.pk).owner)
        self.assertEqual(agreements.recipient(self.agreement), 'contact@radiosperanta.ro')
        self.assertEqual(self.agreement.title, 'Radio Speranța')
        self.assertEqual(self.agreement.status, AgreementStatus.NOT_SENT)

    def test_first_valid_address_of_a_list(self):
        station = make_station('two', email='not-an-email; second@example.com, third@example.com')
        self.assertEqual(agreements.recipient(agreements.for_station(station)), 'second@example.com')

    def test_create_missing_skips_disabled_private_and_existing(self):
        make_station('public-one')
        make_station('disabled', disabled=True)
        make_station('private', is_public=False)
        self.assertEqual(agreements.create_missing(), 1)
        self.assertEqual(agreements.create_missing(), 0)
        self.assertEqual(Agreement.objects.count(), 2)

    def test_regenerate_code_retires_the_old_link(self):
        old = self.agreement.code
        new = agreements.regenerate_code(self.agreement)
        self.assertNotEqual(old, new)
        self.assertFalse(Agreement.objects.filter(code=old).exists())


PERSONAL = ('owner_type', 'legal_name', 'tax_id', 'registration_number', 'address', 'rights_info',
            'representative_name', 'representative_role', 'representative_email', 'representative_phone', 'notes')


class PrefillTests(AgreementTestCase):
    def test_from_the_station_its_own_streams_and_public_contacts(self):
        StationStreams.objects.create(station=self.station, stream_url='https://direct.example.com/a', type='direct_stream')
        StationStreams.objects.create(station=self.station, stream_url='https://hls.radiocrestin.ro/x', type='HLS')
        Stations.objects.filter(pk=self.station.pk).update(phone='0264 123 456', whatsapp='0712 345 678',
                                                           facebook_page_id='radiosperanta')
        self.agreement.refresh_from_db()
        values = agreements.prefill(self.agreement)
        self.assertEqual(values['name'], 'Radio Speranța')
        self.assertEqual(values['stream_url'], 'https://example.com/radio-speranta')
        self.assertEqual((values['phone'], values['whatsapp']), ('0264 123 456', '0712 345 678'))
        self.assertEqual(values['facebook'], 'https://www.facebook.com/radiosperanta')
        self.assertEqual(values['country'], 'România')

    def test_never_the_people_behind_the_station(self):
        # Whoever proposed the station, and the address the request went to, are not shown to the link's holder.
        ContactMessage.objects.create(kind=ContactKind.STATION, email='ana@example.com', name='Ana Pop',
                                      phone='0712', created_station=self.station)
        values = agreements.prefill(self.agreement)
        self.assertEqual({name: values[name] for name in PERSONAL}, {name: '' for name in PERSONAL})

    def test_after_an_answer_only_its_public_details(self):
        answer = agreements.validate(self.agreement, _post(accept(phone='0264 123 456', facebook='facebook.com/rs',
                                                                  notes='Sunați-mă la 0799')))
        agreements.record(self.agreement, answer)
        values = agreements.prefill(self.agreement)
        self.assertEqual((values['name'], values['phone'], values['facebook']),
                         ('Radio Speranța', '0264 123 456', 'https://facebook.com/rs'))
        self.assertEqual({name: values[name] for name in PERSONAL}, {name: '' for name in PERSONAL})
        self.assertEqual(values['decline_reason'], '')

    @override_settings(CACHES=LOCMEM_CACHE)
    def test_the_page_api_sends_back_nothing_personal(self):
        with patch(ANSWER_EMAILS):
            self.client.post(url(self.agreement.code), accept(representative_phone='0799 000 111'))
        body = self.client.get(url(self.agreement.code)).content.decode()
        for secret in ('Asociația Speranța', 'RO123456', 'Florilor', 'Ion Popescu', 'Președinte',
                       'ion@radiosperanta.ro', '0799 000 111', 'UCMR-ADA'):
            self.assertNotIn(secret, body)


def _post(data):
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
        self.assertEqual(body['subject']['title'], 'Radio Speranța')
        self.assertEqual([c['key'] for c in body['consents']], list(STATION.consent_keys))
        self.assertEqual(body['terms']['version'], STATION.version)
        self.assertNotIn('versiunea', body['consents'][-1]['text'])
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
        submission = AgreementAnswer.objects.get()
        self.assertEqual(submission.decision, Decision.ACCEPT)
        # The page before owners answers for the owner's primary station.
        row = submission.stations.get()
        self.assertEqual((row.station, row.website), (self.station, 'https://radiosperanta.ro'))
        self.assertEqual(row.public_email, 'contact@radiosperanta.ro')
        self.assertIsNone(submission.owner_contacts)
        self.assertEqual(submission.session_id, '0f8e2c1a-5b7d-4e3f-9a2b-6c1d8e4f7a90')
        self.assertEqual(submission.terms_version, STATION.version)
        self.assertEqual([c['key'] for c in submission.consents], list(STATION.consent_keys))
        self.assertEqual(submission.consents[0]['text'], STATION.consents[0].ro)
        self.assertEqual(submission.ip, '203.0.113.9')
        self.assertEqual(submission.user_agent, 'Test Browser')
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        self.assertEqual(self.agreement.latest_answer, submission)
        self.answer_emails.assert_called_once_with(submission.pk)

    def test_every_confirmation_must_be_ticked(self):
        response = self.post(accept(consents=['rights']))
        self.assertEqual(response.status_code, 400)
        errors = response.json()['errors']
        self.assertEqual(errors['consents'], 'required')
        self.assertIn('consent_terms', errors)
        self.assertNotIn('consent_rights', errors)
        self.assertFalse(AgreementAnswer.objects.exists())

    def test_a_session_id_that_is_not_one_is_dropped(self):
        self.post(accept(session_id='<script>'))
        self.assertEqual(AgreementAnswer.objects.get().session_id, '')

    def test_entities_need_a_representatives_role_individuals_do_not(self):
        errors = self.post(accept(tax_id='', representative_role='')).json()['errors']
        self.assertEqual(errors, {'representative_role': 'required'})  # a CUI is optional (the user, 2026-12-12)
        response = self.post(accept(owner_type='individual', tax_id='', representative_role='',
                                    legal_name='Ion Popescu'))
        self.assertEqual(response.status_code, 200, response.content)

    def test_an_address_is_optional_for_an_organization_and_a_person(self):
        self.assertEqual(self.post(accept(address='', tax_id='')).status_code, 200)
        response = self.post(accept(owner_type='individual', tax_id='', representative_role='', address='',
                                    legal_name='Ion Popescu'))
        self.assertEqual(response.status_code, 200, response.content)

    def test_invalid_values(self):
        errors = self.post(accept(owner_type='king', representative_email='nope', website='http://',
                                  legal_name='x' * 201)).json()['errors']
        self.assertEqual(errors['owner_type'], 'invalid_choice')
        self.assertEqual(errors['representative_email'], 'invalid_email')
        self.assertEqual(errors['website'], 'invalid_url')
        self.assertEqual(errors['legal_name'], 'too_long')
        self.assertEqual(self.post({'decision': 'maybe'}).json()['errors'], {'decision': 'invalid_choice'})

    def test_public_phones_and_the_facebook_page_are_checked(self):
        errors = self.post(accept(phone='call me', whatsapp='12', facebook='https://example.com/radio')).json()['errors']
        self.assertEqual(errors, {'phone': 'invalid_phone', 'whatsapp': 'invalid_phone',
                                  'facebook': 'invalid_facebook'})
        with patch(ANSWER_EMAILS):
            self.assertEqual(self.post(accept(phone='+40 (264) 123-456', whatsapp='0712345678',
                                              facebook='m.facebook.com/radiosperanta')).status_code, 200)
        stored = self.agreement.answers.get().stations.get()
        self.assertEqual(stored.facebook, 'https://m.facebook.com/radiosperanta')

    def test_a_station_needs_one_stream_address_that_is_a_web_address(self):
        self.assertEqual(self.post(accept(stream_url='')).json()['errors'], {'stream_url': 'required'})
        for wrong in ('rtmp://stream.radiosperanta.ro/live', 'not an address', 'https://a\nhttps://b'):
            with self.subTest(wrong):
                errors = self.post(accept(stream_url=wrong)).json()['errors']
                self.assertEqual(errors, {'stream_url': 'invalid_url'})
        self.assertEqual(self.post(accept(public_email='contact@')).json()['errors'], {'public_email': 'invalid_email'})

    def test_decline_needs_only_a_name_and_keeps_nothing_else(self):
        self.assertEqual(self.post(decline(representative_name='')).json()['errors'],
                         {'representative_name': 'required'})
        # No representative's email is asked any more (2026-12-11); one the old page sends is kept as evidence.
        self.assertEqual(self.post(decline(representative_email='')).status_code, 200)
        AgreementAnswer.objects.all().delete()
        response = self.post(decline())
        self.assertEqual(response.status_code, 200, response.content)
        submission = AgreementAnswer.objects.get()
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
        self.assertEqual(AgreementAnswer.objects.count(), 3)
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.ACCEPTED)
        self.assertEqual(self.agreement.latest_answer.address, 'Str. Nouă 2')

    def test_answers_are_rate_limited_per_code(self):
        for _ in range(20):
            self.assertEqual(self.post(accept()).status_code, 200)
        self.assertEqual(self.post(accept()).status_code, 429)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class EmailTests(AgreementTestCase):
    def answer(self, data):
        return agreements.record(self.agreement, agreements.validate(self.agreement, _post(data)), ip='203.0.113.9')

    def test_request_goes_to_the_station_with_its_link(self):
        self.assertTrue(agreement_emails.send_request(self.agreement))
        email = mail.outbox[0]
        self.assertEqual(email.to, ['contact@radiosperanta.ro'])
        self.assertEqual(email.reply_to, [terms.CONTACT_EMAIL])
        link = agreement_emails.update_link(self.agreement, agreements.stations_of(self.agreement))
        self.assertTrue(link.url.startswith(terms.site_url()))
        self.assertTrue(link.url.endswith(f'/actualizare-date/{self.agreement.code}/'))
        self.assertIn(link.url, email.body)
        self.assertIn(f'<a href="{link.url}">{link.text}</a>', email.alternatives[0][0])
        self.assertNotIn('Reamintire', email.subject)
        self.agreement.refresh_from_db()
        self.assertEqual(self.agreement.status, AgreementStatus.SENT)
        self.assertEqual(self.agreement.sent_count, 1)

    def test_a_second_send_is_a_reminder(self):
        agreement_emails.send_request(self.agreement)
        agreement_emails.send_request(self.agreement)
        self.assertTrue(mail.outbox[1].subject.startswith('Reamintire: '))
        self.assertIn('Revin', mail.outbox[1].body)

    def test_no_address_no_email(self):
        self.agreement.owner.email = ''
        self.assertFalse(agreement_emails.send_request(self.agreement))
        self.assertEqual(mail.outbox, [])

    def test_signer_gets_a_copy_and_the_team_a_notice(self):
        submission = self.answer(accept())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: 'team@example.com'}):
            sent = agreement_emails.send_answer_emails(submission)
        self.assertEqual(sent, {'signer': True, 'team': True})
        copy, notice = mail.outbox
        self.assertEqual(copy.to, ['ion@radiosperanta.ro'])
        self.assertIn('Am primit datele', copy.subject)
        self.assertIn('Asociația Speranța', copy.body)
        self.assertIn(STATION.consents[0].ro, copy.body)
        self.assertIn('203.0.113.9', copy.body)
        self.assertIn(terms.page_url(self.agreement), copy.body)
        self.assertEqual(notice.to, ['team@example.com'])
        self.assertIn('ACCEPTAT', notice.subject)
        self.assertIn(reverse('admin:radio_crestin_agreement_change', args=(self.agreement.pk,)), notice.body)

    def test_a_decline_copy_says_the_station_will_be_removed(self):
        submission = self.answer(decline())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: ''}):
            self.assertEqual(agreement_emails.send_answer_emails(submission), {'signer': True})
        self.assertIn('scoatem stația radio speranța de pe site', mail.outbox[0].body.lower())

    def test_the_stations_own_address_gets_a_copy_of_answers_from_another_address(self):
        agreement_emails.send_answer_emails(self.answer(accept()))
        self.assertEqual(mail.outbox[0].to, ['ion@radiosperanta.ro'])
        self.assertEqual(mail.outbox[0].cc, ['contact@radiosperanta.ro'])

    def test_signer_copies_are_capped_per_day(self):
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: ''}):
            results = [agreement_emails.send_answer_emails(self.answer(accept())) for _ in range(7)]
        self.assertEqual([r.get('signer', False) for r in results], [True] * 5 + [False] * 2)

    def test_one_failing_email_does_not_stop_the_other(self):
        submission = self.answer(accept())
        with patch.dict(os.environ, {contact_notify.RECIPIENTS_ENV: 'team@example.com'}), \
                patch.object(agreement_emails, 'confirmation_email', side_effect=RuntimeError('smtp')):
            sent = agreement_emails.send_answer_emails(submission)
        self.assertEqual(sent, {'signer': False, 'team': True})


class AdminTests(AgreementTestCase):
    def setUp(self):
        super().setUp()
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        self.changelist = reverse('admin:radio_crestin_agreement_changelist')

    def test_list_change_and_station_pages_render(self):
        agreements.record(self.agreement, agreements.validate(self.agreement, _post(accept())))
        self.assertContains(self.client.get(self.changelist), 'Radio Speranța')
        change = self.client.get(reverse('admin:radio_crestin_agreement_change', args=(self.agreement.pk,)))
        self.assertContains(change, terms.page_url(self.agreement))
        self.assertContains(change, 'Asociația Speranța')
        station = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.station.pk,)))
        self.assertContains(station, reverse('admin:radio_crestin_agreement_change', args=(self.agreement.pk,)))
        self.assertContains(station, 'Review changes')

    def test_send_asks_first_then_queues_one_email_per_station(self):
        no_address = agreements.for_station(make_station('silent', email=''))
        data = {'action': 'send_request', '_selected_action': [self.agreement.pk, no_address.pk]}
        with patch(REQUEST_TASK) as task:
            page = self.client.post(self.changelist, data)
            self.assertContains(page, 'contact@radiosperanta.ro')
            self.assertContains(page, 'Actualizare stații radio')
            task.assert_not_called()
            self.client.post(self.changelist, {**data, 'confirm': 'yes'})
        task.assert_called_once_with(self.agreement.pk)

    def test_sending_one_shows_its_address_plainly_and_says_send_email(self):
        url = reverse('admin:radio_crestin_agreement_send_request_one', args=(self.agreement.pk,))
        page = self.client.get(url).content.decode()
        self.assertRegex(page, r'class="send-to[^"]*text-xl[^"]*">.*contact@radiosperanta\.ro')
        self.assertIn('To: <strong class="text-text">contact@radiosperanta.ro</strong>', page)
        self.assertIn('Send email</button>', page)
        self.assertNotIn('Send emails', page)
        with patch(REQUEST_TASK) as task:
            done = self.client.post(url, {'confirm': 'yes', 'action': 'send_request',
                                          '_selected_action': [self.agreement.pk]}, follow=True)
        task.assert_called_once_with(self.agreement.pk)
        self.assertContains(done, 'The email to contact@radiosperanta.ro is on its way.')

    def test_the_station_page_has_no_agreement_button_any_more(self):
        page = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.station.pk,)))
        self.assertNotContains(page, 'open_agreement')
        self.assertContains(page, reverse('admin:radio_crestin_stations_update_email', args=(self.station.pk,)))

    def test_evidence_report_and_csv(self):
        agreements.record(self.agreement, agreements.validate(self.agreement, _post(accept())), ip='203.0.113.9')
        agreements.for_station(make_station('waiting'))
        report = self.client.get(reverse('admin:radio_crestin_agreement_evidence_report'))
        self.assertContains(report, 'Asociația Speranța')
        self.assertContains(report, STATION.consents[0].ro)
        self.assertContains(report, STATION.consents[0].en)
        self.assertContains(report, '203.0.113.9')
        self.assertContains(report, 'Not accepted yet')
        # Where the answers come from: the website's form before the partner portal, the admin since.
        self.assertContains(report, 'Until December 2026 the link opened a form on www.radiocrestin.ro')
        self.assertContains(report, 'the answers are given in the Radio Creștin admin, after signing in')
        csv = self.client.get(reverse('admin:radio_crestin_agreement_export_csv')).content.decode()
        self.assertIn('Asociația Speranța', csv)
        self.assertIn('waiting', csv)

    def test_the_evidence_copes_with_a_person_without_an_address(self):
        agreements.record(self.agreement, agreements.validate(self.agreement, _post(accept(
            owner_type='individual', tax_id='', representative_role='', address='', legal_name='Ion Popescu'))))
        report = self.client.get(reverse('admin:radio_crestin_agreement_evidence_report'))
        self.assertContains(report, '<tr><th>Address</th><td>România</td></tr>')

    def test_csv_cells_cannot_become_formulas(self):
        agreements.record(self.agreement, agreements.validate(self.agreement, _post(accept(
            legal_name='=HYPERLINK("http://evil")', address='+40 Str. Mare'))))
        csv = self.client.get(reverse('admin:radio_crestin_agreement_export_csv')).content.decode()
        self.assertIn("'=HYPERLINK", csv)
        self.assertIn("'+40 Str. Mare", csv)

    def test_answers_cannot_be_deleted_or_edited(self):
        submission = agreements.record(self.agreement, agreements.validate(self.agreement, _post(accept())))
        admin = self.client
        self.assertEqual(admin.post(reverse('admin:radio_crestin_agreement_delete', args=(self.agreement.pk,)),
                                    {'post': 'yes'}).status_code, 403)
        self.assertTrue(Agreement.objects.filter(pk=self.agreement.pk).exists())
        self.assertEqual(admin.post(reverse('admin:radio_crestin_agreementanswer_delete',
                                            args=(submission.pk,)), {'post': 'yes'}).status_code, 403)


class PlatformTests(AgreementTestCase):
    def answer(self, data):
        return agreements.record(self.agreement, agreements.validate(self.agreement, _post(data)))

    def shows_on(self):
        self.station.refresh_from_db()
        return self.station.platforms

    def test_a_new_station_shows_everywhere(self):
        self.assertEqual(self.shows_on(), list(Platform.values))

    def test_a_removal_request_hides_it_everywhere_until_it_accepts_again(self):
        self.answer(decline())
        self.assertEqual(self.shows_on(), [])
        self.answer(accept())
        self.assertEqual(self.shows_on(), list(Platform.values))

    def test_the_admin_chooses_the_platforms(self):
        self.station.hidden_platforms = ['desktop']
        self.station.save()
        self.assertNotIn('desktop', self.shows_on())
        self.assertIn('ios', self.shows_on())

    def test_permission_platforms_wait_for_an_accepted_answer(self):
        settings = StationPlatformSettings.load()
        settings.permission_required_platforms = ['apple_tv']
        settings.save()
        self.assertNotIn('apple_tv', self.shows_on())
        self.assertIn('android_tv', self.shows_on())
        self.answer(accept())
        self.assertIn('apple_tv', self.shows_on())

    def test_the_admin_ticks_where_it_shows_and_the_rest_is_kept_hidden(self):
        from ..forms.platform_choices import StationPlatformsForm

        form_class = forms.modelform_factory(Stations, form=StationPlatformsForm, fields=[])
        form = form_class({'allowed_platforms': ['web', 'android']}, instance=self.station)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        self.assertEqual(self.shows_on(), ['web', 'android'])
        self.assertEqual(form_class(instance=self.station).fields['allowed_platforms'].initial, ['web', 'android'])

    def test_the_api_sends_platforms_and_leaves_out_a_station_shown_nowhere(self):
        self.station.hidden_platforms = ['desktop']
        self.station.save()
        query = '{ stations { slug platforms } }'
        stations = self.client.get('/graphql', {'query': query}).json()['data']['stations']
        expected = [key for key in Platform.values if key != 'desktop']
        self.assertIn({'slug': 'radio-speranta', 'platforms': expected}, stations)
        self.answer(decline())
        stations = self.client.get('/graphql', {'query': query}).json()['data']['stations']
        self.assertNotIn('radio-speranta', [s['slug'] for s in stations])
        self.assertTrue(Stations.objects.filter(slug='radio-speranta', disabled=False).exists())


def produce(**overrides):
    data = {
        'decision': 'accept',
        'name': 'Grupul Speranța',
        'catalogue': 'https://youtube.com/@grupulsperanta\nAlbumul „Har” (2024)',
        'owner_type': 'individual',
        'legal_name': 'Maria Ionescu',
        'address': 'Str. Lalelelor 3, Iași',
        'country': 'România',
        'representative_name': 'Maria Ionescu',
        'representative_email': 'maria@example.com',
        'consents': list(PRODUCER.consent_keys),
    }
    data.update(overrides)
    return data


@override_settings(CACHES=LOCMEM_CACHE, EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class ProducerTests(TestCase):
    def setUp(self):
        cache.clear()
        self.agreement = Agreement.objects.create(
            kind=AgreementKind.PRODUCER, title='Grupul Speranța', send_to='maria@example.com',
        )
        patcher = patch(ANSWER_EMAILS)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_its_link_and_page_are_the_producers(self):
        # The partner portal's access page, on the admin's address (the website's pages redirect there).
        self.assertEqual(terms.page_url(self.agreement),
                         f'https://admin.radiocrestin.ro/portal/acces/{self.agreement.code}/')
        body = self.client.get(url(self.agreement.code)).json()
        self.assertEqual(body['kind'], 'producer')
        self.assertEqual(body['subject']['title'], 'Grupul Speranța')
        self.assertEqual(body['values']['name'], 'Grupul Speranța')
        self.assertIn('catalogue', body['values'])
        self.assertNotIn('stream_url', body['values'])
        self.assertEqual([c['text'] for c in body['consents']], [c.ro for c in PRODUCER.consents])
        self.assertTrue(body['terms']['url'].endswith('/termeni-producatori/2026-12-09/'))  # the text it accepted

    def test_it_must_say_where_the_songs_are_and_tick_its_own_confirmations(self):
        errors = self.client.post(url(self.agreement.code), produce(catalogue='', consents=['terms'])).json()['errors']
        self.assertEqual(errors['catalogue'], 'required')
        self.assertIn('consent_rights', errors)
        response = self.client.post(url(self.agreement.code), produce())
        self.assertEqual(response.status_code, 200, response.content)
        stored = AgreementAnswer.objects.get()
        self.assertIn('grupulsperanta', stored.catalogue)
        self.assertEqual(stored.consents[0]['text'], PRODUCER.consents[0].ro)
        self.assertEqual(stored.terms_version, PRODUCER.version)

    def test_its_emails_talk_about_its_songs(self):
        agreement_emails.send_request(self.agreement)
        request = mail.outbox[0]
        self.assertEqual(request.subject, 'Actualizare date Grupul Speranța')
        self.assertIn('muzică la cerere', request.body)
        self.assertIn(terms.page_url(self.agreement), request.body)
        answer = agreements.record(self.agreement, agreements.validate(self.agreement, _post(decline())))
        agreement_emails.confirmation_email(answer).send()
        self.assertIn('Nu vom include melodiile', mail.outbox[1].body)

    def test_an_admin_adds_a_producer_by_name_and_a_station_by_station(self):
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))
        add = reverse('admin:radio_crestin_agreement_add')
        page = self.client.post(add, {'kind': 'producer', 'title': '', 'send_to': 'x@example.com',
                                      'answers-TOTAL_FORMS': 0, 'answers-INITIAL_FORMS': 0})
        # The theme's add form (a drawer, or its page without JavaScript) answers a refused post with 422 and
        # the errors, which its script swaps in (admin_portal ui/containers.py invalid()).
        self.assertContains(page, "Write the producer", status_code=422)
        page = self.client.post(add, {'kind': 'station', 'title': 'x', 'send_to': 'x@example.com',
                                      'answers-TOTAL_FORMS': 0, 'answers-INITIAL_FORMS': 0})
        self.assertContains(page, 'Pick the station', status_code=422)
        page = self.client.post(add, {'kind': 'producer', 'title': 'Corul Harul', 'send_to': 'cor@example.com',
                                      'answers-TOTAL_FORMS': 0, 'answers-INITIAL_FORMS': 0})
        added = Agreement.objects.get(kind='producer', title='Corul Harul')
        self.assertRedirects(page, reverse('admin:radio_crestin_agreement_change', args=(added.pk,)),
                             fetch_redirect_response=False)


class LinkTests(AgreementTestCase):
    def test_a_stations_link_is_the_portal_access_page_opened_with_its_code(self):
        self.assertEqual(terms.page_url(self.agreement),
                         f'https://admin.radiocrestin.ro/portal/acces/{self.agreement.code}/')

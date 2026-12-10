"""The stations list's update emails: the filter, each station's email, one email for several stations, and
the station's link to copy (admin/station_update_emails.py)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from ..models import Agreement, AgreementStatus
from ..services import agreement_emails, agreement_terms as terms, agreements
from ..tasks.agreement_emails import send_agreement_requests_together
from .test_agreements import titled_station

ONE = 'superapp.apps.radio_crestin.admin.station_update_emails.send_agreement_request.delay'
TOGETHER = 'superapp.apps.radio_crestin.admin.station_update_emails.send_agreement_requests_together.delay'
CHANGELIST = reverse('admin:radio_crestin_stations_changelist')


class StationUpdateEmailsTestCase(TestCase):
    def setUp(self):
        self.speranta = titled_station('radio-speranta', 'Radio Speranța', email='contact@radiosperanta.ro')
        self.vocea = titled_station('radio-vocea', 'Radio Vocea Evangheliei', email='')
        self.client.force_login(get_user_model().objects.create_superuser(email='admin@example.com', password='x'))

    def update_email(self, station, **post):
        url = reverse('admin:radio_crestin_stations_update_email', args=(station.pk,))
        return self.client.post(url, post) if post else self.client.get(url)


class FilterTests(StationUpdateEmailsTestCase):
    def shown(self, value):
        response = self.client.get(CHANGELIST, {'update_email': value})
        return {station.slug for station in response.context['cl'].result_list}

    def test_filters_by_where_the_update_email_stands(self):
        sent = titled_station('radio-sent', 'Radio Sent', email='a@example.com')
        agreements.mark_sent(agreements.for_station(sent))
        reviewed = titled_station('radio-review', 'Radio Review', email='b@example.com')
        Agreement.objects.filter(pk=agreements.for_station(reviewed).pk).update(
            status=AgreementStatus.ACCEPTED, to_review=True)

        self.assertEqual(self.shown('not_sent'), {'radio-speranta', 'radio-vocea'})
        self.assertEqual(self.shown('waiting'), {'radio-sent'})
        self.assertEqual(self.shown('accepted'), {'radio-review'})
        self.assertEqual(self.shown('to_review'), {'radio-review'})
        self.assertEqual(self.shown('no_address'), {'radio-vocea'})

    def test_each_row_has_its_email_button(self):
        page = self.client.get(CHANGELIST).content.decode()
        self.assertIn(reverse('admin:radio_crestin_stations_update_email', args=(self.speranta.pk,)), page)


class StationEmailTests(StationUpdateEmailsTestCase):
    def test_shows_the_email_ready_to_send_or_copy_and_creates_the_link(self):
        page = self.update_email(self.speranta)
        agreement = Agreement.objects.get(station=self.speranta)
        body = page.content.decode()
        self.assertContains(page, terms.page_url(agreement))
        self.assertContains(page, 'Actualizare date Radio Speranța')
        self.assertIn('mailto:contact%40radiosperanta.ro?subject=Actualizare%20date%20Radio%20Speran', body)
        self.assertIn('data-copy=', body)

    def test_send_saves_the_address_and_queues_the_email(self):
        with patch(ONE) as queued:
            response = self.update_email(self.vocea, do='send', to='Office@RVE.ro', back=CHANGELIST + '?update_email=not_sent')
        agreement = Agreement.objects.get(station=self.vocea)
        queued.assert_called_once_with(agreement.pk)
        self.assertEqual(agreement.send_to, 'office@rve.ro')
        self.assertRedirects(response, CHANGELIST + '?update_email=not_sent', fetch_redirect_response=False)

    def test_counts_an_email_the_admin_sent_by_hand(self):
        self.update_email(self.speranta, do='mark_sent', to='contact@radiosperanta.ro')
        agreement = Agreement.objects.get(station=self.speranta)
        self.assertEqual((agreement.status, agreement.sent_count), (AgreementStatus.SENT, 1))
        self.assertContains(self.update_email(self.speranta), 'Reamintire: Actualizare date Radio Speranța')

    def test_refuses_a_bad_address_and_sends_nothing(self):
        with patch(ONE) as queued:
            page = self.update_email(self.vocea, do='send', to='nope')
        queued.assert_not_called()
        self.assertContains(page, 'Write a valid email address.')
        self.assertEqual(Agreement.objects.get(station=self.vocea).send_to, '')

    def test_goes_back_only_to_this_site(self):
        response = self.update_email(self.speranta, do='mark_sent', to='a@example.com', back='https://evil.example/')
        self.assertRedirects(response, CHANGELIST, fetch_redirect_response=False)


class TogetherTests(StationUpdateEmailsTestCase):
    def act(self, **extra):
        data = {'action': 'send_update_emails_together', '_selected_action': [self.speranta.pk, self.vocea.pk]}
        return self.client.post(CHANGELIST, {**data, **extra})

    def test_shows_one_email_with_every_link_then_sends_it(self):
        page = self.act()
        chosen = list(Agreement.objects.filter(station__in=[self.speranta, self.vocea]))
        self.assertContains(page, 'Actualizare date Radio Speranța și Radio Vocea Evangheliei')
        for agreement in chosen:
            self.assertContains(page, terms.page_url(agreement))
        self.assertContains(page, 'value="contact@radiosperanta.ro"')

        with patch(TOGETHER) as queued:
            self.act(confirm='yes', to='office@rve.ro')
        ids, to = queued.call_args.args
        self.assertEqual((sorted(ids), to), (sorted(a.pk for a in chosen), 'office@rve.ro'))
        self.assertEqual(set(Agreement.objects.values_list('send_to', flat=True)), {'office@rve.ro'})

    def test_the_email_goes_out_once_and_counts_for_every_station(self):
        chosen = [agreements.for_station(self.speranta), agreements.for_station(self.vocea)]
        send_agreement_requests_together([a.pk for a in chosen], 'office@rve.ro')
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['office@rve.ro'])
        for agreement in chosen:
            self.assertIn(terms.page_url(agreement), mail.outbox[0].body)
            agreement.refresh_from_db()
            self.assertEqual((agreement.status, agreement.sent_count), (AgreementStatus.SENT, 1))

    def test_many_stations_are_counted_in_the_subject(self):
        many = [agreements.for_station(titled_station(f'r{n}', f'Radio {n}')) for n in range(4)]
        self.assertEqual(agreement_emails.joint_request_email(many, 'a@example.com').subject,
                         'Actualizare date pentru 4 stații')
        self.assertEqual(agreement_emails._stations(20), '20 de stații')
        self.assertEqual(agreement_emails._stations(101), '101 stații')

    def test_refuses_a_bad_address(self):
        with patch(TOGETHER) as queued:
            self.assertContains(self.act(confirm='yes', to='nope'), 'Write a valid email address.')
        queued.assert_not_called()


class StationPageTests(StationUpdateEmailsTestCase):
    def test_shows_the_update_link_with_a_copy_button(self):
        change = reverse('admin:radio_crestin_stations_change', args=(self.speranta.pk,))
        self.assertContains(self.client.get(change), 'Create it')
        agreement = agreements.for_station(self.speranta)
        page = self.client.get(change)
        self.assertContains(page, f'data-copy="{terms.page_url(agreement)}"')
        self.assertContains(page, 'Copy link')


class PermissionTests(StationUpdateEmailsTestCase):
    """The links and emails follow the Agreement permissions, not the station's."""

    def setUp(self):
        super().setUp()
        from django.contrib.auth.models import Permission
        from django.utils import timezone

        editor = get_user_model().objects.create_user(email='editor@example.com', password='x')
        editor.is_staff = True
        editor.email_verified = timezone.now()
        editor.save()
        editor.user_permissions.set(Permission.objects.filter(
            content_type__app_label='radio_crestin', codename__in=['view_stations', 'change_stations']))
        self.client.force_login(editor)
        self.agreement = agreements.for_station(self.speranta)

    def test_a_station_editor_without_agreement_rights_sees_no_link_and_sends_nothing(self):
        change = self.client.get(reverse('admin:radio_crestin_stations_change', args=(self.speranta.pk,)))
        self.assertEqual(change.status_code, 200)
        self.assertNotContains(change, terms.page_url(self.agreement))
        self.assertNotContains(self.client.get(CHANGELIST), 'update_email')
        with patch(ONE) as queued:
            self.assertEqual(self.update_email(self.speranta, do='send', to='a@example.com').status_code, 403)
            self.client.post(CHANGELIST, {'action': 'send_update_emails', '_selected_action': [self.speranta.pk],
                                          'confirm': 'yes'})
        queued.assert_not_called()
        self.assertEqual(Agreement.objects.get(pk=self.agreement.pk).send_to, 'contact@radiosperanta.ro')

    def test_the_evidence_export_and_links_need_the_agreement_view_right(self):
        for name, args in (('evidence_report', ()), ('export_csv', ()), ('open_page', (self.agreement.pk,))):
            response = self.client.get(reverse(f'admin:radio_crestin_agreement_{name}', args=args))
            self.assertEqual(response.status_code, 403, name)

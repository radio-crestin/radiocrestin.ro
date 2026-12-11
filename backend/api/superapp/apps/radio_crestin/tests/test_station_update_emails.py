"""The stations list's side of the update emails, which go to station owners: the filter, the station's "Update
email" (its owner's, with every station of the owner), sending to the owners of the selected stations, "Same
owner", and the station page's link (admin/station_update_emails.py, admin/update_emails.py)."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from ..models import Agreement, AgreementStatus, StationOwner, Stations
from ..services import agreement_emails, agreement_terms as terms, agreements
from ..tasks.agreement_emails import send_agreement_request
from .test_agreements import titled_station

ONE = 'superapp.apps.radio_crestin.admin.update_emails.send_agreement_request.delay'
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

    def test_filters_by_where_the_owners_update_email_stands(self):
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
        self.assertEqual(self.shown('no_owner'), {'radio-speranta', 'radio-vocea'})

    def test_the_list_has_no_update_email_column(self):
        # The action stays in the station's page (and the row's own menu); the list has no column for it.
        response = self.client.get(CHANGELIST)
        self.assertNotIn('update_email_display', response.context['cl'].list_display)


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class StationEmailTests(StationUpdateEmailsTestCase):
    def test_is_the_owners_email_with_every_station_sharing_its_address(self):
        elim = titled_station('radio-elim', 'Radio Elim', email='contact@radioelim.ro')
        kids = titled_station('radio-elim-kids', 'Radio Elim Kids', email='Contact@RadioElim.ro; alt@example.com')
        titled_station('radio-other', 'Radio Other', email='other@example.com')

        page = self.update_email(kids)

        owner = Stations.objects.get(pk=elim.pk).owner
        self.assertEqual(set(owner.stations.values_list('slug', flat=True)), {'radio-elim', 'radio-elim-kids'})
        self.assertEqual((owner.name, owner.email), ('Radio Elim', 'contact@radioelim.ro'))
        agreement = Agreement.objects.get(owner=owner)
        self.assertContains(page, terms.page_url(agreement))
        self.assertContains(page, 'Actualizare date Radio Elim și Radio Elim Kids')
        self.assertContains(page, '- Radio Elim Kids')
        self.assertIn('mailto:contact%40radioelim.ro?subject=', page.content.decode())

    def test_sending_counts_for_the_owner_so_for_all_its_stations(self):
        elim = titled_station('radio-elim', 'Radio Elim', email='contact@radioelim.ro')
        kids = titled_station('radio-elim-kids', 'Radio Elim Kids', email='contact@radioelim.ro')
        with patch(ONE) as queued:
            self.update_email(elim, do='send', to='Office@RadioElim.ro')
        agreement = Agreement.objects.get(owner__stations=elim)
        queued.assert_called_once_with(agreement.pk)
        send_agreement_request(agreement.pk)

        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['office@radioelim.ro'])
        agreement.refresh_from_db()
        self.assertEqual((agreement.status, agreement.sent_count), (AgreementStatus.SENT, 1))
        waiting = self.client.get(CHANGELIST, {'update_email': 'waiting'}).context['cl'].result_list
        self.assertEqual({station.pk for station in waiting}, {elim.pk, kids.pk})
        self.assertEqual(StationOwner.objects.get(stations=kids).email, 'office@radioelim.ro')

    def test_goes_back_to_the_station(self):
        response = self.update_email(self.speranta, do='mark_sent', to='contact@radiosperanta.ro')
        self.assertRedirects(response, reverse('admin:radio_crestin_stations_change', args=(self.speranta.pk,)),
                             fetch_redirect_response=False)
        agreement = agreements.for_station(self.speranta)
        self.assertEqual((agreement.status, agreement.sent_count), (AgreementStatus.SENT, 1))
        self.assertContains(self.update_email(self.speranta), 'Reamintire: Actualizare date Radio Speranța')

    def test_refuses_a_bad_address_and_sends_nothing(self):
        with patch(ONE) as queued:
            page = self.update_email(self.vocea, do='send', to='nope')
        queued.assert_not_called()
        self.assertContains(page, 'Write a valid email address.')

    def test_goes_back_only_to_this_site(self):
        url = reverse('admin:radio_crestin_stations_update_email', args=(self.speranta.pk,))
        response = self.client.post(url + '?next=https://evil.example/', {'do': 'mark_sent', 'to': 'a@example.com'})
        self.assertRedirects(response, reverse('admin:radio_crestin_stations_change', args=(self.speranta.pk,)),
                             fetch_redirect_response=False)


class SeveralStationsTests(StationUpdateEmailsTestCase):
    def test_one_email_per_owner(self):
        kids = titled_station('radio-speranta-kids', 'Radio Speranța Kids', email='contact@radiosperanta.ro')
        data = {'action': 'send_update_emails', '_selected_action': [self.speranta.pk, kids.pk, self.vocea.pk]}
        with patch(ONE) as queued:
            page = self.client.post(CHANGELIST, data)
            self.assertContains(page, 'Radio Speranța, Radio Speranța Kids')
            self.assertContains(page, 'No email address')
            self.client.post(CHANGELIST, {**data, 'confirm': 'yes'})
        owner = StationOwner.objects.get(stations=kids)
        queued.assert_called_once_with(Agreement.objects.get(owner=owner).pk)

    def test_same_owner_moves_the_stations_and_removes_the_emptied_owner(self):
        agreements.for_station(self.speranta)
        agreements.for_station(self.vocea)
        target = StationOwner.objects.get(stations=self.speranta)
        data = {'action': 'same_owner', '_selected_action': [self.speranta.pk, self.vocea.pk]}

        self.assertContains(self.client.post(CHANGELIST, data), 'One owner for 2 stations')
        response = self.client.post(CHANGELIST, {**data, 'confirm': 'yes', 'owner': target.pk})

        self.assertRedirects(response, reverse('admin:radio_crestin_stationowner_change', args=(target.pk,)),
                             fetch_redirect_response=False)
        self.assertEqual(set(target.stations.all()), {self.speranta, self.vocea})
        self.assertEqual(StationOwner.objects.count(), 1)
        self.assertEqual(Agreement.objects.count(), 1)

    def test_same_owner_can_make_a_new_one(self):
        data = {'action': 'same_owner', '_selected_action': [self.speranta.pk, self.vocea.pk], 'confirm': 'yes',
                'owner': 'new', 'name': 'Asociația Speranța'}
        self.client.post(CHANGELIST, data)
        owner = StationOwner.objects.get()
        self.assertEqual((owner.name, owner.email), ('Asociația Speranța', 'contact@radiosperanta.ro'))
        self.assertEqual(owner.stations.count(), 2)


class StationPageTests(StationUpdateEmailsTestCase):
    def test_shows_the_owner_and_its_update_link_with_a_copy_button(self):
        change = reverse('admin:radio_crestin_stations_change', args=(self.speranta.pk,))
        self.assertContains(self.client.get(change), 'No owner yet')
        agreement = agreements.for_station(self.speranta)
        page = self.client.get(change)
        self.assertContains(page, f'data-copy="{terms.page_url(agreement)}"')
        self.assertContains(page, 'Copy link')
        self.assertContains(page, reverse('admin:radio_crestin_stationowner_update_email', args=(agreement.owner_id,)))


class OwnerAdminTests(StationUpdateEmailsTestCase):
    def test_lists_owners_with_their_stations_and_sends_from_the_owner(self):
        agreement = agreements.for_station(self.speranta)
        listed = self.client.get(reverse('admin:radio_crestin_stationowner_changelist'))
        self.assertContains(listed, 'Radio Speranța')
        page = self.client.get(reverse('admin:radio_crestin_stationowner_change', args=(agreement.owner_id,)))
        self.assertContains(page, terms.page_url(agreement))
        self.assertContains(page, reverse('admin:radio_crestin_stationowner_update_email', args=(agreement.owner_id,)))
        email = self.client.get(reverse('admin:radio_crestin_stationowner_update_email', args=(agreement.owner_id,)))
        self.assertContains(email, agreement_emails.request_email(agreement).subject)

    def test_create_for_every_station_groups_them_by_email(self):
        titled_station('radio-speranta-kids', 'Radio Speranța Kids', email='CONTACT@radiosperanta.ro')
        url = reverse('admin:radio_crestin_stationowner_create_missing')
        self.client.get(url)  # asks to confirm
        self.assertEqual(StationOwner.objects.count(), 0)
        self.client.post(url)
        self.assertEqual(StationOwner.objects.count(), 2)
        self.assertEqual(StationOwner.objects.get(email='contact@radiosperanta.ro').stations.count(), 2)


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
            self.client.post(CHANGELIST, {'action': 'same_owner', '_selected_action': [self.speranta.pk],
                                          'confirm': 'yes', 'owner': 'new'})
        queued.assert_not_called()
        self.assertEqual(StationOwner.objects.count(), 1)
        self.assertEqual(agreements.recipient(Agreement.objects.get(pk=self.agreement.pk)), 'contact@radiosperanta.ro')

    def test_the_evidence_export_and_links_need_the_agreement_view_right(self):
        for name, args in (('evidence_report', ()), ('export_csv', ()), ('open_page', (self.agreement.pk,))):
            response = self.client.get(reverse(f'admin:radio_crestin_agreement_{name}', args=args))
            self.assertEqual(response.status_code, 403, name)


class OwnerPrivacyTests(TestCase):
    """An owner's legal details and representative follow the Agreement permissions, as its answers do."""

    def setUp(self):
        from django.contrib.auth.models import Permission
        from django.utils import timezone

        self.owner = StationOwner.objects.create(name='Radio Elim', email='contact@radioelim.ro',
                                                 legal_name='Asociația Elim', tax_id='RO123',
                                                 representative_name='Ana Pop')
        editor = get_user_model().objects.create_user(email='editor@example.com', password='x')
        editor.is_staff = True
        editor.email_verified = timezone.now()
        editor.save()
        editor.user_permissions.set(Permission.objects.filter(
            content_type__app_label='radio_crestin',
            codename__in=['view_stations', 'change_stations', 'view_stationowner', 'change_stationowner']))
        self.client.force_login(editor)

    def test_a_station_editor_sees_the_owner_but_not_its_private_details(self):
        page = self.client.get(reverse('admin:radio_crestin_stationowner_change', args=(self.owner.pk,)))
        self.assertContains(page, 'Radio Elim')
        for secret in ('Asociația Elim', 'RO123', 'Ana Pop'):
            self.assertNotContains(page, secret)
        listed = self.client.get(reverse('admin:radio_crestin_stationowner_changelist'), {'q': 'RO123'})
        self.assertNotContains(listed, 'Radio Elim')
        probe = self.client.get(reverse('admin:radio_crestin_stationowner_changelist'), {'tax_id': 'RO123'})
        self.assertNotContains(probe, 'Radio Elim', status_code=probe.status_code)
        self.assertNotEqual(probe.status_code, 200)

    def test_and_cannot_change_where_we_write(self):
        url = reverse('admin:radio_crestin_stationowner_change', args=(self.owner.pk,))
        self.client.post(url, {'name': 'Radio Elim', 'email': 'evil@example.com', 'admin_notes': ''})
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, 'contact@radioelim.ro')


class StationZeroTests(StationUpdateEmailsTestCase):
    """Aripi Spre Cer's id is 0 in production: its page shows its update link like any station's."""

    def test_a_station_with_id_0_shows_its_update_page(self):
        zero = titled_station('aripi-zero', 'Aripi Zero', id=0, email='zero@example.com')
        page = reverse('admin:radio_crestin_stations_change', args=(0,))
        self.assertContains(self.client.get(page), 'No owner yet')
        self.update_email(zero)  # makes its owner and agreement
        zero.refresh_from_db()
        self.assertContains(self.client.get(page), terms.page_url(zero.owner.agreement))


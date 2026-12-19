"""Partners in the admin: who is one, their own rows only, the guard that keeps them on their pages, and the sidebar
that shows each side its own pages."""
import re

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.http import HttpResponse
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone, translation

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.admin_portal.ui.dashboard.registry import permitted
from superapp.apps.admin_portal.ui.search import search_callback
from superapp.apps.admin_portal.ui.views import UIPage, ui_page
from superapp.apps.radio_crestin.overview_widgets import PAGE as OVERVIEW

from .. import access
from ..models import PartnerAccount, PartnerStation
from ..partner_admin import is_partner_safe, partner_view
from .helpers import PortalTestCase, make_station, producer_agreement, station_agreement


def sidebar_titles(user) -> set[str]:
    """The sidebar's titles in English (a request of an earlier test may have left another language active)."""
    request = RequestFactory().get('/portal/')
    request.user = user
    titles = set()
    with translation.override('en'):
        for group in superapp_admin_site.get_sidebar_list(request):
            for item in group['items']:
                titles.add(str(item['title']))
                titles.update(str(sub['title']) for sub in item.get('items') or ())
    return titles


class PartnerAdminTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.agreement = station_agreement('radio-unu', 'radio-unu-copii')
        self.partner = self.ready_account(self.agreement).user
        self.other = station_agreement('radio-doi', email='doi@exemplu.test')
        self.ready_account(self.other)
        self.staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        get_user_model().objects.filter(pk=self.staff.pk).update(email_verified=timezone.now())

    def station(self, slug):
        return self.agreement.owner.stations.get(slug=slug) if slug.startswith('radio-unu') else \
            self.other.owner.stations.get(slug=slug)

    def status(self, url, user=None):
        self.client.force_login(user or self.partner)
        return self.client.get(url).status_code


class RoleTests(PartnerAdminTestCase):
    def test_a_partner_is_staff_in_the_partners_group_holding_only_the_partner_permissions(self):
        self.assertTrue(access.is_partner(self.partner))
        self.assertTrue(self.partner.is_staff)
        group = Group.objects.get(name=access.PARTNER_GROUP)
        self.assertIn(self.partner, group.user_set.all())
        codenames = set(group.permissions.values_list('content_type__app_label', 'codename'))
        self.assertEqual(codenames, access.declared_permissions())
        self.assertIn(('partners', 'view_partnerstation'), codenames)
        self.assertFalse(self.partner.has_perm('radio_crestin.view_stations'))

    def test_staff_superusers_and_closed_accounts_are_not_partners(self):
        self.assertFalse(access.is_partner(self.staff))
        get_user_model().objects.filter(pk=self.partner.pk).update(is_active=False)
        self.assertFalse(access.is_partner(get_user_model().objects.get(pk=self.partner.pk)))
        PartnerAccount.objects.filter(user=self.partner).update(user=self.staff)
        self.assertFalse(access.is_partner(get_user_model().objects.get(pk=self.staff.pk)))

    def test_the_sync_makes_earlier_partner_accounts_staff_and_members(self):
        get_user_model().objects.filter(pk=self.partner.pk).update(is_staff=False)
        self.partner.groups.clear()
        access.sync_group()
        self.partner.refresh_from_db()
        self.assertTrue(self.partner.is_staff)
        self.assertTrue(self.partner.groups.filter(name=access.PARTNER_GROUP).exists())

    def test_error_reports_tell_partners_from_staff(self):
        from superapp.apps.posthog_error_tracking.settings import add_user_tags

        request = RequestFactory().get('/portal/')
        for user, partner in ((self.partner, True), (self.staff, False)):
            request.user = user
            self.assertEqual((add_user_tags(request)['is_staff'], add_user_tags(request)['is_partner']), (True, partner))

    def test_a_partners_lists_sit_in_its_pages_centred_box_staffs_fill_the_window(self):
        html_class = re.compile(r'<html[^>]*class="[^"]*\bel-lists-centred\b')
        for user, url, centred in ((self.partner, 'admin:partners_partnerstation_changelist', True),
                                   (self.partner, 'admin:partners_partnersong_changelist', True),
                                   (self.staff, 'admin:radio_crestin_stations_changelist', False)):
            with self.subTest(url=url):
                self.client.force_login(user)
                page = self.client.get(reverse(url)).content.decode()
                self.assertEqual(bool(html_class.search(page)), centred)

    def test_the_account_menu_names_a_partners_role_not_staff(self):
        from superapp.apps.admin_portal.ui.shell import role_label

        def label(user):
            request = RequestFactory().get('/portal/')
            request.user = user
            return role_label(request)

        producer = self.ready_account(producer_agreement()).user
        self.assertEqual((label(self.partner), label(producer), label(self.staff)), ('Partner', 'Producer', ''))
        self.client.force_login(self.partner)
        page = self.client.get(reverse('admin:partners_partnerstation_changelist')).content.decode()
        self.assertIn('<span>Partner</span>', page)
        self.assertNotIn('Staff', page[page.index('el-switch'):])  # nor in the account menu

    def test_what_the_request_says_of_the_partner(self):
        request = RequestFactory().get('/portal/')
        request.user = self.partner
        self.assertEqual(access.owner_for(request), self.agreement.owner)
        self.assertIsNone(access.producer_for(request))
        producer = producer_agreement()
        request.user = self.ready_account(producer).user
        self.assertIsNone(access.owner_for(request))
        self.assertEqual(access.producer_for(request), producer)


class ScopingTests(PartnerAdminTestCase):
    def test_my_stations_lists_only_the_partners_own(self):
        self.client.force_login(self.partner)
        page = self.client.get(reverse('admin:partners_partnerstation_changelist')).content.decode()
        self.assertIn('Radio Unu Copii', page)
        self.assertNotIn('Radio Doi', page)
        own = self.station('radio-unu')
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_change', args=(own.pk,))), 200)

    def test_a_station_shows_only_what_listeners_see(self):
        own = self.station('radio-unu')
        own.playlist_api_key = 'cheie-de-test-ascunsa'
        own.save(update_fields=['playlist_api_key'])
        self.client.force_login(self.partner)
        page = self.client.get(reverse('admin:partners_partnerstation_change', args=(own.pk,))).content.decode()
        self.assertIn(own.stream_url, page)
        for staffs in ('cheie-de-test-ascunsa', 'Playlist API Key', 'Metadata Scrape Interval', 'Audio Gain'):
            self.assertNotIn(staffs, page)

    def test_a_stations_note_for_staff_never_reaches_its_partner(self):
        """Staff's note on a station (radio_crestin admin/station_notes.py: a record note, in the staff header and
        list) shows on none of the partner's pages, and its URLs are the guard's 403."""
        from superapp.apps.admin_portal.ui.notes import Note

        own = self.station('radio-unu')
        note = Note.objects.create(record=own, author=self.staff, body='Notă internă: muzică generată de AI')
        self.client.force_login(self.partner)
        dialog = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}
        pages = [
            self.client.get(reverse('admin:partners_partnerstation_changelist')),
            self.client.get(reverse('admin:partners_partnerstation_change', args=(own.pk,))),
            self.client.get(reverse('admin:partners_partnerstation_confirm', args=(own.pk,)), **dialog),
            *(self.client.get(reverse('admin:partners_partnerstation_section', args=(own.pk, key)), **dialog)
              for key in ('public', 'listening')),
        ]
        for page in pages:
            with self.subTest(page=page.wsgi_request.get_full_path()):
                self.assertEqual(page.status_code, 200)
                self.assertNotContains(page, 'Notă internă')
                self.assertNotContains(page, 'Add note')
        for url in (reverse('admin:radio_crestin_stations_note', args=(own.pk,)),
                    reverse('admin:radio_crestin_stations_note_add', args=(own.pk,)),
                    reverse('admin:radio_crestin_stations_note_pin', args=(own.pk, note.pk))):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 403)
                self.assertEqual(self.client.post(url, {'body': 'x'}).status_code, 403)
        self.assertTrue(Note.objects.on(own).get().pinned)  # the pin's POST changed nothing

    def test_another_partners_station_is_not_found(self):
        theirs = self.station('radio-doi')
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_change', args=(theirs.pk,))), 404)
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_row_menu', args=(theirs.pk,))), 404)

    def test_the_record_menu_offers_no_history(self):
        from ..partner_admin import PartnerModelAdmin

        own = self.station('radio-unu')
        model_admin = superapp_admin_site._registry[PartnerStation]
        request = RequestFactory().get('/portal/')
        request.user = self.partner
        history = reverse('admin:partners_partnerstation_history', args=(own.pk,))
        urls = [action.url for action in PartnerModelAdmin.get_object_actions(model_admin, request, own)]
        self.assertNotIn(history, urls)

    def test_a_station_without_an_owner_is_nobodys(self):
        loose = make_station('radio-fara-titular')
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_change', args=(loose.pk,))), 404)

    def test_no_staff_tools_on_the_partners_own_rows(self):
        own = self.station('radio-unu')
        for name in ('history', 'delete', 'metadata', 'note_add'):
            self.assertEqual(self.status(reverse(f'admin:partners_partnerstation_{name}', args=(own.pk,))), 403, name)
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_export')), 403)
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_add')), 403)
        self.client.post(reverse('admin:partners_partnerstation_change', args=(own.pk,)), {'title': 'Altul'})
        own.refresh_from_db()
        self.assertEqual(own.title, 'Radio Unu')

    def test_a_producer_has_no_stations(self):
        self.client.force_login(self.ready_account(producer_agreement()).user)
        page = self.client.get(reverse('admin:partners_partnerstation_changelist')).content.decode()
        self.assertNotIn('Radio Unu', page)

    def test_staff_keep_their_admins_and_never_open_the_partners(self):
        self.assertEqual(self.status(reverse('admin:radio_crestin_stations_changelist'), self.staff), 200)
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_changelist'), self.staff), 403)
        own = self.station('radio-unu')
        self.assertEqual(self.status(reverse('admin:partners_partnerstation_change', args=(own.pk,)), self.staff), 403)

    def test_every_partner_admin_refuses_staff_its_list_and_add_pages(self):
        partner_admins = [admin for admin in superapp_admin_site._registry.values() if is_partner_safe(admin)]
        self.assertGreaterEqual(len(partner_admins), 2)
        for admin in partner_admins:
            for page in ('changelist', 'add'):
                url = reverse(f'admin:{admin.opts.app_label}_{admin.opts.model_name}_{page}')
                with self.subTest(url):
                    self.assertEqual(self.status(url, self.staff), 403)


class GuardTests(PartnerAdminTestCase):
    def test_a_partner_opens_its_pages_and_the_admins_own_shell(self):
        for url in (reverse('admin:index'), reverse('admin:search') + '?s=statii', reverse('admin:ui_shortcuts'),
                    reverse('admin:settings_profile'), reverse('admin:notifications'),
                    reverse('admin:jsi18n'), reverse('admin:partners_partnerstation_changelist'),
                    # Personal details' dialogs: the person's own name and two-step methods.
                    reverse('admin:settings_profile_edit', args=('user',)),
                    reverse('admin:authentication_profile_add_method')):
            self.assertEqual(self.status(url), 200, url)

    def test_every_other_admin_page_is_refused(self):
        station = self.station('radio-unu')
        for url in (
            reverse('admin:radio_crestin_stations_changelist'),
            reverse('admin:radio_crestin_stations_change', args=(station.pk,)),
            reverse('admin:radio_crestin_agreement_changelist'),
            reverse('admin:partners_termsversion_changelist'),
            reverse('admin:authentication_user_changelist'),
            reverse('admin:platform_health'),
            reverse('admin:api_docs'),
            reverse('admin:settings_mail_test'),
            reverse('admin:autocomplete'),
            reverse('admin:app_list', args=('radio_crestin',)),
            reverse('admin:ui_gallery'),
            reverse('admin:radio_crestin_stations_export'),  # admin_portal 0.15: no mass change page any more
        ):
            self.assertEqual(self.status(url), 403, url)

    def test_a_partner_manages_its_email_addresses_in_the_sign_in_card(self):
        # allauth's page, outside the guard, in the admin theme's card (authentication's account/email.html).
        from allauth.account.models import EmailAddress

        EmailAddress.objects.get_or_create(user=self.partner, email=self.partner.email,
                                           defaults={'primary': True, 'verified': True})
        self.client.force_login(self.partner)
        page = self.client.get(reverse('account_email'))
        self.assertContains(page, 'class="el-choice-card"')
        self.assertContains(page, 'name="action_add" class="el-btn')
        self.assertContains(page, 'id="profile_back"')  # back to Personal details

    def test_staff_are_not_guarded(self):
        self.assertEqual(self.status(reverse('admin:radio_crestin_agreement_changelist'), self.staff), 200)

    def test_marked_views_pass_and_refuse_anyone_but_a_partner(self):
        @partner_view
        def page(request):
            return HttpResponse('ok')

        wrapped = superapp_admin_site.admin_view(page)
        self.assertTrue(is_partner_safe(wrapped))
        request = RequestFactory().get('/portal/x/')
        request.user = self.staff
        with self.assertRaises(PermissionDenied):
            page(request)
        request.user = self.partner
        self.assertEqual(page(request).content, b'ok')

        @partner_view
        class Page(UIPage):
            title = 'x'

        self.assertTrue(is_partner_safe(ui_page(Page, 'x/', 'x').callback))
        self.assertFalse(is_partner_safe(ui_page(UIPage, 'y/', 'y').callback))
        request.user = self.staff
        self.assertFalse(Page.permission(request))


class SidebarTests(PartnerAdminTestCase):
    def test_a_station_owner_sees_only_its_pages(self):
        titles = sidebar_titles(self.partner)
        self.assertIn('My stations', titles)
        self.assertIn('Songs', titles)
        self.assertIn('Home', titles)
        for staff_page in ('Overview', 'Stations', 'Station owners', 'Contact messages', 'Configuration', 'Users'):
            self.assertNotIn(staff_page, titles)

    def test_a_producer_has_no_stations_page(self):
        titles = sidebar_titles(self.ready_account(producer_agreement()).user)
        self.assertIn('Home', titles)
        self.assertNotIn('My stations', titles)
        self.assertNotIn('Songs', titles)

    def test_staff_see_theirs_and_not_the_partners(self):
        titles = sidebar_titles(self.staff)
        self.assertIn('Stations', titles)
        self.assertIn('Overview', titles)
        self.assertNotIn('My stations', titles)
        self.assertNotIn('Home', titles)

    def test_search_and_the_overview_offer_a_partner_nothing_of_staffs(self):
        request = RequestFactory().get('/portal/search/')
        request.user = self.partner
        # The palette: the pages it finds, and the lists of unfold's own model search (the app list).
        links = [str(result.link) for result in search_callback(request, 'stat')]
        lists = [str(model['admin_url']) for app in superapp_admin_site.get_app_list(request) for model in app['models']]
        self.assertEqual(sorted(lists), sorted([reverse('admin:partners_partnerstation_changelist'),
                                                reverse('admin:partners_partnersong_changelist'),
                                                reverse('admin:partners_partnerreview_changelist'),
                                                reverse('admin:partners_partnerpost_changelist'),
                                                reverse('admin:partners_partnerannouncement_changelist')]))
        self.assertFalse([link for link in links if '/radio_crestin/' in link], links)
        self.assertEqual(permitted(request, OVERVIEW), {})

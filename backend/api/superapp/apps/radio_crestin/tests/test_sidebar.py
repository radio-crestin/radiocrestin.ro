"""The admin's sidebar (radio_crestin/sidebar.py): each role sees its own pages in the order of its day, only those it
may open, with the counts of what waits, which cost no query while they are kept."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.db import connection
from django.test import RequestFactory, TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import translation

from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.authentication.settings import DIRECTORY_SIGN_IN
from superapp.apps.partners.tests.helpers import PortalTestCase, producer_agreement, station_agreement
from superapp.apps.radio_crestin import sidebar as sidebar_module
from superapp.test_runner import romanian_catalogue, site_language

from ..models import ContactMessage
from ..models.contact_messages import ContactStatus

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}


def sidebar(user, path='/portal/'):
    request = RequestFactory().get(path)
    request.user = user
    return superapp_admin_site.get_sidebar_list(request)


def outline(user, path='/portal/'):
    """[(group title, [item title, ...]), ...], an item's pages as "Item › Page"."""
    groups = []
    for group in sidebar(user, path):
        titles = []
        for item in group['items']:
            titles.append(str(item['title']))
            titles += [f"{item['title']} › {sub['title']}" for sub in item.get('items') or ()]
        groups.append((str(group.get('title') or ''), titles))
    return groups


def badges(user):
    return {str(item['title']): item.get('badge') for group in sidebar(user) for item in group['items']}


def staff_user(email, *codenames):
    user = get_user_model().objects.create_user(email=email, password='x')
    user.is_staff = True
    user.save()
    user.user_permissions.set(Permission.objects.filter(codename__in=codenames))
    return get_user_model().objects.get(pk=user.pk)  # without the permission cache of the first object


@override_settings(CACHES=LOCMEM)
class StaffSidebarTests(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')

    def test_the_day_first_then_the_week_then_administration(self):
        groups = outline(self.admin)
        self.assertEqual([title for title, _items in groups], ['', 'Content', 'Administration'])
        daily, content, administration = (items for _title, items in groups)
        self.assertEqual([title for title in daily if '›' not in title],
                         ['Overview', 'Messages', 'Stations', 'Partners', 'Reviews'])
        self.assertEqual([title for title in content if '›' not in title],
                         ['Announcements', 'Music', 'Stories', 'Daily verses', 'Posts', 'Background images'])
        self.assertIn('Stories › Story comments', content)
        self.assertIn('Stories › Profiles', content)
        self.assertEqual([title for title in administration if '›' not in title],
                         ['Listeners', 'Configuration', 'Users', 'System'])
        self.assertNotIn('Stations › Station groups', daily)  # the Stations section's tab, as Announcements' categories
        self.assertNotIn('Stations › Live', daily)  # in the Stations list and on each station's page
        self.assertIn('Partners › Terms', daily)
        self.assertIn('System › Platform health', administration)
        self.assertIn('System › Audit trail', administration)
        # People and their groups; a person's sign-in records open from their page (admin/people.py), how people
        # sign in is set up under System.
        self.assertEqual([title for title in administration if title.startswith('Users ›')],
                         ['Users › Users', 'Users › Groups'])
        self.assertNotIn('System › Directory sign-in', administration)  # off: SUPERAPP_DIRECTORY_SIGN_IN
        self.assertIn('System › External sign-in', administration)
        # Settings is the top bar's gear; no partner page.
        flat = [title for _group, items in groups for title in items]
        self.assertNotIn('Settings', flat)
        self.assertNotIn('Home', flat)
        self.assertNotIn('My stations', flat)

    def test_the_daily_pages_keep_their_g_keys(self):
        keys = {str(item['title']): item.get('shortcut') for group in sidebar(self.admin) for item in group['items']}
        self.assertEqual({title: keys[title] for title in ('Overview', 'Messages', 'Stations', 'Partners', 'Reviews')},
                         {'Overview': 'h', 'Messages': 'i', 'Stations': 's', 'Partners': 'p', 'Reviews': 'r'})

    def test_a_section_entry_stays_current_on_its_tabs_and_opens_on_a_page_under_it(self):
        def item(path, title):
            return next(item for group in sidebar(self.admin, path) for item in group['items']
                        if str(item['title']) == title)

        # Nothing under Stations: its groups are its section's tab, a station's own records are in the list and on its page.
        stations = item(reverse('admin:radio_crestin_stationgroups_changelist'), 'Stations')
        self.assertFalse(stations.get('ui_children'))
        self.assertTrue(stations['active'])
        announcements = item(reverse('admin:radio_crestin_announcementcategory_changelist'), 'Announcements')
        self.assertTrue(announcements['active'])
        partners = item(reverse('admin:radio_crestin_stationowner_changelist'), 'Partners')
        self.assertTrue(partners['active'])
        music = item(reverse('admin:radio_crestin_artists_changelist'), 'Music')
        self.assertTrue(music['active'])
        # Users stays current on Invitations (its section's tab) and on the lists a person's page opens.
        for name in ('authentication_invite', 'account_emailaddress', 'mfa_authenticator'):
            users = item(reverse(f'admin:{name}_changelist'), 'Users')
            people = next(sub for sub in users['ui_children'] if str(sub['title']) == 'Users')
            self.assertTrue(people['active'], name)
            self.assertTrue(users['ui_open'], name)

    def test_a_limited_staff_member_sees_only_what_it_may_open(self):
        user = staff_user('editor@example.com', 'view_stations', 'view_contactmessage', 'view_dailyverse')
        groups = dict(outline(user))
        self.assertEqual(groups[''], ['Overview', 'Messages', 'Stations'])
        self.assertEqual(groups['Content'], ['Daily verses'])
        self.assertNotIn('Administration', groups)
        self.client.force_login(user)
        page = self.client.get(reverse('admin:radio_crestin_dailyverse_changelist'))
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, reverse('admin:radio_crestin_agreement_changelist'))

    def test_counts_of_what_waits(self):
        self.assertFalse(badges(self.admin)['Partners'])
        ContactMessage.objects.create(kind='general', name='Ana', email='ana@exemplu.test', message='Bună ziua')
        ContactMessage.objects.create(kind='general', name='Ion', email='ion@exemplu.test', message='Gata',
                                      status=ContactStatus.DONE)
        agreement = station_agreement('radio-unu')
        badges(self.admin)
        agreement.to_review = True
        agreement.save()  # as a partner's answer does: the save moves the version, the count follows at once
        counts = badges(self.admin)
        self.assertEqual(counts['Messages'], '1')
        self.assertEqual(counts['Partners'], '1')
        self.assertEqual(counts['Stations'], '1')  # enabled, never reported
        self.assertFalse(counts['Reviews'])

        handled = ContactMessage.objects.get(status=ContactStatus.NEW)
        handled.status = ContactStatus.DONE
        handled.save()
        self.assertFalse(badges(self.admin)['Messages'])

    def test_the_email_inbox_counts_its_own_unread_mail(self):
        # Messages counts the contact form's messages to handle; Email, under it, its conversations with unread mail.
        from superapp.apps.email.services import inbound
        from superapp.apps.email.tests.helpers import mailbox

        ContactMessage.objects.create(kind='general', name='Ana', email='ana@exemplu.test', message='Bună ziua')
        inbound.record(mailbox(), from_email='ion@exemplu.test', from_name='Ion', subject='Program', text='Bună ziua')
        messages = next(item for group in sidebar(self.admin) for item in group['items']
                        if str(item['title']) == 'Messages')
        email = next(sub for sub in messages['ui_children'] if str(sub['title']) == 'Email')
        self.assertEqual(messages['badge'], '1')
        self.assertEqual(email['badge'], '1')
        self.assertEqual(outline(self.admin)[0][1][2:4], ['Messages › Email', 'Messages › Email contacts'])

    def test_kept_counts_cost_no_query(self):
        station_agreement('radio-unu')
        badges(self.admin)
        with CaptureQueriesContext(connection) as queries:
            badges(self.admin)
        counted = [query['sql'] for query in queries if 'COUNT(' in query['sql'].upper()]
        self.assertEqual(counted, [])


@site_language()
@override_settings(CACHES=LOCMEM)
class RomanianSidebarTests(TestCase):
    @classmethod
    def setUpClass(cls):
        romanian_catalogue()  # built by the test runner before the workers start
        super().setUpClass()

    def test_the_sidebar_s_own_words_in_romanian(self):
        # In Chrome every title fits the sidebar's 145 px of text in Romanian; these needed the sidebar's own words.
        admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        with translation.override('ro'):
            titles = [title for _group, items in outline(admin) for title in items]
        self.assertIn('Mesaje', titles)
        self.assertIn('Sistem', titles)  # not the theme's "System" ("Ca sistemul")
        self.assertIn('Configurare › Înregistrare sesiuni', titles)
        self.assertIn('Sistem › Autentificare externă', titles)

    @override_settings(**{DIRECTORY_SIGN_IN: True})
    def test_directory_sign_in_s_own_words_in_romanian(self):
        # Only where the project turns directory sign-in on (authentication 0.9).
        admin = get_user_model().objects.create_superuser(email='admin@example.com', password='x')
        with translation.override('ro'):
            titles = [title for _group, items in outline(admin) for title in items]
        self.assertIn('Sistem › Conexiune la director', titles)


@override_settings(CACHES=LOCMEM)
class PartnerSidebarTests(PortalTestCase):
    def test_a_station_owner_sees_its_day(self):
        partner = self.account(station_agreement('radio-unu')).user
        # The stations' work under "Stations", My account (public contacts, terms) under "Settings" (the user's decision).
        self.assertEqual(outline(partner), [
            ('', ['Home']), ('Stations', ['My stations', 'Songs', 'Reviews', 'Articles', 'Announcements']),
            ('Settings', ['My account']),
        ])

    def test_a_partner_page_shows_what_waits_on_it_as_a_badge(self):
        # The partners app counts (PARTNER_COUNTS names its callables); the sidebar shows the number.
        partner = self.account(station_agreement('radio-unu')).user
        waiting = {'partners.partnerstation': 2, 'partners.partnerreview': 3}
        self.assertEqual(set(sidebar_module.PARTNER_COUNTS), set(waiting))
        counts = {sidebar_module.PARTNER_COUNTS[link]: (lambda request, n=n: n) for link, n in waiting.items()}
        with patch('superapp.apps.admin_portal.sidebar.import_string', side_effect=counts.__getitem__):
            shown = badges(partner)
        self.assertEqual((shown['My stations'], shown['Reviews']), ('2', '3'))
        self.assertFalse(shown['Home'])

    def test_a_producer_has_no_stations_nor_reviews(self):
        producer = self.account(producer_agreement()).user
        self.assertEqual(outline(producer), [('', ['Home', 'My details']), ('Settings', ['My account'])])

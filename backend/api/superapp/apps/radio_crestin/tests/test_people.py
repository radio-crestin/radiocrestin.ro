"""Users, the one place for people (admin/people.py): "Invite to the team" makes the account and mails the invitation
(counted in the day's emails), a person's page shows their sign-in records and a partner's owner, the list tells the
team from the partners. Synthetic people only."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core import mail
from django.core.cache import cache
from django.core.mail.backends.base import BaseEmailBackend
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from superapp.apps.authentication.models import Invite
from superapp.apps.authentication.tests.helpers import mark_reauthenticated
from superapp.apps.partners.services import accounts as partner_accounts

from ..mail import CAPPED_BACKEND, capped_backend
from ..models import Agreement, AgreementKind, StationOwner

User = get_user_model()
CAPPED = dict(EMAIL_BACKEND=CAPPED_BACKEND, CAPPED_EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',
              CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'people'}})
INVITE_ADD = reverse('admin:authentication_invite_add')
USERS = reverse('admin:authentication_user_changelist')


class FailingBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        raise ConnectionRefusedError


def user_page(user):
    return reverse('admin:authentication_user_change', args=(user.pk,))


def staff(email='echipa@exemplu.test', *permissions):
    user = User.objects.create_user(email=email, password='x')
    user.is_staff = True
    user.email_verified = user.date_joined
    user.save()
    user.user_permissions.set(Permission.objects.filter(codename__in=permissions))
    return user


def partner(email, kind=AgreementKind.STATION, login='active'):
    """A partner's login: its user and the PartnerAccount tying it to an agreement (and the owner, for a station).
    Made with the agreement, inactive and without a password ("new"); "invited" once the request email left;
    "active" once its link was opened."""
    owner = StationOwner.objects.create(name='Radio Exemplu', email=email) if kind == AgreementKind.STATION else None
    agreement = Agreement.objects.create(kind=kind, owner=owner, title='' if owner else 'Grupul Exemplu',
                                         send_to='' if owner else email)
    user = partner_accounts.invite(agreement).user  # made with the agreement, or here
    if login != 'new':
        Agreement.objects.filter(pk=agreement.pk).update(sent_count=1)
    if login == 'active':  # its link opened: a password, active
        user.set_password('x')
        user.is_active = True
        user.save()
    return user


@override_settings(**CAPPED)
class PeopleTestCase(TestCase):
    def setUp(self):
        cache.clear()
        mail.outbox = []
        self.admin = User.objects.create_superuser(email='admin@exemplu.test', password='x')
        self.sign_in(self.admin)

    def sign_in(self, user):
        """Signed in, and confirmed it's them just now (step_up.py: inviting asks for it)."""
        self.client.force_login(user)
        mark_reauthenticated(self.client, user)


class InviteToTheTeamTests(PeopleTestCase):
    def invite(self, email='nou@exemplu.test', **extra):
        return self.client.post(INVITE_ADD, {'email': email, 'first_name': 'Maria', 'last_name': 'Pop', **extra})

    def test_the_lists_offer_it_and_the_form_asks_for_the_person(self):
        users = self.client.get(USERS)
        self.assertContains(users, 'Invite to the team')
        self.assertContains(users, f'href="{INVITE_ADD}"')
        invitations = self.client.get(reverse('admin:authentication_invite_changelist'))
        self.assertContains(invitations, 'Invite to the team')
        form = self.client.get(INVITE_ADD)
        self.assertEqual(form.status_code, 200)
        for name in ('email', 'first_name', 'last_name'):
            self.assertContains(form, f'name="{name}"')

    def test_it_makes_a_team_account_without_a_password_and_mails_the_invitation_counted_in_the_day(self):
        editors = Group.objects.create(name='Editori')
        response = self.invite(groups=[editors.pk])
        person = User.objects.get(email='nou@exemplu.test')
        self.assertRedirects(response, user_page(person), fetch_redirect_response=False)
        self.assertTrue(person.is_staff)
        self.assertFalse(person.is_superuser)
        self.assertFalse(person.has_usable_password())
        self.assertEqual((person.first_name, person.last_name), ('Maria', 'Pop'))
        self.assertEqual(list(person.groups.values_list('name', flat=True)), ['Editori'])
        invite = Invite.objects.get(user=person)
        self.assertTrue(invite.is_pending)
        self.assertEqual(invite.created_by, self.admin)
        self.assertEqual([message.to for message in mail.outbox], [['nou@exemplu.test']])
        self.assertIn('/accounts/invite/', mail.outbox[0].body)
        self.assertEqual(mail.outbox[0].extra_headers.get(capped_backend.ACCOUNT_HEADER), 'account')
        self.assertEqual(cache.get(capped_backend.count_key(capped_backend.today())), 1)

    def test_the_partners_group_is_never_offered(self):
        Group.objects.get_or_create(name='Parteneri')  # partners.access.sync_group makes it at migrate
        Group.objects.create(name='Editori')
        form = self.client.get(INVITE_ADD)
        self.assertContains(form, 'Editori')
        self.assertNotContains(form, '>Parteneri<')

    def test_an_address_that_has_an_account_points_to_it(self):
        existing = staff('ocupat@exemplu.test')
        response = self.invite('Ocupat@exemplu.test')
        self.assertContains(response, 'already has an account', status_code=200)
        self.assertContains(response, user_page(existing))
        self.assertFalse(Invite.objects.exists())
        self.assertEqual(mail.outbox, [])

    def test_when_the_days_emails_are_used_up_it_says_so_and_makes_nothing(self):
        with patch.object(capped_backend, 'has_room', return_value=False):
            response = self.invite()
        self.assertContains(response, "Today&#x27;s emails are used up")
        self.assertFalse(User.objects.filter(email='nou@exemplu.test').exists())
        self.assertEqual(mail.outbox, [])

    @override_settings(CAPPED_EMAIL_BACKEND=f'{__name__}.FailingBackend')
    def test_a_failed_email_leaves_no_account(self):
        response = self.invite()
        self.assertContains(response, 'could not be sent (ConnectionRefusedError); no account was made')
        self.assertFalse(User.objects.filter(email='nou@exemplu.test').exists())
        self.assertFalse(Invite.objects.exists())

    def test_it_asks_to_confirm_it_is_you_first(self):
        self.client.logout()
        self.client.force_login(self.admin)  # no recent confirmation
        page = self.client.get(INVITE_ADD)
        self.assertEqual(page.status_code, 302)
        self.assertIn('reauthenticate', page['Location'])
        dialog = self.client.get(INVITE_ADD, headers={'HX-Request': 'true'})
        self.assertEqual(dialog.status_code, 204)
        self.assertIn('reauthenticate', dialog['HX-Redirect'])
        self.assertEqual(self.invite().status_code, 302)
        self.assertFalse(User.objects.filter(email='nou@exemplu.test').exists())

    def test_only_superusers_invite_team_members(self):
        manager = staff('manager@exemplu.test', 'view_user', 'add_user', 'change_user', 'view_invite')
        self.sign_in(manager)
        self.assertNotContains(self.client.get(USERS), 'Invite to the team')
        self.assertEqual(self.client.get(INVITE_ADD).status_code, 403)
        self.assertEqual(self.invite().status_code, 403)
        self.assertFalse(User.objects.filter(email='nou@exemplu.test').exists())


class PersonPageTests(PeopleTestCase):
    def send(self, user):
        return self.client.post(reverse('admin:authentication_user_send_invitation', args=(user.pk,)))

    def test_it_shows_their_sign_in_records(self):
        person = staff('persoana@exemplu.test')
        page = self.client.get(user_page(person))
        for title in ('Invitations', 'Email addresses', 'Second factors', 'External accounts'):
            self.assertContains(page, title)
        self.assertContains(page, 'Send invitation')

    def test_sending_an_invitation_from_the_page_replaces_the_pending_one(self):
        person = staff('persoana@exemplu.test')
        person.set_unusable_password()
        person.save()
        self.assertRedirects(self.send(person), user_page(person), fetch_redirect_response=False)
        first = Invite.objects.get(user=person)
        page = self.client.get(user_page(person))
        self.assertContains(page, 'Send the invitation again')
        self.assertContains(page, 'Invitation pending')
        self.send(person)
        first.refresh_from_db()
        self.assertIsNotNone(first.cancelled_at)
        self.assertEqual(Invite.objects.pending().filter(user=person).count(), 1)
        self.assertEqual(len(mail.outbox), 2)
        self.assertEqual(self.client.get(reverse('admin:authentication_user_send_invitation',
                                                 args=(person.pk,))).status_code, 405)

    def test_only_a_superuser_invites_another_staff_account(self):
        manager = staff('manager@exemplu.test', 'view_user', 'change_user')
        person = staff('persoana@exemplu.test')
        self.sign_in(manager)
        self.assertRedirects(self.send(person), user_page(person), fetch_redirect_response=False)
        self.assertFalse(Invite.objects.exists())
        self.assertContains(self.client.get(user_page(person)), 'Only a superuser can send an invite')

    def test_a_partners_page_names_its_owner_once(self):
        owner_login = partner('radio@exemplu.test')
        page = self.client.get(user_page(owner_login))
        self.assertEqual(page.context['ui_page'].badges[0][1], 'Partner')
        # The partners app's "Partner" section (SUPERAPP_USER_SECTIONS), not a second one of ours.
        agreement = owner_login.partner_account.agreement
        owner = reverse('admin:radio_crestin_stationowner_change', args=(agreement.owner_id,))
        self.assertContains(page, f'href="{owner}"', count=1)
        producer = partner('producator@exemplu.test', AgreementKind.PRODUCER)
        page = self.client.get(user_page(producer))
        self.assertEqual(page.context['ui_page'].badges[0][1], 'Producer')

    def test_an_invited_partner_waits_for_its_link_rather_than_looking_closed(self):
        def badges(user):
            return [str(words) for _tone, words in self.client.get(user_page(user)).context['ui_page'].badges]

        self.assertEqual(badges(partner('nou@exemplu.test', login='invited')),
                         ['Invited partner', 'Invitation pending'])
        # Its login exists from the agreement on, before any email: as the owner's page says, not invited yet.
        self.assertEqual(badges(partner('nou2@exemplu.test', login='new')), ['Partner, not invited yet'])


class PeopleListTests(PeopleTestCase):
    def rows(self, view=''):
        response = self.client.get(USERS + (f'?view={view}' if view else ''))
        return sorted(user.email for user in response.context['cl'].result_list)

    def test_the_access_badge_tells_the_team_from_the_partners(self):
        staff('echipa@exemplu.test')
        partner('radio@exemplu.test')
        partner('producator@exemplu.test', AgreementKind.PRODUCER)
        partner('nou@exemplu.test', login='invited')
        User.objects.create_user(email='cont@exemplu.test', password='x')
        page = self.client.get(USERS)
        for words in ('Administrator', 'Staff', 'Partner', 'Producer', 'Invited partner', 'No access'):
            self.assertContains(page, words)

    def test_the_views_staff_partners_and_invited(self):
        staff('echipa@exemplu.test')
        partner('radio@exemplu.test')
        partner('radio-nou@exemplu.test', login='invited')
        partner('radio-neinvitat@exemplu.test', login='new')
        invited = staff('invitat@exemplu.test')
        self.client.post(reverse('admin:authentication_user_send_invitation', args=(invited.pk,)))
        self.assertEqual(self.rows('staff'), ['admin@exemplu.test', 'echipa@exemplu.test', 'invitat@exemplu.test'])
        self.assertEqual(self.rows('partners'),
                         ['radio-neinvitat@exemplu.test', 'radio-nou@exemplu.test', 'radio@exemplu.test'])
        # A team member's invitation and a partner's unused link alike.
        self.assertEqual(self.rows('invited'), ['invitat@exemplu.test', 'radio-nou@exemplu.test'])

    def test_users_and_invitations_are_one_section(self):
        page = self.client.get(USERS)
        self.assertContains(page, reverse('admin:authentication_invite_changelist'))
        self.assertNotContains(page, 'Anonymous users</a>')  # the user-type tabs are a filter now
        self.assertEqual(self.client.get(USERS + '?user_type=anonymous').status_code, 200)

    def test_more_partners_add_no_queries(self):
        partner('radio0@exemplu.test')
        one = self.queries()
        for index in range(1, 4):
            partner(f'radio{index}@exemplu.test')
        self.assertEqual(self.queries(), one)

    def queries(self):
        self.client.get(USERS)  # what a first visit caches
        with CaptureQueriesContext(connection) as done:
            self.client.get(USERS)
        return len(done)

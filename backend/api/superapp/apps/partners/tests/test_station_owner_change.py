"""Changing which partner a station belongs to (the user, 2026-12-19: "in the agreement's page or in the station I want
to modify the link between a partner and a station"): from the agreement's page and the owner's page (their stations,
ticked or unticked) and from the station's page (its Owner section's pencil); then the old partner's login no longer
sees the station and the new one does, and what hung on the old owner follows (radio_crestin services/station_owners.py
`moved`). Synthetic owners and stations only."""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.urls import reverse

from superapp.apps.admin_portal.ui.containers import section_slug
from superapp.apps.radio_crestin.forms import owner_stations
from superapp.apps.radio_crestin.models import (
    AgreementAnswer, AgreementAnswerStation, Announcement, Decision, Placement, StationOwner, Stations,
)
from superapp.apps.radio_crestin.services import agreement_changes

from ..services import station_reviews
from .helpers import PortalTestCase, station_agreement

MY_STATIONS = reverse('admin:partners_partnerstation_changelist')
DIALOG = {'HTTP_X_UI_CONTAINER': 'dialog', 'HTTP_HX_REQUEST': 'true'}


def change_url(obj, suffix=''):
    return reverse(f'admin:radio_crestin_{obj._meta.model_name}_change', args=(obj.pk,)) + suffix


def form_data(response) -> dict:
    """The change form as the page drew it (its values, and its inlines' management forms): what Save posts."""
    form = response.context['adminform'].form
    data = {}
    for name, field in form.fields.items():
        value = form[name].value()
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            data[name] = [str(getattr(item, 'pk', item)) for item in value]
        elif isinstance(value, bool):
            if value:
                data[name] = 'on'
        else:
            data[name] = str(getattr(value, 'pk', value))
    for inline in response.context.get('inline_admin_formsets', []):
        management = inline.formset.management_form
        for name in management.fields:
            data[f'{management.prefix}-{name}'] = management[name].value()
        for index, inline_form in enumerate(inline.formset.forms):
            if inline_form.instance.pk:
                data[f'{inline.formset.prefix}-{index}-id'] = str(inline_form.instance.pk)
    return data


class OwnerChangeTestCase(PortalTestCase):
    def setUp(self):
        super().setUp()
        self.first = station_agreement('radio-unu', 'radio-unu-kids', email='unu@exemplu.test')
        self.second = station_agreement('radio-doi', email='doi@exemplu.test')
        self.unu = Stations.objects.get(slug='radio-unu')
        self.kids = Stations.objects.get(slug='radio-unu-kids')
        self.doi = Stations.objects.get(slug='radio-doi')
        self.first_login = self.ready_account(self.first).user
        self.second_login = self.ready_account(self.second).user
        self.staff = get_user_model().objects.create_superuser(email='echipa@exemplu.test', password='x')
        self.client.force_login(self.staff)

    def owner_of(self, station):
        station.refresh_from_db()
        return station.owner

    def my_stations(self, user):
        self.client.force_login(user)
        response = self.client.get(MY_STATIONS, {'q': ''})  # the list (the bare address: the checklist)
        self.assertEqual(response.status_code, 200)
        return {station.slug for station in response.context['cl'].result_list}

    def assert_kids_moved_to_second(self):
        self.assertEqual(self.owner_of(self.kids), self.second.owner)
        self.assertEqual(self.my_stations(self.first_login), {'radio-unu'})
        self.assertEqual(self.my_stations(self.second_login), {'radio-doi', 'radio-unu-kids'})
        self.client.force_login(self.first_login)
        page = self.client.get(reverse('admin:partners_partnerstation_change', args=(self.kids.pk,)))
        self.assertNotEqual(page.status_code, 200)  # its page is gone for the old partner


class AgreementPageTests(OwnerChangeTestCase):
    def test_the_agreement_page_lists_its_stations_and_its_form_ticks_them(self):
        response = self.client.get(change_url(self.first))
        self.assertContains(response, 'Radio Unu Kids')
        form = response.context['adminform'].form
        self.assertEqual(set(form[owner_stations.FIELD].value()), {self.unu.pk, self.kids.pk})
        # Another owner's station says whose it is now: picking it moves it.
        options = dict(form.fields[owner_stations.FIELD].choices)
        self.assertIn('Radio Doi (now: Radio Doi)', [str(label) for label in options.values()])

    def test_adding_another_owners_station_moves_it_here(self):
        response = self.client.get(change_url(self.second))
        data = form_data(response)
        data[owner_stations.FIELD] = [str(self.doi.pk), str(self.kids.pk)]
        saved = self.client.post(change_url(self.second), data, follow=True)
        self.assertEqual(saved.status_code, 200)
        self.assertContains(saved, 'Added: Radio Unu Kids.')
        self.assert_kids_moved_to_second()

    def test_removing_a_station_leaves_it_without_an_owner(self):
        data = form_data(self.client.get(change_url(self.first)))
        data[owner_stations.FIELD] = [str(self.unu.pk)]
        self.client.post(change_url(self.first), data)
        self.assertIsNone(self.owner_of(self.kids))
        self.assertEqual(self.owner_of(self.unu), self.first.owner)
        self.assertEqual(self.my_stations(self.first_login), {'radio-unu'})

    def test_saving_without_touching_the_stations_moves_nothing(self):
        data = form_data(self.client.get(change_url(self.first)))
        data['admin_notes'] = 'Sunat pe 19 decembrie.'
        self.client.post(change_url(self.first), data)
        self.assertEqual(set(self.first.owner.stations.values_list('slug', flat=True)), {'radio-unu', 'radio-unu-kids'})

    def test_who_may_not_change_stations_sees_them_as_links_and_moves_none(self):
        editor = get_user_model().objects.create_user(email='editor@exemplu.test', password='x')
        editor.is_staff = True
        editor.save(update_fields=['is_staff'])
        editor.user_permissions.add(*Permission.objects.filter(
            content_type__app_label='radio_crestin', codename__in=['view_agreement', 'change_agreement']))
        self.client.force_login(editor)
        response = self.client.get(change_url(self.first))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(owner_stations.FIELD, response.context['adminform'].form.fields)
        data = form_data(response)
        data[owner_stations.FIELD] = []
        self.client.post(change_url(self.first), data)
        self.assertEqual(self.owner_of(self.kids), self.first.owner)

    def test_adding_an_agreement_asks_no_stations(self):
        owner = StationOwner.objects.create(name='Fără acord')
        response = self.client.get(reverse('admin:radio_crestin_agreement_add'))
        self.assertNotIn(owner_stations.FIELD, response.context['adminform'].form.fields)
        self.assertTrue(owner.pk)


class OwnerPageTests(OwnerChangeTestCase):
    def test_the_owners_page_moves_a_station_too(self):
        owner = self.second.owner
        data = form_data(self.client.get(change_url(owner)))
        data[owner_stations.FIELD] = [str(self.doi.pk), str(self.kids.pk)]
        self.client.post(change_url(owner), data)
        self.assert_kids_moved_to_second()

    def test_one_sections_dialog_leaves_the_stations_alone(self):
        owner = self.first.owner
        response = self.client.post(change_url(owner, f'?_fieldset={section_slug("Public contacts")}'),
                                    {'public_email': 'contact@exemplu.test', 'phone': '', 'whatsapp': ''}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        owner.refresh_from_db()
        self.assertEqual(owner.public_email, 'contact@exemplu.test')
        self.assertEqual(set(owner.stations.values_list('slug', flat=True)), {'radio-unu', 'radio-unu-kids'})


class StationPageTests(OwnerChangeTestCase):
    def owner_dialog(self):
        return change_url(self.kids, f'?_fieldset={section_slug("Owner")}')

    def test_the_owner_section_names_the_owner_and_its_agreement_and_comes_second(self):
        html = self.client.get(change_url(self.kids)).content.decode()
        section = html[html.index('id="ui-owner"'):html.index('id="ui-listening"')]
        self.assertIn('Radio Unu', section)
        self.assertIn(change_url(self.first), section)  # "Open agreement"
        self.assertIn(self.owner_dialog(), section)  # its pencil
        self.assertLess(html.index('id="ui-owner"'), html.index('id="ui-public"'))

    def test_its_pencil_changes_the_owner(self):
        dialog = self.client.get(self.owner_dialog(), **DIALOG)
        self.assertContains(dialog, 'name="owner"')
        self.assertContains(dialog, "the previous owner's login no longer sees it")  # what a move does
        response = self.client.post(self.owner_dialog(), {'owner': str(self.second.owner.pk)}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assert_kids_moved_to_second()

    def test_an_empty_owner_is_allowed(self):
        response = self.client.post(self.owner_dialog(), {'owner': ''}, **DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertIsNone(self.owner_of(self.kids))
        self.assertEqual(self.my_stations(self.first_login), {'radio-unu'})


class WhatHungOnTheOldOwnerTests(OwnerChangeTestCase):
    def test_an_answer_waiting_for_review_no_longer_offers_changes_to_a_station_that_left(self):
        answer = AgreementAnswer.objects.create(agreement=self.first, decision=Decision.ACCEPT)
        AgreementAnswerStation.objects.create(answer=answer, station=self.kids, name='Radio Unu Copii')
        self.first.latest_answer, self.first.to_review = answer, True
        self.first.save(update_fields=['latest_answer', 'to_review'])
        self.assertTrue(agreement_changes.needs_review(answer))
        self.client.post(self.owner_dialog_url(), {'owner': str(self.second.owner.pk)}, **DIALOG)
        self.first.refresh_from_db()
        self.assertFalse(self.first.to_review)  # its only change was the station that left
        self.assertEqual(agreement_changes.changes(answer), [])
        self.kids.refresh_from_db()
        self.assertEqual(self.kids.title, 'Radio Unu Kids')
        # Back with its owner, the answer offers it again.
        self.client.post(self.owner_dialog_url(), {'owner': str(self.first.owner.pk)}, **DIALOG)
        self.first.refresh_from_db()
        self.assertTrue(self.first.to_review)

    def owner_dialog_url(self):
        return change_url(self.kids, f'?_fieldset={section_slug("Owner")}')

    def test_the_old_owners_announcement_stops_showing_inside_it(self):
        announcement = Announcement.objects.create(
            title='Concert', slug='concert-unu', owner=self.first.owner, placement=Placement.STATION)
        announcement.stations.set([self.unu, self.kids])
        self.client.post(self.owner_dialog_url(), {'owner': str(self.second.owner.pk)}, **DIALOG)
        self.assertEqual(set(announcement.stations.values_list('slug', flat=True)), {'radio-unu'})

    def test_both_owners_my_stations_counts_are_counted_again(self):
        self.assertEqual(station_reviews.count(self.first.owner), 2)  # cached
        self.assertEqual(station_reviews.count(self.second.owner), 1)
        self.client.post(self.owner_dialog_url(), {'owner': str(self.second.owner.pk)}, **DIALOG)
        self.assertEqual(station_reviews.count(self.first.owner), 1)
        self.assertEqual(station_reviews.count(self.second.owner), 2)  # the new owner checks it
        self.assertEqual(station_reviews.progress(self.second.owner), (0, 2))

    def test_the_update_email_lists_the_owners_stations_as_they_are_now(self):
        from superapp.apps.radio_crestin.services import station_owners

        self.client.post(self.owner_dialog_url(), {'owner': str(self.second.owner.pk)}, **DIALOG)
        self.assertEqual([s.slug for s in station_owners.stations_of(self.first.owner)], ['radio-unu'])
        self.assertEqual({s.slug for s in station_owners.stations_of(self.second.owner)}, {'radio-doi', 'radio-unu-kids'})

    def test_same_owner_on_the_stations_list_does_the_same(self):
        from superapp.apps.radio_crestin.services import station_owners

        announcement = Announcement.objects.create(
            title='Concert', slug='concert-doi', owner=self.first.owner, placement=Placement.STATION)
        announcement.stations.set([self.kids])
        station_reviews.count(self.first.owner)
        station_owners.put_under(self.second.owner, [self.kids])
        self.assertEqual(announcement.stations.count(), 0)
        self.assertEqual(station_reviews.count(self.first.owner), 1)

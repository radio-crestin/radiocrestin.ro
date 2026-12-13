"""A record whose primary key is 0 (a legal key: SQLite and PostgreSQL store it) is a record like any other: its page,
its actions and its list row's "…" link to it. Unfold builds an action's link and checks its permission on the record
only when the id is truthy, so the theme hands it the id as text, as the record page has it from its URL."""

from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..package import here
from ..ui import table
from ..ui.record_actions import object_actions
from .urls_record import actions_site


@override_settings(ROOT_URLCONF=here(".tests.urls_record"))
class PkZeroTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        name = "boss@example.com" if "email" in user_model.USERNAME_FIELD else "boss"
        self.boss = user_model.objects.create(
            **{user_model.USERNAME_FIELD: name, "is_active": True, "is_staff": True, "is_superuser": True}
        )
        self.zero = Group.objects.create(pk=0, name="Zero")
        self.admin = actions_site._registry[Group]
        self.send = reverse("record_actions_test:auth_group_send", args=[0])

    def _request(self):
        request = RequestFactory().get("/")
        request.user = self.boss
        return request

    def test_its_actions_link_to_it(self):
        self.assertIn(self.send, [action.url for action in object_actions(self.admin, self._request(), self.zero)])

    def test_its_list_rows_menu_links_to_it(self):
        changelist = SimpleNamespace(model_admin=self.admin, opts=self.admin.opts)
        self.assertIn(self.send, [item.href for item in table.row_menu(changelist, self._request(), self.zero)])

    def test_its_page_and_its_rows_menu(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get(reverse("record_actions_test:auth_group_change", args=[0])), self.send)
        self.assertContains(self.client.get(reverse("record_actions_test:auth_group_row_menu", args=[0])), self.send)

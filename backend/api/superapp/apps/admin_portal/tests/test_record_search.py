"""The palette's record search (``UNFOLD["COMMAND"]["search_models"]``, unfold's ``_search_models``) lists the records
of a model only to someone who may view or change it, the gate Django's changelist applies: a person who may only add
or only delete a model learns nothing of its records there. Unfold 0.112 checks it; 0.111 listed every model of
Django's app list, which keeps a model for any one of its permissions."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import path, reverse

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin
from ..sites import SuperAppAdminSite


class SearchedGroupAdmin(SuperAppModelAdmin):
    search_fields = ["name"]


record_search_site = SuperAppAdminSite(name="record_search_test")
record_search_site.register(Group, SearchedGroupAdmin)
urlpatterns = [path("record-search-test/", record_search_site.urls), *project_urlpatterns]


def _staff(name, *codenames):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_staff": True})
    for codename in codenames:
        user.user_permissions.add(Permission.objects.get(content_type__app_label="auth", codename=codename))
    return user


@override_settings(ROOT_URLCONF=__name__, UNFOLD={"COMMAND": {"search_models": True}})
class RecordSearchTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Group.objects.create(name="Payroll reviewers")

    def setUp(self):
        cache.clear()  # unfold keeps each person's results per term for five minutes

    def _finds_the_record(self, user):
        self.client.force_login(user)
        response = self.client.get(reverse("record_search_test:search"), {"s": "payroll"})
        self.assertEqual(response.status_code, 200)
        return "Payroll reviewers" in response.content.decode()

    def test_someone_who_may_view_or_change_the_model_finds_its_records(self):
        self.assertTrue(self._finds_the_record(_staff("viewer", "view_group")))
        self.assertTrue(self._finds_the_record(_staff("editor", "change_group")))

    def test_someone_who_may_only_add_or_only_delete_finds_none(self):
        self.assertFalse(self._finds_the_record(_staff("adder", "add_group")))
        self.assertFalse(self._finds_the_record(_staff("deleter", "delete_group")))

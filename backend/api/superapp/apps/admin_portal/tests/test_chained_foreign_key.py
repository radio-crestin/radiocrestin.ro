"""A ChainedForeignKey enforces its filters on what is saved, on any model (db_fields/chained_foreign_key.py), and
SuperAppBaseModel checks the chain a form leaves out (models/base.py). The models have no migration: the test class
creates their tables, as tests/file_models.py does."""

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.test import TestCase, override_settings
from django.urls import path, reverse
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin
from ..db_fields import ChainedForeignKey
from ..models.base import SuperAppBaseModel


class ChainRegion(models.Model):
    name = models.CharField(max_length=20)


class ChainOption(models.Model):
    name = models.CharField(max_length=20)
    region = models.ForeignKey(ChainRegion, on_delete=models.CASCADE)
    is_visible = models.BooleanField(default=True)


def _option():
    return ChainedForeignKey(
        ChainOption,
        on_delete=models.PROTECT,
        related_name="+",
        filters={"is_visible": True},
        dynamic_filters={"region": "region"},
    )


class PlainChoice(models.Model):
    """As the field's docstring declares it: on a plain Model."""

    region = models.ForeignKey(ChainRegion, on_delete=models.PROTECT, related_name="+")
    option = _option()


class BaseChoice(SuperAppBaseModel):
    region = models.ForeignKey(ChainRegion, on_delete=models.PROTECT, related_name="+")
    option = _option()


MODELS = (ChainRegion, ChainOption, PlainChoice, BaseChoice)


class ChoiceAdmin(SuperAppModelAdmin):
    fields = ("region", "option")

    def get_readonly_fields(self, request, obj=None):
        return ("region",) if obj is not None else ()


class RegionFirstChoiceAdmin(SuperAppModelAdmin):
    """Once added, the region is edited in its own dialog and the option is read-only."""

    fields = ("region", "option")

    def get_readonly_fields(self, request, obj=None):
        return ("option",) if obj is not None else ()


chained_site = UnfoldAdminSite(name="chained_test")
chained_site.register(PlainChoice, ChoiceAdmin)
chained_site.register(BaseChoice, RegionFirstChoiceAdmin)
urlpatterns = [path("chained-test/", chained_site.urls), *project_urlpatterns]


@override_settings(ROOT_URLCONF=__name__)
class ChainedForeignKeyTests(TestCase):
    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            for model in MODELS:
                editor.create_model(model)
        ContentType.objects.get_for_models(*MODELS)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        ContentType.objects.filter(app_label="admin_portal", model__in=[m._meta.model_name for m in MODELS]).delete()
        ContentType.objects.clear_cache()
        with connection.schema_editor() as editor:
            for model in reversed(MODELS):
                editor.delete_model(model)

    def setUp(self):
        north, self.south = ChainRegion.objects.create(name="North"), ChainRegion.objects.create(name="South")
        self.north = north
        self.shown = ChainOption.objects.create(name="shown", region=north)
        self.hidden = ChainOption.objects.create(name="hidden", region=north, is_visible=False)
        self.elsewhere = ChainOption.objects.create(name="elsewhere", region=self.south)
        user = get_user_model().objects.create(username="editor", is_staff=True, is_superuser=True)
        self.client.force_login(user)

    def _url(self, model, view, *args):
        return reverse(f"chained_test:admin_portal_{model._meta.model_name}_{view}", args=args)

    def test_an_add_takes_only_a_chained_choice(self):
        url = self._url(PlainChoice, "add")
        for option in (self.hidden, self.elsewhere):
            with self.subTest(option.name):
                response = self.client.post(url, {"region": self.north.pk, "option": option.pk, "_save": "1"})
                self.assertIn("That choice is not one of the available choices.", response.content.decode())
        self.assertFalse(PlainChoice.objects.exists())
        self.client.post(url, {"region": self.north.pk, "option": self.shown.pk, "_save": "1"})
        self.assertEqual(PlainChoice.objects.get().option, self.shown)

    def test_a_change_takes_only_a_chained_choice_with_the_region_read_only(self):
        choice = PlainChoice.objects.create(region=self.north, option=self.shown)
        for option in (self.hidden, self.elsewhere):
            with self.subTest(option.name):
                self.client.post(self._url(PlainChoice, "change", choice.pk), {"option": option.pk, "_save": "1"})
                choice.refresh_from_db()
                self.assertEqual(choice.option, self.shown)

    def test_a_base_model_says_it_once(self):
        response = self.client.post(self._url(BaseChoice, "add"), {"region": self.north.pk, "option": self.hidden.pk})
        self.assertEqual(response.content.decode().count("That choice is not one of the available choices."), 1)
        self.assertFalse(BaseChoice.objects.exists())

    def test_a_base_model_checks_the_chain_a_dialog_leaves_out(self):
        choice = BaseChoice.objects.create(region=self.north, option=self.shown)
        response = self.client.post(self._url(BaseChoice, "field", choice.pk, "region"), {"region": self.south.pk})
        self.assertIn("Option isn&#x27;t one of its available choices any more.", response.content.decode())
        choice.refresh_from_db()
        self.assertEqual(choice.region, self.north)

"""Shelves of books, for test_related_lists: a record (Shelf) with an ordered list of link rows (ShelfBook: the shelf,
the book and an integer position) through `ui_related`. No migration: RelatedListTestCase creates their tables and
their permissions, as migrate would."""

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.test import TestCase, override_settings

from ..admin import SuperAppModelAdmin
from ..package import here


class Shelf(models.Model):
    name = models.CharField(max_length=50)

    def __str__(self):
        return self.name


class Book(models.Model):
    title = models.CharField(max_length=50)

    def __str__(self):
        return self.title


class ShelfBook(models.Model):
    """A link row: its book's place on the shelf."""

    shelf = models.ForeignKey(Shelf, on_delete=models.CASCADE, related_name="placements")
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="placements")
    position = models.IntegerField(null=True, blank=True, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["shelf", "book"], name="admin_portal_test_shelf_book_once")]

    def __str__(self):
        return f"{self.book} on {self.shelf}"


MODELS = (Shelf, Book, ShelfBook)


class ShelfAdmin(SuperAppModelAdmin):
    fields = ("name",)
    ui_related = (("placements", {"title": "Books", "columns": ("book",), "order_field": "position", "remove": True}),)


class ShelfBookAdmin(SuperAppModelAdmin):
    """Scoped as a project scopes them: a book titled "Secret …" is never in its queryset."""

    fields = ("shelf", "book", "position")
    list_display = ("book", "shelf", "position")
    list_select_related = ("book",)

    def get_queryset(self, request):
        return super().get_queryset(request).exclude(book__title__startswith="Secret")


class BookAdmin(SuperAppModelAdmin):
    fields = ("title",)


class RelatedListTestCase(TestCase):
    """These models' tables, content types and permissions (made before the class's transaction, as migrate would)."""

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            for model in MODELS:
                editor.create_model(model)
        for model, content_type in ContentType.objects.get_for_models(*MODELS).items():
            for action in ("add", "change", "delete", "view"):
                Permission.objects.get_or_create(
                    codename=f"{action}_{model._meta.model_name}", content_type=content_type,
                    defaults={"name": f"Can {action} {model._meta.verbose_name}"},
                )  # fmt: skip
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        names = [model._meta.model_name for model in MODELS]
        ContentType.objects.filter(app_label="admin_portal", model__in=names).delete()
        ContentType.objects.clear_cache()
        with connection.schema_editor() as editor:
            for model in reversed(MODELS):
                editor.delete_model(model)


def with_urls(cls):
    return override_settings(ROOT_URLCONF=here(".tests.urls_related_lists"))(cls)

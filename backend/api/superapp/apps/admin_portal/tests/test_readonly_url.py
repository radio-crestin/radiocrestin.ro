"""A read-only URLField value is a link only when Django would link it (admin/safe_url_readonly.py): a stored
javascript: URL, which an import can save because it skips the form, shows as text on the record page, for the record
and for its inline rows. The models have no migration: the test class creates their tables."""

from unittest import mock

from django.contrib.admin import helpers as django_helpers
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.test import TestCase, override_settings
from django.urls import path, reverse
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin, SuperAppTabularInline
from ..admin.safe_url_readonly import SafeUrlReadonlyField

UNSAFE = "javascript:alert(document.domain)"
SAFE = "https://example.com/docs"


class Bookmark(models.Model):
    title = models.CharField(max_length=50)
    address = models.URLField(blank=True)


class BookmarkMirror(models.Model):
    bookmark = models.ForeignKey(Bookmark, on_delete=models.CASCADE, related_name="mirrors")
    address = models.URLField(blank=True)


class BookmarkMirrorInline(SuperAppTabularInline):
    model = BookmarkMirror
    extra = 0


class BookmarkAdmin(SuperAppModelAdmin):
    inlines = [BookmarkMirrorInline]


class LockedBookmarkAdmin(SuperAppModelAdmin):
    """The address is read-only for everyone, superusers included."""

    readonly_fields = ("address",)


bookmark_site = UnfoldAdminSite(name="readonly_url_test")
bookmark_site.register(Bookmark, BookmarkAdmin)
locked_site = UnfoldAdminSite(name="locked_url_test")
locked_site.register(Bookmark, LockedBookmarkAdmin)
urlpatterns = [path("bookmarks/", bookmark_site.urls), path("locked/", locked_site.urls), *project_urlpatterns]

MODELS = (Bookmark, BookmarkMirror)


def _user(name, *codenames, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_staff": True, **flags})
    for model, codename in codenames:
        content_type = ContentType.objects.get_for_model(model)
        permission, _ = Permission.objects.get_or_create(
            content_type=content_type, codename=codename, defaults={"name": codename}
        )
        user.user_permissions.add(permission)
    return user


@override_settings(ROOT_URLCONF=__name__)
class ReadonlyUrlTests(TestCase):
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
        ContentType.objects.filter(app_label="admin_portal", model__in=["bookmark", "bookmarkmirror"]).delete()
        ContentType.objects.clear_cache()
        with connection.schema_editor() as editor:
            for model in reversed(MODELS):
                editor.delete_model(model)

    def _page(self, user, url_name, bookmark):
        self.client.force_login(user)
        response = self.client.get(reverse(url_name, args=[bookmark.pk]))
        self.assertEqual(response.status_code, 200)
        return response.content.decode()

    def test_a_view_only_user_sees_an_unsafe_url_as_text_on_the_record_and_its_inline_rows(self):
        bookmark = Bookmark.objects.create(title="Imported", address=UNSAFE)
        BookmarkMirror.objects.create(bookmark=bookmark, address=UNSAFE)
        viewer = _user("viewer", (Bookmark, "view_bookmark"), (BookmarkMirror, "view_bookmarkmirror"))
        page = self._page(viewer, "readonly_url_test:admin_portal_bookmark_change", bookmark)
        self.assertEqual(page.count("javascript:alert(document.domain)"), 2)  # the record's and the inline row's
        self.assertEqual(page.count('href="javascript:'), 0)

    def test_a_safe_url_stays_a_link(self):
        bookmark = Bookmark.objects.create(title="Docs", address=SAFE)
        BookmarkMirror.objects.create(bookmark=bookmark, address=SAFE)
        viewer = _user("viewer", (Bookmark, "view_bookmark"), (BookmarkMirror, "view_bookmarkmirror"))
        page = self._page(viewer, "readonly_url_test:admin_portal_bookmark_change", bookmark)
        self.assertEqual(page.count(f'<a href="{SAFE}" class="text-link">'), 2)

    def test_a_superuser_sees_a_read_only_fields_unsafe_url_as_text(self):
        bookmark = Bookmark.objects.create(title="Imported", address=UNSAFE)
        page = self._page(_user("boss", is_superuser=True), "locked_url_test:admin_portal_bookmark_change", bookmark)
        self.assertIn("javascript:alert(document.domain)", page)
        self.assertEqual(page.count('href="javascript:'), 0)

    def test_the_older_read_only_field_links_the_same_way(self):
        with mock.patch.object(django_helpers, "AdminReadonlyField"):  # the import installs it into Django's helpers
            from ..helpers.readonly_field import SuperAppAdminReadonlyField  # noqa: PLC0415

        self.assertTrue(issubclass(SuperAppAdminReadonlyField, SafeUrlReadonlyField))

"""An ordered related list on a record page (ui/related_lists.py, `ui_related` with `order_field` and `remove`): every
row in its order, its new order saved in one POST (integer numbers here; the showcase's collections test floats), a
new row placed last, ticked rows removed, each only for whoever may, only this record's rows the related admin shows."""

import json
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import checks
from django.db import connection
from django.db.models import F
from django.test import Client, SimpleTestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from ..audit.models import AuditEvent
from ..ui import related_lists
from .related_list_models import Book, RelatedListTestCase, Shelf, ShelfAdmin, ShelfBook, ShelfBookAdmin, with_urls

DIALOG = {"HX-Request": "true", "X-UI-Container": "dialog"}


def _user(name, *perms, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, **flags})
    user.user_permissions.add(*Permission.objects.filter(codename__in=perms))
    return user_model.objects.get(pk=user.pk)


def _url(name, *args):
    return reverse(f"related_lists_test:admin_portal_{name}", args=args)


@with_urls
class ShelfTests(RelatedListTestCase):
    def setUp(self):
        self.boss = _user("boss", is_superuser=True)
        self.client.force_login(self.boss)
        self.shelf = Shelf.objects.create(name="Kitchen")
        self.other = Shelf.objects.create(name="Hall")
        self.rows = [self._place(self.shelf, title, number) for title, number in
                     (("Bread", 30), ("Soup", 10), ("Tarts", None), ("Pies", 20), ("Jam", 10), ("Rice", 40))]  # fmt: skip
        self.foreign = self._place(self.other, "Maps", 1)

    def _place(self, shelf, title, number):
        return ShelfBook.objects.create(shelf=shelf, book=Book.objects.create(title=title), position=number)

    def _titles(self, shelf=None):
        rows = ShelfBook.objects.filter(shelf=shelf or self.shelf).order_by(F("position").asc(nulls_last=True), "pk")
        rows = rows.select_related("book")
        return [row.book.title for row in rows]

    def _module(self, user=None):
        if user is not None:
            self.client.force_login(user)
        response = self.client.get(_url("shelf_change", self.shelf.pk))
        return response, next(m for m in response.context["ui_table_modules"] if m.key == "related-1")

    def _save(self, keys):
        return self.client.post(_url("shelf_related_order", self.shelf.pk, "placements"),
                                {"order": json.dumps([str(key) for key in keys])}, headers={"HX-Request": "true"})  # fmt: skip

    # --- the list

    def test_every_row_shows_in_its_order_without_more(self):
        response, module = self._module()
        self.assertTrue(module.ordered)
        # By number (rows without one last), then by key; more than a plain table's five, no "N results".
        self.assertEqual([row.name for row in module.rows], ["Soup", "Jam", "Pies", "Bread", "Rice", "Tarts"])
        self.assertEqual((module.count, module.more), (6, ""))
        html = response.content.decode().split('id="ui-related-1"')[1].split("</section>")[0]
        self.assertIn('x-data="elRelatedList"', html)
        self.assertEqual(html.count("data-grip"), 6)
        self.assertEqual(html.count('name="rows"'), 6)
        self.assertNotIn("Maps", html)  # another shelf's

    def test_a_link_row_opens_the_record_it_links(self):
        _response, module = self._module()
        self.assertEqual(module.rows[0].href, _url("book_change", self.rows[1].book_id))
        self.assertEqual(module.rows[0].menu_url, _url("shelfbook_row_menu", self.rows[1].pk))
        self.assertEqual((module.thing, module.add_label, module.add_container), ("book", "Add book", "dialog"))
        # Its add form's skeleton: the shelf locked on top, then the book; its place isn't asked.
        self.assertEqual(module.add_rows, "l1 1")

    def test_the_related_admins_scoping_hides_rows(self):
        hidden = self._place(self.shelf, "Secret recipes", 1)
        _response, module = self._module()
        self.assertNotIn(hidden.pk, [row.obj.pk for row in module.rows])

    def test_controls_follow_the_related_models_permissions(self):
        viewer = _user("viewer", "view_shelf", "view_shelfbook")
        _response, module = self._module(viewer)
        self.assertEqual((module.reorder, module.remove, module.add), ("", "", ""))
        mover = _user("mover", "view_shelf", "view_shelfbook", "change_shelfbook")
        _response, module = self._module(mover)
        self.assertTrue(module.reorder)
        self.assertEqual((module.remove, module.add), ("", ""))
        remover = _user("remover", "view_shelf", "view_shelfbook", "delete_shelfbook", "add_shelfbook")
        _response, module = self._module(remover)
        self.assertEqual(module.reorder, "")
        self.assertTrue(module.remove)
        back = _url("shelf_change", self.shelf.pk)
        self.assertEqual(module.add, f"{_url('shelfbook_add')}?shelf={self.shelf.pk}&back={back.replace('/', '%2F')}")

    def test_queries_dont_grow_with_rows(self):
        def count():
            with CaptureQueriesContext(connection) as captured:
                self.client.get(_url("shelf_change", self.shelf.pk))
            return len(captured)

        count()
        few = count()
        for index in range(20):
            self._place(self.shelf, f"Book {index}", index)
        self.assertEqual(count(), few)

    # --- the order

    def test_saving_numbers_the_rows_again_from_one(self):
        wanted = [self.rows[2], self.rows[0], self.rows[5], self.rows[1], self.rows[3], self.rows[4]]
        response = self._save([row.pk for row in wanted])
        self.assertEqual(response.status_code, 204)
        self.assertIn("ui:saved", response["HX-Trigger"])
        positions = dict(ShelfBook.objects.filter(shelf=self.shelf).values_list("pk", "position"))
        self.assertEqual([positions[row.pk] for row in wanted], [1, 2, 3, 4, 5, 6])
        self.assertEqual(self._titles(self.other), ["Maps"])
        self.assertEqual(ShelfBook.objects.get(pk=self.foreign.pk).position, 1)

    def test_rows_it_doesnt_name_keep_their_order_after_it(self):
        self.assertEqual(self._save([self.rows[5].pk]).status_code, 204)
        self.assertEqual(self._titles(), ["Rice", "Soup", "Jam", "Pies", "Bread", "Tarts"])

    def test_the_history_and_audit_trail_name_the_rows_that_moved(self):
        shown = ["Soup", "Jam", "Pies", "Bread", "Rice", "Tarts"]
        by_title = {row.book.title: row for row in self.rows}
        wanted = ["Rice", *[title for title in shown if title != "Rice"]]  # Rice dragged to the top
        self._save([by_title[title].pk for title in wanted])
        entry = LogEntry.objects.get(object_id=str(self.shelf.pk), content_type__model="shelf")
        self.assertEqual([part["changed"]["object"] for part in json.loads(entry.change_message)], ["Rice on Kitchen"])
        event = AuditEvent.objects.get(action="admin_portal.shelf.change", object_id=str(self.shelf.pk))
        self.assertEqual([row["object"] for row in event.details["related"]], ["Rice on Kitchen"])

    def test_another_records_row_is_refused(self):
        before = self._titles()
        response = self._save([self.rows[0].pk, self.foreign.pk])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._titles(), before)
        self.assertEqual(ShelfBook.objects.get(pk=self.foreign.pk).position, 1)

    def test_a_row_the_related_admin_hides_is_refused(self):
        hidden = self._place(self.shelf, "Secret recipes", 99)
        self.assertEqual(self._save([hidden.pk, self.rows[0].pk]).status_code, 400)
        self.assertEqual(ShelfBook.objects.get(pk=hidden.pk).position, 99)

    def test_nonsense_and_twice_named_rows_are_refused(self):
        for order in ("[1,", json.dumps({"a": 1}), json.dumps([self.rows[0].pk, self.rows[0].pk]), json.dumps([True])):
            with self.subTest(order=order):
                response = self.client.post(_url("shelf_related_order", self.shelf.pk, "placements"), {"order": order})
                self.assertEqual(response.status_code, 400)

    def test_ordering_needs_change_permission_and_a_post(self):
        url = _url("shelf_related_order", self.shelf.pk, "placements")
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(_user("viewer", "view_shelf", "view_shelfbook", "change_shelf"))
        self.assertEqual(self._save([self.rows[5].pk]).status_code, 403)
        self.assertEqual(self._titles()[0], "Soup")
        self.client.force_login(_user("stranger", "change_shelfbook", "view_shelfbook"))  # may not view the shelf
        self.assertIn(self._save([self.rows[5].pk]).status_code, (403, 404))

    def test_an_unordered_or_unknown_list_has_no_order_view(self):
        url = _url("shelf_related_order", self.shelf.pk, "nothing")
        self.assertEqual(self.client.post(url, {"order": "[]"}).status_code, 404)

    # --- adding: the new row goes last

    def test_a_row_added_from_the_list_goes_last_without_asking_its_place(self):
        add = f"{_url('shelfbook_add')}?shelf={self.shelf.pk}"
        form = self.client.get(add, headers=DIALOG).context["adminform"].form
        self.assertNotIn("position", form.fields)
        self.assertTrue(form.fields["shelf"].disabled)
        # Books on the shelf already aren't offered again (shelf and book are unique together).
        offered = set(form.fields["book"].queryset.values_list("title", flat=True))
        self.assertNotIn("Bread", offered)
        self.assertIn("Maps", offered)
        maps = Book.objects.get(title="Maps")
        response = self.client.post(add, {"book": maps.pk, "_save": "1"}, headers=DIALOG)
        self.assertEqual(response.status_code, 204)
        added = ShelfBook.objects.get(shelf=self.shelf, book=maps)
        self.assertEqual(added.position, 41)  # after the highest number, 40
        self.assertEqual(self._titles()[-2:], ["Maps", "Tarts"])  # before the row without a number

    def test_a_row_added_elsewhere_keeps_its_own_form(self):
        form = self.client.get(_url("shelfbook_add"), headers=DIALOG).context["adminform"].form
        self.assertIn("position", form.fields)

    # --- removing

    def test_remove_asks_naming_how_many_and_which(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        response = self.client.get(url, {"rows": [self.rows[0].pk, self.rows[1].pk]}, headers=DIALOG)
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn("Remove 2 books?", html)
        self.assertIn("Bread", html)
        self.assertIn("the books themselves stay", html)
        self.assertIn("data-autofocus", html.split("Cancel")[0].rsplit("<button", 1)[1])
        one = self.client.get(url, {"rows": [self.rows[0].pk]}, headers=DIALOG).content.decode()
        self.assertIn("Remove Bread?", one)

    def test_remove_deletes_only_the_link_rows(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        chosen = [self.rows[0].pk, self.rows[1].pk]
        response = self.client.post(url, {"rows": chosen, "remove": "1"}, headers=DIALOG)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(ShelfBook.objects.filter(pk__in=chosen).exists())
        self.assertEqual(Book.objects.filter(title__in=["Bread", "Soup"]).count(), 2)  # the books stay
        self.assertEqual(ShelfBook.objects.filter(shelf=self.shelf).count(), 4)
        self.assertEqual(AuditEvent.objects.filter(action="admin_portal.shelfbook.delete").count(), 2)
        self.assertEqual(LogEntry.objects.filter(content_type__model="shelfbook").count(), 2)

    def test_remove_refuses_another_records_row(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        response = self.client.post(url, {"rows": [self.rows[0].pk, self.foreign.pk]}, headers=DIALOG)
        self.assertEqual(response.status_code, 400)
        self.assertTrue(ShelfBook.objects.filter(pk__in=[self.rows[0].pk, self.foreign.pk]).count() == 2)

    def test_remove_without_javascript_is_a_page(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        page = self.client.get(url, {"rows": [self.rows[0].pk]})
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, 'name="rows" value="%s"' % self.rows[0].pk)
        response = self.client.post(url, {"rows": [self.rows[0].pk]})
        self.assertRedirects(response, _url("shelf_change", self.shelf.pk), fetch_redirect_response=False)
        self.assertFalse(ShelfBook.objects.filter(pk=self.rows[0].pk).exists())

    def test_rows_other_records_need_stay_and_the_dialog_says_why(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        needed = ([], {}, set(), ["Loan of Bread"])
        with mock.patch.object(ShelfBookAdmin, "get_deleted_objects", return_value=needed):
            response = self.client.post(url, {"rows": [self.rows[0].pk]}, headers=DIALOG)
        self.assertEqual(response.status_code, 422)
        self.assertContains(response, "Loan of Bread", status_code=422)
        self.assertNotContains(response, "data-ui-submit", status_code=422)
        self.assertTrue(ShelfBook.objects.filter(pk=self.rows[0].pk).exists())

    def test_writes_need_the_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.boss)
        order = client.post(_url("shelf_related_order", self.shelf.pk, "placements"), {"order": "[]"})
        remove = client.post(_url("shelf_related_remove", self.shelf.pk, "placements"), {"rows": [self.rows[0].pk]})
        self.assertEqual((order.status_code, remove.status_code), (403, 403))
        self.assertTrue(ShelfBook.objects.filter(pk=self.rows[0].pk).exists())

    def test_remove_needs_delete_permission(self):
        url = _url("shelf_related_remove", self.shelf.pk, "placements")
        self.client.force_login(_user("mover", "view_shelf", "view_shelfbook", "change_shelfbook"))
        self.assertEqual(self.client.get(url, {"rows": [self.rows[0].pk]}).status_code, 404)
        self.assertEqual(self.client.post(url, {"rows": [self.rows[0].pk]}).status_code, 403)
        self.assertTrue(ShelfBook.objects.filter(pk=self.rows[0].pk).exists())


class CheckTests(RelatedListTestCase):
    def test_a_wrong_accessor_or_order_field_stops_check(self):
        class Wrong(ShelfAdmin):
            ui_related = ("nothing", ("placements", {"order_field": "book"}), ("placements", {"order_field": "x"}))

        from django.contrib.admin import AdminSite  # noqa: PLC0415

        problems = Wrong(Shelf, AdminSite()).check()
        ids = [problem.id for problem in problems if problem.id.startswith("admin_portal.")]
        self.assertEqual(ids, ["admin_portal.E301", "admin_portal.E302", "admin_portal.E302"])
        self.assertTrue(all(problem.level == checks.ERROR for problem in problems))
        self.assertEqual(related_lists.check(ShelfAdmin(Shelf, AdminSite())), [])


class MovedRowsTests(SimpleTestCase):
    def test_only_rows_that_moved_among_the_others(self):
        self.assertEqual(related_lists.moved_rows([1, 2, 3, 4, 5], [5, 1, 2, 3, 4]), {5})
        self.assertEqual(related_lists.moved_rows([1, 2, 3, 4, 5], [1, 2, 3, 4, 5]), set())
        self.assertEqual(len(related_lists.moved_rows([1, 2, 3], [3, 2, 1])), 2)
        self.assertEqual(len(related_lists.moved_rows([1, 2, 3, 4], [2, 1, 4, 3])), 2)

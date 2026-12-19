"""Notifications (notifications/): notify() and its preferences, the unread count's cache, marking read, the bell,
its panel and poll, and the Notifications page."""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.template import Context, Template
from django.test import Client, RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..notifications import Kind, mark_read, notify, recent, unread_count
from ..notifications.models import Notification, NotificationPreference
from ..notifications.services import CACHE_NAME, preferences_of, save_preferences
from ..package import here
from ..ui import shell

LOCMEM = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "notifications"}}


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    fields = {user_model.USERNAME_FIELD: value, "is_active": True, "is_staff": True, **flags}
    if "email" in {f.name for f in user_model._meta.fields}:
        fields.setdefault("email", f"{name}@example.com")
    return user_model.objects.create(**fields)


@override_settings(CACHES=LOCMEM)
class NotifyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = _user("ada")
        self.bob = _user("bob")

    def test_one_person(self):
        made = notify(self.ada, "Payout failed", body="The bank refused it.", kind=Kind.ACTION_REQUIRED,
                      level="critical", link="/portal/payouts/7/")  # fmt: skip
        self.assertEqual(len(made), 1)
        found = Notification.objects.get()
        self.assertEqual((found.recipient, found.kind, found.level), (self.ada, "action_required", "critical"))
        self.assertTrue(found.is_unread)
        self.assertEqual(found.safe_link, "/portal/payouts/7/")

    def test_many_people_in_one_insert_each_once(self):
        with self.assertNumQueries(2):  # who muted the kind, the insert
            made = notify([self.ada, self.bob, self.ada], "Export ready")
        self.assertEqual([n.recipient_id for n in made], [self.ada.pk, self.bob.pk])
        made = notify(get_user_model().objects.filter(pk__in=[self.ada.pk, self.bob.pk]), "Import done")
        self.assertEqual(len(made), 2)
        self.assertEqual(notify([], "Nobody"), [])

    def test_people_who_turned_the_kind_off_get_none(self):
        NotificationPreference.objects.create(user=self.bob, kind=Kind.UPDATE, in_app=False)
        made = notify([self.ada, self.bob], "Export ready")
        self.assertEqual([n.recipient_id for n in made], [self.ada.pk])
        made = notify([self.ada, self.bob], "Verify your bank account", kind=Kind.ACTION_REQUIRED)
        self.assertEqual(len(made), 2)

    def test_wrong_values_are_refused_before_anything_is_written(self):
        for kwargs in ({"link": "https://evil.example.com/"}, {"link": "//evil.example.com/x"},
                       {"link": "javascript:alert(1)"}, {"kind": "gossip"}, {"level": "loud"}):  # fmt: skip
            with self.subTest(kwargs), self.assertRaises(ValidationError):
                notify(self.ada, "Hello", **kwargs)
        with self.assertRaises(ValidationError):
            notify(self.ada, "x" * 141)
        self.assertFalse(Notification.objects.exists())

    def test_a_link_stored_otherwise_is_never_shown(self):
        notify(self.ada, "Fine")
        Notification.objects.update(link="https://evil.example.com/")
        self.assertEqual(Notification.objects.get().safe_link, "")


@override_settings(CACHES=LOCMEM)
class UnreadCountTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = _user("ada")

    def test_the_count_is_kept_and_forgotten_on_every_change(self):
        self.assertEqual(unread_count(self.ada), 0)
        with self.assertNumQueries(0):
            self.assertEqual(unread_count(self.ada), 0)  # kept
        notify(self.ada, "One")
        notify(self.ada, "Two")
        self.assertEqual(unread_count(self.ada), 2)
        mark_read(self.ada, ids=[Notification.objects.order_by("id").first().pk])
        self.assertEqual(unread_count(self.ada), 1)
        mark_read(self.ada)
        self.assertEqual(unread_count(self.ada), 0)

    def test_the_shell_reads_the_same_kept_value(self):
        notify(self.ada, "One")
        unread_count(self.ada)
        kept = cache.get(shell.key(CACHE_NAME, self.ada.pk))
        self.assertEqual(kept[1].unread, 1)


@override_settings(CACHES=LOCMEM)
class MarkReadTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = _user("ada")
        self.bob = _user("bob")

    def test_only_the_persons_own_are_marked(self):
        mine = notify(self.ada, "Mine")[0]
        theirs = notify(self.bob, "Theirs")[0]
        self.assertEqual(mark_read(self.ada, ids=[mine.pk, theirs.pk]), 1)
        theirs.refresh_from_db()
        self.assertTrue(theirs.is_unread)
        self.assertEqual(mark_read(self.ada), 0)  # nothing left

    def test_recent_puts_unread_action_required_first(self):
        notify(self.ada, "Old action", kind=Kind.ACTION_REQUIRED)
        notify(self.ada, "Update")
        done = notify(self.ada, "Done action", kind=Kind.ACTION_REQUIRED)[0]
        mark_read(self.ada, ids=[done.pk])
        self.assertEqual([n.title for n in recent(self.ada)], ["Old action", "Done action", "Update"])
        self.assertEqual([n.title for n in recent(self.ada, kind=Kind.UPDATE)], ["Update"])
        self.assertEqual(len(recent(self.ada, limit=1)), 1)


class PreferenceTests(TestCase):
    def test_defaults_and_saving(self):
        ada = _user("ada")
        self.assertEqual(preferences_of(ada)["update"], {"in_app": True, "email": False})
        save_preferences(ada, {"update": {"in_app": False, "email": True}})
        self.assertEqual(preferences_of(ada)["update"], {"in_app": False, "email": True})
        self.assertEqual(preferences_of(ada)["action_required"], {"in_app": True, "email": False})
        self.assertEqual(notify(ada, "Muted"), [])


@override_settings(CACHES=LOCMEM)
class BellTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = _user("ada")

    def render(self, user, **extra):
        request = RequestFactory().get("/portal/")
        request.user = user
        request.__dict__.update(extra)
        return Template("{% include 'ui/shell/notifications.html' %}").render(Context({"request": request}))

    def test_the_bell_has_a_dot_only_while_something_is_unread(self):
        html = self.render(self.ada)
        self.assertIn('class="el-bell"', html)
        self.assertNotIn("el-bell-dot", html)
        self.assertIn(">Notifications</span>", html)
        notify(self.ada, "One")
        notify(self.ada, "Two")
        html = self.render(self.ada)
        self.assertIn("el-bell-dot", html)
        self.assertIn("Notifications, 2 unread", html)
        self.assertIn(reverse("admin:notifications_poll"), html)

    def test_no_bell_for_nobody_or_a_held_account(self):
        self.assertEqual(self.render(AnonymousUser()).strip(), "")
        self.assertEqual(self.render(self.ada, _ui_held=(self.ada.pk, True)).strip(), "")

    @override_settings(ROOT_URLCONF=here(".tests.urls"))
    def test_no_bell_on_an_admin_site_without_its_urls(self):
        self.assertEqual(self.render(self.ada, current_app="theme_test").strip(), "")


@override_settings(CACHES=LOCMEM)
class ViewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.ada = _user("ada")
        self.bob = _user("bob")
        self.client.force_login(self.ada)

    def test_signed_out_people_are_sent_to_sign_in(self):
        self.client.logout()
        for name in ("admin:notifications", "admin:notifications_panel", "admin:notifications_poll"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_the_page_lists_only_the_persons_own(self):
        notify(self.ada, "Mine <script>alert(1)</script>", kind=Kind.ACTION_REQUIRED)
        notify(self.bob, "Not mine")
        page = self.client.get(reverse("admin:notifications"))
        self.assertContains(page, "Mine &lt;script&gt;alert(1)&lt;/script&gt;")
        self.assertNotContains(page, "<script>alert(1)")
        self.assertNotContains(page, "Not mine")
        self.assertContains(page, "Mark all as read")
        self.assertContains(page, "Viewing <b>1–1</b> of <b>1</b> results", html=False)
        updates = self.client.get(reverse("admin:notifications"), {"kind": "update"})
        self.assertContains(updates, "No updates yet.")
        self.assertEqual([card["current"] for card in updates.context["cards"]], [False, False, True])

    def test_the_page_pages_by_twenty_and_says_when_empty(self):
        self.assertContains(self.client.get(reverse("admin:notifications")), "No notifications yet.")
        notify([self.ada], "First")
        for n in range(21):
            notify(self.ada, f"Update {n}")
        second = self.client.get(reverse("admin:notifications"), {"p": 2})
        self.assertContains(second, "Viewing <b>21–22</b> of <b>22</b> results", html=False)
        self.assertContains(second, "First")

    def test_the_count_cards_reload_only_the_list(self):
        notify(self.ada, "An update")
        response = self.client.get(
            reverse("admin:notifications"),
            {"kind": "update"},
            headers={"HX-Request": "true", "HX-Target": "ui-content"},
        )
        self.assertContains(response, 'id="ui-content"')
        self.assertNotContains(response, "<html")

    def test_the_panel_is_a_fragment_of_the_page(self):
        notify(self.ada, "Payout failed", kind=Kind.ACTION_REQUIRED, link="/portal/payouts/7/")
        panel = self.client.get(reverse("admin:notifications_panel"), headers={"HX-Request": "true"})
        self.assertContains(panel, "Payout failed")
        self.assertContains(panel, 'href="/portal/payouts/7/"')
        self.assertContains(panel, "data-notification-read=")
        self.assertContains(panel, "View all")
        opened_alone = self.client.get(reverse("admin:notifications_panel"))
        self.assertRedirects(opened_alone, reverse("admin:notifications"), fetch_redirect_response=False)

    def test_an_unsafe_link_is_never_drawn(self):
        notify(self.ada, "Tricked")
        Notification.objects.update(link="https://evil.example.com/")
        panel = self.client.get(reverse("admin:notifications_panel"), headers={"HX-Request": "true"})
        self.assertNotContains(panel, "evil.example.com")

    def test_the_poll_answers_304_until_something_changes(self):
        url = reverse("admin:notifications_poll")
        first = self.client.get(url, headers={"HX-Request": "true"})
        self.assertEqual(first.status_code, 200)
        etag = first["ETag"]
        self.assertEqual(etag, '"0-0"')
        self.assertNotContains(first, "el-toast")  # nothing it knew of before: no toasts
        self.assertEqual(self.client.get(url, headers={"If-None-Match": etag}).status_code, 304)
        notify(self.ada, "Payout failed", kind=Kind.ACTION_REQUIRED)
        changed = self.client.get(url, headers={"If-None-Match": etag, "HX-Request": "true"})
        self.assertEqual(changed.status_code, 200)
        self.assertContains(changed, "Payout failed")
        self.assertContains(changed, 'hx-swap-oob="beforeend"')
        self.assertContains(changed, "el-bell-dot")
        self.assertIn("ui-notified", changed["HX-Trigger"])
        self.assertEqual(self.client.get(url, headers={"If-None-Match": changed["ETag"]}).status_code, 304)

    def test_opening_a_row_marks_it_read_and_only_ones_own(self):
        mine = notify(self.ada, "Mine", link="/portal/")[0]
        theirs = notify(self.bob, "Theirs")[0]
        url = reverse("admin:notifications_read", args=[mine.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        response = self.client.post(url, headers={"X-UI-Notification": "read"})
        self.assertEqual(response.status_code, 204)
        mine.refresh_from_db()
        self.assertFalse(mine.is_unread)
        self.assertEqual(self.client.post(reverse("admin:notifications_read", args=[theirs.pk])).status_code, 404)
        theirs.refresh_from_db()
        self.assertTrue(theirs.is_unread)

    def test_a_row_without_a_link_is_marked_read_in_place(self):
        n = notify(self.ada, "No link")[0]
        response = self.client.post(reverse("admin:notifications_read", args=[n.pk]), headers={"HX-Request": "true"})
        self.assertContains(response, "No link")
        self.assertNotContains(response, "data-unread")
        self.assertContains(response, 'id="ui-bell-state"')

    def test_changes_need_the_csrf_token(self):
        n = notify(self.ada, "Guarded")[0]
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.ada)
        self.assertEqual(client.post(reverse("admin:notifications_read", args=[n.pk])).status_code, 403)
        self.assertEqual(client.post(reverse("admin:notifications_read_all")).status_code, 403)

    def test_mark_all_as_read(self):
        notify(self.ada, "One")
        notify(self.bob, "Theirs")
        response = self.client.post(reverse("admin:notifications_read_all"))
        self.assertRedirects(response, reverse("admin:notifications"), fetch_redirect_response=False)
        self.assertEqual(unread_count(self.ada), 0)
        self.assertEqual(unread_count(self.bob), 1)
        notify(self.ada, "Two")
        panel = self.client.post(
            reverse("admin:notifications_read_all"), {"panel": "1"}, headers={"HX-Request": "true"}
        )
        self.assertContains(panel, 'id="ui-notif-title"')
        self.assertContains(panel, 'hx-swap-oob="true"')
        self.assertEqual(unread_count(self.ada), 0)

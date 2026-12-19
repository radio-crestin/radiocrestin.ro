import csv
import io
import socket
import threading
from unittest import skipUnless

from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import Group, Permission
from django.db import DatabaseError, connection, transaction
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse

from ..audit import acting, record
from ..audit.forwarding import forward_pending, frame
from ..audit.models import AppendOnlyError, AuditEvent, AuditOutbox, Category, Result
from ..audit.services import REDACTED, bound_details, client_address
from ..package import here
from .urls import CALLS, audit_site

URLS = here(".tests.urls")
PASSWORD = "audit-test-password-1"


def _user(name, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model(**{user_model.USERNAME_FIELD: value, "is_active": True, **flags})
    user.set_password(PASSWORD)
    user.save()
    return user


def _request(user=None, **meta):
    request = RequestFactory().get("/somewhere/", **meta)
    if user is not None:
        request.user = user
    return request


class RecordTests(TestCase):
    def test_fills_in_user_address_and_object(self):
        user = _user("alice")
        group = Group.objects.create(name="Editors")
        event = record("groups.rename", request=_request(user, REMOTE_ADDR="192.0.2.7"), obj=group)
        self.assertEqual(event.actor, user)
        self.assertEqual(event.actor_label, str(user))
        self.assertEqual(event.source_address, "192.0.2.7")
        self.assertEqual(
            (event.object_type, event.object_id, event.object_label), ("auth.group", str(group.pk), "Editors")
        )
        self.assertEqual((event.category, event.result), (Category.OTHER, Result.SUCCESS))

    def test_acting_names_a_process(self):
        with acting(label="worker"):
            event = record("jobs.cleanup")
        self.assertIsNone(event.actor)
        self.assertEqual(event.actor_label, "worker")

    def test_details_are_redacted_and_bounded(self):
        event = record("x.y", details={"api_key": "s3cr3t", "nested": {"password": "p"}, "note": "n" * 5000})
        self.assertEqual(event.details["api_key"], REDACTED)
        self.assertEqual(event.details["nested"]["password"], REDACTED)
        self.assertLess(len(event.details["note"]), 1100)


class BoundDetailsTests(TestCase):
    def test_lists_and_depth_are_cut(self):
        shrunk = bound_details({"ids": list(range(500)), "deep": {"a": {"b": {"c": {"d": {"e": {"f": {"g": 1}}}}}}}})
        self.assertEqual(len(shrunk["ids"]), 101)
        self.assertEqual(shrunk["ids"][-1], "… 400 more")
        self.assertIn("…", str(shrunk["deep"]))

    def test_too_large_becomes_a_preview(self):
        details = {f"key{i}": "v" * 900 for i in range(50)}
        shrunk = bound_details(details, max_bytes=4096)
        self.assertTrue(shrunk["truncated"])
        self.assertGreater(shrunk["size"], 4096)
        self.assertLessEqual(len(shrunk["preview"].encode()), 1024)

    def test_small_details_unchanged(self):
        self.assertEqual(bound_details({"fields": ["Name"], "count": 2}), {"fields": ["Name"], "count": 2})


class ClientAddressTests(TestCase):
    @override_settings(SUPERAPP_AUDIT_TRUSTED_PROXIES=None)
    def test_forwarded_header_ignored_without_trusted_proxies(self):
        request = _request(REMOTE_ADDR="10.0.0.5", HTTP_X_FORWARDED_FOR="203.0.113.9")
        self.assertEqual(client_address(request), "10.0.0.5")

    @override_settings(SUPERAPP_AUDIT_TRUSTED_PROXIES=["10.0.0.0/24"])
    def test_right_most_untrusted_entry_from_a_trusted_proxy(self):
        request = _request(REMOTE_ADDR="10.0.0.5", HTTP_X_FORWARDED_FOR="1.1.1.1, 203.0.113.9, 10.0.0.4")
        self.assertEqual(client_address(request), "203.0.113.9")

    @override_settings(SUPERAPP_AUDIT_TRUSTED_PROXIES=["10.0.0.0/24"])
    def test_untrusted_peer_cannot_name_an_address(self):
        request = _request(REMOTE_ADDR="198.51.100.1", HTTP_X_FORWARDED_FOR="203.0.113.9")
        self.assertEqual(client_address(request), "198.51.100.1")


class AppendOnlyTests(TestCase):
    def setUp(self):
        self.event = record("x.created")

    def test_model_refuses_change_and_delete(self):
        with self.assertRaises(AppendOnlyError):
            self.event.save()
        with self.assertRaises(AppendOnlyError):
            self.event.delete()

    def test_queryset_refuses_update_and_delete(self):
        with self.assertRaises(AppendOnlyError):
            AuditEvent.objects.filter(pk=self.event.pk).update(action="x.forged")
        with self.assertRaises(AppendOnlyError):
            AuditEvent.objects.filter(pk=self.event.pk).delete()

    @skipUnless(connection.vendor == "postgresql", "the trigger is PostgreSQL only")
    def test_database_refuses_update_and_delete(self):
        table = AuditEvent._meta.db_table
        for sql in (f"UPDATE {table} SET action = 'x.forged' WHERE id = %s", f"DELETE FROM {table} WHERE id = %s"):
            with self.subTest(sql=sql.split()[0]):
                with self.assertRaisesMessage(DatabaseError, "append-only"):
                    with transaction.atomic(), connection.cursor() as cursor:
                        cursor.execute(sql, [self.event.pk])
        self.assertEqual(AuditEvent.objects.get(pk=self.event.pk).action, "x.created")

    def test_deleting_a_user_keeps_their_entries(self):
        user = _user("bob")
        event = record("x.done", actor=user)
        user.delete()
        kept = AuditEvent.objects.get(pk=event.pk)
        self.assertEqual(kept.actor_label, str(user))


@override_settings(ROOT_URLCONF=URLS)
class AutomaticAdminEntriesTests(TestCase):
    def setUp(self):
        CALLS.clear()
        self.admin_user = _user("admin", is_staff=True, is_superuser=True)
        self.client.force_login(self.admin_user)

    def _entries(self, category=Category.CHANGE):
        return list(AuditEvent.objects.filter(category=category).order_by("id"))

    def test_add_change_and_delete(self):
        self.client.post(reverse("audit_test:auth_group_add"), {"name": "Editors"})
        group = Group.objects.get(name="Editors")
        self.client.post(reverse("audit_test:auth_group_change", args=[group.pk]), {"name": "Writers"})
        self.client.post(reverse("audit_test:auth_group_delete", args=[group.pk]), {"post": "yes"})
        entries = self._entries()
        self.assertEqual([e.action for e in entries], ["auth.group.create", "auth.group.change", "auth.group.delete"])
        self.assertEqual(entries[1].details["fields"], ["Name"])
        self.assertEqual(entries[2].object_label, "Writers")
        self.assertTrue(all(e.actor == self.admin_user for e in entries))

    def test_save_without_changes_writes_nothing(self):
        group = Group.objects.create(name="Editors")
        self.client.post(reverse("audit_test:auth_group_change", args=[group.pk]), {"name": "Editors"})
        self.assertEqual(self._entries(), [])

    def test_bulk_action_and_delete_selected(self):
        groups = [Group.objects.create(name=f"G{i}") for i in range(3)]
        changelist = reverse("audit_test:auth_group_changelist")
        self.client.post(changelist, {"action": "rename_all", "_selected_action": [g.pk for g in groups[:2]]})
        (entry,) = self._entries(Category.ACTION)
        self.assertEqual(entry.action, "auth.group.action.rename_all")
        self.assertEqual(entry.details["count"], 2)
        self.assertEqual(sorted(entry.details["selected"]), sorted(str(g.pk) for g in groups[:2]))
        self.client.post(changelist, {"action": "delete_selected", "_selected_action": [groups[2].pk], "post": "yes"})
        self.assertEqual([e.action for e in self._entries()], ["auth.group.delete"])

    def test_unfold_actions_success_denied_and_failed(self):
        group = Group.objects.create(name="Editors")
        self.client.post(reverse("audit_test:auth_group_touch_one", args=[group.pk]))
        self.client.post(reverse("audit_test:auth_group_refuse_one", args=[group.pk]))
        with self.assertRaises(RuntimeError):
            self.client.post(reverse("audit_test:auth_group_break_one", args=[group.pk]))
        self.client.get(reverse("audit_test:auth_group_open_report"))  # only shows a page: not recorded
        entries = self._entries(Category.ACTION)
        self.assertEqual(
            [(e.action.rsplit(".", 1)[-1], e.result) for e in entries],
            [("touch_one", Result.SUCCESS), ("refuse_one", Result.DENIED), ("break_one", Result.FAILED)],
        )
        self.assertEqual(entries[0].object_id, str(group.pk))
        self.assertEqual(entries[0].details["action"], "Touch one")

    def test_own_entry_replaces_the_automatic_one(self):
        from .urls import AuditedGroupAdmin, audit_site

        model_admin = audit_site._registry[Group]

        def save_model(request, obj, form, change):
            obj.save()
            record("groups.custom_save", request=request, obj=obj)

        model_admin.save_model = save_model
        try:
            self.client.post(reverse("audit_test:auth_group_add"), {"name": "Editors"})
        finally:
            del model_admin.save_model
        self.assertIsInstance(model_admin, AuditedGroupAdmin)
        self.assertEqual(list(AuditEvent.objects.exclude(category=Category.SIGN_IN).values_list("action", flat=True)),
                         ["groups.custom_save"])  # fmt: skip

    def test_an_admin_can_turn_it_off(self):
        group = Group.objects.create(name="Editors")
        from .urls import audit_site  # noqa: PLC0415

        model_admin = audit_site._registry[Group]
        model_admin.audit_admin = False
        self.addCleanup(setattr, model_admin, "audit_admin", True)
        self.client.post(reverse("audit_test:auth_group_change", args=[group.pk]), {"name": "Writers"})
        self.client.post(reverse("audit_test:auth_group_touch_one", args=[group.pk]))
        self.assertEqual(AuditEvent.objects.exclude(category=Category.SIGN_IN).count(), 0)
        self.assertEqual(CALLS, [f"touch:{group.pk}"])


@override_settings(ROOT_URLCONF=URLS, SUPERAPP_AUDIT_FORWARDING={"host": "siem.invalid"})
class RefusedAndFailedEntriesOutliveTheRollbackTests(TestCase):
    """A denied or failed entry stays when the request's transaction rolls back: ATOMIC_REQUESTS on or off, and in
    the admin's change form (a submit-line action), which is always atomic."""

    def setUp(self):
        self.group = Group.objects.create(name="Editors")

    def _atomic_requests(self, on: bool):
        settings_dict = connection.settings_dict
        self.addCleanup(settings_dict.__setitem__, "ATOMIC_REQUESTS", settings_dict["ATOMIC_REQUESTS"])
        settings_dict["ATOMIC_REQUESTS"] = on

    def _kept(self):
        events = AuditEvent.objects.exclude(category=Category.SIGN_IN).order_by("id")
        self.assertEqual(AuditOutbox.objects.filter(event__in=events).count(), events.count())
        return [(e.action, e.result) for e in events]

    def _refuse_and_break(self):
        self.client.force_login(_user("admin", is_staff=True, is_superuser=True))
        self.client.post(reverse("audit_test:auth_group_refuse_one", args=[self.group.pk]))
        with self.assertRaises(RuntimeError):
            self.client.post(reverse("audit_test:auth_group_break_one", args=[self.group.pk]))
        model_admin = audit_site._registry[Group]
        model_admin.actions_submit_line = ["break_one"]
        self.addCleanup(delattr, model_admin, "actions_submit_line")
        with self.assertRaises(RuntimeError):
            self.client.post(reverse("audit_test:auth_group_change", args=[self.group.pk]),
                             {"name": "Writers", "auth_group_break_one": "1"})  # fmt: skip
        self.group.refresh_from_db()
        self.assertEqual(self.group.name, "Editors")  # the save rolled back with the action
        self.assertEqual(
            self._kept(),
            [
                ("auth.group.action.refuse_one", Result.DENIED),
                ("auth.group.action.break_one", Result.FAILED),
                ("auth.group.action.break_one", Result.FAILED),
            ],
        )

    def _refuse_an_export(self):
        self.client.force_login(_user("clerk", is_staff=True))
        self.assertEqual(self.client.get(reverse("exchange_test:auth_group_export")).status_code, 403)
        self.assertEqual(self._kept(), [("data.export", Result.DENIED)])

    def test_actions_with_atomic_requests(self):
        self._atomic_requests(True)
        self._refuse_and_break()

    def test_actions_without_atomic_requests(self):
        self._atomic_requests(False)
        self._refuse_and_break()

    def test_an_export_with_atomic_requests(self):
        self._atomic_requests(True)
        self._refuse_an_export()

    def test_an_export_without_atomic_requests(self):
        self._atomic_requests(False)
        self._refuse_an_export()


class SignInTests(TestCase):
    def test_sign_in_out_and_failure(self):
        user = _user("carol", is_staff=True)
        self.client.force_login(user)
        self.client.logout()
        authenticate(None, username="nobody@example.com", password="wrong")
        events = list(AuditEvent.objects.filter(category=Category.SIGN_IN).order_by("id"))
        self.assertEqual([e.action for e in events], ["auth.sign_in", "auth.sign_out", "auth.sign_in_failed"])
        self.assertEqual(events[0].actor, user)
        self.assertEqual(events[2].result, Result.FAILED)
        self.assertEqual(events[2].actor_label, "nobody@example.com")
        self.assertNotIn("wrong", str(events[2].details))


class AuditTrailPageTests(TestCase):
    def setUp(self):
        self.superuser = _user("root", is_staff=True, is_superuser=True)
        record("auth.group.change", category=Category.CHANGE, details={"fields": ["Name"]})
        record("auth.sign_in_failed", category=Category.SIGN_IN, result=Result.FAILED, actor_label="=cmd|'/c calc'!A1")
        self.changelist = reverse("admin:admin_portal_auditevent_changelist")

    def test_list_and_tabs(self):
        self.client.force_login(self.superuser)
        response = self.client.get(self.changelist)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign-ins")
        failures = self.client.get(self.changelist, {"kind": "failures"})
        self.assertEqual([e.result for e in failures.context["cl"].result_list], [Result.FAILED])
        changes = self.client.get(self.changelist, {"kind": "changes"})
        self.assertEqual([e.action for e in changes.context["cl"].result_list], ["auth.group.change"])

    def test_entry_page_is_read_only(self):
        self.client.force_login(self.superuser)
        event = AuditEvent.objects.filter(category=Category.CHANGE).get()
        response = self.client.get(reverse("admin:admin_portal_auditevent_change", args=[event.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="_save"')
        self.assertEqual(self.client.get(reverse("admin:admin_portal_auditevent_add")).status_code, 403)

    def test_staff_without_permission_is_refused(self):
        self.client.force_login(_user("staff", is_staff=True))
        self.assertEqual(self.client.get(self.changelist).status_code, 403)

    def test_csv_export_is_filtered_escaped_and_recorded(self):
        self.client.force_login(self.superuser)
        export = reverse("admin:admin_portal_auditevent_export_csv")
        response = self.client.get(export, {"kind": "failures"})
        self.assertEqual(response.status_code, 200)
        rows = list(csv.reader(io.StringIO(b"".join(response.streaming_content).decode())))
        self.assertEqual(rows[0][:3], ["id", "at", "actor_label"])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], "'=cmd|'/c calc'!A1")  # never run as a formula
        exported = AuditEvent.objects.get(action="audit.export")
        self.assertEqual(exported.details["rows"], 1)
        self.assertEqual(exported.details["filters"], {"kind": ["failures"]})

    def test_export_needs_the_export_permission(self):
        viewer = _user("viewer", is_staff=True)
        viewer.user_permissions.add(Permission.objects.get(codename="view_auditevent"))
        self.client.force_login(viewer)
        self.assertEqual(self.client.get(self.changelist).status_code, 200)
        response = self.client.get(reverse("admin:admin_portal_auditevent_export_csv"))
        self.assertEqual(response.status_code, 403)


class _Receiver:
    """A TCP syslog server on localhost that keeps what it received."""

    def __init__(self):
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen()
        self.port = self.server.getsockname()[1]
        self.received = b""
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        while True:
            try:
                conn, _address = self.server.accept()
            except OSError:
                return
            with conn:
                while chunk := conn.recv(65536):
                    self.received += chunk

    def close(self):
        self.server.close()


class ForwardingTests(TestCase):
    def setUp(self):
        self.receiver = _Receiver()
        self.addCleanup(self.receiver.close)
        self.config = {"host": "127.0.0.1", "port": self.receiver.port, "protocol": "tcp", "tag": "test-audit"}

    def test_no_outbox_without_forwarding(self):
        record("x.one")
        self.assertFalse(AuditOutbox.objects.exists())
        self.assertEqual(forward_pending(), 0)

    def test_sends_in_order_and_empties_the_outbox(self):
        with self.settings(SUPERAPP_AUDIT_FORWARDING=self.config):
            first, second = record("x.one"), record("x.two")
            self.assertEqual(forward_pending(), 2)
        self.assertFalse(AuditOutbox.objects.exists())
        self.receiver.close()
        self.receiver.thread.join(timeout=5)
        text = self.receiver.received.decode()
        self.assertLess(text.index(f'"id": {first.pk}'), text.index(f'"id": {second.pk}'))
        self.assertIn("<14>test-audit: ", text)

    def test_a_late_commit_is_not_skipped(self):
        # finding M11: an event whose transaction committed after a later event was forwarded still goes out.
        with self.settings(SUPERAPP_AUDIT_FORWARDING=self.config):
            early = record("x.early")
            AuditOutbox.objects.filter(event=early).delete()  # as if its transaction had not committed yet
            later = record("x.later")
            self.assertEqual(forward_pending(), 1)
            AuditOutbox.objects.create(event=early)  # it commits now
            self.assertEqual(forward_pending(), 1)
        self.receiver.close()
        self.receiver.thread.join(timeout=5)
        text = self.receiver.received.decode()
        self.assertIn(f'"id": {later.pk}', text)
        self.assertIn(f'"id": {early.pk}', text)

    def test_unreachable_server_keeps_the_events(self):
        unused = socket.socket()
        unused.bind(("127.0.0.1", 0))  # bound, never listening: connections are refused
        self.addCleanup(unused.close)
        port = unused.getsockname()[1]
        with self.settings(SUPERAPP_AUDIT_FORWARDING={**self.config, "port": port, "timeout": 1}):
            record("x.one")
            with self.assertRaises(OSError):
                forward_pending()
        self.assertEqual(AuditOutbox.objects.count(), 1)

    def test_octet_counting(self):
        self.assertEqual(frame("a\nb"), b"7 <14>a\nb")

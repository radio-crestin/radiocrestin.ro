"""Settings groups (settings_groups/): one row per group, the version cache, the Settings index and each group's page,
the change handler, mail through the relay, the General settings' site name and time zone, and personal settings."""

from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core import mail
from django.db import IntegrityError, connection, models, transaction
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext, isolate_apps
from django.urls import reverse
from django.utils import timezone

from ..audit.models import AuditEvent
from ..settings_groups import checks as group_checks
from ..settings_groups import versions
from ..settings_groups.changes import DirectChanges, Outcome
from ..settings_groups.general import SiteName, TimeZoneMiddleware
from ..settings_groups.mail import EmailBackend
from ..settings_groups.models import ROW, GeneralSettings, MailSettings, SettingsGroup, SettingsVersion
from ..settings_groups.registry import may_view_settings, settings_groups, visible_groups
from ..settings_groups.setup import CONSOLE_MAIL, MAIL_BACKEND, extend_settings

LOCMEM = "django.core.mail.backends.locmem.EmailBackend"
PAGE = "admin:settings"


def group_page(key):
    return reverse("admin:settings_group", args=[key])


def _user(name, *permissions, **flags):
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    fields = {user_model.USERNAME_FIELD: value, "is_active": True, **flags}
    if "email" in {f.name for f in user_model._meta.fields}:
        fields.setdefault("email", f"{name}@example.com")
    user = user_model.objects.create(**fields)
    for codename in permissions:
        user.user_permissions.add(
            Permission.objects.get(content_type__app_label="superapp_settings", codename=codename)
        )
    return user


class GroupRowTests(TestCase):
    def test_every_group_has_its_row_and_version_after_migrate(self):
        for group in (GeneralSettings, MailSettings):
            self.assertTrue(group.objects.filter(pk=ROW).exists(), group)
            self.assertTrue(SettingsVersion.objects.filter(label=group._meta.label).exists(), group)
        self.assertEqual(GeneralSettings.load().values(), {"site_name": "", "time_zone": ""})

    def test_the_groups_are_found_in_page_order(self):
        self.assertEqual(settings_groups()[:2], [GeneralSettings, MailSettings])

    def test_save_keeps_one_row_and_bumps_the_version(self):
        before = versions.version_of(GeneralSettings._meta.label)
        group = GeneralSettings(pk=7, site_name="Acme")
        group.save()
        self.assertEqual(group.pk, ROW)
        self.assertEqual(GeneralSettings.objects.count(), 1)
        self.assertEqual(versions.version_of(GeneralSettings._meta.label), before + 1)
        self.assertEqual(GeneralSettings.load().site_name, "Acme")

    def test_a_second_row_is_refused_by_the_database(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            GeneralSettings.objects.bulk_create([GeneralSettings(pk=2)])

    def test_a_group_is_never_deleted(self):
        with self.assertRaises(TypeError):
            GeneralSettings.load().delete()

    def test_load_gives_a_copy(self):
        GeneralSettings.load().site_name = "changed in memory"
        self.assertEqual(GeneralSettings.load().site_name, "")

    def test_without_a_row_load_gives_the_defaults(self):
        MailSettings.objects.all()._raw_delete(connection.alias)
        versions.forget_all()
        found = MailSettings.load()
        self.assertEqual((found.pk, found.port, found.enabled), (ROW, 587, False))
        self.assertFalse(MailSettings.objects.exists())

    def test_only_view_and_change_permissions(self):
        codenames = set(
            Permission.objects.filter(content_type__app_label="superapp_settings").values_list("codename", flat=True)
        )
        self.assertEqual(
            codenames, {"view_generalsettings", "change_generalsettings", "view_mailsettings", "change_mailsettings"}
        )


class VersionCacheTests(TransactionTestCase):
    """Outside a test transaction: what a process keeps and when it reads again."""

    def setUp(self):
        versions.forget_all()

    def test_a_kept_group_costs_one_query(self):
        GeneralSettings.load()
        with CaptureQueriesContext(connection) as queries:
            GeneralSettings.load()
        self.assertEqual(len(queries), 1)  # its version

    def test_in_a_request_the_versions_are_read_once(self):
        GeneralSettings.load()
        MailSettings.load()
        versions.request_began()
        try:
            with CaptureQueriesContext(connection) as queries:
                GeneralSettings.load()
                MailSettings.load()
                GeneralSettings.load()
            self.assertEqual(len(queries), 1)
        finally:
            versions.request_ended()

    def test_a_save_elsewhere_is_read_at_the_next_load(self):
        self.assertEqual(GeneralSettings.load().site_name, "")
        # Another process: the row and the version change, nothing kept here is told.
        GeneralSettings.objects.filter(pk=ROW).update(site_name="Elsewhere")
        SettingsVersion.objects.filter(label=GeneralSettings._meta.label).update(version=models.F("version") + 1)
        self.assertEqual(GeneralSettings.load().site_name, "Elsewhere")

    def test_a_rolled_back_change_is_never_kept(self):
        class Rollback(Exception):
            pass

        with self.assertRaises(Rollback), transaction.atomic():
            GeneralSettings(site_name="Rolled back").save()
            self.assertEqual(GeneralSettings.load().site_name, "Rolled back")
            raise Rollback
        self.assertEqual(GeneralSettings.load().site_name, "")
        # The same version number again, with other values: the rolled-back row must not come back.
        GeneralSettings(site_name="Committed").save()
        self.assertEqual(GeneralSettings.load().site_name, "Committed")


class ChecksTests(SimpleTestCase):
    def test_the_built_in_groups_pass(self):
        self.assertEqual(group_checks.problems([GeneralSettings, MailSettings]), [])

    @isolate_apps("superapp.apps.admin_portal.settings_groups")
    def test_mistakes_are_named(self):
        class LostMeta(SettingsGroup):
            secret_destinations = {"value": ("missing",)}
            value = models.CharField(max_length=5, default="")

            class Meta:
                app_label = "superapp_settings"

        class NoDefault(SettingsGroup):
            settings_key = "general"
            secret_fields = ("token",)
            audit_values = ("value",)
            value = models.CharField(max_length=5)

            class Meta(SettingsGroup.Meta):
                app_label = "superapp_settings"

        class Personal(SettingsGroup):
            settings_key = "personal"
            settings_fieldsets = ((None, {"fields": ("value", "missing")}),)
            value = models.CharField(max_length=5, default="")

            class Meta(SettingsGroup.Meta):
                app_label = "superapp_settings"

        ids = [error.id for error in group_checks.problems([GeneralSettings, LostMeta, NoDefault, Personal])]
        self.assertEqual(
            ids,
            [
                "superapp_settings.E001",
                "superapp_settings.E004",
                "superapp_settings.E002",
                "superapp_settings.E003",
                "superapp_settings.E004",
                "superapp_settings.E005",
                "superapp_settings.E004",
            ],
        )


class NeverApplied(DirectChanges):
    """A change handler that keeps every change for a later approval."""

    def submit(self, change):
        return Outcome(applied=False, message="Sent for approval.")

    def state(self, request, group):
        return "Waiting for approval"


@override_settings(EMAIL_BACKEND=MAIL_BACKEND, SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND=LOCMEM)
class SettingsPageTests(TestCase):
    def setUp(self):
        versions.forget_all()
        self.superuser = _user("root", is_staff=True, is_superuser=True)

    def save(self, key, **values):
        data = {f"{key}-{name}": value for name, value in values.items()}
        return self.client.post(reverse("admin:settings_save", args=[key]), data)

    def test_signed_out_people_are_sent_to_sign_in(self):
        response = self.client.get(reverse(PAGE))
        self.assertEqual(response.status_code, 302)

    def test_staff_without_a_group_see_only_their_own_settings(self):
        user = _user("staff", is_staff=True)
        self.client.force_login(user)
        index = self.client.get(reverse(PAGE))
        self.assertEqual(index.status_code, 200)
        self.assertContains(index, 'data-settings-group="personal-profile"')
        self.assertNotContains(index, 'data-settings-group="general"')
        self.assertEqual(self.client.get(group_page("general")).status_code, 404)
        self.assertFalse(may_view_settings(_request(user)))

    def test_the_index_is_cards_linking_to_each_groups_page(self):
        self.client.force_login(self.superuser)
        index = self.client.get(reverse(PAGE))
        # The component's own sections, in order; a project's apps may add theirs (the example's showcase does).
        titles = [str(section["title"]) for section in index.context["sections"]]
        self.assertEqual(titles[0], "Personal settings")
        self.assertEqual([title for title in titles if title in {"Personal settings", "General", "Integrations"}],
                         ["Personal settings", "General", "Integrations"])
        self.assertContains(index, f'href="{group_page("general")}"')
        self.assertContains(index, f'href="{reverse("admin:settings_appearance")}"')
        self.assertEqual(reverse("admin:settings_save", args=["general"]), group_page("general"))

    def test_a_reader_sees_the_values_read_only(self):
        reader = _user("reader", "view_generalsettings", is_staff=True)
        self.client.force_login(reader)
        index = self.client.get(reverse(PAGE))
        self.assertContains(index, 'data-settings-group="general"')
        self.assertNotContains(index, 'data-settings-group="mail"')
        response = self.client.get(group_page("general"))
        self.assertContains(response, 'data-settings-group="general"')
        self.assertContains(response, "Read only")
        self.assertContains(response, "disabled")
        self.assertNotContains(response, ">Save<", html=False)
        self.assertEqual(self.client.get(group_page("mail")).status_code, 404)
        self.assertEqual(self.save("general", site_name="Mine", time_zone="").status_code, 403)
        self.assertEqual(GeneralSettings.load().site_name, "")
        self.assertEqual(visible_groups(reader), [GeneralSettings])
        self.assertTrue(may_view_settings(_request(reader)))

    def test_older_links_and_search(self):
        self.client.force_login(self.superuser)
        self.assertRedirects(
            self.client.get(reverse(PAGE), {"open": "mail"}), group_page("mail"), fetch_redirect_response=False
        )
        found = self.client.get(reverse(PAGE), {"q": "time zone"})
        self.assertContains(found, 'data-settings-group="general"')
        self.assertNotContains(found, 'data-settings-group="mail"')
        self.assertContains(self.client.get(reverse(PAGE), {"q": "dark"}), 'data-settings-group="personal-appearance"')
        self.assertContains(self.client.get(reverse(PAGE), {"q": "nothing like this"}), "No settings match")

    def test_a_groups_page_has_its_sections_and_a_save_each(self):
        self.client.force_login(self.superuser)
        page = self.client.get(group_page("mail"))
        self.assertEqual([section.heading for section in page.context["sections"]], ["Relay", "Sign-in", "Sender"])
        self.assertContains(page, ">Save<", count=3, html=False)
        self.assertContains(page, 'href="/portal/settings/"')  # the breadcrumb
        self.assertContains(page, "Send a test mail")
        self.assertContains(page, 'type="checkbox" name="mail-enabled"')  # saved with Save: a box, not a switch

    def test_saving_applies_audits_and_names_the_site(self):
        self.client.force_login(self.superuser)
        response = self.save("general", site_name="Acme Portal", time_zone="Europe/Vienna")
        self.assertRedirects(response, group_page("general"), fetch_redirect_response=False)
        self.assertEqual(GeneralSettings.load().site_name, "Acme Portal")
        event = AuditEvent.objects.get(action="settings.changed")
        self.assertEqual(event.object_type, "superapp_settings.generalsettings")
        self.assertEqual(event.details["fields"], ["Site name", "Time zone"])
        self.assertEqual(event.details["values"]["time_zone"], {"from": "", "to": "Europe/Vienna"})
        page = self.client.get(group_page("general"))
        self.assertEqual(page.context["site_header"], "Acme Portal")
        self.assertContains(page, "General saved.")
        self.assertContains(page, "Last saved")

    def test_nothing_changed_writes_nothing(self):
        self.client.force_login(self.superuser)
        self.save("general", site_name="", time_zone="")
        self.assertFalse(AuditEvent.objects.filter(action="settings.changed").exists())

    def test_wrong_values_are_shown_not_saved(self):
        self.client.force_login(self.superuser)
        response = self.save("general", site_name="x", time_zone="Mars/Olympus")
        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "Mars/Olympus", status_code=400)
        self.assertContains(response, "Couldn't save", status_code=400)
        response = self.save("mail", enabled="on", host="", port="587", security="starttls")
        self.assertContains(response, "Name the relay", status_code=400)
        self.assertEqual(GeneralSettings.load().site_name, "")
        self.assertFalse(MailSettings.load().enabled)

    def test_a_secret_is_kept_when_left_empty_and_never_audited(self):
        self.client.force_login(self.superuser)
        common = {"host": "smtp.example.com", "port": "587", "security": "starttls", "username": "relay"}
        self.save("mail", password="s3cret-value", **common)
        self.assertEqual(MailSettings.load().password, "s3cret-value")
        page = self.client.get(group_page("mail"))
        self.assertNotContains(page, "s3cret-value")
        self.assertContains(page, "Set: leave empty to keep it")
        self.save("mail", password="", **{**common, "username": "relay2"})
        self.assertEqual((MailSettings.load().password, MailSettings.load().username), ("s3cret-value", "relay2"))
        self.save("mail", password="", **{**common, "username": "relay2", "clear__password": "on"})
        self.assertEqual(MailSettings.load().password, "")
        for event in AuditEvent.objects.filter(action="settings.changed"):
            self.assertNotIn("s3cret-value", str(event.details))
        self.assertIn("Password", AuditEvent.objects.filter(action="settings.changed").last().details["fields"])

    def test_mail_is_hidden_while_the_project_sends_mail_its_own_way(self):
        self.client.force_login(self.superuser)
        with override_settings(EMAIL_BACKEND=LOCMEM):
            self.assertNotContains(self.client.get(reverse(PAGE)), 'data-settings-group="mail"')
            self.assertEqual(self.save("mail", host="x").status_code, 404)

    def test_the_test_mail_goes_to_the_signed_in_person(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse("admin:settings_mail_test"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, [self.superuser.email])
        self.assertTrue(AuditEvent.objects.filter(action="settings.mail_test", result="success").exists())
        self.assertEqual(self.client.get(reverse("admin:settings_mail_test")).status_code, 405)

    @override_settings(SUPERAPP_SETTINGS_CHANGES=f"{__name__}.NeverApplied")
    def test_a_change_handler_can_hold_changes_back(self):
        self.client.force_login(self.superuser)
        response = self.save("general", site_name="Later", time_zone="")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(GeneralSettings.load().site_name, "")
        self.assertFalse(AuditEvent.objects.filter(action="settings.changed").exists())
        page = self.client.get(group_page("general"))
        self.assertContains(page, "Sent for approval.")
        self.assertContains(page, "Waiting for approval")


@override_settings(EMAIL_BACKEND=MAIL_BACKEND, SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND=LOCMEM)
class MailChangeTests(TestCase):
    """Only a superuser changes Settings > Mail: whoever sets the relay receives every mail of the project."""

    RELAY = {"enabled": "on", "host": "smtp.attacker.example", "port": "25", "security": "none"}

    def setUp(self):
        versions.forget_all()
        MailSettings(host="smtp.example.com").save()
        # The authentication component's Editor role: "*.view_*" and "*.change_*", without auth.*.
        self.editor = _user("editor", "view_mailsettings", "change_mailsettings", is_staff=True)

    def save_as(self, user):
        self.client.force_login(user)
        return self.client.post(group_page("mail"), {f"mail-{name}": value for name, value in self.RELAY.items()})

    def relay(self):
        saved = MailSettings.load()
        return saved.enabled, saved.host

    def test_an_editor_sees_it_locked(self):
        self.client.force_login(self.editor)
        page = self.client.get(group_page("mail"))
        self.assertContains(page, "You can view these settings. Ask an administrator to change them.")
        self.assertContains(page, "Read only")
        self.assertRegex(page.content.decode(), r'<input[^>]*name="mail-host"[^>]*disabled')
        self.assertNotContains(page, "Send a test mail")

    def test_an_editors_save_and_test_mail_are_refused(self):
        self.assertEqual(self.save_as(self.editor).status_code, 403)
        self.assertEqual(self.relay(), (False, "smtp.example.com"))
        self.assertEqual(self.client.post(reverse("admin:settings_mail_test")).status_code, 403)
        self.assertEqual(mail.outbox, [])

    @override_settings(SUPERAPP_SETTINGS_CHANGES=f"{__name__}.NeverApplied")
    def test_an_approval_handler_never_gets_an_editors_change(self):
        self.assertEqual(self.save_as(self.editor).status_code, 403)
        self.assertNotContains(self.client.get(group_page("mail")), "Sent for approval.")

    def test_the_change_permission_alone_shows_it_read_only(self):
        self.client.force_login(_user("changer", "change_mailsettings", is_staff=True))
        self.assertContains(self.client.get(group_page("mail")), "Read only")

    def test_staff_without_its_permissions_dont_find_it(self):
        self.client.force_login(_user("reader", "view_generalsettings", is_staff=True))
        self.assertEqual(self.client.get(group_page("mail")).status_code, 404)
        self.assertEqual(self.save_as(_user("other", "view_generalsettings", is_staff=True)).status_code, 404)
        self.assertEqual(self.relay(), (False, "smtp.example.com"))

    def test_a_superuser_changes_it(self):
        superuser = _user("root", is_staff=True, is_superuser=True)
        self.assertEqual(self.save_as(superuser).status_code, 302)
        self.assertEqual(self.relay(), (True, "smtp.attacker.example"))


def _request(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


class MailBackendTests(TestCase):
    def setUp(self):
        versions.forget_all()

    @override_settings(SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND=LOCMEM)
    def test_while_mail_is_off_the_fallback_sends(self):
        sent = EmailBackend().send_messages([mail.EmailMessage("Hi", "Body", "app@example.com", ["a@example.com"])])
        self.assertEqual(sent, 1)
        self.assertEqual(mail.outbox[0].from_email, "app@example.com")

    @override_settings(SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND=MAIL_BACKEND)
    def test_the_fallback_is_never_this_backend(self):
        self.assertEqual(type(EmailBackend().inner).__module__, "django.core.mail.backends.smtp")

    def test_while_mail_is_on_the_relay_sends_from_its_address(self):
        MailSettings(
            enabled=True, host="relay.example.com", port=465, security="tls", username="u", password="p",
            from_address="noreply@example.com",
        ).save()  # fmt: skip
        backend = EmailBackend()
        relay = backend.inner
        self.assertEqual(
            (relay.host, relay.port, relay.use_ssl, relay.use_tls), ("relay.example.com", 465, True, False)
        )
        self.assertEqual((relay.username, relay.password, relay.timeout), ("u", "p", 10))
        message = mail.EmailMessage("Hi", "Body", "app@example.com", ["a@example.com"])
        with mock.patch.object(type(relay), "send_messages", return_value=1) as send:
            self.assertEqual(backend.send_messages([message]), 1)
        send.assert_called_once()
        self.assertEqual(message.from_email, "noreply@example.com")


class GeneralTests(TestCase):
    def setUp(self):
        versions.forget_all()

    def test_the_site_name_falls_back_to_the_projects(self):
        name = SiteName("Project")
        self.assertEqual((str(name), name(None)), ("Project", "Project"))
        self.assertEqual(name, "Project")
        GeneralSettings(site_name="Deployment").save()
        self.assertEqual((str(name), name(None)), ("Project", "Deployment"))

    def test_pages_show_times_in_the_time_zone_of_general(self):
        seen = []

        def view(request):
            seen.append(timezone.get_current_timezone_name())
            return HttpResponse()

        middleware = TimeZoneMiddleware(view)
        middleware(RequestFactory().get("/"))
        GeneralSettings(time_zone="Asia/Tokyo").save()
        middleware(RequestFactory().get("/"))
        self.assertEqual(seen[1], "Asia/Tokyo")
        self.assertNotEqual(timezone.get_current_timezone_name(), "Asia/Tokyo")


class SetupTests(SimpleTestCase):
    def _main_settings(self, **extra):
        return {
            "BASE_DIR": Path("/app"),
            "INSTALLED_APPS": ["superapp.apps.admin_portal", "superapp.apps.billing"],
            "MIDDLEWARE": [
                "django.contrib.sessions.middleware.SessionMiddleware",
                "django.contrib.auth.middleware.AuthenticationMiddleware",
                "django.contrib.messages.middleware.MessageMiddleware",
            ],
            "UNFOLD": {"SITE_HEADER": "Demo", "SITE_TITLE": "Demo"},
            **extra,
        }

    def test_the_app_middleware_backend_site_name_and_sidebar(self):
        main_settings = self._main_settings()
        extend_settings(main_settings)
        self.assertEqual(main_settings["INSTALLED_APPS"][1], "superapp.apps.admin_portal.settings_groups")
        self.assertEqual(
            main_settings["MIDDLEWARE"][2], "superapp.apps.admin_portal.settings_groups.general.TimeZoneMiddleware"
        )
        self.assertEqual(main_settings["EMAIL_BACKEND"], MAIL_BACKEND)
        self.assertIsInstance(main_settings["UNFOLD"]["SITE_HEADER"], SiteName)
        self.assertEqual(str(main_settings["UNFOLD"]["SITE_TITLE"]), "Demo")
        groups = main_settings["UNFOLD"]["SIDEBAR"]["navigation"]
        self.assertEqual([(group["key"], group["order"]) for group in groups], [("administration", 900)])
        self.assertEqual([item["title"] for item in groups[0]["items"]], ["Settings"])

    def test_a_projects_own_mail_backend_and_no_sidebar_item(self):
        main_settings = self._main_settings(EMAIL_BACKEND=LOCMEM, SUPERAPP_SETTINGS_SIDEBAR_GROUP=None)
        extend_settings(main_settings)
        self.assertEqual(main_settings["EMAIL_BACKEND"], LOCMEM)
        self.assertNotIn("SIDEBAR", main_settings["UNFOLD"])

    def test_without_a_mail_server_the_fallback_prints_mail_to_the_log(self):
        main_settings = self._main_settings()
        extend_settings(main_settings)
        self.assertEqual(main_settings["SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND"], CONSOLE_MAIL)

    def test_the_projects_mail_server_or_fallback_stays(self):
        main_settings = self._main_settings(EMAIL_HOST="smtp.example.com")
        extend_settings(main_settings)
        self.assertNotIn("SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND", main_settings)  # Django's SMTP backend
        main_settings = self._main_settings(SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND=LOCMEM)
        extend_settings(main_settings)
        self.assertEqual(main_settings["SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND"], LOCMEM)
        main_settings = self._main_settings(EMAIL_BACKEND=LOCMEM)
        extend_settings(main_settings)
        self.assertNotIn("SUPERAPP_SETTINGS_MAIL_FALLBACK_BACKEND", main_settings)

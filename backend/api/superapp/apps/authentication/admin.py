import logging

from django.apps import apps
from django.contrib import admin, messages
from django.contrib.admin import SimpleListFilter
from django.conf import settings
from django.contrib.admin.utils import unquote
from django.contrib.auth.admin import GroupAdmin as BaseGroupAdmin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils import formats, timezone
from django.utils.decorators import method_decorator
from django.utils.translation import gettext_lazy as _
from django.utils.module_loading import import_string
from django.utils.translation import ngettext
from django.views.decorators.debug import sensitive_post_parameters
from guardian.conf import settings as guardian_settings
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm, UserChangeForm, UserCreationForm

from superapp.apps.admin_portal.helpers import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site

from . import admin_directory, invites, lockout, privileged, roles, step_up  # noqa: F401 - registers its admin
from .admin_exchange import NoImportExport
from .models import (
    Invite,
    User,
)

logger = logging.getLogger(__name__)


class UserTypeFilter(SimpleListFilter):
    title = _("User type")
    parameter_name = "user_type"

    def lookups(self, request, model_admin):
        return (
            ("authenticated", _("Authenticated users")),
            ("anonymous", _("Anonymous users")),
            ("all", _("All users")),
        )

    def value(self):
        # No choice in the URL (the sidebar's link) means the people who sign in, without a filter shown as applied.
        return super().value() or "authenticated"

    def queryset(self, request, queryset):
        if self.value() == "authenticated":
            return queryset.filter(anonymous_id__isnull=True)
        elif self.value() == "anonymous":
            return queryset.filter(anonymous_id__isnull=False)
        return queryset


class RoleFilter(SimpleListFilter):
    title = _("Role")
    parameter_name = "role"

    def lookups(self, request, model_admin):
        return [*roles.choices(), ("-", _("No role"))]

    def queryset(self, request, queryset):
        if self.value() == "-":
            return queryset.filter(role="")
        if self.value():
            return queryset.filter(role=self.value())
        return queryset


@admin.register(User, site=superapp_admin_site)
class UserAdmin(NoImportExport, BaseUserAdmin, SuperAppModelAdmin):
    form = UserChangeForm
    add_form = UserCreationForm
    change_password_form = AdminPasswordChangeForm
    search_fields = ["email", "first_name", "last_name", "phone_number", "anonymous_id"]
    list_display = [
        "display_header",
        "is_active",
        "display_staff",
        "display_superuser",
        "display_created",
    ]
    list_filter = [UserTypeFilter, "is_active", "is_staff", "is_superuser"]

    def get_queryset(self, request):
        # django-guardian's AnonymousUser row stands for visitors who aren't signed in: not a person to manage.
        queryset = super().get_queryset(request)
        name = guardian_settings.ANONYMOUS_USER_NAME
        return queryset.exclude(**{User.USERNAME_FIELD: name}) if name else queryset

    add_fieldsets = (
        (
            None,
            {
                "fields": (
                    "email",
                    # "Password-based authentication: disabled" creates the user without a password; then send an
                    # invite so the person chooses one.
                    "usable_password",
                    "password1",
                    "password2",
                ),
            },
        ),
    )
    fieldsets = (
        (
            None,
            {
                "fields": (
                    "email",
                    "email_verified",
                    "phone_number",
                    "phone_number_verified",
                    "anonymous_id",
                    "anonymous_id_verified",
                )
            },
        ),
        (
            _("Personal info"),
            {
                "fields": (
                    ("first_name", "last_name"),
                    "user_phone_number",
                    "address",
                    "photo_url",
                )
            },
        ),
        (
            _("Permissions"),
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        # The password (its hash summary and the "Set password" button) sits with the other sign-in facts, not at the
        # top of the page next to the email address.
        (_("Sign-in"), {"fields": ("password", "sign_in_status")}),
        (_("Important dates"), {"fields": ("last_login", "date_joined")}),
    )
    filter_horizontal = (
        "groups",
        "user_permissions",
    )
    readonly_fields = ["last_login", "date_joined", "user_phone_number", "sign_in_status"]
    ordering = ["-created_at"]
    actions = ["send_invite", "unlock_sign_in", "reset_second_factor", "forget_directory_object"]

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if not request.user.is_superuser:
            # Only superusers make superusers, and only they change another admin's email address (privileged.py).
            readonly.append("is_superuser")
            if obj is not None and privileged.refusal(request.user, obj, privileged.EMAIL):
                readonly.append("email")
            if roles.enabled():
                # With roles, rights come from the role: only superusers give extra groups or permissions, and nobody
                # changes their own role or the role of an account above their own (roles.may_change_role).
                readonly += ["groups", "user_permissions"]
                if obj is not None and not roles.may_change_role(request.user, obj):
                    readonly.append("role")
        if roles.enabled() and obj is not None and roles.get(obj.role) is not None:
            readonly.append("is_staff")  # the role decides (its "staff")
        readonly += ["source", "display_directory_object"]
        if obj is not None and obj.is_directory_account and "is_superuser" not in readonly:
            readonly.append("is_superuser")  # superusers are local accounts
        return readonly

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        if obj is None:
            return fieldsets
        changed = []
        for name, options in fieldsets:
            fields = tuple(options.get("fields", ()))
            if roles.enabled() and "is_active" in fields and "role" not in fields:
                fields = ("role", *fields)
            if "sign_in_status" in fields and "source" not in fields:
                # Where the account signs in, and the directory object a directory account belongs to.
                fields = (*fields, "source", "display_directory_object")
            changed.append((name, {**options, "fields": fields}))
        return changed

    def get_list_display(self, request):
        found = list(super().get_list_display(request))
        if roles.enabled() and "display_role" not in found:
            found.insert(1, "display_role")
        return found

    def get_list_filter(self, request):
        found = list(super().get_list_filter(request))
        if roles.enabled() and RoleFilter not in found:
            found.insert(1, RoleFilter)
        return found

    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "role" and roles.enabled():
            from django import forms
            from unfold.widgets import UnfoldAdminSelectWidget

            return forms.ChoiceField(
                label=_("Role"),
                required=False,
                widget=UnfoldAdminSelectWidget,
                choices=[("", _("No role"))] + [(role.key, str(role)) for role in roles.assignable(request.user)],
                help_text=_("What the account may do: its role's group holds the permissions (Users › Roles)."),
            )
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        if db_field.name == "groups" and roles.enabled():
            from django.contrib.auth.models import Group

            # A role's group is given by the role field, never picked here.
            kwargs["queryset"] = Group.objects.exclude(pk__in=roles.group_ids())
        return super().formfield_for_manytomany(db_field, request, **kwargs)

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # The form's groups never hold a role's group: put the account back in its role's.
        roles.apply_to_user(form.instance)

    @method_decorator(sensitive_post_parameters("password1", "password2"))
    def user_change_password(self, request, id, form_url=""):
        target = self.get_object(request, unquote(id))
        if target is not None:
            refused = privileged.refusal(request.user, target, privileged.PASSWORD)
            if refused:
                self.message_user(request, refused, messages.ERROR)
                return HttpResponseRedirect(
                    reverse(f"{self.admin_site.name}:authentication_user_change", args=[target.pk])
                )
            # Asked before the form is shown; a POST without it goes back to the form, never kept for later.
            if confirm := step_up.require(request, next_url=request.path):
                return confirm
        return super().user_change_password(request, id, form_url)

    @admin.action(description=_("Reset second factor"), permissions=["change"])
    def reset_second_factor(self, request, queryset):
        if confirm := step_up.require(request):
            return confirm
        reset = 0
        for user in queryset:
            if user.pk == request.user.pk:
                self.message_user(
                    request,
                    _("Change your own second factor on your account's Two-Factor Authentication page."),
                    messages.ERROR,
                )
                continue
            refused = privileged.refusal(request.user, user, privileged.SECOND_FACTOR)
            if refused:
                self.message_user(request, refused, messages.ERROR)
                continue
            if privileged.reset_second_factor(user):
                logger.warning("Second factor of user=%s reset by user=%s", user.pk, request.user.pk)
                reset += 1
        if reset:
            self.message_user(
                request,
                ngettext(
                    "Second factor reset for %(count)d user; they set up a new one at their next sign-in.",
                    "Second factor reset for %(count)d users; they set up a new one at their next sign-in.",
                    reset,
                )
                % {"count": reset},
            )

    @admin.action(description=_("Send invite (the user chooses a password)"), permissions=["change"])
    def send_invite(self, request, queryset):
        if confirm := step_up.require(request):
            return confirm
        sent, skipped = 0, []
        for user in queryset:
            if not user.is_active or not user.email or user.is_directory_account:
                skipped.append(str(user))
                continue
            refused = privileged.refusal(request.user, user, privileged.INVITE)
            if refused:
                self.message_user(request, refused, messages.ERROR)
                continue
            try:
                invites.issue(user, request=request, created_by=request.user)
            except Exception as exc:  # the mail could not be sent (no mail server configured, refused, ...)
                logger.exception("Invite mail to user=%s failed", user.pk)
                self.message_user(
                    request,
                    _("The invite mail to %(user)s could not be sent (%(error)s).")
                    % {"user": user, "error": type(exc).__name__},
                    messages.ERROR,
                )
                continue
            sent += 1
        if sent:
            self.message_user(
                request, ngettext("%(count)d invite sent.", "%(count)d invites sent.", sent) % {"count": sent}
            )
        if skipped:
            self.message_user(
                request,
                _("No invite for inactive users, users without an email address or directory accounts: %(users)s")
                % {"users": ", ".join(skipped)},
                messages.WARNING,
            )

    def has_forget_directory_object_permission(self, request):
        return request.user.is_superuser

    @admin.action(description=_("Unlink directory object"), permissions=["forget_directory_object"])
    def forget_directory_object(self, request, queryset):
        """The way back when a directory account was deleted and made again for the same person (a rehire, a domain
        migration): the next directory password sign-in pins the account to the object that signs in then. Its
        passkeys are removed and its sessions end (directory/live.py, forget)."""
        if confirm := step_up.require(request):
            return confirm
        from . import audit
        from .directory import live

        done = 0
        for user in queryset.filter(source="directory"):
            pinned = user.directory_object_id
            removed = live.forget(user)
            audit.record(
                "auth.directory_object_forgotten",
                request=request,
                obj=user,
                details={"email": user.email, "pinned": pinned, "passkeys_removed": removed},
            )
            logger.warning("Directory object of user=%s forgotten by user=%s", user.pk, request.user.pk)
            done += 1
        self.message_user(
            request,
            ngettext(
                "%(count)d directory account forgets its directory object: its next sign-in with the directory "
                "password ties it to the object that signs in then.",
                "%(count)d directory accounts forget their directory object: the next sign-in with the directory "
                "password ties each to the object that signs in then.",
                done,
            )
            % {"count": done},
            messages.SUCCESS if done else messages.WARNING,
        )

    @display(description=_("Directory object"))
    def display_directory_object(self, instance: User):
        if not instance.is_directory_account:
            return "-"
        if not instance.directory_object_id:
            return _("not tied yet: the next directory password sign-in ties it")
        from .directory.config import row
        from .directory.state import display_id

        found = row()
        active_directory = found is None or found.kind == found.KIND_ACTIVE_DIRECTORY
        return display_id(instance.directory_object_id, active_directory=active_directory)

    @admin.action(description=_("Unlock sign-in"), permissions=["change"])
    def unlock_sign_in(self, request, queryset):
        if confirm := step_up.require(request):
            return confirm
        unlocked = sum(lockout.unlock(user) for user in queryset)
        self.message_user(
            request,
            ngettext("%(count)d account unlocked.", "%(count)d accounts unlocked.", unlocked) % {"count": unlocked},
        )

    @display(description=_("Sign-in"))
    def sign_in_status(self, instance: User):
        """Second factors and lock state, never a secret."""
        if instance.pk is None:
            return "-"
        parts = []
        until = lockout.locked_until(instance)
        if until is not None:
            parts.append(_("Locked until %(time)s") % {"time": formats.localize(timezone.localtime(until))})
        else:
            parts.append(_("Not locked"))
        pending = invites.pending_invite(instance)
        if pending is not None:
            parts.append(
                _("invite pending until %(time)s") % {"time": formats.localize(timezone.localtime(pending.expires_at))}
            )
        if apps.is_installed("allauth.mfa"):
            from allauth.mfa.models import Authenticator

            types = list(Authenticator.objects.filter(user_id=instance.pk).values_list("type", flat=True))
            passkeys = types.count(Authenticator.Type.WEBAUTHN)
            if Authenticator.Type.TOTP in types:
                parts.append(_("authenticator app"))
            if passkeys:
                parts.append(ngettext("%(count)d passkey", "%(count)d passkeys", passkeys) % {"count": passkeys})
            if Authenticator.Type.RECOVERY_CODES in types:
                parts.append(_("recovery codes"))
            if not passkeys and Authenticator.Type.TOTP not in types:
                parts.append(_("no second factor"))
        return ", ".join(str(part) for part in parts)

    @display(description=_("Phone number"))
    def user_phone_number(self, instance: User):
        return instance.phone_number or instance.checkout_phone_number or _("Not provided")

    @display(description=_("User"), header=True)
    def display_header(self, instance: User):
        return instance.full_name, str(instance)

    def get_ui_detail_sections(self, request, obj):
        """The project's own sections of a user's page, after the theme's: SUPERAPP_USER_SECTIONS, dotted paths of
        callables taking the request and the user and returning a list of admin_portal DetailSections (a partner's
        login names the station owner it is: radiocrestin.ro's partners app)."""
        sections = list(super().get_ui_detail_sections(request, obj))
        for path in getattr(settings, "SUPERAPP_USER_SECTIONS", ()):
            sections += import_string(path)(request, obj) or []
        return sections

    @display(description=_("Role"))
    def display_role(self, instance: User):
        role = roles.get(instance.role)
        if role is not None:
            return str(role)
        return instance.role or "-"

    @display(description=_("Staff"), boolean=True)
    def display_staff(self, instance: User):
        return instance.is_staff

    @display(description=_("Superuser"), boolean=True)
    def display_superuser(self, instance: User):
        return instance.is_superuser

    @display(description=_("Created"))
    def display_created(self, instance: User):
        return instance.created_at


@admin.register(Invite, site=superapp_admin_site)
class InviteAdmin(NoImportExport, SuperAppModelAdmin):
    """Sent invites (read only). Users › "Send invite" creates them; a new invite cancels the older ones."""

    ui_title = _("Invitations")  # as the sidebar calls them

    list_display = ["email", "user", "created_at", "expires_at", "display_state", "created_by"]
    list_filter = ["created_at", "used_at", "cancelled_at"]
    search_fields = ["email", "user__email"]
    fields = ["user", "email", "created_at", "expires_at", "used_at", "cancelled_at", "created_by"]
    readonly_fields = fields
    actions = ["cancel_invites"]

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("user", "created_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    # The state as the theme's badge (a colour per state), not plain text.
    @display(
        description=_("State"), label={"used": "success", "pending": "info", "expired": "warning", "cancelled": ""}
    )
    def display_state(self, instance: Invite):
        if instance.used_at:
            return "used", _("Used")
        if instance.cancelled_at:
            return "cancelled", _("Cancelled")
        return ("pending", _("Pending")) if instance.is_pending else ("expired", _("Expired"))

    @admin.action(description=_("Cancel invites"), permissions=["view"])
    def cancel_invites(self, request, queryset):
        if not request.user.has_perm("authentication.change_user"):
            self.message_user(request, _("Cancelling invites needs the permission to change users."), messages.ERROR)
            return
        cancelled = queryset.pending().update(cancelled_at=timezone.now())
        self.message_user(
            request,
            ngettext("%(count)d invite cancelled.", "%(count)d invites cancelled.", cancelled) % {"count": cancelled},
        )


@admin.register(Group, site=superapp_admin_site)
class GroupAdmin(NoImportExport, BaseGroupAdmin, SuperAppModelAdmin):  # the theme's list and record page
    """Django's groups. A role's group (roles.py) is shown read only: SUPERAPP_ROLES decides its name, permissions
    and members, and the next migrate (or ``manage.py sync_roles``) would undo a change made here."""

    list_display = ["name", "display_role"]

    def _role_key(self, obj):
        link = getattr(obj, "superapp_role", None) if obj is not None else None
        return link.key if link is not None else None

    @display(description=_("Role"))
    def display_role(self, obj):
        key = self._role_key(obj)
        if key is None:
            return "-"
        role = roles.get(key)
        return str(role) if role is not None else key

    def get_queryset(self, request):
        return super().get_queryset(request).select_related("superapp_role")

    def get_readonly_fields(self, request, obj=None):
        readonly = list(super().get_readonly_fields(request, obj))
        if self._role_key(obj) is not None:
            readonly += ["name", "permissions"]
        return readonly

    def get_fieldsets(self, request, obj=None):
        fieldsets = super().get_fieldsets(request, obj)
        key = self._role_key(obj)
        if key is None:
            return fieldsets
        note = _(
            "This group is the role %(role)s: SUPERAPP_ROLES in the project's settings decides its permissions and "
            "members (Users › Roles)."
        ) % {"role": self.display_role(obj)}
        return [(None, {"fields": ("name", "permissions"), "description": note})]

    def has_delete_permission(self, request, obj=None):
        if self._role_key(obj) is not None:
            return False
        return super().has_delete_permission(request, obj)


class SuperusersChange:
    """The sign-in providers (social applications): their client ID and secret decide who signs in through them, so
    only superusers add or change them; other staff may still view them (radiocrestin.ro, for upstream). Email
    addresses and connected accounts follow OwnedSignInAdmin's rule instead."""

    def has_add_permission(self, request, *args, **kwargs):
        return request.user.is_superuser and super().has_add_permission(request, *args, **kwargs)

    def has_change_permission(self, request, obj=None):
        return request.user.is_superuser and super().has_change_permission(request, obj)


class OwnedSignInAdmin(SuperAppModelAdmin):
    """An admin of rows that are part of how their account (``row.user``) signs in: its email addresses, its connected
    social accounts. As in the User admin (privileged.py), only a superuser adds, changes or removes another staff
    account's: the row's owner is checked to open, change or delete it; the owner picked in the form (and the one it
    had) when it is saved, as a form error and again on save; every row of a bulk delete or action. An import can't
    be checked row by row before it writes, so only superusers import here."""

    privileged_action = privileged.EMAIL

    def owner_refusal(self, request, *owners):
        """Why the request's account may not touch rows of these owners, or None."""
        for owner in owners:
            if owner is not None and (why := privileged.refusal(request.user, owner, self.privileged_action)):
                return why
        return None

    def check_rows(self, request, queryset):
        for row in queryset.select_related("user"):
            if why := self.owner_refusal(request, row.user):
                raise PermissionDenied(why)

    def has_change_permission(self, request, obj=None):
        allowed = super().has_change_permission(request, obj)
        return allowed and (obj is None or self.owner_refusal(request, obj.user) is None)

    def has_delete_permission(self, request, obj=None):
        allowed = super().has_delete_permission(request, obj)
        return allowed and (obj is None or self.owner_refusal(request, obj.user) is None)

    def has_import_permission(self, request, *args, **kwargs):
        return request.user.is_superuser and super().has_import_permission(request, *args, **kwargs)

    def get_form(self, request, obj=None, **kwargs):
        form = super().get_form(request, obj, **kwargs)
        owner_refusal = self.owner_refusal

        class OwnerCheckedForm(form):
            def clean(self):
                cleaned = super().clean()
                if (why := owner_refusal(request, cleaned.get("user"))) and "user" in self.fields:
                    self.add_error("user", why)
                elif why:
                    raise ValidationError(why)
                return cleaned

        return OwnerCheckedForm

    def save_model(self, request, obj, form, change):
        before = type(obj)._default_manager.filter(pk=obj.pk).values_list("user", flat=True).first() if obj.pk else None
        had = User._default_manager.filter(pk=before).first() if before is not None else None
        if why := self.owner_refusal(request, obj.user, had):
            raise PermissionDenied(why)
        super().save_model(request, obj, form, change)

    def delete_model(self, request, obj):
        if why := self.owner_refusal(request, obj.user):
            raise PermissionDenied(why)
        super().delete_model(request, obj)

    def delete_queryset(self, request, queryset):
        self.check_rows(request, queryset)
        super().delete_queryset(request, queryset)


if apps.is_installed("allauth.account"):
    from allauth.account.admin import EmailAddressAdmin, EmailConfirmationAdmin
    from allauth.account.models import EmailAddress, EmailConfirmation

    if admin.site.is_registered(EmailAddress):

        class OwnedEmailAddressAdmin(NoImportExport, EmailAddressAdmin, OwnedSignInAdmin):
            """allauth's email address admin with the User admin's rule for another staff account's email."""

            def make_verified(self, request, queryset):
                self.check_rows(request, queryset)
                return super().make_verified(request, queryset)

            make_verified.short_description = EmailAddressAdmin.make_verified.short_description

        superapp_admin_site.register(EmailAddress, OwnedEmailAddressAdmin)

    if admin.site.is_registered(EmailConfirmation):
        superapp_admin_site.register(
            EmailConfirmation,
            (lambda: type(
                "EmailConfirmationAdmin", (NoImportExport, EmailConfirmationAdmin, SuperAppModelAdmin), {}
            ))(),
        )

if apps.is_installed("allauth.usersessions"):
    from allauth.usersessions.admin import UserSessionAdmin
    from allauth.usersessions.models import UserSession

    if admin.site.is_registered(UserSession):
        superapp_admin_site.register(
            UserSession,
            (lambda: type("UserSessionAdmin", (NoImportExport, UserSessionAdmin, SuperAppModelAdmin), {}))(),
        )

if apps.is_installed("allauth.mfa"):
    from allauth.mfa.models import Authenticator

    @admin.register(Authenticator, site=superapp_admin_site)
    class AuthenticatorAdmin(NoImportExport, SuperAppModelAdmin):
        """Second factors of the users: who has which, never their secrets.

        allauth's own admin edits ``data``, which holds the TOTP secret and the recovery-code seed: anyone with
        the view permission could read them and sign in as that user. Here nothing can be added or changed; a
        factor can only be removed.
        """

        list_display = ["user", "type", "created_at", "last_used_at"]
        list_filter = ["type", "created_at", "last_used_at"]
        search_fields = ["user__email"]
        fields = ["user", "type", "created_at", "last_used_at"]
        readonly_fields = fields

        def get_queryset(self, request):
            return super().get_queryset(request).select_related("user")

        def has_add_permission(self, request):
            return False

        def has_change_permission(self, request, obj=None):
            return False

        def has_delete_permission(self, request, obj=None):
            if not super().has_delete_permission(request, obj):
                return False
            if obj is None:
                # The changelist's bulk delete can't check each owner: superusers only.
                return request.user.is_superuser
            return privileged.refusal(request.user, obj.user, privileged.SECOND_FACTOR) is None

        def delete_view(self, request, object_id, extra_context=None):
            if confirm := step_up.require(request, next_url=request.path):
                return confirm
            return super().delete_view(request, object_id, extra_context)

        def delete_queryset(self, request, queryset):
            for authenticator in queryset.select_related("user"):
                if privileged.refusal(request.user, authenticator.user, privileged.SECOND_FACTOR):
                    raise PermissionDenied
            super().delete_queryset(request, queryset)


if apps.is_installed("allauth.socialaccount"):
    from allauth.socialaccount.admin import SocialAccountAdmin, SocialAppAdmin, SocialTokenAdmin
    from allauth.socialaccount.models import SocialAccount, SocialApp, SocialToken

    if admin.site.is_registered(SocialApp):
        superapp_admin_site.register(
            SocialApp,
            # The sign-in providers: set up by superusers (not written at sign-in).
            (lambda: type(
                "SocialAppAdmin", (SuperusersChange, NoImportExport, SocialAppAdmin, SuperAppModelAdmin), {}
            ))(),
        )

    if admin.site.is_registered(SocialToken):

        class GuardedSocialTokenAdmin(NoImportExport, SocialTokenAdmin, SuperAppModelAdmin):
            """A connected account's OAuth tokens open that person's account at the provider (within the app's scopes):
            only superusers see, change or remove them, nobody adds or imports one, and the token and its secret never
            show, not even to them: read only and masked ("••••••••", secret_fields), and no column in the list."""

            list_display = ("app", "account", "expires_at")
            secret_fields = ("token", "token_secret")
            readonly_fields = ("token", "token_secret")

            def has_view_permission(self, request, obj=None):
                return request.user.is_superuser and super().has_view_permission(request, obj)

            def has_change_permission(self, request, obj=None):
                return request.user.is_superuser and super().has_change_permission(request, obj)

            def has_delete_permission(self, request, obj=None):
                return request.user.is_superuser and super().has_delete_permission(request, obj)

            def has_add_permission(self, request):
                return False

            def has_import_permission(self, request, *args, **kwargs):
                return False

        superapp_admin_site.register(SocialToken, GuardedSocialTokenAdmin)

    if admin.site.is_registered(SocialAccount):

        class OwnedSocialAccountAdmin(NoImportExport, SocialAccountAdmin, OwnedSignInAdmin):
            """allauth's connected-account admin: only a superuser connects, changes or removes another staff
            account's (one's own Google account connected to it would sign in as that person)."""

            privileged_action = privileged.SOCIAL_ACCOUNT

        superapp_admin_site.register(SocialAccount, OwnedSocialAccountAdmin)


if apps.is_installed("allauth.socialaccount.providers.openid"):
    from allauth.socialaccount.providers.openid.admin import OpenIDNonceAdmin, OpenIDStoreAdmin
    from allauth.socialaccount.providers.openid.models import OpenIDNonce, OpenIDStore

    if admin.site.is_registered(OpenIDStore):
        superapp_admin_site.register(
            OpenIDStore,
            (lambda: type("OpenIDStoreAdmin", (NoImportExport, OpenIDStoreAdmin, SuperAppModelAdmin), {}))(),
        )

    if admin.site.is_registered(OpenIDNonce):
        superapp_admin_site.register(
            OpenIDNonce,
            (lambda: type("OpenIDNonceAdmin", (NoImportExport, OpenIDNonceAdmin, SuperAppModelAdmin), {}))(),
        )

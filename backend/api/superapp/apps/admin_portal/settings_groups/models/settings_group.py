"""The base of every settings group: one model, exactly one row (pk 1), read with ``load()``."""

from __future__ import annotations

from typing import Any, ClassVar, Self

from django.db import models, transaction
from django.utils.text import capfirst
from django.utils.translation import gettext_lazy as _

ROW = 1  # the one row's primary key


class SettingsGroup(models.Model):
    """One row (pk 1) holding an app's settings.

    Declare it in the app that uses it, with a default for every field (the row is made after ``migrate`` with
    them), and inherit ``SettingsGroup.Meta`` in the model's own ``Meta`` (the one-row constraint lives there);
    ``manage.py check`` names a group that breaks a rule (checks.py). The class attributes below say how the Settings
    page shows it; all of them are optional.
    """

    # The group's name in URLs, audit entries and ?open= (default: the model's name, e.g. "mailsettings").
    settings_key: ClassVar[str] = ""
    # Its title on the Settings page (default: the model's verbose_name, first letter upper case).
    settings_label: ClassVar[Any] = ""
    # One line under the title.
    settings_description: ClassVar[Any] = ""
    # The heading the group is listed under, and the group's place: sections and groups are sorted by their order.
    settings_section: ClassVar[Any] = _("General")
    settings_section_order: ClassVar[int] = 100
    settings_order: ClassVar[int] = 100
    # A Material Symbols name, like the sidebar's icons.
    settings_icon: ClassVar[str] = "tune"
    # The fields shown on the page, in this order (default: every value field).
    settings_fields: ClassVar[tuple[str, ...] | None] = None
    # The group's page in sections, like a ModelAdmin's fieldsets: ((heading, {"fields": (...), "description": ...}),
    # ...). Each section shows its heading and description on the left, its fields on the right (default: one section,
    # the group's label and description, with every field).
    settings_fieldsets: ClassVar[tuple[tuple[Any, dict[str, Any]], ...] | None] = None
    # A ModelForm subclass (or its import path) for the page. It is made per section, with only that fieldset's
    # fields, so a check across sections belongs in the model's clean() (it sees the whole row: the section's new
    # values, the others as saved). Subclass settings_groups.forms.SettingsGroupForm to keep the secrets' handling.
    settings_form: ClassVar[Any] = None
    # Fields whose value is never shown: the page shows only whether one is set, and an empty input keeps it.
    secret_fields: ClassVar[tuple[str, ...]] = ()
    # A secret field and the fields that say where it is sent (e.g. {"password": ("host", "port")}): a save that changes
    # one of them removes the stored secret unless that save sets a new one, so it never goes to a server nobody typed
    # it for.
    secret_destinations: ClassVar[dict[str, tuple[str, ...]]] = {}
    # Fields whose old and new values the audit entry of a change shows (others: only their names). Never secrets.
    audit_values: ClassVar[tuple[str, ...]] = ()
    # Django permissions to see and to change the group (default: the model's view_ and change_ permissions).
    view_permission: ClassVar[str] = ""
    change_permission: ClassVar[str] = ""

    changed_at = models.DateTimeField(_("changed"), auto_now=True)

    class Meta:
        abstract = True
        # A group is never added or deleted: its row is made after migrate and only changed.
        default_permissions = ("view", "change")
        constraints = [
            models.CheckConstraint(condition=models.Q(pk=ROW), name="%(app_label)s_%(class)s_one_row"),
        ]

    def __str__(self) -> str:
        return str(self.label())

    # ---------------------------------------------------------------------------------------------------------------
    # Writing

    def save(self, *args: Any, **kwargs: Any) -> None:
        from ..versions import bump  # noqa: PLC0415

        self.pk = ROW
        with transaction.atomic(using=kwargs.get("using")):
            super().save(*args, **kwargs)
            bump(type(self))

    def delete(self, *args: Any, **kwargs: Any) -> Any:
        msg = f"{self._meta.label} is a settings group: it is changed, never deleted."
        raise TypeError(msg)

    # ---------------------------------------------------------------------------------------------------------------
    # Reading

    @classmethod
    def load(cls) -> Self:
        """A copy of the group as saved, or its defaults (unsaved) while it has no row. Kept per process until the
        group is saved again (``SettingsVersion``); within a web request the versions of all groups cost one query."""
        from ..versions import loaded  # noqa: PLC0415

        return loaded(cls)

    @classmethod
    def value_fields(cls) -> list[str]:
        """The group's values (not its key or when it changed)."""
        return [
            field.name for field in cls._meta.concrete_fields if not field.primary_key and field.name != "changed_at"
        ]

    def values(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in self.value_fields()}

    # ---------------------------------------------------------------------------------------------------------------
    # How the Settings page shows it

    @classmethod
    def key(cls) -> str:
        return cls.settings_key or cls._meta.model_name

    @classmethod
    def page_fields(cls) -> list[str]:
        """The fields the group's page shows, in their order: those of ``settings_fieldsets``, else
        ``settings_fields``, else every value field."""
        if cls.settings_fieldsets:
            return [name for _heading, options in cls.settings_fieldsets for name in options.get("fields", ())]
        return list(cls.settings_fields or cls.value_fields())

    @classmethod
    def fieldsets(cls) -> list[tuple[str, str, list[str]]]:
        """The page's sections: (heading, description, field names); ``settings_fieldsets`` or one for all fields."""
        if not cls.settings_fieldsets:
            return [(cls.label(), str(cls.settings_description), cls.page_fields())]
        return [
            (str(heading or cls.label()), str(options.get("description", "")), list(options.get("fields", ())))
            for heading, options in cls.settings_fieldsets
        ]

    @classmethod
    def label(cls) -> str:
        return str(capfirst(cls.settings_label or cls._meta.verbose_name))

    @classmethod
    def permission(cls, verb: str) -> str:
        """The Django permission to ``view`` or ``change`` the group."""
        declared = cls.view_permission if verb == "view" else cls.change_permission
        return declared or f"{cls._meta.app_label}.{verb}_{cls._meta.model_name}"

    @classmethod
    def may_view(cls, user: Any) -> bool:
        """With the view or the change permission (the change one lets see, as in Django's admin), or whoever
        ``may_change``: a group whose ``may_change`` asks for more than its permission shows its holders read only."""
        holds = user.has_perm(cls.permission("view")) or user.has_perm(cls.permission("change"))
        return bool(holds or cls.may_change(user))

    @classmethod
    def may_change(cls, user: Any) -> bool:
        return bool(user.has_perm(cls.permission("change")))

    @classmethod
    def is_shown(cls) -> bool:
        """Whether the Settings page lists the group (e.g. only while a feature that reads it is in use)."""
        return True

    def state(self) -> str:
        """A short word shown next to the group's title (e.g. "On" / "Off" for an integration), or ""."""
        return ""

    def applied(self, request: Any = None) -> None:
        """Runs after a change was saved: clear what was derived from the old values."""

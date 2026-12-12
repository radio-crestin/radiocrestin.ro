"""The directory connection's settings as one value (``Config``), and what keeps them from working (``problems``).

Directory sign-in works only while the project turns it on (``SUPERAPP_DIRECTORY_SIGN_IN``, settings.py; off by
default): off, ``enabled`` and ``load`` say off whatever the row holds, so nothing asks a directory, every directory
account is refused and signed out (live.py), and the admin of the row is gone (admin_directory.py). The row keeps its
data.

The row is edited in the admin (``DirectoryConnection`` with its ``DirectoryGroup`` rows); the service account's
password may come from the environment instead (``SUPERAPP_DIRECTORY_BIND_PASSWORD``, read in settings.py). Plain
``ldap://`` without StartTLS would send passwords in clear: refused unless ``SUPERAPP_DIRECTORY_ALLOW_PLAIN`` is True
(a test directory on the developer's machine only).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.parse import urlsplit

from django.conf import settings
from django.utils.translation import gettext as _

EMAIL_PLACEHOLDER = "{email}"


@dataclass(frozen=True)
class Config:
    urls: tuple[str, ...]
    start_tls: bool
    ca_certificate: str
    bind_dn: str
    bind_password: str = field(repr=False)
    user_base: str
    user_filter: str
    group_base: str
    kind: str
    nested_groups: bool
    timeout: int
    groups: tuple[tuple[str, str], ...]  # (group DN lower-case, role key or "")
    version: str = ""  # when the row last changed

    @property
    def active_directory(self) -> bool:
        """Every kind but groupOfNames is treated as Active Directory (its account state is checked)."""
        from ..models import DirectoryConnection

        return self.kind != DirectoryConnection.KIND_GROUP_OF_NAMES


def urls_of(text: str) -> tuple[str, ...]:
    return tuple(line.strip() for line in (text or "").replace(",", "\n").splitlines() if line.strip())


def bind_password(row) -> str:
    return getattr(settings, "SUPERAPP_DIRECTORY_BIND_PASSWORD", "") or row.bind_password or ""


def sign_in_on() -> bool:
    """The project turned directory sign-in on (``SUPERAPP_DIRECTORY_SIGN_IN``)."""
    return bool(getattr(settings, "SUPERAPP_DIRECTORY_SIGN_IN", False))


def row():
    """The connection row, or None. One query; never talks to the directory."""
    from ..models import DirectoryConnection

    return DirectoryConnection.objects.filter(pk=1).first() or DirectoryConnection.objects.order_by("pk").first()


def enabled() -> bool:
    """Directory sign-in is on in the project and its connection is enabled."""
    if not sign_in_on():
        return False
    found = row()
    return bool(found and found.enabled)


def config_of(found) -> Config:
    groups = tuple((group.group_dn.strip().lower(), group.role) for group in found.groups.all() if group.group_dn)
    return Config(
        urls=urls_of(found.server_urls),
        start_tls=found.start_tls,
        ca_certificate=found.ca_certificate.strip(),
        bind_dn=found.bind_dn.strip(),
        bind_password=bind_password(found),
        user_base=found.user_base.strip(),
        user_filter=found.user_filter.strip(),
        group_base=found.group_base.strip(),
        kind=found.kind,
        nested_groups=found.nested_groups,
        timeout=max(1, int(found.timeout_seconds or 5)),
        groups=groups,
        version=str(found.changed_at or ""),
    )


def load() -> tuple[Config | None, list[str]]:
    """``(config, [])`` when directory sign-in is on and usable; ``(None, problems)`` when it is on but not usable;
    ``(None, [])`` when it is off."""
    if not sign_in_on():
        return None, []
    found = row()
    if found is None or not found.enabled:
        return None, []
    issues = problems(found, mappings=list(found.groups.all()))
    if issues:
        return None, issues
    return config_of(found), []


def problems(found, mappings=None) -> list[str]:
    """What keeps an enabled connection from working, in words ([] when nothing, or when it is off). ``mappings``:
    its group rows, or None to leave them out (the row's own form, before its inline rows are saved)."""
    if not found.enabled:
        return []
    from .. import roles

    issues = []
    urls = urls_of(found.server_urls)
    if not urls:
        issues.append(_("Give at least one server URL."))
    allow_plain = bool(getattr(settings, "SUPERAPP_DIRECTORY_ALLOW_PLAIN", False))
    for url in urls:
        parts = urlsplit(url)
        if parts.scheme not in ("ldaps", "ldap") or not parts.hostname:
            issues.append(_("%(url)s is not an ldaps:// or ldap:// URL.") % {"url": url})
        elif parts.scheme == "ldap" and not found.start_tls and not allow_plain:
            issues.append(_("%(url)s would send passwords in clear: use ldaps://, or turn on StartTLS.") % {"url": url})
    if found.ca_certificate.strip() and "BEGIN CERTIFICATE" not in found.ca_certificate:
        issues.append(_("The CA certificate is not a PEM certificate (-----BEGIN CERTIFICATE-----)."))
    if not found.bind_dn.strip() or not bind_password(found):
        issues.append(_("Give the service account and its password."))
    if not found.user_base.strip():
        issues.append(_("Give the users base DN."))
    if EMAIL_PLACEHOLDER not in found.user_filter:
        issues.append(_("The user filter needs {email}."))
    needs_group_base = found.kind != found.KIND_ACTIVE_DIRECTORY or found.nested_groups
    if needs_group_base and not found.group_base.strip():
        issues.append(_("Give the groups base DN."))
    if mappings is not None:
        if not mappings:
            issues.append(_("Map at least one directory group: only members of a mapped group sign in."))
        known = {role.key for role in roles.configured()} if roles.enabled() else set()
        for mapping in mappings:
            if mapping.role and mapping.role not in known:
                issues.append(
                    _("%(dn)s names the role %(role)s, which is not declared.")
                    % {
                        "dn": mapping.group_dn,
                        "role": mapping.role,
                    }
                )
    return issues

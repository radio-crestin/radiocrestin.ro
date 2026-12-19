"""The LDAP client of directory sign-in, on ldap3 (pure Python, no system libraries).

Every request gives up after the connection's timeout (to connect, and for each answer). TLS always verifies the
server's certificate and name, against the connection's CA or the system's trusted CAs. ``make_connection`` is the
one place that builds an ldap3 connection: the tests replace it with ldap3's in-memory directory (MOCK_SYNC).

Errors: a wrong password is ``False`` from ``password_ok``; a directory that can't be reached, refuses the service
account or answers a search with an error raises ``DirectoryUnreachable``, so no error turns into "no such user".
"""

from __future__ import annotations

import ssl
from dataclasses import dataclass
from typing import Any

from .config import EMAIL_PLACEHOLDER, Config
from .state import ID_ATTRIBUTES, STATE_ATTRIBUTES

INVALID_CREDENTIALS = 49
SIZE_LIMIT_EXCEEDED = 4
USER_ATTRIBUTES = ("mail", "givenName", "sn", "displayName", "userPrincipalName", "memberOf", *ID_ATTRIBUTES)
IN_CHAIN = "1.2.840.113556.1.4.1941"  # Active Directory's LDAP_MATCHING_RULE_IN_CHAIN: nested membership


class DirectoryUnreachable(Exception):
    """The directory can't be asked: down, too slow, TLS refused, the service account refused, a search error."""


@dataclass(frozen=True)
class Entry:
    dn: str
    attrs: dict[str, list]  # raw values (bytes), names as the directory sent them


def make_server(config: Config) -> Any:
    from ldap3 import FIRST, NONE, Server, ServerPool, Tls

    tls = Tls(validate=ssl.CERT_REQUIRED, ca_certs_data=config.ca_certificate or None)
    servers = [
        Server(
            url,
            use_ssl=url.lower().startswith("ldaps://"),
            tls=tls,
            connect_timeout=config.timeout,
            get_info=NONE,
        )
        for url in config.urls
    ]
    return servers[0] if len(servers) == 1 else ServerPool(servers, FIRST, active=1, exhaust=False)


def make_connection(config: Config, user: str, password: str) -> Any:
    """An ldap3 connection, not opened yet (the tests swap this for the in-memory directory)."""
    from ldap3 import SYNC, Connection

    return Connection(
        make_server(config),
        user=user,
        password=password,
        client_strategy=SYNC,
        receive_timeout=config.timeout,
        read_only=True,
        auto_referrals=False,
        raise_exceptions=False,
    )


def _bind(config: Config, user: str, password: str) -> tuple[Any, bool]:
    """(connection, bound); a wrong password is (connection, False). Raises DirectoryUnreachable."""
    from ldap3.core.exceptions import LDAPException

    if not user or not password:
        # An empty password is an "unauthenticated bind" that many directories accept: never a sign-in.
        return None, False
    try:
        connection = make_connection(config, user, password)
        connection.open()
        if config.start_tls and not connection.start_tls():
            raise DirectoryUnreachable(f"StartTLS refused: {connection.result.get('description', '')}")
        if connection.bind():
            return connection, True
    except LDAPException as exc:
        raise DirectoryUnreachable(f"{type(exc).__name__}: {exc}") from exc
    code = (connection.result or {}).get("result")
    _close(connection)
    if code == INVALID_CREDENTIALS:
        return None, False
    raise DirectoryUnreachable(f"bind refused: {(connection.result or {}).get('description', code)}")


def _close(connection: Any) -> None:
    from ldap3.core.exceptions import LDAPException

    try:
        connection.unbind()
    except LDAPException:
        pass


def service_connection(config: Config) -> Any:
    """Bound as the service account. A refused service account is the directory's problem, not the user's."""
    connection, bound = _bind(config, config.bind_dn, config.bind_password)
    if not bound:
        raise DirectoryUnreachable("the service account's password was refused")
    return connection


def password_ok(config: Config, dn: str, password: str) -> bool:
    connection, bound = _bind(config, dn, password)
    if connection is not None:
        _close(connection)
    return bound


def close(connection: Any) -> None:
    if connection is not None:
        _close(connection)


def _search(connection: Any, base: str, search_filter: str, scope: str, attributes, size_limit: int = 0) -> list:
    from ldap3.core.exceptions import LDAPException

    try:
        connection.search(base, search_filter, search_scope=scope, attributes=list(attributes), size_limit=size_limit)
    except LDAPException as exc:
        raise DirectoryUnreachable(f"{type(exc).__name__}: {exc}") from exc
    code = (connection.result or {}).get("result")
    if code not in (0, SIZE_LIMIT_EXCEEDED):
        raise DirectoryUnreachable(f"search refused: {(connection.result or {}).get('description', code)}")
    return [
        Entry(dn=item["dn"], attrs=dict(item.get("raw_attributes") or {}))
        for item in connection.response or []
        if item.get("type") == "searchResEntry" and item.get("dn")  # referrals left out
    ]


def escape(value: str) -> str:
    from ldap3.utils.conv import escape_filter_chars

    return escape_filter_chars(value)


def find_users(connection: Any, config: Config, email: str) -> list[Entry]:
    """The entries the user filter finds for this email (at most two: more than one is "ambiguous")."""
    from ldap3 import SUBTREE

    search_filter = config.user_filter.replace(EMAIL_PLACEHOLDER, escape(email.strip()))
    return _search(connection, config.user_base, search_filter, SUBTREE, USER_ATTRIBUTES, size_limit=2)


def state_of(connection: Any, dn: str) -> dict[str, list]:
    """The account's state attributes (Active Directory constructs the computed one only when asked by name)."""
    from ldap3 import BASE

    found = _search(connection, dn, "(objectClass=*)", BASE, STATE_ATTRIBUTES)
    return found[0].attrs if found else {}


def groups_of(connection: Any, config: Config, entry: Entry) -> set[str]:
    """The user's groups, DNs lower-case: nested ones too on Active Directory with ``nested_groups``."""
    from ldap3 import SUBTREE

    from .state import lowered, text

    if not config.active_directory:
        found = _search(
            connection, config.group_base, f"(&(objectClass=groupOfNames)(member={escape(entry.dn)}))", SUBTREE, ["cn"]
        )
        return {item.dn.lower() for item in found}
    if config.nested_groups:
        found = _search(
            connection,
            config.group_base,
            f"(&(objectClass=group)(member:{IN_CHAIN}:={escape(entry.dn)}))",
            SUBTREE,
            ["cn"],
        )
        return {item.dn.lower() for item in found}
    return {text(value).lower() for value in lowered(entry.attrs).get("memberof", [])}

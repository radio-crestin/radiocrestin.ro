"""An in-memory directory for the directory sign-in tests: ldap3's MOCK_SYNC strategy behind client.make_connection.

    with FakeDirectory() as directory:        # patches client.make_connection
        directory.add_user("jane@example.org", "jane-secret", groups=[STAFF])

Active Directory's in-chain matching rule (nested groups) is not supported by the mock: connections made with
``nested_groups`` True raise there, so the tests use direct memberOf (and test the nested filter on its own).
"""

from unittest import mock

from ldap3 import MOCK_SYNC, Connection, Server

BASE = "dc=example,dc=org"
USERS = f"ou=users,{BASE}"
GROUPS = f"ou=groups,{BASE}"
SERVICE_DN = f"cn=svc,ou=service,{BASE}"
SERVICE_PASSWORD = "svc-demo-secret"
STAFF = f"cn=staff,{GROUPS}"
ADMINS = f"cn=admins,{GROUPS}"
OTHERS = f"cn=others,{GROUPS}"


def guid(n: int) -> bytes:
    return bytes([n]) * 16


class FakeDirectory:
    def __init__(self):
        self.server = Server("fake-directory")
        self.calls = 0
        self.down = False
        self._seed = Connection(self.server, user=SERVICE_DN, password=SERVICE_PASSWORD, client_strategy=MOCK_SYNC)
        self._seed.strategy.add_entry(SERVICE_DN, {"objectClass": ["person"], "userPassword": SERVICE_PASSWORD})
        for dn in (STAFF, ADMINS, OTHERS):
            self._seed.strategy.add_entry(dn, {"objectClass": ["group", "groupOfNames"], "cn": dn.split(",")[0][3:]})
        self._patch = mock.patch(
            "superapp.apps.authentication.directory.client.make_connection", side_effect=self.connection
        )

    def connection(self, config, user, password):
        from ldap3.core.exceptions import LDAPSocketOpenError

        self.calls += 1
        if self.down:
            raise LDAPSocketOpenError("socket connection error while opening: [Errno 111] Connection refused")
        return Connection(self.server, user=user, password=password, client_strategy=MOCK_SYNC, raise_exceptions=False)

    def add_user(self, email, password, *, groups=(), object_guid=None, uac="512", computed="0", expires="0", cn=None):
        dn = f"cn={cn or email.split('@')[0]},{USERS}"
        attrs = {
            "objectClass": ["top", "person", "user"],
            "mail": email,
            "userPassword": password,
            "givenName": (cn or email.split("@")[0]).title(),
            "sn": "Example",
            "objectGUID": object_guid if object_guid is not None else guid(len(self._seed.strategy.entries) % 250 + 1),
            "memberOf": list(groups),
        }
        for name, value in (
            ("userAccountControl", uac),
            ("msDS-User-Account-Control-Computed", computed),
            ("accountExpires", expires),
        ):
            if value is not None:
                attrs[name] = value
        self._seed.strategy.add_entry(dn, attrs)
        for group in groups:
            entry = self.server.dit[group]
            entry.setdefault("member", []).append(dn.encode())
        return dn

    def change(self, dn, **attrs):
        entry = self.server.dit[dn]
        for name, value in attrs.items():
            entry[name] = [value if isinstance(value, bytes) else str(value).encode()]

    def remove(self, dn):
        self._seed.strategy.remove_entry(dn)

    def __enter__(self):
        self._patch.start()
        return self

    def __exit__(self, *exc):
        self._patch.stop()


def connection_row(*, enabled=True, kind="ad", nested_groups=False, groups=((STAFF, "member"), (ADMINS, "admin"))):
    """The DirectoryConnection the tests use (and its group mappings)."""
    from ..models import DirectoryConnection, DirectoryGroup

    row = DirectoryConnection.objects.create(
        enabled=enabled,
        server_urls="ldaps://dc1.example.org",
        bind_dn=SERVICE_DN,
        bind_password=SERVICE_PASSWORD,
        user_base=USERS,
        group_base=GROUPS,
        kind=kind,
        nested_groups=nested_groups,
    )
    for dn, role in groups:
        DirectoryGroup.objects.create(connection=row, group_dn=dn, role=role)
    return row

"""Directory sign-in: Active Directory or another LDAP directory checks the password of a directory account.

Off unless the project turns it on (``SUPERAPP_DIRECTORY_SIGN_IN``, settings.py), then off until a
``DirectoryConnection`` row is enabled in the admin; nothing talks to a directory before. See the README, "Directory
sign-in". The modules:

- ``state``: plain rules over a user entry (account state, object ID), no Django and no network;
- ``config``: the connection's settings as one value, and what keeps them from working;
- ``client``: the LDAP client (ldap3, pure Python): connect, find a user, their groups, their account state;
- ``standing``: is a directory account still allowed in, asked with the service account (no user password);
- ``backend``: the authentication backend, and the padding of failed sign-ins that didn't ask the directory;
- ``live``: the directory stays the authority after the sign-in (sessions, passkeys and other sign-ins without the
  directory password, confirmations).
"""

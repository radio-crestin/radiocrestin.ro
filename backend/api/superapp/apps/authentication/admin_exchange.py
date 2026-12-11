"""The authentication app's admins take no import and give no export (every admin of this app lists it first).

An import writes rows without the checks of the admin's forms: who may make a superuser, give a role, change a
role's permissions or another admin's email address (privileged.py, roles.py), or link a sign-in to an account. An
export hands out what the pages keep back: password hashes, second-factor secrets, tokens, the directory's bind
password. django-import-export's default resource has every model field, so neither is safe here.
"""


class NoImportExport:
    """Before SuperAppModelAdmin in the bases: no Import or Export button, and their URLs answer 403."""

    def has_import_permission(self, request, *args, **kwargs):
        return False

    def has_export_permission(self, request, *args, **kwargs):
        return False

"""Words the admin shows that other apps leave in English: field labels their models never translate, and Django's
permission names (stored in English in the database). The admin is in Romanian (docs/admin-romanian.md).

Only labels change, at startup (apps.py): a field's `verbose_name`, never its `_verbose_name`, which is what
migrations read, so no app gets a migration. A permission reads "Poate adăuga stație" through its __str__, the text
every permission picker and record page shows; the database keeps Django's English name.
"""
from django.apps import apps
from django.contrib.auth.models import Permission
from django.utils.translation import gettext, gettext_lazy as _, gettext_noop

FIELD_LABELS = {
    ('authentication', 'user', 'photo_url'): _('Photo URL'),
    ('authentication', 'user', 'address'): _('Address'),
    ('authentication', 'invite', 'token_hash'): _('Token hash'),
    ('django_celery_beat', 'periodictask', 'task'): _('Task name'),
    ('mfa', 'authenticator', 'user'): _('User'),
    ('mfa', 'authenticator', 'type'): _('Type'),
    ('mfa', 'authenticator', 'data'): _('Data'),
    ('mfa', 'authenticator', 'created_at'): _('Created at'),
    ('mfa', 'authenticator', 'last_used_at'): _('Last used at'),
    ('socialaccount', 'socialapp', 'settings'): _('Settings'),
    ('socialaccount', 'socialtoken', 'app'): _('App'),
    ('socialaccount', 'socialtoken', 'account'): _('Account'),
    ('socialaccount', 'socialaccount', 'user'): _('User'),
}
MODEL_NAMES = {
    ('mfa', 'authenticator'): (_('second factor'), _('second factors')),
}
DEFAULT_PERMISSIONS = {
    'add': _('Can add %(model)s'),
    'change': _('Can change %(model)s'),
    'delete': _('Can delete %(model)s'),
    'view': _('Can view %(model)s'),
}
# The other apps' own permissions (Meta.permissions), so that `make messages` finds them.
OWN_PERMISSIONS = [
    gettext_noop('Can export the audit trail'),
    gettext_noop('Can view the API documentation'),
    gettext_noop('Can view custom page'),
    gettext_noop('Can view dashboard'),
    gettext_noop('Is a normal user?'),
    gettext_noop('Can view the platform health'),
]


def permission_name(permission: Permission) -> str:
    """Django's name for a model's add/change/delete/view permission, in the active language; any other through
    the catalogue."""
    model = permission.content_type.model_class()
    action, _sep, model_name = permission.codename.partition('_')
    if model is not None and model_name == model._meta.model_name and action in DEFAULT_PERMISSIONS:
        return DEFAULT_PERMISSIONS[action] % {'model': model._meta.verbose_name}
    return gettext(permission.name)


def _permission_str(permission: Permission) -> str:
    return f'{permission.content_type} | {permission_name(permission)}'


def apply():
    for (app_label, model_name, field_name), label in FIELD_LABELS.items():
        model = _model(app_label, model_name)
        if model is not None:
            model._meta.get_field(field_name).verbose_name = label
    for (app_label, model_name), (singular, plural) in MODEL_NAMES.items():
        model = _model(app_label, model_name)
        if model is not None:
            model._meta.verbose_name, model._meta.verbose_name_plural = singular, plural
    Permission.__str__ = _permission_str


def _model(app_label, model_name):
    try:
        return apps.get_model(app_label, model_name)
    except LookupError:  # an app this project doesn't install
        return None

"""Who is a partner, and what of the admin is theirs.

A partner is an account with a `PartnerAccount` (a station owner's or a music producer's login) that is not a
superuser and has no staff role. Partners sign in to the admin (/portal/) like staff: they are `is_staff` (the admin
lets only staff in) and in the "Parteneri" group, whose permissions are only those the partner admins declare
(`PartnerModelAdmin.partner_permissions`). The guard (middleware.PartnerGuardMiddleware) keeps them on their pages.

    is_partner(user)                  the account is a partner's
    lists_centred(request)            <html>'s class putting a partner's lists in its pages' centred box
    account_for(request)              its PartnerAccount, with the agreement and the owner (one query a request)
    owner_for(request)                the StationOwner of a station partner, else None
    producer_for(request)             the Agreement of a music producer, else None
    enroll(user)                      made a partner: staff, in the group (the account's creation calls it)
    sync_group()                      the group's permissions and members as declared (after every migrate)
"""
from __future__ import annotations

import logging

from django.utils.translation import gettext as _

from superapp.apps.admin_portal.ui.layers import LISTS_CENTRED

logger = logging.getLogger(__name__)

PARTNER_GROUP = 'Parteneri'
_MEMO = '_partner_account_memo'


def _account(user):
    """The user's PartnerAccount or None, read once per user object (a request's user lives for the request)."""
    if not getattr(user, 'is_authenticated', False) or not getattr(user, 'pk', None):
        return None
    if _MEMO not in user.__dict__:
        from .models import PartnerAccount

        user.__dict__[_MEMO] = (
            PartnerAccount.objects.select_related('agreement__owner', 'agreement__latest_answer')
            .filter(user_id=user.pk).first()
        )
    return user.__dict__[_MEMO]


def _has_staff_role(user) -> bool:
    from superapp.apps.authentication import roles

    return roles.enabled() and roles.get(getattr(user, 'role', '')) is not None


def is_partner(user) -> bool:
    if user is None or not getattr(user, 'is_active', False) or getattr(user, 'is_superuser', False):
        return False
    return _account(user) is not None and not _has_staff_role(user)


def is_partner_request(request) -> bool:
    """`is_partner` for the request's user: a page's or a sidebar item's permission."""
    return is_partner(getattr(request, 'user', None))


def lists_centred(request) -> str:
    """A partner's lists, a few short rows, sit in the same centred box as its home and its other pages rather than
    the whole window (<html class>, admin_portal's layers.register_html_class)."""
    return LISTS_CENTRED if is_partner_request(request) else ''


def role_label(request):
    """The account's role under its name and the site's (SUPERAPP_ROLE_LABEL): "Partner" for a station owner,
    "Producer" for a music producer, where is_staff alone would say "Staff" and "Admin"; None for the team (the
    theme's own words)."""
    if not is_partner_request(request):
        return None
    return _('Partner') if is_station_owner(request) else _('Producer')


def account_for(request):
    user = getattr(request, 'user', None)
    return _account(user) if is_partner(user) else None


def owner_for(request):
    from superapp.apps.radio_crestin.models import AgreementKind

    account = account_for(request)
    if account is None or account.agreement.kind != AgreementKind.STATION:
        return None
    return account.agreement.owner


def producer_for(request):
    from superapp.apps.radio_crestin.models import AgreementKind

    account = account_for(request)
    if account is None or account.agreement.kind != AgreementKind.PRODUCER:
        return None
    return account.agreement


def is_station_owner(request) -> bool:
    return owner_for(request) is not None


def is_producer(request) -> bool:
    return producer_for(request) is not None


def partner_group():
    from django.contrib.auth.models import Group

    return Group.objects.get_or_create(name=PARTNER_GROUP)[0]


def enroll(user) -> None:
    """The account becomes a partner's: it reaches the admin (staff) and holds the partner pages' permissions."""
    if not user.is_staff:
        type(user).objects.filter(pk=user.pk).update(is_staff=True)
        user.is_staff = True
    user.groups.add(partner_group())


def declared_permissions() -> set[tuple[str, str]]:
    """(app label, codename) of every permission the partner admins declare (`partner_permissions`)."""
    from superapp.apps.admin_portal.sites import superapp_admin_site

    from .partner_admin import PartnerModelAdmin

    wanted = set()
    for model, model_admin in superapp_admin_site._registry.items():
        if isinstance(model_admin, PartnerModelAdmin):
            for action in model_admin.partner_permissions:
                wanted.add((model._meta.app_label, f'{action}_{model._meta.model_name}'))
    return wanted


def sync_group() -> None:
    """The "Parteneri" group holds exactly the declared permissions, and every partner account is in it and staff
    (accounts made before partners worked in the admin included)."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Permission
    from django.db import transaction
    from django.db.models import Q

    wanted = declared_permissions()
    found = Q(pk__in=[])
    for app_label, codename in wanted:
        found |= Q(content_type__app_label=app_label, codename=codename)
    permissions = list(Permission.objects.filter(found))
    missing = wanted - {(p.content_type.app_label, p.codename) for p in permissions}
    if missing:
        logger.warning('Partner permissions not found: %s', sorted(missing))
    partners = get_user_model().objects.filter(partner_account__isnull=False, is_superuser=False)
    with transaction.atomic():
        group = partner_group()
        group.permissions.set(permissions)
        partners.filter(is_staff=False).update(is_staff=True)
        group.user_set.set(partners)


_synced_for: list[int] = []


def sync_after_migrate(sender, apps=None, using='default', plan=None, **kwargs):
    """post_migrate comes once per app: the first call makes every app's permissions, then syncs once a migrate."""
    run = id(plan)
    if run in _synced_for or apps is None:
        return
    try:
        apps.get_model('partners', 'PartnerAccount')
    except LookupError:
        return  # migrated back to before the partners app
    _synced_for.append(run)
    from django.apps import apps as global_apps
    from django.contrib.auth.management import create_permissions
    from django.contrib.contenttypes.management import create_contenttypes

    for config in global_apps.get_app_configs():
        create_contenttypes(config, verbosity=0, using=using)
        create_permissions(config, verbosity=0, using=using)
    sync_group()

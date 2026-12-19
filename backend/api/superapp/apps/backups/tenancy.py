"""
Optional integration with the multi_tenant app.

Backups and restores get a tenant field and run per tenant only when the project really uses multi-tenancy: the
multi_tenant app is in INSTALLED_APPS, TENANT_MODEL is set and django-multitenant is installed. Otherwise this module
imports nothing from either of them, the models have no tenant field and the tenant helpers do nothing.
"""

import importlib.util

from django.conf import settings
from django.db import models

MULTI_TENANT_APP = "superapp.apps.multi_tenant"


def is_multi_tenant_configured():
    """True when the project uses the multi_tenant app with a TENANT_MODEL and django-multitenant is installed."""
    installed = any(
        app == MULTI_TENANT_APP or app.startswith(f"{MULTI_TENANT_APP}.") for app in settings.INSTALLED_APPS
    )
    return (
        installed
        and bool(getattr(settings, "TENANT_MODEL", None))
        and importlib.util.find_spec("django_multitenant") is not None
    )


# Decided once at import time: the models need it to know whether they have a tenant field.
# Keep MULTI_TENANT_ENABLED, TENANT_MODEL and TenantForeignKey: the 0001_initial.py that v0.1.2 shipped (now a
# project's own migration) imports them.
MULTI_TENANT_ENABLED = is_multi_tenant_configured()

if MULTI_TENANT_ENABLED:
    from django_multitenant.fields import TenantForeignKey
    from django_multitenant.utils import set_current_tenant, unset_current_tenant

    from superapp.apps.multi_tenant.models import AppAwareTenantModel

    TENANT_MODEL = settings.TENANT_MODEL
    TenantAwareBaseModel = AppAwareTenantModel
else:
    TenantForeignKey = None
    TENANT_MODEL = None
    TenantAwareBaseModel = models.Model

    def set_current_tenant(tenant):
        pass

    def unset_current_tenant():
        pass


def get_tenant_model():
    """The project's tenant model class, or None without multi-tenancy."""
    if not MULTI_TENANT_ENABLED:
        return None
    from django.apps import apps

    return apps.get_model(TENANT_MODEL)


def add_tenant_field(model, related_name):
    """Add the nullable `tenant` foreign key to a backups model when multi-tenancy is enabled."""
    if not MULTI_TENANT_ENABLED:
        return
    model.add_to_class(
        "tenant",
        TenantForeignKey(TENANT_MODEL, on_delete=models.SET_NULL, related_name=related_name, blank=True, null=True),
    )

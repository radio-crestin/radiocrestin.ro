"""Models with a FileField, their admins, FileModelsTestCase and `staff`, for test_import_files, test_duplicate_files,
test_exchange_access and test_confirmation_received: the component has no such model of its own. They have no
migration: FileModelsTestCase creates their tables, and connects django-cleanup to them as its ready() does for a
project's models."""

import tempfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django import forms
from django.db import connection, models
from django.test import TestCase, override_settings
from django_cleanup import cache, handlers
from import_export import resources

from ..admin import SuperAppModelAdmin, SuperAppTabularInline


class Receipt(models.Model):
    """A record whose stored file the importer must not reach."""

    title = models.CharField(max_length=50)
    scan = models.FileField(upload_to="receipts/")


class Expense(models.Model):
    """What the importer imports, and what Duplicate copies: a row with a file of its own, line items, and state the
    admin keeps from its forms."""

    subject = models.CharField(max_length=50)
    attachment = models.FileField(upload_to="expenses/", blank=True)
    status = models.CharField(max_length=10, default="draft")
    approved = models.BooleanField(default=False)


class ExpenseLine(models.Model):
    """A line item with its own file."""

    expense = models.ForeignKey(Expense, on_delete=models.CASCADE, related_name="lines")
    title = models.CharField(max_length=50)
    quantity = models.DecimalField(max_digits=8, decimal_places=2, default=1)
    price = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    attachment = models.FileField(upload_to="lines/", blank=True)


FILE_MODELS = (Receipt, Expense, ExpenseLine)


class ExpenseResource(resources.ModelResource):
    """A project's own resource that names the file column."""

    class Meta:
        model = Expense
        fields = ("id", "subject", "attachment")


class ExpenseAdmin(SuperAppModelAdmin):
    """django-import-export's resource of every field, held to the person's access (test_exchange_access): the status
    is read-only, the approval left out of the form."""

    readonly_fields = ("status",)
    exclude = ("approved",)


class LockedSubjectExpenseAdmin(SuperAppModelAdmin):
    """An admin whose form locks the subject (a disabled field): shown, never set (test_exchange_access)."""

    def get_form(self, request, obj=None, change=False, **kwargs):
        form = super().get_form(request, obj, change=change, **kwargs)
        form.base_fields["subject"].disabled = True
        return form


class LockedWhenApprovedForm(forms.ModelForm):
    """Once an expense is approved its form locks the subject: a field disabled for a given record."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.approved and "subject" in self.fields:
            self.fields["subject"].disabled = True


class ApprovalLockedExpenseAdmin(SuperAppModelAdmin):
    form = LockedWhenApprovedForm
    fields = ("subject", "status")


class DeletingExpenseResource(resources.ModelResource):
    """A row whose "delete" column says 1 deletes its expense."""

    class Meta:
        model = Expense
        fields = ("id", "subject")

    def for_delete(self, row, instance):
        return row.get("delete") == "1"


class DeletingExpenseAdmin(SuperAppModelAdmin):
    resource_classes = [DeletingExpenseResource]


class ExpenseWithResourceAdmin(SuperAppModelAdmin):
    resource_classes = [ExpenseResource]


class ConfirmedExpenseAdmin(SuperAppModelAdmin):
    """Sets django-admin-confirm's options, as a project could: they no longer change what a Save does
    (test_confirmation_received)."""

    fields = ("subject", "attachment")
    confirm_add = True
    confirm_change = True


class ExpenseLineInline(SuperAppTabularInline):
    model = ExpenseLine
    ui_line_fields = ("title", "quantity", "price")


class PricedLineInline(ExpenseLineInline):
    """Line items whose price the person can't set."""

    readonly_fields = ("price",)


class DuplicatedExpenseAdmin(SuperAppModelAdmin):
    """Duplicate, on records whose status is read-only and approval left out of the form."""

    ui_duplicate = True
    readonly_fields = ("status",)
    exclude = ("approved",)
    inlines = [PricedLineInline]


def staff(name, *codenames):
    """A staff user with these permissions on the models above ("add_expense", "view_expenseline", ...)."""
    user_model = get_user_model()
    value = f"{name}@example.com" if "email" in user_model.USERNAME_FIELD else name
    user = user_model.objects.create(**{user_model.USERNAME_FIELD: value, "is_staff": True})
    for codename in codenames:
        content_type = ContentType.objects.get(app_label="admin_portal", model=codename.split("_", 1)[1])
        permission, _ = Permission.objects.get_or_create(
            content_type=content_type, codename=codename, defaults={"name": codename}
        )
        user.user_permissions.add(permission)
    return user


class FileModelsTestCase(TestCase):
    """These models' tables and content types (made before the class's transaction, as migrate would: the admin log
    caches a content type's ID), django-cleanup on them, and their files in a temporary MEDIA_ROOT."""

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            for model in FILE_MODELS:
                editor.create_model(model)
        ContentType.objects.get_for_models(*FILE_MODELS)
        for model in FILE_MODELS:
            for field in model._meta.concrete_fields:
                if isinstance(field, models.FileField):
                    cache.add_field_for_model(cache.get_model_name(model), field.name, field)
        handlers.connect()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        names = [model._meta.model_name for model in FILE_MODELS]
        ContentType.objects.filter(app_label="admin_portal", model__in=names).delete()
        ContentType.objects.clear_cache()
        with connection.schema_editor() as editor:
            for model in reversed(FILE_MODELS):
                editor.delete_model(model)

    def setUp(self):
        self.enterContext(override_settings(MEDIA_ROOT=self.enterContext(tempfile.TemporaryDirectory())))

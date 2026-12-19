"""Records and what keeps them, for test_deletion: an owner whose pets cascade (and a vet's visit PROTECTs a pet), a
licence that PROTECTs it, a booking that RESTRICTs it (deleted with its pet), a badge set to NULL, a log it does
nothing about, notes through a GenericRelation (an attachment PROTECTs a note), mentees of its own model (a tree), a
multi-table child (a breeder, whose kennel PROTECTs it), tags and clubs (many-to-many, one through a model of its
own whose club PROTECTs), and holds of a project's own on_delete. No migration: DeletionTestCase creates the tables
before the class's transaction, as migrate would."""

from django.contrib.contenttypes.fields import GenericForeignKey, GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.db.models.deletion import ProtectedError
from django.test import TestCase


def keep_while_active(collector, field, sub_objs, using):
    """A project's own on_delete: an active hold keeps the owner, an ended one goes with it."""
    active = [hold for hold in sub_objs if hold.active]
    if active:
        raise ProtectedError("An active hold keeps it.", set(active))
    collector.collect(sub_objs, source=field.remote_field.model, source_attr=field.name, nullable=field.null)


class DelTag(models.Model):
    name = models.CharField(max_length=20)


class DelClub(models.Model):
    name = models.CharField(max_length=20)


class DelNote(models.Model):
    # DO_NOTHING, no constraint: another test class deleting content types never looks for this table, which exists
    # only while DeletionTestCase runs.
    content_type = models.ForeignKey(ContentType, on_delete=models.DO_NOTHING, db_constraint=False)
    object_id = models.PositiveIntegerField()
    record = GenericForeignKey("content_type", "object_id")


class DelOwner(models.Model):
    name = models.CharField(max_length=20)
    mentor = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="mentees")
    tags = models.ManyToManyField(DelTag, blank=True)
    clubs = models.ManyToManyField(DelClub, blank=True, through="DelMembership")
    notes = GenericRelation(DelNote, related_query_name="owner")


class DelBreeder(DelOwner):
    kennel_name = models.CharField(max_length=20, blank=True)


class DelPet(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=models.CASCADE, related_name="pets")


class DelVisit(models.Model):
    pet = models.ForeignKey(DelPet, on_delete=models.PROTECT)


class DelLicence(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=models.PROTECT)


class DelBooking(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=models.RESTRICT)
    pet = models.ForeignKey(DelPet, on_delete=models.CASCADE)


class DelBadge(models.Model):
    owner = models.ForeignKey(DelOwner, null=True, on_delete=models.SET_NULL)


class DelLog(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=models.DO_NOTHING, db_constraint=False)


class DelAttachment(models.Model):
    note = models.ForeignKey(DelNote, on_delete=models.PROTECT)


class DelKennel(models.Model):
    breeder = models.ForeignKey(DelBreeder, on_delete=models.PROTECT)


class DelMembership(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=models.CASCADE)
    club = models.ForeignKey(DelClub, on_delete=models.PROTECT)


class DelHold(models.Model):
    owner = models.ForeignKey(DelOwner, on_delete=keep_while_active)
    active = models.BooleanField(default=True)


MODELS = (DelTag, DelClub, DelNote, DelOwner, DelBreeder, DelPet, DelVisit, DelLicence, DelBooking, DelBadge, DelLog,
          DelAttachment, DelKennel, DelMembership, DelHold)  # fmt: skip


class DeletionTestCase(TestCase):
    """These models' tables, made before the class's transaction (as migrate would), dropped after it."""

    @classmethod
    def setUpClass(cls):
        with connection.schema_editor() as editor:
            for model in MODELS:
                editor.create_model(model)
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        ContentType.objects.filter(app_label="admin_portal", model__startswith="del").delete()
        ContentType.objects.clear_cache()
        with connection.schema_editor() as editor:
            for model in reversed(MODELS):
                editor.delete_model(model)

"""What keeps a record from being deleted, and what it takes with it (ui/deletion.py), asked without reading the
related rows: each answer checked against Django's collector on the same rows."""

from django.contrib.admin.utils import NestedObjects
from django.db import DEFAULT_DB_ALIAS, connection, transaction
from django.test.utils import CaptureQueriesContext

from ..ui import containers, deletion
from .delete_models import (
    DelAttachment,
    DelBadge,
    DelBooking,
    DelBreeder,
    DelClub,
    DelHold,
    DelKennel,
    DelLicence,
    DelLog,
    DelMembership,
    DelNote,
    DelOwner,
    DelPet,
    DelTag,
    DelVisit,
    DeletionTestCase,
)


def _owner(name="Ana", **fields):
    return DelOwner.objects.create(name=name, **fields)


def _pet(owner):
    return DelPet.objects.create(owner=owner)


def _visited(owner):
    DelVisit.objects.create(pet=_pet(owner))
    return owner


def _booked_by_own_pet(owner):
    DelBooking.objects.create(owner=owner, pet=_pet(owner))  # RESTRICT, but the pet's cascade deletes it too
    return owner


def _booked_by_other_pet(owner):
    DelBooking.objects.create(owner=owner, pet=_pet(_owner("Bo")))
    return owner


def _noted(owner, attached=False):
    note = owner.notes.create()
    if attached:
        DelAttachment.objects.create(note=note)
    return owner


def _mentoring(owner, licensed=False):
    mentee = _owner("Cy", mentor=owner)
    if licensed:
        DelLicence.objects.create(owner=mentee)
    return owner


def _breeder(kennel=False, licence=False):
    breeder = DelBreeder.objects.create(name="Dee")
    if kennel:
        DelKennel.objects.create(breeder=breeder)
    if licence:
        DelLicence.objects.create(owner=breeder)
    return breeder


def _member(owner):
    DelMembership.objects.create(owner=owner, club=DelClub.objects.create(name="Kennel club"))
    return owner


def _held(owner, active):
    DelHold.objects.create(owner=owner, active=active)
    return owner


# (what, the record, kept, in use: what the collector collects besides the record, the rows that keep it aside)
CASES = (
    ("nothing else", lambda: _owner(), False, False),
    ("a pet goes with it", lambda: _pet(_owner()).owner, False, True),
    ("a vet's visit PROTECTs its pet", lambda: _visited(_owner()), True, True),
    ("a licence PROTECTs it", lambda: DelLicence.objects.create(owner=_owner()).owner, True, False),
    ("a RESTRICT row deleted by another path", lambda: _booked_by_own_pet(_owner()), False, True),
    ("a RESTRICT row that stays", lambda: _booked_by_other_pet(_owner()), True, False),
    ("a badge is set to NULL", lambda: DelBadge.objects.create(owner=_owner()).owner, False, False),
    ("a log it does nothing about", lambda: DelLog.objects.create(owner=_owner()).owner, False, False),
    ("a note goes with it", lambda: _noted(_owner()), False, True),
    ("an attachment PROTECTs its note", lambda: _noted(_owner(), attached=True), True, True),
    ("a mentee goes with it", lambda: _mentoring(_owner()), False, True),
    ("a mentee's licence PROTECTs it", lambda: _mentoring(_owner(), licensed=True), True, True),
    ("a breeder alone (its own owner row)", lambda: _breeder(), False, False),
    ("a kennel PROTECTs a breeder", lambda: _breeder(kennel=True), True, False),
    ("a licence PROTECTs a breeder's owner row", lambda: _breeder(licence=True), True, False),
    ("a kennel PROTECTs the breeder an owner row is", lambda: DelOwner.objects.get(pk=_breeder(kennel=True).pk),
     True, True),
    ("a tag's link goes with it", lambda: _tagged(_owner()), False, True),
    ("a club membership goes with it", lambda: _member(_owner()), False, True),
    ("a membership PROTECTs its club", lambda: _member(_owner()).delmembership_set.get().club, True, False),
    ("an active hold keeps it", lambda: _held(_owner(), active=True), True, False),
    ("an ended hold goes with it", lambda: _held(_owner(), active=False), False, True),
)


def _tagged(owner):
    owner.tags.add(DelTag.objects.create(name="calm"))
    return owner


def _collectors_answer(obj):
    """Django's collector on the same rows: protected, and what it collects but the record and its own parent rows."""
    collector = NestedObjects(using=DEFAULT_DB_ALIAS, origin=obj)
    collector.collect([obj])
    own = {model._meta.concrete_model for model in (obj._meta.model, *obj._meta.all_parents)}
    others = [o for objs in collector.model_objs.values() for o in objs
              if o.pk != obj.pk or type(o)._meta.concrete_model not in own]  # fmt: skip
    return bool(collector.protected), bool(others)


class DeletionTests(DeletionTestCase):
    def test_each_answer_is_the_collectors(self):
        for what, make, kept, used in CASES:
            with self.subTest(what), transaction.atomic():
                obj = make()
                self.assertEqual(_collectors_answer(obj), (kept, used))  # the case is what it says
                self.assertEqual(deletion.kept(obj, DEFAULT_DB_ALIAS), kept)
                self.assertEqual(deletion.in_use(obj, DEFAULT_DB_ALIAS), used)
                transaction.set_rollback(True)

    def test_no_related_row_is_read(self):
        # A pet's relations say it all (no tree, no generic relation): one EXISTS per relation that could keep it,
        # never the rows (its 30 visits), and none at all past the first that does.
        pet = _pet(_owner())
        for _ in range(30):
            DelVisit.objects.create(pet=pet)
        self.assertTrue(deletion.paths(DelPet)[1])
        with CaptureQueriesContext(connection) as queries:
            self.assertTrue(deletion.kept(pet, DEFAULT_DB_ALIAS))
        self.assertEqual(len(queries.captured_queries), 1)
        self.assertIn("LIMIT 1", queries.captured_queries[0]["sql"])
        unvisited = _pet(_owner("Eve"))
        with CaptureQueriesContext(connection) as queries:
            self.assertFalse(deletion.kept(unvisited, DEFAULT_DB_ALIAS))
        self.assertEqual(len(queries.captured_queries), len(deletion.paths(DelPet)[0]))

    def test_the_relations_that_can_keep_an_owner(self):
        keepers, exact = deletion.paths(DelOwner)
        found = {(keeper.model.__name__, keeper.lookup, keeper.sure) for keeper in keepers}
        self.assertLessEqual({
            ("DelLicence", "owner", True),  # PROTECT
            ("DelVisit", "pet__owner", True),  # PROTECT, past the pets' CASCADE
            ("DelBooking", "owner", False),  # RESTRICT: the collector decides when a row exists
            ("DelHold", "owner", False),  # a project's own on_delete: the same
            ("DelKennel", "breeder__delowner_ptr", True),  # PROTECT, past the breeder (its child row)
        }, found)  # fmt: skip
        self.assertFalse(any(name in {"DelBadge", "DelLog"} for name, _, _ in found))  # SET_NULL, DO_NOTHING
        self.assertFalse(exact)  # a tree of owners (mentees) and notes with attachments: the collector answers
        breeder = {(keeper.model.__name__, keeper.lookup) for keeper in deletion.paths(DelBreeder)[0]}
        self.assertIn(("DelLicence", "owner__delbreeder"), breeder)  # its parent's relation, down to the breeder

    def test_delete_blocked_says_why(self):
        class Admin:
            ui_archive_field = None

        class Archivable:
            ui_archive_field = "name"

        licensed = DelLicence.objects.create(owner=_owner()).owner
        with_pet = _pet(_owner("Fay")).owner
        self.assertEqual(containers.delete_blocked(Admin(), None, licensed),
                         "Other records still use this del owner, so it can't be deleted.")  # fmt: skip
        self.assertEqual(containers.delete_blocked(Admin(), None, with_pet), "")
        self.assertEqual(containers.delete_blocked(Archivable(), None, with_pet),
                         "Del owners that are in use can only be archived.")  # fmt: skip
        self.assertEqual(containers.delete_blocked(Archivable(), None, _owner("Gus")), "")

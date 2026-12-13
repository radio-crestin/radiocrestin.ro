"""Whether deleting a record would be stopped, or would take other records with it, asked as Django's delete
collector answers it but without reading the related rows: one EXISTS per relation that could say so.

The collector (django.db.models.deletion.Collector, the admin's NestedObjects) loads every row a delete would touch,
a station's whole history, to say whether a PROTECT or RESTRICT row stops it. On a record page that ran on each
view (containers.delete_blocked: Delete's reason, an archivable admin's "in use"). Here each model's relations are
walked once (cached: the schema doesn't change while the process runs) as the collector walks them:

- CASCADE goes on to the related model (its rows are deleted too), as do a multi-table child's parent rows and a
  GenericRelation's rows;
- PROTECT stops it when a row exists (`sure`);
- RESTRICT and a project's own on_delete stop it or not depending on the other rows (a RESTRICT row the delete
  removes by another path doesn't): when such a row exists, the collector answers;
- SET_NULL, SET_DEFAULT, SET(...) and DO_NOTHING never stop it (the collector skips DO_NOTHING: a database that
  cascades itself is the project's to say).

Where a lookup can't follow the rows, the collector answers too: a cycle (a tree of records of one model, rows at
any depth) or a GenericRelation, when what lies past it could stop the delete. Django's delete view still collects
everything when someone deletes.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Any

from django.contrib.admin.utils import NestedObjects
from django.db import models
from django.db.models.deletion import get_candidate_relations_to_delete

NEVER_KEEP = (models.CASCADE, models.SET_NULL, models.SET_DEFAULT, models.DO_NOTHING)


@dataclass(frozen=True)
class Keeper:
    """A relation whose rows can stop the delete: rows of `model` that `lookup` leads back to the record from."""

    model: Any
    lookup: str
    sure: bool  # PROTECT: a row stops it; else (RESTRICT, a project's own on_delete) the collector decides


def kept(obj: Any, using: str) -> bool:
    """Whether other records stop `obj` from being deleted (the collector's `protected`)."""
    keepers, exact = paths(obj._meta.concrete_model)
    if not exact:
        return bool(_collected(obj, using).protected)
    unsure = False
    for keeper in keepers:
        if keeper.model._base_manager.using(using).filter(**{keeper.lookup: obj}).exists():
            if keeper.sure:
                return True
            unsure = True
    return unsure and bool(_collected(obj, using).protected)


def in_use(obj: Any, using: str) -> bool:
    """Whether deleting `obj` would delete other records with it: rows of any model, its own included, that its
    relations cascade to (a many-to-many's links too), never its own parent rows (they are the record)."""
    model = obj._meta.concrete_model
    for relation in get_candidate_relations_to_delete(model._meta):
        on_delete = relation.field.remote_field.on_delete
        if _own_parent_link(relation, model) or not (on_delete is models.CASCADE or _own_on_delete(on_delete)):
            continue  # PROTECT and RESTRICT rows stay (or go by a cascade); SET_* and DO_NOTHING delete nothing
        related = relation.related_model._meta.concrete_model
        rows = related._base_manager.using(using).filter(**{_lookup(relation, model): obj})
        if (rows.exclude(pk=obj.pk) if related is model else rows).exists():
            if on_delete is models.CASCADE:
                return True
            return _others(obj, using)  # a project's own on_delete: the collector says what it does
    return any(
        field.bulk_related_objects([obj], using).exists()
        for field in model._meta.private_fields
        if hasattr(field, "bulk_related_objects")
    )


@functools.cache
def paths(model: Any) -> tuple[tuple[Keeper, ...], bool]:
    """The relations that can stop deleting a record of `model`, its own and those of what it cascades to, and
    whether their lookups say it all (`exact`: no cycle or GenericRelation leads to one)."""
    keepers: list[Keeper] = []
    exact = True

    def walk(current: Any, suffix: str, seen: frozenset[Any], inherited: bool) -> None:
        nonlocal exact
        for relation in get_candidate_relations_to_delete(current._meta):
            target = relation.field.remote_field.model._meta.concrete_model
            if _own_parent_link(relation, current) or (target is not current and not inherited):
                continue  # its own parent row is the record; a parent's relations, walked from the parent already
            on_delete = relation.field.remote_field.on_delete
            related = relation.related_model._meta.concrete_model
            lookup = _lookup(relation, current) + suffix
            if on_delete is models.CASCADE:
                if related in seen:
                    exact = exact and not reaches_keeper(related)
                else:
                    parent_link = bool(relation.field.remote_field.parent_link)
                    walk(related, f"__{lookup}", seen | {related}, inherited=not parent_link)
            elif on_delete is models.PROTECT:
                keepers.append(Keeper(related, lookup, sure=True))
            elif _may_keep(on_delete):
                keepers.append(Keeper(related, lookup, sure=False))
        generic = [f.related_model for f in current._meta.private_fields if hasattr(f, "bulk_related_objects")]
        if any(reaches_keeper(related._meta.concrete_model) for related in generic):
            exact = False

    walk(model, "", frozenset({model}), inherited=True)
    return tuple(keepers), exact


def reaches_keeper(model: Any, seen: frozenset[Any] = frozenset()) -> bool:
    """Whether anything could stop deleting a record of `model`: a relation that may keep it, on its rows or on
    what it cascades to."""
    if model in seen:
        return False
    seen |= {model}
    for relation in get_candidate_relations_to_delete(model._meta):
        if _own_parent_link(relation, model):
            continue
        on_delete = relation.field.remote_field.on_delete
        related = relation.related_model._meta.concrete_model
        if on_delete is models.CASCADE and reaches_keeper(related, seen):
            return True
        if on_delete is models.PROTECT or _may_keep(on_delete):
            return True
    return any(
        reaches_keeper(f.related_model._meta.concrete_model, seen)
        for f in model._meta.private_fields
        if hasattr(f, "bulk_related_objects")
    )


def _may_keep(on_delete: Any) -> bool:
    """RESTRICT, or a project's own on_delete: whether it stops the delete depends on the rows."""
    return on_delete is models.RESTRICT or _own_on_delete(on_delete)


def _own_on_delete(on_delete: Any) -> bool:
    """A project's own on_delete (it may keep, cascade or leave the rows: only the collector can tell)."""
    django_s = (*NEVER_KEEP, models.PROTECT, models.RESTRICT)
    return on_delete not in django_s and getattr(on_delete, "__name__", "") != "set_on_delete"


def _own_parent_link(relation: Any, model: Any) -> bool:
    """The link from `model`'s parent row back to it (multi-table inheritance): the record itself."""
    return bool(relation.field.remote_field.parent_link) and relation.related_model._meta.concrete_model is model


def _lookup(relation: Any, model: Any) -> str:
    """From the relation's model to a record of `model`: its field, then down from a parent to `model` when the
    field points at one of `model`'s parents ("place__restaurant")."""
    target = relation.field.remote_field.model._meta.concrete_model
    names = []
    current = model
    while current is not target:
        current, link = next(
            (parent, link) for parent, link in current._meta.parents.items()
            if parent is target or target in parent._meta.all_parents
        )  # fmt: skip
        names.append(link.related_query_name())
    return "__".join([relation.field.name, *reversed(names)])


def _collected(obj: Any, using: str) -> NestedObjects:
    collector = NestedObjects(using=using, origin=obj)
    collector.collect([obj])
    return collector


def _others(obj: Any, using: str) -> bool:
    """The collector's answer to in_use: anything it collects but the record and its own parent rows."""
    own = {model._meta.concrete_model for model in (obj._meta.model, *obj._meta.all_parents)}
    return any(
        other.pk != obj.pk or type(other)._meta.concrete_model not in own
        for objs in _collected(obj, using).model_objs.values()
        for other in objs
    )

"""The chained select's autocomplete view: the choices of a ChainedForeignKey, narrowed by its filters."""

import json

from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.core.exceptions import BadRequest

SCALARS = (str, int, float, bool)


def declared_filters(field, sent: str) -> dict:
    """The filters to apply: the field's own static filters, plus a value for each dynamic filter it declares.

    `sent` is the request's JSON object. Only the lookups the field declares are taken from it (its static ones keep
    the field's values), each with a plain value; any other lookup is refused, so a request can't filter on, and so
    learn, fields the chained select doesn't use (e.g. `owner__password__startswith`)."""
    try:
        values = json.loads(sent or "{}")
    except ValueError:
        raise BadRequest("filters is not JSON.") from None
    if not isinstance(values, dict):
        raise BadRequest("filters is not a JSON object.")
    static = dict(getattr(field, "filters", None) or {})
    dynamic = getattr(field, "dynamic_filters", None)
    dynamic = set(dynamic) if isinstance(dynamic, dict) else set()
    unknown = set(values) - set(static) - dynamic
    if unknown:
        raise BadRequest(f"Unknown filters: {', '.join(sorted(unknown))}.")
    applied = dict(static)
    for lookup in dynamic & set(values):
        value = values[lookup]
        if value is None or value == "":
            continue
        if not isinstance(value, SCALARS):
            raise BadRequest(f"The filter {lookup} needs a plain value.")
        applied[lookup] = value
    return applied


class SmartSelectAutocompleteJsonView(AutocompleteJsonView):
    def get_queryset(self):
        """The model admin's search results, narrowed by the field's limit_choices_to and its declared filters."""
        qs = self.model_admin.get_queryset(self.request)
        qs = qs.complex_filter(self.source_field.get_limit_choices_to())
        qs, search_use_distinct = self.model_admin.get_search_results(self.request, qs, self.term)
        qs = qs.filter(**declared_filters(self.source_field, self.request.GET.get("filters", "")))
        if search_use_distinct:
            qs = qs.distinct()
        return qs

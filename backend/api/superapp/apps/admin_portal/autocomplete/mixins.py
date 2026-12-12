import json

from django.contrib.admin.options import BaseModelAdmin
from django.contrib.admin.views.autocomplete import AutocompleteJsonView
from django.contrib.admin.widgets import AutocompleteSelect

from ..middleware import get_request_cache, set_request_cache
from .widgets import CachedAutocompleteSelect


class CachedAutocompleteForeignKeyMixins(BaseModelAdmin):
    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if "widget" not in kwargs:
            if db_field.name in self.get_autocomplete_fields(request):
                db = kwargs.get("using")
                kwargs["widget"] = CachedAutocompleteSelect(db_field, self.admin_site, using=db)
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

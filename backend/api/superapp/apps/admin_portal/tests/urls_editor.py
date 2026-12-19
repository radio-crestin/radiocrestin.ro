"""The project's URLs plus admin sites for test_editor: groups on the document editor (autosave, a preview tab, a
review with two choices, duplicate, a rename wizard), and the same without autosave."""

from django import forms
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.urls import path
from unfold.sites import UnfoldAdminSite

from superapp.urls import urlpatterns as project_urlpatterns

from ..admin import SuperAppModelAdmin
from ..ui.editor import PreviewTab, ReviewOption
from ..ui.wizard import Step, Wizard, answered


class NameForm(forms.Form):
    name = forms.CharField(label="New name", max_length=150)

    def __init__(self, *args, group=None, **kwargs):
        super().__init__(*args, **kwargs)


class NoteForm(forms.Form):
    note = forms.CharField(label="Internal note", required=False)

    def __init__(self, *args, group=None, **kwargs):
        super().__init__(*args, **kwargs)


class RenameWizard(Wizard):
    eyebrow = "Rename group"
    confirm_label = "Rename group"

    def steps(self, answers):
        return [Step("name", "Choose a name", NameForm), Step("confirm", "Confirm the new name", NoteForm, summary=True)]

    def get_form_kwargs(self, step, answers):
        return {"group": self.obj}

    def summary(self, answers):
        return {"title": self.obj.name, "rows": [("New name", answered(answers, "name", "name", ""))]}

    def disabled_reason(self):
        return "Locked groups keep their name." if self.obj.name.startswith("locked") else None

    def done(self, answers):
        if answers["name"]["name"] == "taken":
            raise ValidationError("That name is taken.")
        self.obj.name = answers["name"]["name"]
        self.obj.save()


class EditorGroupAdmin(SuperAppModelAdmin):
    fieldsets = (("Name", {"fields": ("name",)}), ("Access", {"fields": ("permissions",)}))
    ui_editor = "document"
    ui_editor_key_field = "name"
    ui_editor_autosave = True
    ui_duplicate = True
    ui_wizards = {"rename": RenameWizard}

    def get_preview_tabs(self, request, obj):
        return [PreviewTab("doc", "Document", "ui/editor/document.html")]

    def get_review_options(self, request, obj):
        if obj is not None and obj.name.startswith("final"):
            return []
        return [ReviewOption("plain", "Save only", "Save"), ReviewOption("loud", "Save loud", "Save loud")]

    def review_document(self, request, obj, mode, data):
        if obj.name == "fail":
            raise ValidationError("This group can't be reviewed.")
        obj.name = f"{obj.name} (reviewed{', loud' if mode == 'loud' else ''})"
        obj.save()

    def get_editor_disabled_reason(self, request, obj):
        return "A final group stays as it is." if obj.name.startswith("final") else None

    def duplicate_object(self, request, obj):
        return Group.objects.create(name=f"{obj.name} (copy {Group.objects.count() + 1})")


class GuardedGroupAdmin(SuperAppModelAdmin):
    fields = ("name",)
    ui_editor = "document"


editor_site = UnfoldAdminSite(name="editor_test")
editor_site.register(Group, EditorGroupAdmin)
guarded_site = UnfoldAdminSite(name="guarded_test")
guarded_site.register(Group, GuardedGroupAdmin)

urlpatterns = [
    path("editor-test/", editor_site.urls),
    path("guarded-test/", guarded_site.urls),
    *project_urlpatterns,
]

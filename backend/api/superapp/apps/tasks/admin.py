from django.contrib import admin
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.utils.translation import gettext_lazy as _
from django_celery_beat.models import ClockedSchedule, CrontabSchedule, IntervalSchedule, PeriodicTask, SolarSchedule
from django_celery_results.admin import GroupResult, GroupResultAdmin, TaskResult, TaskResultAdmin
from unfold.decorators import action, display
from unfold.paginator import InfinitePaginator

from superapp.apps.admin_portal.admin import SuperAppModelAdmin
from superapp.apps.admin_portal.sites import superapp_admin_site
from superapp.apps.tasks.management.commands.truncate_all_tasks import drop_all_tasks

STATE_TONES = {"SUCCESS": "success", "FAILURE": "danger", "RETRY": "warning", "REVOKED": "warning", "STARTED": "info"}
STATE_NAMES = {
    "PENDING": _("Pending"), "RECEIVED": _("Received"), "STARTED": _("Started"), "SUCCESS": _("Succeeded"),
    "FAILURE": _("Failed"), "RETRY": _("Retrying"), "REVOKED": _("Revoked"), "IGNORED": _("Ignored"),
}


# Celery Tasks
@admin.register(TaskResult, site=superapp_admin_site)
class BasePortalTaskResultAdmin(TaskResultAdmin, SuperAppModelAdmin):
    actions_list = [
        "drop_all_tasks_action",
    ]
    list_display = ("task_id", "periodic_task_name", "task_name", "date_created", "date_done", "status_badge", "worker")

    list_filter = ('status', 'date_done')
    # The library sets date_hierarchy = 'date_done': SELECT DISTINCT over every result.
    date_hierarchy = None
    ordering = ('-date_created',)
    paginator = InfinitePaginator
    show_full_result_count = False

    # Celery writes the results: adding one by hand makes no sense.
    def has_add_permission(self, request):
        return False

    # The state as the theme's badge (words, a colour per outcome) rather than Celery's upper-case code.
    @display(description=_("State"), ordering="status", label=STATE_TONES)
    def status_badge(self, obj):
        return obj.status, STATE_NAMES.get(obj.status, obj.status)

    @action(description=_("Drop all tasks"))
    def drop_all_tasks_action(self, request):
        purged = drop_all_tasks()
        self.message_user(
            request,
            _("Purged %(count)d pending message(s) and deleted the stored task results.") % {"count": purged},
        )
        return redirect(reverse_lazy("admin:django_celery_results_taskresult_changelist"))


@admin.register(GroupResult, site=superapp_admin_site)
class BasePortalResultAdmin(GroupResultAdmin, SuperAppModelAdmin):
    # Celery writes the results: adding one by hand makes no sense.
    def has_add_permission(self, request):
        return False


# Celery Beat
@admin.register(PeriodicTask, site=superapp_admin_site)
class PeriodicTaskAdminBase(SuperAppModelAdmin):
    pass


@admin.register(IntervalSchedule, site=superapp_admin_site)
class IntervalScheduleAdminBase(SuperAppModelAdmin):
    pass


@admin.register(CrontabSchedule, site=superapp_admin_site)
class CrontabScheduleAdminBase(SuperAppModelAdmin):
    pass


@admin.register(SolarSchedule, site=superapp_admin_site)
class SolarScheduleAdminBase(SuperAppModelAdmin):
    pass


@admin.register(ClockedSchedule, site=superapp_admin_site)
class ClockedScheduleAdminBase(SuperAppModelAdmin):
    pass

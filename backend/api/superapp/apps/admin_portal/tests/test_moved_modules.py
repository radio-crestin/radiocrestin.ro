"""admin_portal.E004: a setting that still names a module the component moved says where it went."""

from django.test import SimpleTestCase, override_settings

from ..checks.moved_modules import check_moved_modules
from ..package import APP

OLD = APP


class MovedModulesTests(SimpleTestCase):
    def test_the_current_settings_name_no_moved_module(self):
        self.assertEqual(check_moved_modules(), [])

    @override_settings(
        MIDDLEWARE=[f"{OLD}.server_timing.ServerTimingMiddleware"],
        FILE_UPLOAD_HANDLERS=[f"{OLD}.body_limit.SpoolingHandler"],
        UNFOLD={"COMMAND": {"search_callback": f"{OLD}.search.search_callback"}},
    )
    def test_an_old_path_is_reported_with_its_new_one(self):
        hints = [(error.id, error.hint) for error in check_moved_modules()]
        self.assertEqual(
            hints,
            [
                ("admin_portal.E004", f"Write '{OLD}.middleware.server_timing.ServerTimingMiddleware'."),
                ("admin_portal.E004", f"Write '{OLD}.middleware.body_limit.SpoolingHandler'."),
                ("admin_portal.E004", f"Write '{OLD}.ui.search.search_callback'."),
            ],
        )

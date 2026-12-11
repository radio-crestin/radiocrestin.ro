"""Tests run in English: they assert the English source text of the admin, while the site is Romanian
(settings.py LANGUAGE_CODE, docs/admin-romanian.md). settings.TEST_RUNNER names EnglishTestRunner, so this is the
one place that pins the language; a test that checks the Romanian wraps itself in site_language().

    @site_language()                      # the site's own settings again: Romanian
    class StationsListInRomanianTests(TestCase): ...
"""

import importlib
import os

from django.core.signals import request_finished
from django.test.runner import DiscoverRunner, ParallelTestSuite, _init_worker
from django.test.utils import override_settings
from django.utils import translation

ENGLISH = {"LANGUAGE_CODE": "en", "LANGUAGES": [("en", "English")]}


def site_language() -> override_settings:
    """The site's languages as configured (Romanian), for a test class, a test or a `with` block: read from the
    settings module itself, which the English pin leaves as it is."""
    module = importlib.import_module(os.environ["DJANGO_SETTINGS_MODULE"])
    return override_settings(LANGUAGE_CODE=module.LANGUAGE_CODE, LANGUAGES=list(module.LANGUAGES))


def _back_to_the_default_language(**kwargs):
    """A request leaves its language active (LocaleMiddleware, the API's and the partner pages' middleware): the
    test goes on in the default one, as the next request of a server would start."""
    translation.deactivate()


def _in_english():
    override = override_settings(**ENGLISH)
    override.enable()
    request_finished.connect(_back_to_the_default_language, dispatch_uid="tests_in_english")
    return override


def _init_english_worker(*args, **kwargs):
    """A --parallel worker: spawned processes load the settings again (Romanian), so English again here."""
    _init_worker(*args, **kwargs)
    _in_english()


class EnglishParallelTestSuite(ParallelTestSuite):
    init_worker = _init_english_worker


class EnglishTestRunner(DiscoverRunner):
    parallel_test_suite = EnglishParallelTestSuite

    def setup_test_environment(self, **kwargs):
        super().setup_test_environment(**kwargs)
        self.english = _in_english()

    def teardown_test_environment(self, **kwargs):
        request_finished.disconnect(dispatch_uid="tests_in_english")
        self.english.disable()
        super().teardown_test_environment(**kwargs)

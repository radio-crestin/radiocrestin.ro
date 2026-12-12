from django.test import SimpleTestCase

from ..checks import check_offline_assets
from ..utils.offline_assets import (
    external_assets,
    stylesheet_findings,
    template_findings,
)


class OfflineAssetTests(SimpleTestCase):
    def test_no_installed_app_loads_anything_from_another_host(self):
        found = [f"{path}:{line} {address}" for path, line, address in external_assets()]
        self.assertEqual(found, [], "pages must load every file from the project's own static files")
        self.assertEqual(check_offline_assets(), [])

    def test_what_a_template_loads_from_another_host(self):
        template = """
            <script src="https://unpkg.com/react@18/umd/react.min.js"></script>
            <link rel="stylesheet" href='//cdn.example.org/x.css'>
            <link rel="preconnect" href="https://fonts.gstatic.com">
            <img class="logo" src="http://example.org/logo.png" alt="">
            <div style="background: url(https://example.org/bg.png)"></div>
        """
        self.assertEqual(
            [address for _line, address in template_findings(template)],
            [
                "https://unpkg.com/react@18/umd/react.min.js",
                "//cdn.example.org/x.css",
                "https://fonts.gstatic.com",
                "http://example.org/logo.png",
                "https://example.org/bg.png",
            ],
        )

    def test_what_loads_nothing_or_comes_from_the_site(self):
        template = """
            {% load static %}
            <script src="{% static 'admin_portal/theme/ui.js' %}"></script>
            <a href="https://docs.djangoproject.com/">Django</a>
            <link rel="canonical" href="https://example.org/page/">
            <img src="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E%3C/svg%3E">
            <script src="{{ script_url }}"></script>
        """
        self.assertEqual(template_findings(template), [])

    def test_stylesheets(self):
        css = "@import url('https://fonts.googleapis.com/css?family=Roboto');\n.a{background:url(/static/a.png)}\n" \
            ".b{background:url(\"data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg'/>\")}\n" \
            "@font-face{src:url(//fonts.example.org/f.woff2)}"  # fmt: skip
        self.assertEqual(
            stylesheet_findings(css),
            [(1, "https://fonts.googleapis.com/css?family=Roboto"), (4, "//fonts.example.org/f.woff2")],
        )

"""`python -m superapp.apps.admin_portal.ui.lint`: the theme's checks against the installed Unfold (also run by
tests/test_ui_lint.py)."""

from __future__ import annotations

import sys

from superapp.apps.admin_portal.ui.lint import css_coverage, material_names, unfold_glyphs, unfold_pins


def main() -> int:
    problems = [
        *unfold_pins.problems(),
        *unfold_glyphs.problems(),
        *css_coverage.problems(),
        *material_names.problems(),
    ]
    for problem in problems:
        print(problem)  # noqa: T201 - a command-line check
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())

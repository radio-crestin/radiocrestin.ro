"""The gallery's foundations (themes/base/templates/ui/gallery/sections/foundations.html): the theme's token names, and
the classes that show its spacing, radii, elevation and motion. Values are never written here: each swatch draws its
token (themes/base/css/components/gallery.css .el-tok-<name>), so the page shows the active theme and mode."""

from __future__ import annotations

from typing import Any

from django.utils.translation import gettext_lazy as _

TOKENS = (
    (_("Surfaces"), ("bg", "bg-sub", "bg-sub2", "raised", "offset")),
    (_("Text"), ("text", "text-body", "text-2", "text-3", "placeholder")),
    (_("Lines"), ("border", "border-strong", "border-hover")),
    (_("Accent"), ("primary", "primary-hover", "primary-pressed", "primary-text", "primary-soft", "danger", "danger-text")),
    (_("Feedback"), ("ok-bg", "ok-fg", "bad-bg", "bad-fg", "warn-bg", "warn-fg", "info-bg", "info-fg", "neutral-bg",
                     "neutral-fg", "brand-bg", "brand-fg")),  # fmt: skip
    (_("Charts"), ("chart-1", "chart-2", "chart-3", "chart-4", "chart-5", "chart-6", "chart-compare", "chart-grid")),
)
SPACING = (("2", "w-0.5"), ("4", "w-1"), ("8", "w-2"), ("16", "w-4"), ("24", "w-6"), ("32", "w-8"), ("48", "w-12"))
RADII = (
    ("--r-badge 4", "rounded-badge"),
    ("--r-control 6", "rounded-control"),
    ("--r-card 8", "rounded-card"),
    ("12", "rounded-xl"),
    ("16", "rounded-2xl"),
    ("full", "rounded-full"),
)
ELEVATION = (
    ("--ring", "shadow-ring"),
    ("--ring-primary", "shadow-ring-primary"),
    ("--focus", "shadow-focus"),
    ("--sh-1", "shadow-elev-1"),
    ("--pop", "shadow-pop"),
    ("--sh-3", "shadow-elev-3"),
    ("--modal", "shadow-modal"),
)
MOTION = (
    ("--dur-1 80 ms", "el-dur-1"),
    ("--dur-2 120 ms", "el-dur-2"),
    ("--dur-3 160 ms", "el-dur-3"),
    ("--dur-4 240 ms", "el-dur-4"),
    ("--dur-5 320 ms", "el-dur-5"),
    ("--dur-6 400 ms", "el-dur-6"),
)


def foundations() -> dict[str, Any]:
    return {"tokens": TOKENS, "spacing": SPACING, "radii": RADII, "elevation": ELEVATION, "motion": MOTION}

"""The themes' template folders (themes/README.md "Folders"): a template loader that settings._theme puts after the
project's own folders (TEMPLATES' DIRS) and before the apps' templates (Unfold's, Django admin's).

    <active theme's folder>/template_overrides/   another app's template, changed for this theme only
    <active theme's folder>/templates/            one of ours, changed for this theme only
    <the built-in theme it extends>/...           the same two, for a theme in another mini app
    themes/base/template_overrides/               another app's template, as every theme draws it
    themes/base/templates/                        ours, as every theme draws it

A theme replaces a base file by holding one at the same relative path, and a project's own copy (in its DIRS) beats
them all. Template names never say where a file lives. The active theme is read when a template is looked up, like
the page's data-theme, so a test that changes SUPERAPP_THEME gets that theme's templates.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from django.core.signals import setting_changed
from django.dispatch import receiver
from django.template.autoreload import reset_loaders
from django.template.loaders import filesystem

from . import THEMES, active
from .theme import Theme

ROOT: Final = Path(__file__).resolve().parent
BASE: Final = "base"
KINDS: Final = ("template_overrides", "templates")


def folders(theme: Theme) -> list[Path]:
    """Where a template is looked for in `theme`, first to last (folders that don't exist included): its own folder,
    the built-in theme's it extends, then base."""
    roots = [theme.folder, THEMES[theme.extends].folder if theme.extends else None, ROOT / BASE]
    return [root / kind for root in roots if root is not None for kind in KINDS]


class Loader(filesystem.Loader):
    def get_dirs(self) -> list[Path]:
        return [folder for folder in folders(active()) if folder.is_dir()]


@receiver(setting_changed)
def theme_changed(*, setting: str, **kwargs: object) -> None:
    """The cached loader forgets what it found once SUPERAPP_THEME changes (only tests change it)."""
    if setting == "SUPERAPP_THEME":
        reset_loaders()

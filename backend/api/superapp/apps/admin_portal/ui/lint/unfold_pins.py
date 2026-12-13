"""Every Unfold file we copy into a theme's template_overrides/ (themes/base/ or themes/<name>/; from unfold's
templates or a contrib app's) is pinned to the hash of the upstream file it was copied from. When Unfold changes one
of them, this fails until someone compares our copies with the new upstream file, carries the change over and updates
the pin."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Final

import unfold

UNFOLD_TEMPLATES: Final = Path(unfold.__file__).resolve().parent / "templates"
# unfold's own templates, then each contrib app's (unfold.contrib.forms has unfold/forms/array.html, ...).
TEMPLATE_DIRS: Final = [UNFOLD_TEMPLATES, *sorted(Path(unfold.__file__).resolve().parent.glob("contrib/*/templates"))]
# Every theme's copies: the shared ones (themes/base/template_overrides/), then a theme's own.
OVERRIDE_DIRS: Final = sorted(
    (Path(__file__).resolve().parents[2] / "themes").glob("*/template_overrides"), key=lambda p: p.parent.name != "base"
)

# Upstream file (under unfold/templates/) -> sha256 of the version our copy is based on.
PINS: Final[dict[str, str]] = {
    "unfold/helpers/add_link.html": ("b10877ba3500e4eb683cb8d7796c9672b9c623f7e2f340a88175f0a85a2ee08e"),
    "unfold/helpers/change_list_headers.html": ("554b2efdc837d861098d58d1ba4ef827e35eec2a099fad49cb00c881fd406d85"),
    "unfold/helpers/actions_row.html": ("1beeb55339c50eb3b0658cb5413cf10833776702f83ac5b268226342df0ff6e8"),
    "unfold/helpers/boolean.html": ("f6431424053f440ea3617b85060f9d40aa0f37cd3b27749db2cde0d0da115266"),
    "unfold/helpers/header_title.html": ("708a66bc1c0997f3927ce7ea61e6840d612cf2a465505d5c7e5bdc88f3515d1f"),
    "unfold/helpers/change_list_filter_vertical.html": (
        "90c293bcd26f910f3839dc111e967c4468151c4ce9139c2ad249c7377705d8f0"
    ),
    "admin/base.html": ("12b3022f6cb7f353a5c59e1095db0979880934ed8749f3c9b0dd1251c5bb813d"),
    "admin/nav_sidebar.html": ("a299329fc615d9df92646b02ad834ecf61b6520a54228ecf023e7ba805e284c2"),
    "admin/change_form.html": (  # the form action through $here()
        "3fc6d1194eda5f6c154b7c56c33bbc4c8d7209f51830f017b307c90ed342bf04"
    ),
    "unfold/helpers/command.html": ("22bd7f91974c88a92ecaaf89feb93e8eef4d9b8e2a7bbd0fe274e409ae9c75c0"),
    "unfold/helpers/command_results.html": ("dae3b9b188adbdac1359ef13dbc53bca517e16e87f1dc2d76293bfc723b529b7"),
    "unfold/helpers/header.html": ("40708fcc53f5cb02f9c5d61c36bd3a1cd99ae662151c0e975b56bf826a57fa79"),
    "unfold/components/button.html": ("3bcaa3884575dbcdf717bd9cec616785855258220c193693144bf811f98e2bf6"),
    "unfold/components/card.html": ("aa4cc9edab0629f263b7d807a63079ad8c780a2547c05ed7f8a185a04c4b1343"),
    "unfold/helpers/dialog.html": ("695471a2c53d357d59e360bf24f0032de4248430e0b499bd3bf542309289ac95"),
    "unfold/helpers/label.html": ("6a21864c34311f1899cde9881b3970aeb47d3f8f403fc018c5e790574a6606cd"),
    "unfold/helpers/messages.html": ("8b9c5423166ee26bfa751e2e671ad210857fd09e49570bb877f7a383980e9089"),
    "unfold/helpers/modal.html": ("a0a942232d6d9b324820722ed7f07ebb0fda343a65771d1b56d31d069c0555ed"),
    "unfold/layouts/skeleton.html": ("8b95dbd81b6e26f18377d5a215617a6d369506bc9857c2161007616c4a04631f"),
    "unfold/helpers/shortcuts.html": ("5521f8ee1660f08250634fa303c1b67904bedc05a15e84bb80daab82811d3d86"),
    # Without inline handlers or statements (Alpine's CSP build, the Content Security Policy's script-src).
    "unfold/helpers/change_list_filter_horizontal.html": (
        "3a731f80bb7d7fcf61001613deaa23e116ee6d779b6b25aa07dd897de96d982c"
    ),
    "unfold/helpers/fieldset_row.html": ("3233905b7dc643a2049e436264b44252cc144e3239a5520fecc807e650035fb8"),
    "unfold/helpers/pagination_default.html": ("fad73d3c053476ef02975f5967f82c38835f73293cd92e2fec35968a07d659eb"),
    "unfold/widgets/color.html": ("8af2e83379a32ce2838308cf99e21e30e32340cf330ad957c408e151f10448da"),
    "unfold/forms/array.html": (
        "10a37f4e4d582ab76165f39c0bd68c29930ac8888193d7eb174b580d65ea8830"
    ),  # unfold.contrib.forms
    "simple_history/object_history_list.html": (  # unfold.contrib.simple_history
        "153fa0607f57d3df78aed1e164bae31ffb9a2fb160fc0799dade201c1ba7b4ab"
    ),
}


def upstream_file(name: str) -> Path | None:
    """The Unfold file a template name resolves to (unfold's templates first, then the contrib apps'), or None."""
    return next((folder / name for folder in TEMPLATE_DIRS if (folder / name).is_file()), None)


def copies() -> set[str]:
    """The template names our themes copy (every theme's template_overrides/)."""
    return {p.relative_to(folder).as_posix() for folder in OVERRIDE_DIRS for p in folder.rglob("*.html")}


def problems() -> list[str]:
    ours = copies()
    found: list[str] = [
        f"{name}: our override of an Unfold file has no pin: add its upstream sha256 to PINS."
        for name in sorted(ours)
        if upstream_file(name) and name not in PINS
    ]
    for name, pinned in PINS.items():
        upstream = upstream_file(name)
        if name not in ours:
            found.append(f"{name}: pinned, but no theme's template_overrides/ has a copy: drop the pin.")
            continue
        if upstream is None:
            found.append(f"{name}: Unfold no longer has this file: check what replaced it.")
            continue
        if hashlib.sha256(upstream.read_bytes()).hexdigest() != pinned:
            found.append(
                f"Unfold changed {name}: compare it with our copies in themes/*/template_overrides/, "
                "carry the change over, then update the pin (ui/lint/unfold_pins.py)."
            )
    return found

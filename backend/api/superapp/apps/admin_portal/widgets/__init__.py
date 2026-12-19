"""Form widgets for admins: one module per widget (the theme's own inputs are in components/inputs/).

Each of these brings a script of its own (its Media), which a form swapped into the theme's drawer or dialog doesn't
run: a form with one opens as a page instead (ui/containers.py).
"""

from .chained_select import ChainedAdminSelect
from .markdown_editor import MarkdownEditorWidget
from .secret import SecretInput, SecretTextarea
from .password_toggle import PasswordToggleWidget
from .rich_text import RichTextWidget

__all__ = [
    "ChainedAdminSelect",
    "MarkdownEditorWidget",
    "PasswordToggleWidget",
    "RichTextWidget",
    "SecretInput",
    "SecretTextarea",
]

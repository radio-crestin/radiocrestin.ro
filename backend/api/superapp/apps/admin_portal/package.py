"""This app's own dotted paths, built from the package it is installed as, so it keeps working when its folder is
renamed. A setting, a mock or a check names one of its modules as `here(".ui.search.search_callback")`, never by the
full path (tests/test_rename_safe.py)."""

APP = __name__.rpartition(".")[0]


def here(relative: str) -> str:
    """The dotted path of `relative` (".ui.formats", with its leading dot) inside this app."""
    return APP + relative

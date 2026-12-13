"""Date and time formats of the admin theme (FORMAT_MODULE_PATH): day first and a 24-hour
clock, "15.10.2026, 11:21" in German (de/) and "15 Oct 2026, 11:21" in English (en/). Display formats only: the input
formats stay Django's.

admin_portal's settings set `FORMAT_MODULE_PATH = ["superapp.apps.admin_portal.ui.formats"]` only when the project
hasn't (settings.py). `FORMAT_MODULE_PATH = None` keeps Django's formats; a list of the project's own modules with
this one after them keeps these for the languages the project's don't cover.
"""

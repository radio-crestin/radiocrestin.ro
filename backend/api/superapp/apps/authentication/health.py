"""Health check of the authentication app (found by the health app, ``superapp.apps.health``).

``directory-sign-in``: while directory sign-in is on, it is set up completely and the directory answers the service
account. Off (in the project, SUPERAPP_DIRECTORY_SIGN_IN, or its connection), it is skipped (at most one query, nothing
asked). Each directory server gets 1 second to answer, so a directory that doesn't answer fails the check instead of
hanging it. It names no host and no error text on the page; the log has them.
"""

import dataclasses
import logging

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

logger = logging.getLogger(__name__)

try:
    from superapp.apps.health import Finding, check
except ImportError:  # the health app isn't installed: nothing to register
    check = None

DIRECTORY_TIMEOUT = 1  # seconds per directory server, to connect and for each answer


def directory_finding() -> "Finding":
    from .directory import client
    from .directory.config import config_of, problems, row, sign_in_on

    found = row() if sign_in_on() else None
    if found is None or not found.enabled:
        return Finding.skipped(_("Directory sign-in is off: local accounts only."))
    issues = problems(found, mappings=list(found.groups.all()))
    fix = _("Finish it on the Directory sign-in page (Users › Directory sign-in); local accounts sign in meanwhile.")
    if issues:
        return Finding.fail(
            _("Directory sign-in is on but not fully set up: %(problems)s") % {"problems": " ".join(issues)}, fix
        )
    config = config_of(found)
    config = dataclasses.replace(config, timeout=min(config.timeout, DIRECTORY_TIMEOUT))
    connection = None
    try:
        connection = client.service_connection(config)
    except client.DirectoryUnreachable as exc:
        logger.warning("Health check: the directory can't be asked (%s)", exc)
        return Finding.fail(
            _("The directory doesn't answer, or refuses the service account: directory accounts can't sign in."),
            _("Run Test connection on the Directory sign-in page; the web log says why."),
        )
    finally:
        client.close(connection)
    return Finding.ok(_("Directory sign-in is set up and the directory answers."))


if check is not None:
    # Two directory servers at 1 second each, plus the query for the settings.
    @check("directory-sign-in", gettext_lazy("Directory sign-in"), timeout=3)
    def directory_sign_in() -> Finding:
        return directory_finding()

#!/bin/bash
set -e;

# Once, on databases made before the authentication app shipped its migrations (see the command's docstring).
python manage.py adopt_authentication_migrations
python manage.py migrate

python manage.py collectstatic --noinput

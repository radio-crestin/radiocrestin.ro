SHELL := /bin/bash
ifneq ("$(wildcard .env.local)","")
include .env.local
export $(shell sed 's/=.*//' .env.local)

# Update PATH variable
PATH := $(shell sed -n 's/^PATH=//p' .env.local):$(PATH):/home/linuxbrew/.linuxbrew/bin:/home/linuxbrew/.linuxbrew/sbin
endif

venv: venv/touchfile

venv/touchfile: requirements.txt
	test -d venv || virtualenv venv
	touch venv/touchfile

install-requirements: venv/touchfile
	. venv/bin/activate && ./scripts/generate-requirements.sh | pip install --upgrade -r /dev/stdin
	. venv/bin/activate && pip install psycopg2-binary --force-reinstall --no-cache-dir

# constraints.txt: the newest versions the requirements allow, checked with pip-audit (scripts/lock-requirements.sh).
lock:
	./scripts/lock-requirements.sh

setup-sample-env:
	cp .env.local.example .env.local;
	cp .env.example .env;

web-bash:
	docker-compose exec -ti web bash

web-logs:
	docker-compose logs -f web -n 1000

start-docker: ui-css compilemessages
	docker-compose up -d --build --remove-orphans

force-start-docker: ui-css compilemessages
	docker-compose up -d --build --force-recreate --remove-orphans

stop-docker:
	docker-compose stop

destroy-docker:
	docker-compose stop
	docker-compose down -v

makemigrations:
	docker-compose run web python3 manage.py makemigrations

migrate:
	docker-compose run web sh -c "python3 manage.py adopt_authentication_migrations && python3 manage.py migrate"

createsuperuser:
	docker-compose run web python3 manage.py createsuperuser

# The admin theme's stylesheet with the Tailwind classes of every template under superapp/ (Dockerfile ui-assets
# stage, Node only there), into superapp/static/admin_portal/theme/ui.css (git-ignored), which the compose mount of the
# working tree needs too. start-docker runs it; run it after changing a template's classes.
ui-css:
	docker build --quiet --target ui-css --output type=local,dest=superapp/static/admin_portal/theme . >/dev/null
	@# The exporter creates the folders for its own user only: the containers' user must read them.
	chmod 755 superapp/static superapp/static/admin_portal superapp/static/admin_portal/theme
	find superapp/static/admin_portal/theme -type f -exec chmod 644 {} +

collectstatic:
	docker-compose exec web python3 manage.py collectstatic --no-input

list_all_permissions:
	docker-compose exec web python3 manage.py list_all_permissions

list_all_urls_patterns:
	docker-compose exec web python3 manage.py list_all_urls_patterns

# The admin's Romanian (docs/admin-romanian.md): extracts every text the admin shows, keeps the translations made, and
# prints what is left to translate. Needs GNU gettext and the project's Python ($PYTHON, default python3).
messages:
	./scripts/messages.sh

# locale/ro/LC_MESSAGES/django.mo and djangojs.mo (git-ignored) from the .po files, for local runs; the image builds its own (Dockerfile,
# messages stage). With GNU gettext's msgfmt, which also checks them, else in plain Python (superapp/catalogues.py, which
# runserver and the tests also call); start-docker runs it (the compose mount needs it).
compilemessages:
	@if command -v msgfmt >/dev/null; then \
		for domain in django djangojs; do \
			msgfmt --check -o locale/ro/LC_MESSAGES/$$domain.mo locale/ro/LC_MESSAGES/$$domain.po || exit 1; \
		done; \
	else \
		$${PYTHON:-python3} -m superapp.catalogues; \
	fi

generate_material_variant_prices:
	docker-compose exec web python3 manage.py generate_material_variant_prices


# Without personal data or secrets; from production: see dump_dev_fixtures.py
create-fixtures:
	docker-compose exec web python3 manage.py dump_dev_fixtures --output fixtures/fixtures.json

load-fixtures:
	docker-compose exec web python3 manage.py loaddata \
		fixtures/fixtures


sync-prod-db-clean:
	@echo "Creating backup of local database..."
	@docker-compose exec -T postgres pg_dump -U postgres -d postgres > backup_$(shell date +%Y%m%d_%H%M%S).sql
	@echo "Preparing database for import..."
	@psql postgres://postgres:postgrespassword@127.0.0.1:5432/postgres -c "\
		ALTER TABLE songs ALTER COLUMN thumbnail_url TYPE text;"
	@echo "Truncating local tables..."
	@psql postgres://postgres:postgrespassword@127.0.0.1:5432/postgres -c "\
		TRUNCATE TABLE \
		stations_metadata_fetch, \
		station_to_station_group, \
		station_streams, \
		reviews, \
		posts, \
		stations_uptime, \
		stations_now_playing, \
		stations, \
		songs, \
		artists, \
		station_groups, \
		station_metadata_fetch_categories \
		CASCADE;"
	@echo "Exporting data from production database..."
	@ssh root@168.119.107.195 "docker exec ab370527d2bb pg_dump -U postgres -d postgres \
		--data-only --disable-triggers --no-comments \
		--exclude-table-data='*_id_seq' \
		-t posts -t stations_now_playing -t stations_uptime -t stations  \
		-t station_groups -t station_streams -t reviews  \
		-t station_to_station_group -t station_metadata_fetch_categories \
		-t stations_metadata_fetch  \
		" | grep -v "^SELECT pg_catalog.setval" | psql postgres://postgres:postgrespassword@127.0.0.1:5432/postgres
	@echo "Fixing data constraints..."
	@psql postgres://postgres:postgrespassword@127.0.0.1:5432/postgres -c "\
	    UPDATE stations_now_playing SET song_id = NULL WHERE song_id IS NOT NULL;"
	@echo "Database sync completed!"

run-all-scrapers:
	docker-compose exec web python manage.py test_scraping


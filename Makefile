override SERVICE=backend
override paths = openslides_backend/ tests/ cli/

# Build images for different contexts

build-prod:
	docker build ./ $(ARGS) --tag "openslides-$(SERVICE)" --build-arg CONTEXT="prod" --target "prod"

build-dev:
	docker build ./ $(ARGS) --tag "openslides-$(SERVICE)-dev" --build-arg CONTEXT="dev" --target "dev"

build-tests:
	docker build ./ $(ARGS) --tag "openslides-$(SERVICE)-tests" --build-arg CONTEXT="tests" --target "tests"

# Development redirects

.SERVICE_TARGETS := auth backend vote

$(.SERVICE_TARGETS):
	@echo ""

.FLAGS := no-cache compose-local-branch no-log-prefix debug-dry-run

$(.FLAGS):
	@echo ""

.PHONY: dev

dev dev-help dev-detached dev-attached dev-transient dev-stop dev-exec dev-enter dev-clean dev-build dev-db dev-log dev-log-attach dev-restart dev-full-restart dev-docker-reset:
	@@$(MAKE) -C .. $@ $(filter-out $@, $(MAKECMDGOALS)) SERVICE_COMPOSE_SETUP=backend

# Tests

run-tests:
	bash dev/run-tests.sh

lint:
	bash dev/run-lint.sh -l
	@@$(MAKE) -C ./meta/dev cleanup-yaml

test:
# s= number of tests to skip from the beginning also works with %
	pytest $(if $(s), --skip-first $s)

coverage:
	pytest --cov --cov-report html

test-file:
# f= to pass the file name
# k= to pass a test name
# v=1 to run verbose test output
# da=1 debug anything without using pytest.
# now=1 no wait for execution for attach. In other words: execute now.
# cap=1 to capture print to system out
# cov=1 to run coverage report
# ARGS Any other arguments to pass to a script.
	python -m debugpy --listen 0.0.0.0:5678 $(if $(now),,--wait-for-client) $(if $(da),,/usr/local/bin/pytest) $f $(if $(k),-k $k) $(if $(v),-vv) $(if $(cap),--capture=no) $(if $(cov),--cov --cov-report term-missing:skip-covered) $(ARGS)

test-file-pyspy:
# f= to pass the file name
# k= to pass a test name
# v=1 to run verbose test output
# cap=1 to capture print to system out
	py-spy record --subprocesses --format speedscope -- python -m debugpy --listen 0.0.0.0:5678 /usr/local/bin/pytest $f $(if $(k),-k $k) $(if $(v),-vv) $(if $(cap),--capture=no)

check-all: validate-models-yml check-models check-initial-data-json check-example-data-json check-permissions

# Individual Linters

pyupgrade:
	pyupgrade --py310-plus --exit-zero-even-if-changed $$(find . -name '*.py')

check-pyupgrade:
	pyupgrade --py310-plus $$(find . -name '*.py')

black:
	black $(paths)

check-black:
	black --check --diff $(paths)

autoflake:
	autoflake $(paths)

isort:
	isort $(paths)

check-isort:
	isort --check-only --diff $(paths)

flake8:
	flake8 $(paths)

mypy:
	mypy $(paths)

# Models

cleanup-collection-yaml:
	make -C meta/dev cleanup-yaml

join-models-yml:
	make -C meta/dev join-models-yml

generate-models:
	python cli/generate_models.py $(MODELS_PATH)
	black openslides_backend/models/models.py

check-models:
	python cli/generate_models.py --check

validate-models-yml:
	make -C meta/dev validate-models

# Permissions

generate-permissions:
	python cli/generate_permissions.py $(MODELS_PATH)
	black openslides_backend/permissions/permissions.py

check-permissions:
	python cli/generate_permissions.py --check

check-initial-data-json:
	python cli/check_json.py data/initial-data.json

check-example-data-json:
	python cli/check_json.py data/example-data.json

# The commands below can be called in the container to open the gunicorn control socket interfaces
# for the action and presenter services respectively.
# Environment setting OPENSLIDES_BACKEND_ENABLE_CONTROL_SOCKET needs to be true for this to be possible.

open-gunicornc-action:
	gunicornc -s "openslides-action.ctl"

open-gunicornc-presenter:
	gunicornc -s "openslides-presenter.ctl"



########################## Deprecation List ##########################

deprecation-warning:
	@echo "\033[1;33m DEPRECATION WARNING: This make command is deprecated and will be removed soon! \033[0m"

deprecation-warning-alternative: | deprecation-warning
	@echo "\033[1;33m Please use the following command instead: $(ALTERNATIVE) \033[0m"

stop-dev:
	@make deprecation-warning-alternative ALTERNATIVE="dev and derivative maketargets are now only available in main repository. (use 'make dev-help' in main repository for more information)"

all: | pyupgrade black autoflake isort flake8 mypy
	@make deprecation-warning-alternative ALTERNATIVE="run-lint"

run-bash:
	@make deprecation-warning-alternative ALTERNATIVE="dev"
	make start-dev
	make run-dev-attach

run-dev-attach:
	@make deprecation-warning-alternative ALTERNATIVE="dev-attached"
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml exec backend ./entrypoint.sh bash --rcfile .bashrc

test-unit-integration: | deprecation-warning
	pytest tests/unit tests/integration

run-debug: | deprecation-warning
	OPENSLIDES_DEVELOPMENT=1 python -m openslides_backend

pip-check: | deprecation-warning
	pip-check -H


extract-translations:
	pybabel extract --no-location --sort-output -o openslides_backend/i18n/messages/template-en.pot openslides_backend

# Database

drop-database:
	make -C meta/dev drop-database

create-database:
	make -C meta/dev create-database

generate-schema:
	make -C meta/dev generate-relational-schema

replace-previous-models:
	rm -rf openslides_backend/migrations/previous_models && \
	mkdir -p openslides_backend/migrations/previous_models/collections && \
	cp -r meta/collections/. openslides_backend/migrations/previous_models/collections/ && \
	cp meta/collection-meta.yml openslides_backend/migrations/previous_models/

generate-migration-diff:
	python openslides_backend/migrations/sql_diff_generator.py $(ARGS)

generate-db: | generate-schema recreate-database

apply-db-schema:
	make -C meta/dev apply-db-schema

create-database-with-schema:
	python cli/create_schema.py

recreate-database:
	make -C meta/dev create-database-with-schema

run-psql:
	make -C meta/dev run-psql

# General

generate-files: | generate-permissions generate-models generate-schema generate-migration-diff

# Build and run production docker container (not usable inside the docker container)

run-prod: | deprecation-warning build-prod
	docker run --interactive --tty \
	--publish 9002:9002 --publish 9003:9003 --rm openslides-backend


# Build and run development docker container setup with docker compose (not usable inside docker container)

start-dev: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml up --build --detach

start-dev-attach start-dev-interactive: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml up --build

# Build and run development container with local datastore in use

start-dev-local: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml -f dev/dc.local.yml up --build --detach

start-dev-attach-local start-dev-interactive-local: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml -f dev/dc.local.yml up --build

stop-dev-local: | deprecation-warning
	CONTEXT="dev" docker compose -f dev/docker-compose.dev.yml -f dev/dc.local.yml down --volumes

run-dev-attach-local: | deprecation-warning
	CONTEXT="dev" docker compose -f dev/docker-compose.dev.yml -f dev/dc.local.yml exec backend ./entrypoint.sh bash --rcfile .bashrc

run-dev-local run-bash-local: | deprecation-warning start-dev-local dev-attach-local


# Build and run development container. Additionally run OpenTelemetry services

start-dev-otel: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml -f dev/dc.otel.yml up --build --detach

start-dev-attach-otel start-dev-interactive-otel: | deprecation-warning
	CONTEXT="dev" USER_ID=$$(id -u $${USER}) GROUP_ID=$$(id -g $${USER}) docker compose -f dev/docker-compose.dev.yml -f dev/dc.otel.yml up --build

stop-dev-otel: | deprecation-warning
	CONTEXT="dev" docker compose -f dev/docker-compose.dev.yml -f dev/dc.otel.yml down --volumes

run-dev-attach-otel: | deprecation-warning
	CONTEXT="dev" docker compose -f dev/docker-compose.dev.yml -f dev/dc.otel.yml exec backend ./entrypoint.sh bash --rcfile .bashrc

run-dev-otel run-bash-otel: | deprecation-warning start-dev-otel dev-attach-otel

rebuild-dev: | deprecation-warning
	docker build . --tag=openslides-backend-dev --no-cache --build-arg CONTEXT=dev

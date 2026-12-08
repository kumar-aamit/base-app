SHELL := /bin/bash
VENV := .venv
PY := $(VENV)/bin/python
LOAD_ENV := set -a; [ -f lab.env ] && . ./lab.env; set +a

.PHONY: dev check wait smoke ship restore

$(PY): platform/requirements.txt platform/requirements-dev.txt
	python3.12 -m venv $(VENV)
	$(PY) -m pip install -q -r platform/requirements-dev.txt
	touch $(PY)

## Run the app on this machine with live reload against the model endpoints in lab.env; needs a terminal (DEV_FORCE=1 skips that test)
dev: $(PY)
	@if [ ! -t 0 ] && [ "$(DEV_FORCE)" != 1 ]; then \
		echo "make dev: this starts a server that never exits and is for a person at a terminal; make check already runs every example and make smoke checks the live app"; \
		exit 0; \
	fi; \
	$(LOAD_ENV); PYTHONPATH=platform APP_DIR=app $(PY) -m uvicorn baseapp.main:app \
		--port $${APP_PORT:-8742} --reload --reload-dir app --reload-include '*.yaml' --reload-include '*.md'

## Validate app/ and run every example against the mock model; run before every push
check: $(PY)
	@PYTHONPATH=platform APP_DIR=app PLATFORM_DIR=platform $(PY) -m baseapp.check

## Wait for the Gitea build and deploy of the commit you just pushed; prints the version and the app URL
wait: $(PY)
	@$(LOAD_ENV); PYTHONPATH=platform $(PY) -m baseapp.wait

## Run every example of each screen against the deployed app (SMOKE_FIRST=1: only the first); skips if unreachable
smoke: $(PY)
	@$(LOAD_ENV); PYTHONPATH=platform $(PY) -m baseapp.smoke

## The whole loop: check, commit app/ with MSG, push, wait and smoke, then one summary; run it in the foreground
ship: $(PY)
	@$(LOAD_ENV); PYTHONPATH=platform APP_DIR=app PLATFORM_DIR=platform $(PY) -u -m baseapp.ship

## Replace app/ with a checkpoint (TO=trade-ticket-2; without TO it lists them), then run make ship
restore: $(PY)
	@$(LOAD_ENV); PYTHONPATH=platform APP_DIR=app PLATFORM_DIR=platform $(PY) -u -m baseapp.restore

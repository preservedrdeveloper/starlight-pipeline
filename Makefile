PYTHON ?= python3
PORT ?= 8765
VENV ?= .venv
PY := $(VENV)/bin/python
RUFF := $(VENV)/bin/ruff
SRC := src tests examples

.DEFAULT_GOAL := help
.PHONY: help setup format lint test test-ui demo benchmark build check web drive-auth clean
help:
	@echo "make setup | lint | format | test | test-ui | demo | benchmark | build | check | drive-auth | web [PORT=8765] | clean"

$(PY):
	$(PYTHON) -m venv $(VENV)

$(VENV)/.ready: pyproject.toml $(PY)
	$(PY) -m pip install -e '.[web,dev]'
	@touch $@

setup: $(VENV)/.ready

format: setup
	$(RUFF) check --fix $(SRC)
	$(RUFF) format $(SRC)

lint: setup
	$(RUFF) check $(SRC)
	$(RUFF) format --check $(SRC)
	@for file in src/starlight/web/static/*.js; do node --check "$$file" || exit 1; done

test: setup
	$(PY) -m unittest discover -s tests -v
	node --test tests/*.test.mjs

$(VENV)/.ui: $(VENV)/.ready
	$(PY) -m pip install -e '.[ui]'
	@touch $@

test-ui: $(VENV)/.ui
	$(PY) tests/browser_smoke.py

demo: setup
	$(PY) tests/demo_advisor.py

benchmark: setup
	$(PY) tests/benchmark_stack.py $(BENCH_ARGS)

build: setup
	$(PY) -m build
	$(PY) -m twine check --strict dist/starlight_pipeline-*.whl dist/starlight_pipeline-*.tar.gz

check: lint test build

drive-auth: setup
	$(PY) -m starlight.publishing.auth

web: setup
	$(PY) -m starlight.web --port $(PORT)

clean:
	rm -rf build dist src/starlight_pipeline.egg-info .ruff_cache

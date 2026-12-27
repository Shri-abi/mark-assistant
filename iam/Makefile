VENV := .venv/bin
PYTHON := $(VENV)/python

.PHONY: help deps test lint format-check type security dependency-audit check check-all

help:
	@echo "MARK IAM development commands"
	@echo "  make -j4 check      Run tests, lint, typing and Bandit in parallel"
	@echo "  make -j5 check-all  Also query the dependency vulnerability audit"
	@echo "  make test           Run the test suite"
	@echo "  make dependency-audit  Audit installed dependencies"

deps:
	$(VENV)/pip check

test:
	$(VENV)/pytest -q

lint:
	$(VENV)/ruff check src tests migrations

format-check:
	$(VENV)/ruff format --check src tests migrations

type:
	$(VENV)/mypy src migrations

security:
	$(VENV)/bandit -q -r src

dependency-audit:
	$(VENV)/pip-audit --local

check: test lint format-check type security

check-all: check deps dependency-audit

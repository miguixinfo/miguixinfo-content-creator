.PHONY: check contracts media-guard
.DEFAULT_GOAL := check

PYTHON ?= uv run --locked python

# Exactly what the `contracts` CI job runs: fails if `schemas/` differs from the code.
contracts:
	$(PYTHON) scripts/check_contracts.py schemas

# The `media-guard` CI job, over origin/main..HEAD when run locally.
media-guard:
	$(PYTHON) scripts/media_guard.py

# What the `python` CI job runs; it includes the `contracts` job.
# lint-imports goes first, so that a forbidden import is reported by its contract name.
check:
	uv sync --locked
	uv run --locked lint-imports --no-cache
	uv run --locked ruff format --check src tests scripts
	uv run --locked ruff check src tests scripts
	uv run --locked mypy
	$(MAKE) contracts
	$(MAKE) media-guard
	uv run --locked pytest --cov --cov-report=term-missing --cov-report=json:coverage/coverage.json
	uv run --locked python scripts/check_coverage.py coverage/coverage.json

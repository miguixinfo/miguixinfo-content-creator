.PHONY: check

# Exactly what the `python` CI job runs.
# lint-imports goes first, so that a forbidden import is reported by its contract name.
check:
	uv sync --locked
	uv run --locked lint-imports --no-cache
	uv run --locked ruff format --check src tests scripts
	uv run --locked ruff check src tests scripts
	uv run --locked mypy
	uv run --locked pytest --cov --cov-report=term-missing --cov-report=json:coverage/coverage.json
	uv run --locked python scripts/check_coverage.py coverage/coverage.json

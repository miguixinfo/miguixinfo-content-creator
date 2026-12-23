.PHONY: check

# Exactly what the `python` CI job runs.
check:
	uv sync --locked
	uv run --locked ruff format --check src tests scripts
	uv run --locked ruff check src tests scripts
	uv run --locked mypy
	uv run --locked pytest --cov --cov-report=term-missing

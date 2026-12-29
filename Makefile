.PHONY: check contracts media-guard gitleaks hooks studio render-tests dashboard
.DEFAULT_GOAL := check

PYTHON ?= uv run --locked python

# Exactly what the `contracts` CI job runs: fails if `schemas/` differs from the code, a skill
# of ours is broken, one of others is not pinned or an integration breaks its contract.
contracts:
	$(PYTHON) scripts/check_contracts.py schemas
	$(PYTHON) -m mcc.cli.wiring --human skills lint
	$(PYTHON) -m mcc.cli.wiring --human integrations validate

# The `media-guard` CI job, over origin/main..HEAD when run locally.
media-guard:
	$(PYTHON) scripts/media_guard.py

# Pinned gitleaks in .venv/bin; downloads only if it is missing or another version.
gitleaks:
	$(PYTHON) -m scripts.install_gitleaks

# One order to set up the local guards.
hooks:
	uv sync --locked --inexact
	$(MAKE) gitleaks
	uv run --locked lefthook install

# What the `studio` CI job runs: the compositions in a real Chrome, with the network blocked.
# It needs `npm ci --ignore-scripts --prefix studio`, Node >= 22.19 and Chrome (MCC_CHROME_PATH, or the usual places).
studio:
	uv run --locked pytest -m chrome tests/chrome

# Real renders with HyperFrames. They need what `studio` needs and also ffmpeg and ffprobe.
# The `studio` CI job runs them too.
render-tests:
	uv run --locked pytest -m render tests/render

# The panel (`dashboard/`): install, style, types, unit and contract tests, build, and a smoke test
# and browser tests of what it builds. It needs Node >= 22.22.2, ffmpeg and the Chromium of
# Playwright (or another Chrome in MCC_E2E_CHROME), and it launches the real `mcc` of this
# repository. `make check` does not run it, so that the Python job needs no Node.
dashboard:
	uv sync --locked --inexact
	npm ci --ignore-scripts --prefix dashboard
	npm run lint --prefix dashboard
	npm run format:check --prefix dashboard
	npm run test:coverage --prefix dashboard
	npm run test:contract --prefix dashboard
	npm run build --prefix dashboard
	npm run test:smoke --prefix dashboard
	npm run test:e2e --prefix dashboard

# What the `python` CI job runs; it includes the `contracts` job.
# lint-imports goes first, so that a forbidden import is reported by its contract name.
# `--inexact` keeps an installed extra (`review`): a sync would remove it after every check.
check:
	uv sync --locked --inexact
	$(MAKE) gitleaks
	uv run --locked lint-imports --no-cache
	uv run --locked ruff format --check src tests scripts integrations .claude/hooks
	uv run --locked ruff check src tests scripts integrations .claude/hooks
	uv run --locked mypy
	$(MAKE) contracts
	$(MAKE) media-guard
	uv run --locked pytest -n auto --dist worksteal --cov --cov-report=term-missing --cov-report=json:coverage/coverage.json
	uv run --locked python scripts/check_coverage.py coverage/coverage.json

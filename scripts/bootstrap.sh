#!/usr/bin/env bash
# Set up a new machine (Linux or macOS) to develop, and end with `mcc doctor` (E01-REQ-12.7).
# Usage: scripts/bootstrap.sh
set -euo pipefail

cd "$(dirname "$0")/.."

# git, make and uv are installed by hand; the rest is installed below.
for tool in git make; do
  if ! command -v "$tool" >/dev/null; then
    echo "bootstrap: falta $tool. En Linux: sudo apt-get install -y $tool. En macOS: xcode-select --install." >&2
    exit 7
  fi
done

# uv is never installed from here: that would run remote code nobody has checked.
# Same version as UV_VERSION in src/mcc/shared/wiring.py.
UV_VERSION=0.11.32
if ! command -v uv >/dev/null; then
  printf '%s\n' \
    "bootstrap: falta uv. Instálalo con una de estas opciones y vuelve a ejecutar este script:" \
    "  macOS: brew install uv" \
    "  Linux o macOS: pipx install uv==$UV_VERSION" \
    "  Instalador versionado: descarga https://astral.sh/uv/$UV_VERSION/install.sh," \
    "  revísalo y ejecútalo a mano." >&2
  exit 7
fi

# Python and the dependencies, the pinned gitleaks and the git hooks. To stderr, so that
# stdout only carries the document of the doctor.
make hooks >&2

# The packages of the studio (`mcc video compose` and its tests in Chrome). Node is installed
# by hand; without it everything else works, so it only warns.
if command -v npm >/dev/null; then
  # No package of the studio needs to run code when installed.
  npm ci --ignore-scripts --prefix studio >&2 || echo "bootstrap: no se han instalado las dependencias de studio/" >&2
else
  echo "bootstrap: falta Node 22.19 o más; studio/ queda sin dependencias" >&2
fi

# The model that listens to the voices (`mcc voice review`): the extra and about 430 MB, from
# GitHub, with its SHA-256 checked. Without it everything else works, so a failure only warns.
# `make check` keeps it; a `uv sync` without `--inexact` removes it.
if uv sync --locked --extra review >&2; then
  uv run --locked python -m scripts.review_model >&2 || echo "bootstrap: sigue sin el modelo de revisión" >&2
else
  echo "bootstrap: no se puede instalar el extra review" >&2
fi

exec uv run --locked mcc doctor

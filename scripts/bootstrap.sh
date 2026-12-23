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

exec uv run --locked mcc doctor

#!/usr/bin/env bash
# Set up a new machine (Linux or macOS) to develop, and end with `mcc doctor` (E01-REQ-12.7).
# Usage: scripts/bootstrap.sh
set -euo pipefail

cd "$(dirname "$0")/.."

# git and make come from the system; the rest is installed below.
for tool in git make; do
  if ! command -v "$tool" >/dev/null; then
    echo "bootstrap: falta $tool. En Linux: sudo apt-get install -y $tool. En macOS: xcode-select --install." >&2
    exit 7
  fi
done

if ! command -v uv >/dev/null; then
  echo "bootstrap: instalando uv" >&2
  curl -LsSf https://astral.sh/uv/install.sh | sh >&2
  export PATH="$HOME/.local/bin:$PATH"
fi

# Python and the dependencies, the pinned gitleaks and the git hooks. To stderr, so that
# stdout only carries the document of the doctor.
make hooks >&2

exec uv run --locked mcc doctor

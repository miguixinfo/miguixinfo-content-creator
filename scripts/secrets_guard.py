"""Look for secrets in what is staged, with gitleaks. Without gitleaks the commit fails.

Usage, from the repository root: python -m scripts.secrets_guard
"""

import shutil
import subprocess
import sys
from pathlib import Path

# Where `make hooks` leaves the pinned version.
LOCAL = Path(".venv/bin/gitleaks")


def find_gitleaks() -> str | None:
    return shutil.which(LOCAL.resolve()) or shutil.which("gitleaks")


def main() -> int:
    gitleaks = find_gitleaks()
    if gitleaks is None:
        print(
            "secrets: falta gitleaks, no se puede buscar secretos. "
            "Instálalo con `make hooks` (o `make gitleaks`) y repite el commit.",
            file=sys.stderr,
        )
        return 1
    # --verbose names the file of each finding; --redact hides the secret itself.
    command = [gitleaks, "git", "--staged", "--redact", "--verbose", "--no-banner"]
    return subprocess.run(command, check=False).returncode


if __name__ == "__main__":
    sys.exit(main())

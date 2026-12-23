"""Install the pinned gitleaks release in .venv/bin, after checking its SHA-256.

Usage, from the repository root: python -m scripts.install_gitleaks
To upgrade, change VERSION and copy the hashes from the release's checksums file.
"""

import hashlib
import io
import platform
import subprocess
import sys
import tarfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

VERSION = "8.30.1"
TARGET = Path(".venv/bin/gitleaks")
URL = "https://github.com/gitleaks/gitleaks/releases/download"
# (system, machine): (name in the release, SHA-256 of the archive)
RELEASES: dict[tuple[str, str], tuple[str, str]] = {
    ("Darwin", "arm64"): (
        "darwin_arm64",
        "b40ab0ae55c505963e365f271a8d3846efbc170aa17f2607f13df610a9aeb6a5",
    ),
    ("Darwin", "x86_64"): (
        "darwin_x64",
        "dfe101a4db2255fc85120ac7f3d25e4342c3c20cf749f2c20a18081af1952709",
    ),
    ("Linux", "aarch64"): (
        "linux_arm64",
        "e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080",
    ),
    ("Linux", "x86_64"): (
        "linux_x64",
        "551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb",
    ),
}


class InstallError(Exception):
    pass


def download(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as response:
        data: bytes = response.read()
    return data


def installed(target: Path) -> bool:
    try:
        done = subprocess.run([target.resolve(), "version"], capture_output=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return False
    return done.stdout.decode(errors="replace").strip().removeprefix("v") == VERSION


def install(target: Path, fetch: Callable[[str], bytes] = download) -> None:
    key = (platform.system(), platform.machine())
    if key not in RELEASES:
        raise InstallError(f"no hay versión fijada para {key[0]} {key[1]}")
    asset, expected = RELEASES[key]
    url = f"{URL}/v{VERSION}/gitleaks_{VERSION}_{asset}.tar.gz"
    try:
        archive = fetch(url)
    except OSError as error:
        raise InstallError(f"no se puede descargar {url}: {error}") from error
    if hashlib.sha256(archive).hexdigest() != expected:
        raise InstallError(f"la suma SHA-256 de {url} no coincide con la fijada")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        member = tar.extractfile("gitleaks")
        if member is None:
            raise InstallError("el archivo descargado no contiene gitleaks")
        binary = member.read()
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(f"{target.name}.partial")
    partial.write_bytes(binary)
    partial.chmod(0o755)
    partial.replace(target)


def main() -> int:
    if installed(TARGET):
        return 0
    try:
        install(TARGET)
    except InstallError as error:
        print(f"gitleaks: {error}", file=sys.stderr)
        return 1
    print(f"gitleaks {VERSION} instalado en {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

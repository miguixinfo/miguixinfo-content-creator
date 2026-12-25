"""A stand-in for rclone over local folders, for tests: no network and no copy.

The script reads its behaviour from `fake.json` next to it, because `mcc` runs rclone with a
minimal environment, and notes every command line and environment in `calls.jsonl`.
"""

import json
import sys
from pathlib import Path
from typing import Any

_SCRIPT = """
import hashlib, json, os, sys
from pathlib import Path

here = Path(__file__).resolve().parent
config = json.loads((here / "fake.json").read_text(encoding="utf-8"))
args = sys.argv[1:]
with (here / "calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "env": sorted(os.environ)}) + "\\n")
command = args[0]


def fail(code, text="boom"):
    sys.stderr.write(text + "\\n")
    sys.exit(code)


if command == "version":
    print("rclone " + config["version"])
elif command == "config":
    print("Configuration file is stored at:")
    print(config["config_file"])
elif command == "listremotes":
    for name, remote in config["remotes"].items():
        print(f"{name}:    {remote['type']}")
else:
    name, _, path = args[args.index("--") + 1].partition(":")
    root = Path(config["remotes"][name]["root"])
    target = root / path
    failure = config.get("fail", {}).get(command)
    if failure and failure.get("match", "") in path:
        if failure.get("partial"):
            sys.stdout.write('[\\n{"Path":"a.txt","Name":"a.txt","Size":1,"IsDir":false},\\n')
        fail(failure["code"], failure.get("stderr", "boom"))
    if command == "cat":
        if not target.is_file():
            fail(3, "directory not found")
        content = target.read_bytes()
        for arg in args:
            if arg.startswith("--count="):
                content = content[: int(arg.split("=")[1])]
        sys.stdout.buffer.write(content)
    elif command == "lsjson":
        if config.get("output") is not None and "--dirs-only" not in args:
            sys.stdout.write(config["output"])
            sys.exit(0)
        if not target.is_dir():
            fail(3, "directory not found")
        entries = []
        found = target.rglob("*") if "--recursive" in args else target.iterdir()
        for file in sorted(found):
            relative = file.relative_to(target).as_posix()
            if "--dirs-only" in args:
                if file.is_dir():
                    entries.append({"Path": relative, "Name": file.name, "IsDir": True})
            elif file.is_file():
                content = file.read_bytes()
                entry = {"Path": relative, "Name": file.name, "Size": len(content), "IsDir": False}
                if relative not in config.get("no_hash", []):
                    entry["Hashes"] = {"sha256": hashlib.sha256(content).hexdigest()}
                entries.append(entry)
                if relative in config.get("twice", []):
                    entries.append(entry)
        print(json.dumps(entries + config.get("extra", [])))
    else:
        fail(99, "not a read-only command")
"""


class FakeRclone:
    def __init__(self, folder: Path, remote_root: Path) -> None:
        self.folder = folder
        self.root = remote_root
        folder.mkdir(parents=True, exist_ok=True)
        remote_root.mkdir(parents=True, exist_ok=True)
        script = folder / "rclone"
        script.write_text(f"#!{sys.executable}\n{_SCRIPT}", encoding="utf-8")
        script.chmod(0o755)
        self.configure(
            version="v1.76.1",
            remotes={"mccdrive": {"type": "drive", "root": str(remote_root)}},
            config_file=str(folder / "rclone-settings"),
        )

    def configure(self, **changes: Any) -> None:
        file = self.folder / "fake.json"
        config = json.loads(file.read_text("utf-8")) if file.exists() else {}
        file.write_text(json.dumps(config | changes), encoding="utf-8")

    def calls(self) -> list[list[str]]:
        return [call["args"] for call in self._log()]

    def environments(self) -> list[list[str]]:
        return [call["env"] for call in self._log()]

    def _log(self) -> list[dict[str, Any]]:
        file = self.folder / "calls.jsonl"
        if not file.exists():
            return []
        return [json.loads(line) for line in file.read_text("utf-8").splitlines()]

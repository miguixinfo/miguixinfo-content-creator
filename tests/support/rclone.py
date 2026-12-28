"""A stand-in for rclone over local folders, for tests: no network and no copy.

The script reads its behaviour from `fake.json` next to it, because `mcc` runs rclone with a
minimal environment, and notes every command line and the names of its environment in
`calls.jsonl`. As rclone does, it takes remotes from `RCLONE_CONFIG_<NAME>_*` variables too.
"""

import json
import shutil
import sys
from pathlib import Path
from typing import Any

_SCRIPT = """
import hashlib, json, os, re, sys, time
from pathlib import Path

here = Path(__file__).resolve().parent
config = json.loads((here / "fake.json").read_text(encoding="utf-8"))
args = sys.argv[1:]
with (here / "calls.jsonl").open("a", encoding="utf-8") as log:
    log.write(json.dumps({"args": args, "env": sorted(os.environ)}) + "\\n")
command = args[0]


def fail(code, text="boom"):
    # A real rclone may write a key on stderr.
    if config.get("leak"):
        text += "".join(v for n, v in os.environ.items() if n.startswith("RCLONE_CONFIG_"))
    sys.stderr.write(text + "\\n")
    sys.exit(code)


def remote_of(name):
    # A variable weighs more than the file, and finds the name whatever its case.
    prefix = "RCLONE_CONFIG_" + name.upper() + "_"
    kind = os.environ.get(prefix + "TYPE")
    if kind is None:
        if name not in config["remotes"]:
            fail(1, "didn't find section in config file")
        return config["remotes"][name]
    if kind == "drive" and prefix + "TOKEN" not in os.environ:
        fail(1, "empty token found")
    return {"type": kind, "root": config["env_root"]}


if command == "version":
    print("rclone " + config["version"])
elif command == "config":
    print("Configuration file is stored at:")
    print(config["config_file"])
elif command == "listremotes":
    failure = config.get("fail", {}).get(command)
    if failure:
        fail(failure["code"])
    listed = {}
    for variable, value in os.environ.items():
        match = re.match(r"^RCLONE_CONFIG_(.*?)_TYPE$", variable)
        if match:
            listed[match[1].lower()] = value
    for name, remote in config["remotes"].items():
        listed.setdefault(name, remote["type"])
    for name, kind in listed.items():
        print(f"{name}:    {kind}")
else:
    where = args[args.index("--") + (2 if command == "copyto" else 1)]
    name, _, path = where.partition(":")
    root = Path(remote_of(name)["root"])
    target = root / path
    for hook in config.get("hooks", []):
        if hook["command"] == command and hook["match"] in path and not hook.get("done"):
            if hook.get("skip"):
                hook["skip"] -= 1
            else:
                hook["done"] = True
                for file, text in hook.get("write", {}).items():
                    Path(file).parent.mkdir(parents=True, exist_ok=True)
                    Path(file).write_bytes(text.encode("utf-8"))
                for file in hook.get("remove", []):
                    Path(file).unlink()
                # From this call on, the fake behaves otherwise.
                config.update(hook.get("configure", {}))
                if "hang" in hook:
                    # Says who it is, and may leave a helper behind, as a wrapper would.
                    pids = [os.getpid()]
                    if hook.get("helper"):
                        # Only here: every call pays for what is imported at the top.
                        import subprocess

                        quiet = subprocess.DEVNULL
                        sleeper = [sys.executable, "-c", "import time; time.sleep(60)"]
                        helper = subprocess.Popen(
                            sleeper, stdout=quiet, stderr=quiet, close_fds=False
                        )
                        pids.append(helper.pid)
                    (here / "fake.json").write_text(json.dumps(config), encoding="utf-8")
                    Path(hook["hang"] + ".part").write_text(json.dumps(pids))
                    os.replace(hook["hang"] + ".part", hook["hang"])
                    time.sleep(60)
                    sys.exit(1)
                if hook.get("kill"):
                    (here / "fake.json").write_text(json.dumps(config), encoding="utf-8")
                    os.kill(os.getppid(), 9)
                    sys.exit(1)
            (here / "fake.json").write_text(json.dumps(config), encoding="utf-8")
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
    elif command == "deletefile":
        # As measured with Drive: code 4 if it is not there; of two with one name, one goes.
        if not target.is_file():
            fail(4, "object not found")
        flags = [a for a in args if a.startswith("--drive-use-trash=")]
        used = flags[-1].endswith("=true") if flags else config.get("use_trash", True)
        if used:
            kept = here / "trash" / target.relative_to(root)
            kept.parent.mkdir(parents=True, exist_ok=True)
            kept.write_bytes(target.read_bytes())
        twice = [t for t in config.get("twice", []) if path.endswith("/" + t)]
        if twice:
            config["twice"].remove(twice[0])
            (here / "fake.json").write_text(json.dumps(config), encoding="utf-8")
        elif not config.get("keeps"):
            target.unlink()
        if config.get("fail_after") and config["fail_after"]["match"] in path:
            fail(config["fail_after"].get("code", 1))
        after = config.get("kill_after")
        if after and after in path:
            os.kill(os.getppid(), 9)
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
    elif command == "copyto":
        source = Path(args[args.index("--") + 1])
        other, _, rest = args[args.index("--") + 2].partition(":")
        target = Path(remote_of(other)["root"]) / rest
        failure = config.get("fail", {}).get("upload")
        content = source.read_bytes()
        immutable = "--immutable" in args and not config.get("ignore_immutable")
        if target.is_file() and immutable and target.read_bytes() != content:
            fail(1, "immutable file modified")
        for arg in args:
            if arg.startswith("--backup-dir=") and target.is_file():
                kept = arg.partition("=")[2].partition(":")[2]
                backup = Path(remote_of(other)["root"]) / kept / target.name
                if config.get("no_backup"):
                    target.unlink()
                else:
                    backup.parent.mkdir(parents=True, exist_ok=True)
                    target.rename(backup)
        if failure and failure["match"] in rest:
            fail(failure.get("code", 1), failure.get("stderr", "boom"))
        target.parent.mkdir(parents=True, exist_ok=True)
        if config.get("corrupt") and config["corrupt"] in rest:
            content = content[:-1] + b"?"
        target.write_bytes(content)
        after = config.get("kill_after")
        if after and after in rest:
            os.kill(os.getppid(), 9)
    else:
        fail(99, "not a command that mcc may use")
"""


def kills_its_caller(path: str) -> bool:
    """Whether the `rclone` found in `path` is a fake that is told to kill whoever runs it."""
    found = shutil.which("rclone", path=path)
    file = Path(found).with_name("fake.json") if found else None
    if file is None or not file.is_file():
        return False
    config = json.loads(file.read_text(encoding="utf-8"))
    hooks = config.get("hooks", [])
    return bool(config.get("kill_after")) or any(
        hook.get("kill") and not hook.get("done") for hook in hooks
    )


class FakeRclone:
    def __init__(self, folder: Path, remote_root: Path) -> None:
        self.folder = folder
        self.root = remote_root
        folder.mkdir(parents=True, exist_ok=True)
        remote_root.mkdir(parents=True, exist_ok=True)
        script = folder / "rclone"
        script.write_text(f"#!{sys.executable} -IS\n{_SCRIPT}", encoding="utf-8")
        script.chmod(0o755)
        self.configure(
            version="v1.76.1",
            remotes={"mccdrive": {"type": "drive", "root": str(remote_root)}},
            config_file=str(folder / "rclone-settings"),
            env_root=str(remote_root),
        )

    def configure(self, **changes: Any) -> None:
        file = self.folder / "fake.json"
        config = json.loads(file.read_text("utf-8")) if file.exists() else {}
        file.write_text(json.dumps(config | changes), encoding="utf-8")

    @property
    def trash(self) -> Path:
        """What `deletefile` sent to the trash, by its path in the remote."""
        return self.folder / "trash"

    def calls(self) -> list[list[str]]:
        return [call["args"] for call in self._log()]

    def environments(self) -> list[list[str]]:
        return [call["env"] for call in self._log()]

    def _log(self) -> list[dict[str, Any]]:
        file = self.folder / "calls.jsonl"
        if not file.exists():
            return []
        return [json.loads(line) for line in file.read_text("utf-8").splitlines()]

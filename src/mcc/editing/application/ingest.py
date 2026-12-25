"""`mcc media ingest --execute`: each clip is copied, read back and only then recorded, or
recorded where it is with `--reference` (E07-REQ-01.2 to 01.8, 02 and 02.2).

The source is only read. The inventory is saved after every clip, so that a repeated order
takes only what is missing.
"""

from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Final

from mcc.editing.application.library import (
    ClipFailed,
    Document,
    OpenLibrary,
    ProjectLibrary,
    Staged,
)
from mcc.editing.application.plan import (
    CHAPTER_MISSING,
    Planning,
    Scan,
    SourceFolder,
    clip_record,
)
from mcc.editing.domain.intake import (
    Clip,
    Found,
    clip_sha256,
    group_clips,
    is_utf8,
    name_key,
    numbered,
    printable,
)
from mcc.shared.api import (
    NOT_ENOUGH_SPACE,
    ORIGINAL_MISSING,
    SOURCE_FOLDER_INVALID,
    VOLUME_UNKNOWN,
    Actor,
    CommandError,
    CommandResult,
    WarningInfo,
)
from mcc.workspace.api import FootageSite, ProjectChange

# What is left free on the disk of the store (E07-REQ-01.6).
FREE_MARGIN_BYTES: Final = 5_000_000_000
TRUNCATED: Final = "truncated"
DUPLICATE: Final = "duplicate"
SOURCE_CHANGED: Final = "source_changed"
# A file that is not registered for a reason that another run may not have.
_FAILURES: Final = frozenset(
    {TRUNCATED, SOURCE_CHANGED, "unreadable", "copy_mismatch", "write_failed", "no_space"}
)


@dataclass(frozen=True)
class Order:
    project_id: str
    folder: str
    batch: str | None
    volume: str | None
    actor: Actor
    request_id: str


@dataclass
class _Run:
    """The state of one execution."""

    source: SourceFolder
    scan: Scan
    store: ProjectLibrary
    volume: str | None
    # Of a referenced folder, from the root of its volume; empty or ending in `/`.
    prefix: str
    inventories: dict[str, Document]
    saved: Document | None
    assets: list[Document]
    left_out: dict[str, Document]
    # SHA-256 of the files of the source read so far.
    hashes: dict[str, str] = field(default_factory=dict)
    copied_bytes: int = 0
    changed: bool = False
    warnings: list[WarningInfo] = field(default_factory=list)

    def registered(self) -> Iterator[tuple[str, Document]]:
        for batch_id, document in self.inventories.items():
            if batch_id != self.scan.batch_id:
                yield from ((batch_id, asset) for asset in document["assets"])
        yield from ((self.scan.batch_id, asset) for asset in self.assets)

    def taken(self) -> set[str]:
        """The names of the copies that the batch already records."""
        return {
            name_key(f.get("stored_as") or f["path"])
            for asset in self.assets
            if asset["storage"] == "copied"
            for f in asset["files"]
        }


@dataclass(frozen=True)
class Ingest:
    planning: Planning
    opening: OpenLibrary
    new_asset_id: Callable[[], str]
    note: Callable[[str, ProjectChange], tuple[WarningInfo, ...]]

    def check_volume(self, site: FootageSite, name: str) -> str:
        """The folder of a configured and mounted volume."""
        root = site.volumes.get(name)
        if root is None:
            raise CommandError(
                VOLUME_UNKNOWN,
                "Ese volumen no está en la configuración de esta máquina.",
                "Añádelo en `[volumes]` de `config.toml`: nombre y carpeta.",
            )
        if not root.is_dir():
            raise CommandError(
                ORIGINAL_MISSING,
                "El volumen no está montado.",
                "Conecta el disco y repite la orden.",
                details={"volume": name},
            )
        return str(root.resolve())

    def plan(self, order: Order) -> CommandResult:
        if order.volume is not None:
            site = self.planning.admit(order.project_id, order.batch)
            root = self.check_volume(site, order.volume)
            with self.planning.source(order.folder) as source:
                _prefix(source.path, root)
        return self.planning.plan(order.project_id, order.folder, order.batch)

    def execute(self, order: Order) -> CommandResult:
        site = self.planning.admit(order.project_id, order.batch)
        root = None if order.volume is None else self.check_volume(site, order.volume)
        with self.planning.source(order.folder) as source:
            prefix = "" if root is None else _prefix(source.path, root)
            scan = self.planning.scan(site, source, order.batch)
            with self.opening(order.project_id, writes=True) as store:
                run = self._start(source, scan, store, order.volume, prefix)
                self._take(run)
                self._save(run)
        warnings = run.warnings + _summary(run)
        if run.changed:
            before = run.inventories.get(run.scan.batch_id, {}).get("assets", [])
            warnings += self.note(
                order.project_id,
                ProjectChange(
                    "footage.ingested",
                    run.scan.batch_id,
                    str(len(before)),
                    str(len(run.assets)),
                    order.actor,
                    order.request_id,
                ),
            )
        return _result(run, warnings)

    def _start(
        self,
        source: SourceFolder,
        scan: Scan,
        store: ProjectLibrary,
        volume: str | None,
        prefix: str,
    ) -> _Run:
        inventories = store.inventories.read_all()
        previous = inventories.get(scan.batch_id)
        seen = {f.path for f in scan.found} | {s.path for s in scan.skipped}
        kept = [] if previous is None else previous["skipped"]
        left_out = {e["path"]: e for e in kept if e["path"] not in seen}
        left_out |= {s.path: {"path": s.path, "reason": s.reason} for s in scan.skipped}
        assets = [] if previous is None else list(previous["assets"])
        return _Run(
            source, scan, store, volume, prefix, inventories, previous, assets, left_out
        )  # fmt: skip

    def _take(self, run: _Run) -> None:
        # A cut file is never registered; without it a recording has a gap.
        healthy = []
        for found in run.scan.found:
            if found.completeness == TRUNCATED:
                _leave(run, [found], TRUNCATED)
            else:
                healthy.append(found)
        clips = group_clips(healthy)
        if run.volume is None:
            run.store.library.sweep(run.scan.batch_id)
            self._require_space(run, clips)
        for clip in clips:
            try:
                self._clip(run, clip)
            except ClipFailed as failure:
                _leave(run, clip.files, failure.reason)

    def _require_space(self, run: _Run, clips: list[Clip]) -> None:
        """Before anything is copied, whether all that is missing fits (E07-REQ-01.6)."""
        sizes = Counter(f.size_bytes for clip in clips for f in clip.files)
        known = {asset["sha256"] for _, asset in run.registered()}
        needed = 0
        for clip in clips:
            try:
                hashes = self._known(run, clip, sizes)
                if None not in hashes:
                    sha = clip_sha256([h for h in hashes if h is not None])
                    if sha in known:
                        continue
                    known.add(sha)
                needed += sum(
                    f.size_bytes
                    for f, said in zip(clip.files, hashes, strict=True)
                    if said is None or self._copy_of(run, f, said, run.taken()) is None
                )
            except ClipFailed:
                # It is told when its turn comes.
                continue
        free = run.store.library.free_bytes()
        if needed and free - needed < FREE_MARGIN_BYTES:
            raise CommandError(
                NOT_ENOUGH_SPACE,
                f"Los clips no caben: hacen falta {needed} bytes dejando "
                f"{FREE_MARGIN_BYTES} libres, y hay {free} libres.",
                "Libera espacio en el disco del almacén o usa `--reference`.",
                details={
                    "needed_bytes": needed,
                    "free_bytes": free,
                    "margin_bytes": FREE_MARGIN_BYTES,
                },
            )

    def _known(self, run: _Run, clip: Clip, sizes: Counter[int]) -> list[str | None]:
        """The hashes of the files that may be already somewhere: only those of a size seen
        are read before copying."""
        registered = {f["size_bytes"] for _, a in run.registered() for f in a["files"]}
        said: list[str | None] = []
        for found in clip.files:
            may_be_there = (
                found.size_bytes in registered
                or sizes[found.size_bytes] > 1
                or run.store.library.size(f"{run.scan.batch_id}/{found.path}") == found.size_bytes
            )
            said.append(self._hash(run, found) if may_be_there else None)
        return said

    def _hash(self, run: _Run, found: Found) -> str:
        if found.path not in run.hashes:
            with _reading(run, found) as descriptor:
                said, size = run.source.digest(descriptor)
                if size != found.size_bytes:
                    raise ClipFailed(SOURCE_CHANGED)
            run.hashes[found.path] = said
        return run.hashes[found.path]

    def _copy_of(self, run: _Run, found: Found, sha256: str, taken: set[str]) -> str | None:
        """A verified copy that a cut run left without recording it."""
        number = 1
        while True:
            stored = numbered(found.path, number)
            path = f"{run.scan.batch_id}/{stored}"
            size = run.store.library.size(path)
            if name_key(stored) not in taken:
                if size is None:
                    return None
                if size == found.size_bytes and run.store.library.state(path, size, sha256) == "ok":
                    return stored
            number += 1

    def _clip(self, run: _Run, clip: Clip) -> None:
        if run.volume is not None:
            hashes = [self._hash(run, found) for found in clip.files]
            if not self._is_there(run, clip, hashes):
                self._record(run, clip, hashes, [run.prefix + f.path for f in clip.files], None)
            return
        sizes = Counter(f.size_bytes for f in clip.files)
        known = self._known(run, clip, sizes)
        if None not in known and self._is_there(run, clip, [h for h in known if h]):
            return
        self._copy(run, clip, known)

    def _is_there(self, run: _Run, clip: Clip, hashes: list[str]) -> bool:
        """Whether the clip is registered in the project, by its content (E07-REQ-01.7). What
        is registered elsewhere or under other names is said as a repeated file."""
        sha = clip_sha256(hashes)
        paths = [run.prefix + f.path for f in clip.files]
        same = [(b, a) for b, a in run.registered() if a["sha256"] == sha]
        if not same:
            return False
        for batch_id, asset in same:
            if (
                batch_id == run.scan.batch_id
                and [f["path"] for f in asset["files"]] == paths
                and asset["volume"] == run.volume
            ):
                self._check_copy(run, asset)
                return True
        for found in clip.files:
            entry = {
                "path": found.path,
                "reason": DUPLICATE,
                "duplicate_of": same[0][1]["asset_id"],
            }
            run.left_out[found.path] = entry
        return True

    def _check_copy(self, run: _Run, asset: Document) -> None:
        """A repeated order must not say that all is well over a copy that is gone."""
        if asset["storage"] != "copied":
            return
        for f in asset["files"]:
            path = f"{run.scan.batch_id}/{f.get('stored_as') or f['path']}"
            if run.store.library.size(path) != f["size_bytes"]:
                run.warnings.append(
                    WarningInfo(
                        "COPY_MISSING",
                        f"La copia registrada de «{printable(f['path'])}» falta o ha cambiado; "
                        "compruébalo con `mcc media verify`.",
                    )
                )

    def _copy(self, run: _Run, clip: Clip, known: list[str | None]) -> None:
        """Every file of the clip is copied and read back before any takes its name."""
        library, taken = run.store.library, run.taken()
        staged: list[tuple[Staged | None, str, str]] = []
        try:
            for found, said in zip(clip.files, known, strict=True):
                stored = None if said is None else self._copy_of(run, found, said, taken)
                if said is not None and stored is not None:
                    staged.append((None, said, stored))
                    continue
                if library.free_bytes() - found.size_bytes < FREE_MARGIN_BYTES:
                    raise ClipFailed("no_space")
                with _reading(run, found) as descriptor:
                    copy = library.stage(f"{run.scan.batch_id}/{found.path}", descriptor)
                    staged.append((copy, copy.sha256, found.path))
                    if copy.size_bytes != found.size_bytes or said not in (None, copy.sha256):
                        raise ClipFailed(SOURCE_CHANGED)
            hashes = [sha for _, sha, _ in staged]
            # A content already registered is known by now, and nothing takes a name.
            if self._is_there(run, clip, hashes):
                return
            names = []
            for found, (aside, sha, stored) in zip(clip.files, staged, strict=True):
                if aside is not None:
                    stored = self._place(run, aside, found, sha, taken)
                    run.copied_bytes += aside.size_bytes
                taken.add(name_key(stored))
                if not library.protect(f"{run.scan.batch_id}/{stored}"):
                    run.warnings.append(
                        WarningInfo(
                            "COPY_NOT_PROTECTED",
                            f"«{printable(stored)}» no se ha podido proteger contra escritura.",
                        )
                    )
                names.append(stored)
            self._record(run, clip, hashes, [f.path for f in clip.files], names)
        finally:
            for left, _, _ in staged:
                if left is not None:
                    library.discard(left)

    def _place(self, run: _Run, copy: Staged, found: Found, sha: str, taken: set[str]) -> str:
        number = 1
        while True:
            stored = numbered(found.path, number)
            if name_key(stored) not in taken:
                path = f"{run.scan.batch_id}/{stored}"
                if run.store.library.place(copy, path):
                    return stored
                if run.store.library.state(path, copy.size_bytes, sha) == "ok":
                    return stored
            number += 1

    def _record(
        self,
        run: _Run,
        clip: Clip,
        hashes: Sequence[str],
        paths: list[str],
        stored: list[str] | None,
    ) -> None:
        asset = clip_record(clip)
        for index, entry in enumerate(asset["files"]):
            entry |= {"path": paths[index], "sha256": hashes[index]}
            if stored is not None and stored[index] != paths[index]:
                entry["stored_as"] = stored[index]
        asset = {
            "asset_id": self.new_asset_id(),
            "storage": "referenced" if stored is None else "copied",
            "volume": run.volume,
            "sha256": clip_sha256(hashes),
            **asset,
        }
        run.assets.append(asset)
        for found in clip.files:
            run.left_out.pop(found.path, None)
        self._save(run)

    def _save(self, run: _Run) -> None:
        skipped = [run.left_out[path] for path in sorted(run.left_out)]
        previous = run.saved
        if previous is None and not run.assets and not skipped:
            return
        if previous is not None and (previous["assets"], previous["skipped"]) == (
            run.assets,
            skipped,
        ):
            return
        document = {
            "schema_version": 1,
            "revision": 1 if previous is None else previous["revision"] + 1,
            "batch_id": run.scan.batch_id,
            "assets": list(run.assets),
            "skipped": skipped,
        }
        run.store.inventories.write(document, previous)
        run.saved, run.changed = document, True


@contextmanager
def _reading(run: _Run, found: Found) -> Iterator[int]:
    """The file, open again and as it was when inspected, before and after what is done with
    it (E07-REQ-02.2)."""
    expected = run.scan.stamps[found.path]
    try:
        with run.source.open(found.path) as descriptor:
            if run.source.stamp(descriptor) != expected:
                raise ClipFailed(SOURCE_CHANGED)
            yield descriptor
            if run.source.stamp(descriptor) != expected:
                raise ClipFailed(SOURCE_CHANGED)
    except FileNotFoundError:
        raise ClipFailed(SOURCE_CHANGED) from None
    except OSError:
        raise ClipFailed("unreadable") from None


def _leave(run: _Run, files: Sequence[Found], reason: str) -> None:
    for found in files:
        run.left_out[found.path] = {"path": found.path, "reason": reason}


def _prefix(source: str, root: str) -> str:
    """Where the folder is within its volume. `root` may be reached through a link."""
    try:
        within = PurePosixPath(source).relative_to(PurePosixPath(root).as_posix()).as_posix()
    except ValueError:
        within = None
    if within is None or not is_utf8(within):
        raise CommandError(
            SOURCE_FOLDER_INVALID,
            "La carpeta de los clips no está dentro de ese volumen.",
            "Indica una carpeta del volumen de `--reference`.",
            details={"reason": "outside_volume"},
        )
    return "" if within == "." else f"{within}/"


def _summary(run: _Run) -> list[WarningInfo]:
    found = [
        WarningInfo(
            CHAPTER_MISSING,
            f"Falta algún capítulo de la grabación de «{printable(a['files'][0]['path'])}».",
        )
        for a in run.assets
        if a["warnings"]
    ]
    failed = sum(1 for entry in run.left_out.values() if entry["reason"] in _FAILURES)
    if failed:
        found.append(
            WarningInfo(
                "CLIPS_NOT_INGESTED",
                f"{failed} archivos no han entrado; mira sus motivos en `data.skipped`. "
                "No borres el origen.",
            )
        )
    return found


def _result(run: _Run, warnings: list[WarningInfo]) -> CommandResult:
    skipped = [run.left_out[path] for path in sorted(run.left_out)]
    total = sum(asset["size_bytes"] for asset in run.assets)
    data = {
        "batch_id": run.scan.batch_id,
        "changed": run.changed,
        "assets": run.assets,
        "skipped": skipped,
        "total_bytes": total,
        "copied_bytes": run.copied_bytes,
    }
    lines = [
        f"Tanda {run.scan.batch_id}: {len(run.assets)} clips registrados, {total} bytes; "
        f"{run.copied_bytes} copiados ahora."
    ]
    lines += [f"  fuera: {printable(e['path'])} ({e['reason']})" for e in skipped]
    return CommandResult(data=data, warnings=tuple(warnings), text="\n".join(lines), executed=True)

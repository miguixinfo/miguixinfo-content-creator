"""`mcc media ingest --execute`: each clip is copied, read back and only then recorded, or
recorded where it is with `--reference` (E07-REQ-01.2 to 01.8, 02 and 02.2).

The source is only read. The inventory is saved after every clip, so that a repeated order
takes only what is missing.

The owner may format the card on the word of this command: a file of the source counts as kept
only with a copy in the store that is verified now, and every other one is listed.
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
# The only files left out that are no clip. Any other reason, also a new one, is one.
_NOT_CLIPS: Final = frozenset({"audio_sidecar", "hidden", "low_res_copy", "photo", "thumbnail"})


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
    # Files of the source that have a verified copy in the store.
    covered: set[str] = field(default_factory=set)
    # Whether each copy looked at is verified.
    checked: dict[str, bool] = field(default_factory=dict)
    # What has already been warned about.
    warned: set[tuple[str, str]] = field(default_factory=set)
    copied_bytes: int = 0
    changed: bool = False
    warnings: list[WarningInfo] = field(default_factory=list)

    def registered(self) -> Iterator[tuple[str, Document]]:
        """Every asset of the project, with the folder of `library/raw/` of its copies."""
        for name, document in self.inventories.items():
            if name != self.scan.batch_id:
                yield from ((document["batch_id"], asset) for asset in document["assets"])
        yield from ((self.scan.batch_id, asset) for asset in self.assets)

    def taken(self, batch_id: str, without: Sequence[Document]) -> set[str]:
        """The names of the copies that a batch records, but for those of `without`."""
        ids = {asset["asset_id"] for asset in without}
        return {
            name_key(f.get("stored_as") or f["path"])
            for folder, asset in self.registered()
            if folder == batch_id and asset["storage"] == "copied" and asset["asset_id"] not in ids
            for f in asset["files"]
        }

    def warn(self, code: str, about: str, message: str) -> None:
        if (code, about) not in self.warned:
            self.warned.add((code, about))
            self.warnings.append(WarningInfo(code, message))


@dataclass(frozen=True)
class _Place:
    """Where the copy of a clip goes, and what of the inventory it takes the place of."""

    batch_id: str
    # An asset with this same content and no verified copy, which gets one.
    restored: Document | None
    # Assets of the batch that hold only some of the chapters of the clip.
    partial: list[Document]
    taken: set[str]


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
        counted: set[str] = set()
        needed = 0
        for clip in clips:
            try:
                hashes = self._known(run, clip, sizes)
                known = [h for h in hashes if h is not None]
                if len(known) == len(hashes):
                    sha = clip_sha256(known)
                    if sha in counted or any(ok for *_, ok in self._holders(run, known)):
                        continue
                    counted.add(sha)
                place = self._place_for(run, clip, hashes)
                needed += sum(
                    f.size_bytes
                    for f, said in zip(clip.files, hashes, strict=True)
                    if said is None or self._copy_of(run, f, said, place) is None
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

    def _copy_of(self, run: _Run, found: Found, sha256: str, place: _Place) -> str | None:
        """A verified copy that a cut run left without recording it."""
        number = 1
        while True:
            stored = numbered(found.path, number)
            path = f"{place.batch_id}/{stored}"
            size = run.store.library.size(path)
            if name_key(stored) not in place.taken:
                if size is None:
                    return None
                if size == found.size_bytes and self._is_copy(run, path, size, sha256):
                    return stored
            number += 1

    def _is_copy(self, run: _Run, path: str, size_bytes: int, sha256: str) -> bool:
        """Whether what is there is a copy of its own, whole and identical. A hard link, above
        all to the source, is no copy, and nothing of it is changed (INV-4)."""
        sources = {(stamp[0], stamp[1]) for stamp in run.scan.stamps.values()}
        if run.store.library.shared(path, sources):
            run.warn(
                "DESTINATION_SHARED",
                path,
                f"«{printable(path)}» de la biblioteca es un enlace a otro archivo: no vale "
                "como copia y no se ha tocado.",
            )
            return False
        return run.store.library.state(path, size_bytes, sha256) == "ok"

    def _verified(self, run: _Run, batch_id: str, entry: Document) -> bool:
        path = f"{batch_id}/{entry.get('stored_as') or entry['path']}"
        if path not in run.checked:
            run.checked[path] = self._is_copy(run, path, entry["size_bytes"], entry["sha256"])
        return run.checked[path]

    def _holders(
        self, run: _Run, hashes: Sequence[str]
    ) -> Iterator[tuple[str, Document, list[Document], bool]]:
        """The assets that hold all these files, with their entries of them and whether there
        is a verified copy of each."""
        for batch_id, asset in run.registered():
            by_sha = {f["sha256"]: f for f in asset["files"]}
            if all(sha in by_sha for sha in hashes):
                entries = [by_sha[sha] for sha in hashes]
                verified = asset["storage"] == "copied" and all(
                    self._verified(run, batch_id, entry) for entry in entries
                )
                yield batch_id, asset, entries, verified

    def _place_for(self, run: _Run, clip: Clip, known: Sequence[str | None]) -> _Place:
        current = run.scan.batch_id
        hashes = [h for h in known if h is not None]
        sha = clip_sha256(hashes) if len(hashes) == len(known) else None
        paths = [f.path for f in clip.files]
        same = [
            (batch_id, asset)
            for batch_id, asset in run.registered()
            # Only an inventory under its own name can be written again.
            if asset["sha256"] == sha
            and (
                batch_id == current or asset in run.inventories.get(batch_id, {}).get("assets", [])
            )
        ]
        if same:
            batch_id, asset = min(
                same,
                key=lambda s: (s[0] != current, [f["path"] for f in s[1]["files"]] != paths),
            )
            return _Place(batch_id, asset, [], run.taken(batch_id, [asset]))
        partial = [a for a in run.assets if _is_part(run, a, clip, known)]
        return _Place(current, None, partial, run.taken(current, partial))

    def _clip(self, run: _Run, clip: Clip) -> None:
        if run.volume is not None:
            hashes = [self._hash(run, found) for found in clip.files]
            if not self._is_there(run, clip, hashes):
                partial = [a for a in run.assets if _is_part(run, a, clip, hashes)]
                paths = [run.prefix + f.path for f in clip.files]
                self._record(run, clip, hashes, paths, None, partial)
            return
        sizes = Counter(f.size_bytes for f in clip.files)
        known = self._known(run, clip, sizes)
        if None not in known and self._is_there(run, clip, [h for h in known if h]):
            return
        self._copy(run, clip, known)

    def _is_there(self, run: _Run, clip: Clip, hashes: list[str]) -> bool:
        """Whether there is nothing to take: its content is in the store, in a copy verified
        now (E07-REQ-01.7), or it is only referenced and its original is already recorded."""
        paths = [run.prefix + f.path for f in clip.files]

        def this(found: tuple[str, Document, list[Document], bool]) -> bool:
            batch_id, asset, entries, _ = found
            return (
                batch_id == run.scan.batch_id
                and [f["path"] for f in entries] == paths
                and asset["volume"] == run.volume
            )

        holders = list(self._holders(run, hashes))
        for _, asset, _, verified in holders:
            if asset["storage"] == "copied" and not verified:
                _copy_missing(run, asset)
        matches = [h for h in holders if h[3]]
        if matches:
            run.covered.update(f.path for f in clip.files)
        elif run.volume is None:
            return False
        else:
            matches = [h for h in holders if h[1]["storage"] == "referenced"]
            if not matches:
                return False
        match = next((h for h in matches if this(h)), None)
        if match is None:
            _repeated(run, clip, matches[0][1])
            match = matches[0]
        else:
            for found in clip.files:
                run.left_out.pop(found.path, None)
        if match[3]:
            for entry in match[2]:
                self._protect(run, match[0], entry.get("stored_as") or entry["path"])
        return True

    def _protect(self, run: _Run, batch_id: str, stored: str) -> None:
        """Asked again in every order, until it can be done."""
        if not run.store.library.protect(f"{batch_id}/{stored}"):
            run.warn(
                "COPY_NOT_PROTECTED",
                f"{batch_id}/{stored}",
                f"«{printable(stored)}» no se ha podido proteger contra escritura.",
            )

    def _copy(self, run: _Run, clip: Clip, known: list[str | None]) -> None:
        """Every file of the clip is copied and read back before any takes its name."""
        library, place = run.store.library, self._place_for(run, clip, known)
        if place.batch_id != run.scan.batch_id:
            library.sweep(place.batch_id)
        for asset in place.partial:
            if asset["storage"] == "copied" and not all(
                self._verified(run, place.batch_id, entry) for entry in asset["files"]
            ):
                _copy_missing(run, asset)
        staged: list[tuple[Staged | None, str, str]] = []
        try:
            for found, said in zip(clip.files, known, strict=True):
                stored = None if said is None else self._copy_of(run, found, said, place)
                if said is not None and stored is not None:
                    staged.append((None, said, stored))
                    continue
                if library.free_bytes() - found.size_bytes < FREE_MARGIN_BYTES:
                    raise ClipFailed("no_space")
                with _reading(run, found) as descriptor:
                    copy = library.stage(f"{place.batch_id}/{found.path}", descriptor)
                    staged.append((copy, copy.sha256, found.path))
                    if copy.size_bytes != found.size_bytes or said not in (None, copy.sha256):
                        raise ClipFailed(SOURCE_CHANGED)
            hashes = [sha for _, sha, _ in staged]
            # A content already in the store is known by now, and nothing takes a name.
            if self._is_there(run, clip, hashes):
                return
            names = []
            for found, (aside, sha, stored) in zip(clip.files, staged, strict=True):
                if aside is not None:
                    stored = self._place(run, aside, found, sha, place)
                    run.copied_bytes += aside.size_bytes
                place.taken.add(name_key(stored))
                run.checked[f"{place.batch_id}/{stored}"] = True
                self._protect(run, place.batch_id, stored)
                names.append(stored)
            if place.restored is None:
                paths = [f.path for f in clip.files]
                self._record(run, clip, hashes, paths, names, place.partial)
            else:
                self._restore(run, clip, place.batch_id, place.restored, names)
            run.covered.update(f.path for f in clip.files)
        finally:
            for left, _, _ in staged:
                if left is not None:
                    library.discard(left)

    def _place(self, run: _Run, copy: Staged, found: Found, sha: str, place: _Place) -> str:
        number = 1
        while True:
            stored = numbered(found.path, number)
            if name_key(stored) not in place.taken:
                path = f"{place.batch_id}/{stored}"
                if run.store.library.place(copy, path):
                    return stored
                if self._is_copy(run, path, copy.size_bytes, sha):
                    return stored
            number += 1

    def _record(
        self,
        run: _Run,
        clip: Clip,
        hashes: Sequence[str],
        paths: list[str],
        stored: list[str] | None,
        partial: list[Document],
    ) -> None:
        """A new asset; or the one of `partial` that is completed, with the others gone."""
        asset = clip_record(clip)
        for index, entry in enumerate(asset["files"]):
            entry |= {"path": paths[index], "sha256": hashes[index]}
            if stored is not None and stored[index] != paths[index]:
                entry["stored_as"] = stored[index]
        gone = [a["asset_id"] for a in partial]
        asset = {
            "asset_id": gone[0] if gone else self.new_asset_id(),
            "storage": "referenced" if stored is None else "copied",
            "volume": run.volume,
            "sha256": clip_sha256(hashes),
            **asset,
        }
        at = run.assets.index(partial[0]) if partial else len(run.assets)
        run.assets[:] = [a for a in run.assets if a["asset_id"] not in gone]
        run.assets.insert(at, asset)
        for entry in run.left_out.values():
            if entry.get("duplicate_of") in gone:
                entry["duplicate_of"] = asset["asset_id"]
        for found in clip.files:
            run.left_out.pop(found.path, None)
        self._save(run)

    def _restore(
        self, run: _Run, clip: Clip, batch_id: str, asset: Document, names: list[str]
    ) -> None:
        """The same asset, now with a copy: its identifier and what was known of it stay."""
        files = []
        for entry, found, stored in zip(asset["files"], clip.files, names, strict=True):
            path = entry["path"] if asset["storage"] == "copied" else found.path
            said = {k: v for k, v in entry.items() if k != "stored_as"} | {"path": path}
            files.append(said if stored == path else said | {"stored_as": stored})
        restored = asset | {"storage": "copied", "volume": None, "files": files}
        current = batch_id == run.scan.batch_id
        assets = run.assets if current else run.inventories[batch_id]["assets"]
        updated = [restored if a["asset_id"] == asset["asset_id"] else a for a in assets]
        if current:
            run.assets[:] = updated
        else:
            previous = run.inventories[batch_id]
            document = previous | {"revision": previous["revision"] + 1, "assets": updated}
            run.store.inventories.write(document, previous)
            run.inventories[batch_id], run.changed = document, True
        if current and [f["path"] for f in files] == [f.path for f in clip.files]:
            for found in clip.files:
                run.left_out.pop(found.path, None)
        else:
            _repeated(run, clip, restored)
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


def _is_part(run: _Run, asset: Document, clip: Clip, known: Sequence[str | None]) -> bool:
    """Whether the asset holds some chapters of the clip and nothing else, such as when one
    could not be read."""
    if len(asset["files"]) >= len(clip.files):
        return False
    referenced = asset["storage"] == "referenced"
    if run.volume is not None and (not referenced or asset["volume"] != run.volume):
        return False
    return all(
        any(
            entry["sha256"] == sha
            and (entry["path"] == f.path or (referenced and entry["path"].endswith(f"/{f.path}")))
            for f, sha in zip(clip.files, known, strict=True)
        )
        for entry in asset["files"]
    )


def _copy_missing(run: _Run, asset: Document) -> None:
    name = printable(asset["files"][0]["path"])
    run.warn(
        "COPY_MISSING",
        asset["asset_id"],
        f"La copia registrada de «{name}» ({asset['asset_id']}) falta o no es idéntica; "
        "compruébalo con `mcc media verify`.",
    )


def _repeated(run: _Run, clip: Clip, asset: Document) -> None:
    for found in clip.files:
        run.left_out[found.path] = {
            "path": found.path,
            "reason": DUPLICATE,
            "duplicate_of": asset["asset_id"],
        }


def _without_copy(run: _Run) -> list[str]:
    """The files of the source that may be clips and have no verified copy in the store."""
    found = {f.path for f in run.scan.found} - run.covered
    return sorted(found | {s.path for s in run.scan.skipped if s.reason not in _NOT_CLIPS})


def _summary(run: _Run) -> list[WarningInfo]:
    found = [
        WarningInfo(
            CHAPTER_MISSING,
            f"Falta algún capítulo de la grabación de «{printable(a['files'][0]['path'])}».",
        )
        for a in run.assets
        if a["warnings"]
    ]
    without = len(_without_copy(run))
    if without:
        found.append(
            WarningInfo(
                "CLIPS_NOT_INGESTED",
                f"{without} archivos del origen no tienen copia comprobada en el almacén "
                "(`data.without_copy`). No borres el origen.",
            )
        )
    return found


def _result(run: _Run, warnings: list[WarningInfo]) -> CommandResult:
    skipped = [run.left_out[path] for path in sorted(run.left_out)]
    total = sum(asset["size_bytes"] for asset in run.assets)
    without = _without_copy(run)
    data = {
        "batch_id": run.scan.batch_id,
        "changed": run.changed,
        "assets": run.assets,
        "skipped": skipped,
        "total_bytes": total,
        "copied_bytes": run.copied_bytes,
        "complete": not without,
        "without_copy": without,
    }
    lines = [
        f"Tanda {run.scan.batch_id}: {len(run.assets)} clips registrados, {total} bytes; "
        f"{run.copied_bytes} copiados ahora."
    ]
    if without:
        lines.append(
            f"NO BORRES EL ORIGEN: {len(without)} archivos sin copia comprobada en el almacén."
        )
        lines += [f"  sin copia: {printable(path)}" for path in without]
    lines += [f"  fuera: {printable(e['path'])} ({e['reason']})" for e in skipped]
    return CommandResult(data=data, warnings=tuple(warnings), text="\n".join(lines), executed=True)

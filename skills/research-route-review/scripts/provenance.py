"""Project-local evidence and lineage checks. No registry is written by an ordinary review."""

import hashlib
import json
import os
import re
import unicodedata
from contextvars import ContextVar
from functools import wraps
from itertools import islice
from pathlib import Path
from typing import NamedTuple


CHECKPOINT = re.compile(r"^```route-checkpoint[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)
SKILL = Path(__file__).resolve().parent.parent


def strict_json(raw):
    def unique(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError(f"Duplicate JSON key {key}")
            result[key] = value
        return result

    def invalid(_):
        raise ValueError("JSON numbers must be finite")

    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def blocks(text):
    text = text.removeprefix("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    found = CHECKPOINT.findall(text)
    if len(found) != len(re.findall(r"^\x60{3}route-checkpoint[ \t]*$", text, re.MULTILINE)):
        raise ValueError("Unclosed checkpoint fence")
    return found


def project_path(name, project, *, require_file=False):
    relative = Path(name)
    teaching = relative.parts[:3] == (".agents", "skills", "research-route-review")
    parts = relative.parts[1:] if teaching else relative.parts
    if relative.is_absolute() or ".." in relative.parts or any(part.startswith(".") for part in parts):
        raise ValueError(f"Use a project-relative path for {name}")
    path = project / relative
    window = _window.get()
    key = (path, require_file)
    if window is not None and key in window.paths:
        return window.paths[key]
    if path.resolve() != path or not path.is_relative_to(project):
        raise ValueError(f"A link or an out-of-project path was found at {name}")
    if require_file and not path.is_file():
        raise ValueError(f"Missing project file {name}")
    if window is not None:
        window.paths[key] = path
    return path


def normalized(text):
    return " ".join(unicodedata.normalize("NFC", text).split())


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Span(NamedTuple):
    file: str
    start: int
    end: int
    digest: str
    lines: tuple

    def already_in(self, other):
        return self.digest == other.digest or (
            self.file == other.file and other.start <= self.start and self.end <= other.end
        )


def used_at(span, previous):
    """Find old citations covering this passage, including unions and relocated copies."""
    for old, loc in previous:
        if span.already_in(old):
            return [loc]
    missing = set(span.lines)
    witnesses = []
    for old, loc in previous:
        if missing.intersection(old.lines):
            missing.difference_update(old.lines)
            if loc not in witnesses:
                witnesses.append(loc)
            if not missing:
                return witnesses
    return []


_window = ContextVar("route_review_window", default=None)


def _stamp(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


class _ReadWindow:
    """One assessment. Retain only validated spans and file identities."""
    def __init__(self):
        self.paths = {}
        self.spans = {}
        self.files = {}

    def observe(self, original, path, stat):
        entry = (path, _stamp(stat))
        if self.files.setdefault(original, entry) != entry:
            raise ValueError("Source changed during review. Read it again")

    def verify(self):
        for (original, _), resolved in self.paths.items():
            if original.resolve() != resolved:
                raise ValueError("Reference path changed during review. Read it again")
        for original, (path, stamp) in self.files.items():
            if _stamp(path.lstat()) != stamp or path.resolve() != path:
                raise ValueError("Source or scope changed during review. Read it again")


def fresh_read(func):
    @wraps(func)
    def check(*args, **kwargs):
        window = _ReadWindow()
        token = _window.set(window)
        try:
            result = func(*args, **kwargs)
            window.verify()
            return result
        finally:
            _window.reset(token)
    return check


def read_checkpoint(path):
    with path.open(encoding="utf-8-sig") as stream:
        window = _window.get()
        if window is not None:
            window.observe(path, path, os.fstat(stream.fileno()))
        return stream.read()


def evidence_span(source, project):
    if not isinstance(source, dict) or not isinstance(source.get("file"), str) or not source["file"].strip():
        raise ValueError("Evidence needs a project-relative file and line number")
    name = Path(source["file"].strip())
    first = source.get("line")
    last = source.get("end_line", first)
    if type(first) is not int or type(last) is not int or not 1 <= first <= last:
        raise ValueError("Evidence ranges use inclusive, one-based line numbers")
    window = _window.get()
    key = (project, name, first, last)
    if window is not None and key in window.spans:
        return window.spans[key]
    path = project_path(name, project, require_file=True)
    with path.open(encoding="utf-8") as stream:
        if window is not None:
            window.observe(project / name, path, os.fstat(stream.fileno()))
        lines = list(islice(stream, first - 1, last))
    if len(lines) != last - first + 1:
        raise ValueError(f"Missing evidence lines in {name}:{first}–{last}")
    passage = normalized("".join(lines))
    if not passage:
        raise ValueError(f"Empty evidence span in {name}:{first}–{last}")
    hashes = tuple(sha(line) for line in map(normalized, lines) if line)
    span = Span(path.relative_to(project).as_posix(), first, last, sha(passage), hashes)
    if window is not None:
        window.spans[key] = span
    return span


def locator_key(locator, project):
    name, sep, ident = locator.rpartition("#")
    if not sep or not name or not ident or Path(name).is_absolute():
        raise ValueError("Use a project-relative path such as notes.md#id")
    path = project_path(name, project)
    return path.relative_to(project).as_posix() + "#" + ident


def checkpoint_documents(project, unreadable=None):
    """Skip installed skill examples, dependency/vendor trees and VCS metadata."""
    ignored = {".git", ".hg", ".svn", ".venv", "node_modules", "__pycache__", ".route-review"}
    def missing(error):
        if unreadable is None:
            raise error
        path = Path(error.filename or project)
        unreadable.append(path.relative_to(project).as_posix() if path.is_relative_to(project) else ".")

    for directory, dirs, files in os.walk(project, onerror=missing):
        folder = Path(directory)
        if folder != project and ("SKILL.md" in files or folder == SKILL):
            dirs.clear()
            continue
        dirs[:] = sorted(d for d in dirs if d not in ignored and not d.startswith(".") and not (folder / d).is_symlink())
        for name in sorted(files):
            if not name.startswith(".") and name.lower().endswith((".md", ".markdown")):
                p = folder / name
                if not p.is_symlink() and p.is_file():
                    yield p


def anchors(record):
    return {(key, normalized(s).casefold()) for key in ("gap_id", "gap", "route")
            for s in (record.get(key),) if isinstance(s, str) and s.strip()}


def _marked_document(path):
    """Read small notes directly. Search larger ones with a bounded overlap."""
    marker = b"```route-checkpoint"
    block_size = 1 << 20
    with path.open("rb") as stream:
        stat = os.fstat(stream.fileno())
        if stat.st_size <= block_size:
            data = stream.read()
            if marker not in data:
                return None
        else:
            block = bytearray(block_size)
            window = memoryview(block)
            start = 0
            while True:
                received = stream.readinto(window[start:])
                if not received:
                    return None
                end = start + received
                if block.find(marker, 0, end) != -1:
                    stream.seek(0)
                    data = stream.read()
                    break
                start = min(end, len(marker) - 1)
                block[:start] = block[end-start:end]
        current = _window.get()
        if current is not None:
            current.observe(path, path, stat)
        return data.decode("utf-8-sig")


def checkpoint_index(project):
    """Build one read-only corpus snapshot for both origin and sibling checks."""
    parents, records, unreadable = {}, {}, []
    for path in checkpoint_documents(project, unreadable):
        try:
            # Most research notes have no checkpoints. Test their bytes before decoding.
            data = _marked_document(path)
            if data is None:
                continue
            for block in blocks(data):
                rec = strict_json(block)
                if not isinstance(rec, dict) or not isinstance(rec.get("id"), str) or not rec["id"].strip():
                    raise ValueError("A checkpoint needs a valid ID")
                if not isinstance(rec.get("evidence"), list):
                    raise ValueError("Checkpoint evidence must be a list")
                loc = path.relative_to(project).as_posix() + "#" + rec["id"].strip()
                prior = rec["previous"]
                if loc in parents:
                    raise ValueError("duplicate checkpoint")
                parents[loc] = locator_key(prior, project) if prior is not None else None
                records[loc] = rec
        except (OSError, KeyError, TypeError, ValueError, AttributeError):
            unreadable.append(path.relative_to(project).as_posix())
    return parents, records, sorted(set(unreadable))


def lineage(loc, parents):
    path = set()
    while loc is not None:
        if loc in path:
            return path, None
        path.add(loc)
        parent = parents.get(loc)
        if parent is None:
            return path, loc
        loc = parent


def other_histories(history, index):
    parents, records, unreadable = index
    current = {loc for loc, _, _ in history}
    root = history[0][0]
    origin = lineage(root, parents)[1]
    keys = set().union(*(anchors(record) for _, record, _ in history))
    spans = {(item["source"]["file"], item["source"]["line"])
             for _, record, _ in history for item in record["evidence"]}
    detached = []
    for loc, rec in records.items():
        if loc in current or lineage(loc, parents)[1] == origin:
            continue
        same_source = any(isinstance(ev, dict) and isinstance(ev.get("source"), dict)
                          and (ev["source"].get("file"), ev["source"].get("line")) in spans
                          for ev in (rec.get("evidence") or []))
        if keys & anchors(rec) or same_source:
            detached.append(loc)
    other_roots = sorted(loc for loc, prior in parents.items() if prior is None and loc != root)
    return sorted(detached), other_roots, unreadable


def claim_sources(record, project):
    """Materials used to derive a result. A review receipt is separate from its proof."""
    sources = [ev["source"] for ev in record["evidence"]]
    if record.get("coverage"):
        sources.append(record["coverage"]["derivation"])
    return [evidence_span(src, project) for src in sources]


def parallel_uses(loc, record, project, index):
    parents, records, _ = index
    own_path, own_root = lineage(loc, parents)
    used, gains = [], set()
    for peer, item in records.items():
        if peer in own_path:
            continue
        peer_path, peer_root = lineage(peer, parents)
        if loc in peer_path:
            continue  # A later descendant cannot supply evidence for its ancestor.
        if own_root != peer_root and not any(item.get(k) == record[k] for k in ("gap_id", "gap")):
            continue
        try:
            cited = claim_sources(item, project)
        except (OSError, KeyError, ValueError, TypeError):
            # Still respect the other valid citations if one citation in a peer is stale.
            cited = []
            peer_sources = [ev.get("source") for ev in (item.get("evidence") or []) if isinstance(ev, dict)]
            if isinstance(item.get("coverage"), dict):
                peer_sources.append(item["coverage"].get("derivation"))
            for source in peer_sources:
                try:
                    cited.append(evidence_span(source, project))
                except (OSError, KeyError, ValueError, TypeError):
                    continue
        used.extend((span, peer) for span in cited)
        if item.get("gap_id") == record["gap_id"] and isinstance(item.get("coverage"), dict):
            added = item["coverage"].get("added")
            if isinstance(added, str) and added.strip():
                gains.add(normalized(added))
    return used, gains

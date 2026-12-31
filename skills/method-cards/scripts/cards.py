#!/usr/bin/env python3
"""Read local Markdown cards from an explicit scope. No index is written."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import unicodedata
from urllib.parse import unquote, urlsplit

SAMPLE = Path(__file__).resolve().parents[1] / "examples" / "cards"
MAX_FILE = 256 * 1024
MAX_TOTAL = 32 * 1024 * 1024
MAX_ENTRIES = 4096
LINK = re.compile(r"^\s*[-*+]\s+\[[^]\n]+\]\(([^)]+)\)(?:\s+.*)?$")
MARKDOWN = {".md", ".markdown"}


def normalized(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def root_path(path):
    if not str(path).strip():
        raise ValueError("specify a library directory")
    base = Path(path).expanduser()
    if base.is_symlink() or not base.is_dir():
        raise ValueError("library must be an existing directory, not a link")
    return base.resolve(strict=True)


def checked(root, relative, start=None):
    """Resolve only ordinary components below the chosen root, including index links."""
    if not relative or "\\" in relative or ":" in relative or relative.startswith("/"):
        raise ValueError("invalid relative path")
    here = start or root
    for name in relative.split("/"):
        if name in (".", ""):
            continue
        if name == "..":
            if here == root:
                raise ValueError("path leaves library")
            here = here.parent
            continue
        if name.startswith(".") or any(ord(c) < 32 for c in name):
            raise ValueError("hidden or invalid component")
        here = here / name
        if here.is_symlink() or getattr(here, "is_junction", lambda: False)():
            raise ValueError("links are outside the reading scope")
        if not here.exists():
            raise ValueError("missing file")
    if (here.suffix.lower() not in MARKDOWN or not here.is_file()
            or here.resolve(strict=True) != here or not here.is_relative_to(root)):
        raise ValueError("expected an ordinary Markdown file")
    return here


def load(path):
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > MAX_FILE:
        raise ValueError("file type or size")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as data:
        opened = os.fstat(data.fileno())
        if not os.path.samestat(before, opened):
            raise ValueError("file changed")
        raw = data.read(MAX_FILE + 1)
    after = path.lstat()
    if (len(raw) > MAX_FILE or b"\x00" in raw or not os.path.samestat(before, after)
            or before.st_mtime_ns != after.st_mtime_ns or before.st_size != after.st_size
            or before.st_ctime_ns != after.st_ctime_ns):
        raise ValueError("binary, oversized or changed file")
    return raw.decode("utf-8-sig"), hashlib.sha256(raw).hexdigest(), len(raw)


def indexed(root, files, skipped):
    indexes = {checked(root, f) for f in files}
    seen = set()
    for index in sorted(indexes):
        text = load(index)[0]
        for line in text.splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            link = LINK.match(line)
            if not link:
                skipped.append("invalid index entry")
                continue
            try:
                ref = link[1].strip().removeprefix("<").removesuffix(">")
                parts = urlsplit(ref)
                if parts.netloc or parts.scheme or parts.query:
                    raise ValueError("non-local link")
                target = checked(root, unquote(parts.path, errors="strict"), index.parent)
                if target in indexes:
                    raise ValueError("index is not a card")
            except (ValueError, OSError, RuntimeError):
                skipped.append("invalid index target")
                continue
            if target not in seen:
                seen.add(target)
                yield target


def listed(root, skipped):
    pending = [root]
    count = 0
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for item in entries:
                    count += 1
                    if count > MAX_ENTRIES:
                        skipped.append("entry limit")
                        return
                    path = Path(item.path)
                    if item.name.startswith("."):
                        continue
                    if item.is_symlink() or getattr(path, "is_junction", lambda: False)():
                        skipped.append("link skipped")
                        continue
                    if item.is_dir(follow_symlinks=False):
                        pending.append(path)
                    elif path.suffix.lower() in MARKDOWN:
                        yield path
        except OSError:
            skipped.append("unreadable directory")


def lookup(root, terms, indexes=(), card=None, expected=None, limit=5):
    root = root_path(root)
    terms = sorted({normalized(term) for term in terms})
    if "" in terms or (not terms and card is None):
        raise ValueError("supply a search term or a card")
    if expected and not card:
        raise ValueError("a digest requires a named card")
    skipped = []
    if card is not None:
        doc = checked(root, card)
        if indexes and doc not in set(indexed(root, indexes, skipped)):
            raise ValueError("card is outside the selected indexes")
        text, digest, _ = load(doc)
        if expected is not None and digest != expected:
            raise ValueError("card changed since search")
        return {"file": doc.relative_to(root).as_posix(), "sha256": digest, "text": text,
                "skipped": len(skipped), "complete": not skipped}
    docs = indexed(root, indexes, skipped) if indexes else listed(root, skipped)
    total = scanned = 0
    hits = []
    for i, path in enumerate(docs, 1):
        if i > MAX_ENTRIES:
            skipped.append("entry limit")
            break
        rel = path.relative_to(root).as_posix()
        try:
            path = checked(root, rel)
            if total + path.stat().st_size > MAX_TOTAL:
                skipped.append("byte limit")
                break
            text, digest, size = load(path)
        except (ValueError, OSError, RuntimeError):
            skipped.append("unreadable card")
            continue
        total += size
        scanned += 1
        lines = text.splitlines()
        title = next((s[2:].strip() for s in lines if s.startswith("# ")), path.stem)
        body = normalized(title + "\n" + text)
        matched = [term for term in terms if term in body]
        if not matched:
            continue
        loc, sample = next(((n, s) for n, s in enumerate(lines, 1)
                            if any(t in normalized(s) for t in matched)), (None, title))
        hits.append({"file": rel, "title": title[:120], "sha256": digest, "terms": matched,
                     "line": loc, "excerpt": sample[:200]})
    hits.sort(key=lambda hit: (-len(hit["terms"]), hit["file"]))
    return {"scanned": scanned, "matched": len(hits), "hits": hits[:limit],
            "more": len(hits) > limit, "skipped": len(skipped),
            "reasons": sorted(set(skipped)), "complete": not skipped}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--library", metavar="DIR")
    scope.add_argument("--demo", action="store_true")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--term", action="append")
    action.add_argument("--card", help="one library-relative Markdown file")
    parser.add_argument("--index", action="append", default=[], help="one library-relative Markdown index")
    parser.add_argument("--expect-sha256", help="refuse to open a changed card")
    parser.add_argument("--limit", type=int, default=5)
    args = parser.parse_args()
    if not 1 <= args.limit <= 50 or len(args.index) > 8:
        parser.error("limit must be 1..50, at most 8 indexes")
    try:
        result = lookup(SAMPLE if args.demo else args.library, args.term or [],
                        args.index, args.card, args.expect_sha256, args.limit)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else "cannot read the selected library")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["complete"] else 2


if __name__ == "__main__":
    sys.exit(main())

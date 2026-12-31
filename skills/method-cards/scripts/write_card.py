#!/usr/bin/env python3
"""Preview one new or revised Markdown card. Apply only the reviewed plan."""
import argparse
from contextlib import contextmanager
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from urllib.parse import quote

# Isolated Python does not put the script directory on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cards import MARKDOWN, MAX_FILE, checked, load, root_path

PACKAGE = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def destination(root, name):
    if (not name or name != name.strip() or name.startswith("/")
            or any(c in name for c in "\\:#?") or any(ord(c) < 32 for c in name)
            or any(not part or part.startswith(".") for part in name.split("/"))
            or Path(name).suffix.lower() not in MARKDOWN):
        raise ValueError("use a visible, relative Markdown path")
    path = root / name
    if (not path.parent.is_dir() or path.parent.resolve(strict=True) != path.parent
            or not path.is_relative_to(root) or path.is_relative_to(PACKAGE)
            or path.is_symlink() or (path.exists() and not path.is_file())):
        raise ValueError("target must be in an existing library subdirectory outside this skill")
    return path


def read_draft(source):
    if source == "-":
        raw = sys.stdin.buffer.read(MAX_FILE + 1)
    else:
        doc = Path(source)
        if doc.is_symlink() or not doc.is_file():
            raise ValueError("expected an ordinary draft file")
        with doc.open("rb") as stream:
            raw = stream.read(MAX_FILE + 1)
    if len(raw) > MAX_FILE or b"\x00" in raw:
        raise ValueError("draft is binary or too large")
    text = raw.decode("utf-8-sig")
    title = re.search(r"(?m)^#[ \t]+([^\n\r]+)", text)
    if not title or not title[1].strip() or not text[title.end():].strip():
        raise ValueError("provide a level-one title and a nonempty body")
    return raw, text, title[1].strip()


def prepare(root, name, draft, previous=None):
    path = destination(root, name)
    old = ""
    if path.exists():
        if not previous:
            raise ValueError("card already exists, read it and supply --replace with its SHA-256")
        old, actual, _ = load(checked(root, name))
        if actual != previous:
            raise ValueError("existing card changed, read it again")
    elif previous is not None:
        raise ValueError("card to replace does not exist")
    raw, text, title = draft
    if digest(raw) == previous:
        raise ValueError("draft is identical to the current card")
    item = {"action": "revise" if previous else "create", "file": name,
            "old_sha256": previous, "new_sha256": digest(raw)}
    target = {"library": str(root), "change": item}
    item["plan"] = digest(json.dumps(target, sort_keys=True).encode())
    item["diff"] = list(difflib.unified_diff(old.splitlines(), text.splitlines(),
                                            fromfile="before", tofile=name, lineterm=""))
    item["index_entry_from_library_root"] = "- [" + title.replace("[", "(").replace("]", ")") + "](" + quote(name) + ")"
    return item


@contextmanager
def directory_lock(path):
    try:
        import fcntl
    except ImportError:
        raise ValueError("applying changes needs a POSIX directory lock") from None
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def apply(root, name, draft, previous, plan):
    path = destination(root, name)
    raw = draft[0]
    with directory_lock(path.parent):
        inspection = prepare(root, name, draft, previous)
        if plan != inspection["plan"]:
            raise ValueError("plan changed, preview again")
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".new-card-", delete=False) as stream:
                temp = Path(stream.name)
                if previous:
                    os.fchmod(stream.fileno(), stat.S_IMODE(path.stat().st_mode) & 0o777)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            if prepare(root, name, draft, previous)["plan"] != plan:
                raise ValueError("target changed while writing")
            if previous:
                os.replace(temp, path)
            else:
                os.link(temp, path)
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
        _, actual, _ = load(checked(root, name))
        if actual != inspection["new_sha256"]:
            raise ValueError("post-write mismatch, inspect the file before retrying")
        inspection.pop("diff")
        inspection["saved"] = True
        return inspection


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", required=True, help="existing, explicitly selected directory")
    parser.add_argument("--file", required=True, help="relative path such as techniques/endpoint.md")
    parser.add_argument("--draft", required=True, help="UTF-8 Markdown file, or - for stdin")
    parser.add_argument("--replace", metavar="OLD_SHA256", help="revision only")
    parser.add_argument("--apply", metavar="PLAN", help="apply exactly this preview")
    args = parser.parse_args()
    try:
        root = root_path(args.library)
        draft = read_draft(args.draft)
        if args.apply is not None:
            result = apply(root, args.file, draft, args.replace, args.apply)
        else:
            result = prepare(root, args.file, draft, args.replace)
            result["saved"] = False
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else "file or lock error, inspect before retrying")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())

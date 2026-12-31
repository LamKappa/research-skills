#!/usr/bin/env python3
"""Portable, append-only research notebook with exact local evidence copies."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import unicodedata
import uuid

SCHEMA = 1
ZERO = "0" * 64
LIMIT = 16 * 1024 * 1024
KINDS = {"note", "attempt", "claim", "counterexample", "handoff", "correction", "review", "received"}
BASIC = {"id", "topic", "kind", "title", "claim", "conditions", "limits", "next", "evidence"}
ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,62}")
SHA = re.compile(r"[0-9a-f]{64}")


class Invalid(ValueError):
    pass


def require(ok, message):
    if not ok:
        raise Invalid(message)


def encode(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(data):
    return sha(encode(data).encode("utf-8"))


def unique(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, "duplicate JSON key")
        data[key] = value
    return data


def read_json(raw):
    return json.loads(raw, object_pairs_hook=unique)


def relpath(value):
    require(isinstance(value, str) and value and not any(c in value for c in "\\:")
            and all(p and not p.startswith(".") for p in value.split("/"))
            and not any(ord(c) < 32 for c in value), "expected a visible relative evidence path")
    return value


def check_record(record):
    require(isinstance(record, dict), "record must be an object")
    kind = record.get("kind")
    require(isinstance(kind, str) and kind in KINDS, "unknown record kind")
    extra = {"correction": {"replaces"}, "review": {"target", "verdict"},
             "received": {"origin"}}.get(kind, set())
    require(set(record) == BASIC | extra, "unexpected or missing record fields")
    for name in BASIC - {"evidence"}:
        text = record[name]
        require(isinstance(text, str) and text.strip() and len(text) <= 16000, f"invalid {name}")
    for name in {"id", "topic", "replaces", "target"} & record.keys():
        value = record[name]
        require(isinstance(value, str) and ID.fullmatch(value), "invalid identifier")
    if kind == "review":
        require(record["verdict"] in ("supports", "objects", "inconclusive"), "unknown review verdict")
    if kind == "received":
        require(isinstance(record["origin"], str) and SHA.fullmatch(record["origin"]), "invalid exchange digest")
    refs = record["evidence"]
    require(isinstance(refs, list) and len(refs) <= 16, "supply at most 16 evidence files")
    seen = set()
    for ref in refs:
        require(isinstance(ref, dict) and set(ref) == {"file", "size", "sha256"}, "invalid evidence entry")
        name = relpath(ref["file"])
        require(name not in seen, "duplicate evidence path")
        seen.add(name)
        require(isinstance(ref["sha256"], str) and SHA.fullmatch(ref["sha256"]), "invalid evidence digest")
        require(type(ref["size"]) is int and 0 <= ref["size"] <= LIMIT, "invalid evidence size")
    require(sum(ref["size"] for ref in refs) <= LIMIT, "record evidence exceeds 16 MiB")


def check_link(record, entries, replaced):
    require(record["id"] not in entries, "record ID already exists")
    key = record.get("replaces") or record.get("target")
    if key:
        require(key in entries and entries[key]["topic"] == record["topic"], "missing or unrelated target")
        require(key not in replaced, "target was already corrected, check the new entry")
        if record["kind"] == "correction":
            replaced[key] = record["id"]


def stamp(s):
    return (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)


def source(path, limit):
    state = path.lstat()
    require(stat.S_ISREG(state.st_mode) and state.st_size <= limit, "invalid or oversized input")
    with path.open("rb") as f:
        require(stamp(os.fstat(f.fileno())) == stamp(state), "source changed")
        data = f.read(limit + 1)
    require(len(data) == state.st_size and stamp(path.lstat()) == stamp(state), "source changed")
    return data, stamp(state)


def materialize(path, incoming=None):
    root = path.parent.resolve(strict=True)
    path = root / path.name
    raw, identity = source(path, 512 * 1024)
    record = read_json(raw.decode("utf-8-sig"))
    require(isinstance(record, dict), "expected JSON object")
    if incoming:
        require(set(record) == {"format", "record", "digest"} and record["format"] == "research-note/1",
                "not a supported exchange")
        body = record["record"]
        require(digest(body) == record["digest"], "exchange contents changed")
        check_record(body)
        expected = body["evidence"]
        record = {k: body[k] for k in BASIC}
        record.update(id=incoming, kind="received", origin=digest(body))
        names = [item["file"] for item in expected]
        require(names == [f"evidence/{i:02d}.bin" for i in range(1, len(names)+1)], "unexpected exchange paths")
    else:
        require(record.get("kind") != "received", "use receive to import a record")
        names = record.get("evidence", [])
    require(isinstance(names, list) and len(names) <= 16, "invalid evidence list")
    files = {path: identity}
    refs, blobs, total = [], {}, 0
    for name in names:
        file = root / relpath(name)
        require(file.resolve(strict=True) == file and file != path, "link or self reference")
        data, state = source(file, LIMIT - total)
        files[file] = state
        total += len(data)
        key = sha(data)
        refs.append({"file": name, "size": len(data), "sha256": key})
        blobs[key] = data
    require(all(f.resolve(strict=True) == f and stamp(f.lstat()) == mark for f, mark in files.items()),
            "source changed during preparation")
    if incoming:
        require(expected == refs, "incoming evidence changed")
    record["evidence"] = refs
    check_record(record)
    return record, blobs


def init(path):
    require(path.name and path.parent.is_dir(), "choose an existing parent directory")
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o600)
    os.close(descriptor)
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE notebook (schema_version INTEGER NOT NULL, identity TEXT PRIMARY KEY);
            CREATE TABLE entries (seq INTEGER PRIMARY KEY, previous TEXT NOT NULL, body TEXT NOT NULL,
                                  stamp TEXT UNIQUE NOT NULL);
            CREATE TABLE blobs (stamp TEXT PRIMARY KEY, content BLOB NOT NULL);
        """)
        db.execute("INSERT INTO notebook VALUES (?, ?)", (SCHEMA, uuid.uuid4().hex))
    return {"created": True, "head": ZERO}


@contextmanager
def database(path, writable=False):
    require(path.is_file() and not path.is_symlink(), "choose an existing ordinary archive")
    mode = "rw" if writable else "ro"
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=" + mode, uri=True, timeout=5)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        if not writable:
            db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN IMMEDIATE" if writable else "BEGIN")
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise


def state(db, expected=None):
    info = db.execute("SELECT schema_version, identity FROM notebook").fetchall()
    require(len(info) == 1 and info[0][0] == SCHEMA, "unsupported archive")
    uid = info[0][1]
    items, replaced, reviews = {}, {}, {}
    head = ZERO
    for seq, previous, raw, token in db.execute("SELECT seq, previous, body, stamp FROM entries ORDER BY seq"):
        doc = read_json(raw)
        check_record(doc)
        require(seq == len(items) + 1 and previous == head and token == digest([uid, seq, head, doc]),
                "inconsistent archive history")
        check_link(doc, items, replaced)
        items[doc["id"]] = doc
        if doc["kind"] == "review":
            reviews.setdefault(doc["target"], []).append(doc["id"])
        head = token
    if expected is not None:
        require(expected == head, "head changed, refresh the current view")
    return uid, head, items, replaced, reviews


def blob(db, ref):
    row = db.execute("SELECT content FROM blobs WHERE stamp=?", (ref["sha256"],)).fetchone()
    require(row and isinstance(row[0], bytes) and len(row[0]) == ref["size"] and sha(row[0]) == ref["sha256"],
            "stored evidence missing or changed")
    return row[0]


def add(path, draft, apply=None, incoming=None, expected=None):
    require(incoming is None or incoming.strip(), "missing incoming ID")
    record, objects = materialize(draft, incoming)
    with database(path, apply is not None) as db:
        uid, head, items, replaced, _ = state(db, expected)
        check_link(record, items, replaced)
        seq = len(items) + 1
        plan = digest([uid, seq, head, record])
        if apply is None:
            return {"saved": False, "head": head, "plan": plan, "record": record}
        require(plan == apply, "record, evidence or archive changed, preview again")
        for key, value in objects.items():
            db.execute("INSERT OR IGNORE INTO blobs VALUES (?,?)", (key, value))
        for ref in record["evidence"]:
            blob(db, ref)
        db.execute("INSERT INTO entries VALUES (?,?,?,?)", (seq, head, encode(record), plan))
        state(db, plan)
    return {"saved": True, "id": record["id"], "head": plan, "kind": record["kind"]}


def restore(db, record, target):
    """Recover one record's local layout without changing the exchange format."""
    files = {}
    paths = set()
    for ref in record["evidence"]:
        name = relpath(ref["file"])
        key = unicodedata.normalize("NFC", name).casefold()
        require(key not in paths and not any(k.startswith(key + "/") or key.startswith(k + "/") for k in paths),
                "ambiguous attachment names")
        paths.add(key)
        files[name] = blob(db, ref)
    require(files, "no attachments to restore")
    target.mkdir(mode=0o700)
    root = target.resolve(strict=True)
    for name, content in files.items():
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        require(dest.parent.resolve(strict=True) == dest.parent and dest.is_relative_to(root), "invalid destination")
        with os.fdopen(os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
            f.write(content)
        require(source(dest, LIMIT)[0] == content, "restored data changed")
    return {"restored": record["id"], "files": len(files), "bytes_checked": True}


def export(db, record, target):
    content = dict(record)
    content["evidence"] = []
    files = []
    for i, ref in enumerate(record["evidence"], 1):
        name = f"evidence/{i:02d}.bin"
        content["evidence"].append({**ref, "file": name})
        files.append((name, blob(db, ref)))
    data = {"format": "research-note/1", "record": content, "digest": digest(content)}
    target.mkdir(mode=0o700)
    if files:
        (target / "evidence").mkdir(mode=0o700)
    for name, payload in files:
        with (target / name).open("xb") as f:
            f.write(payload)
        require(sha((target / name).read_bytes()) == sha(payload), "export size or bytes changed")
    with (target / "record.json").open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return {"exported": record["id"], "files": len(files), "digest": data["digest"]}


def view(path, action, *, expected=None, key=None, query=None, topic=None, target=None, limit=10, offset=0):
    with database(path) as db:
        _, head, items, replaced, reviews = state(db, expected)
        if action == "verify":
            observed = set()
            for doc in items.values():
                for ref in doc["evidence"]:
                    blob(db, ref)
                    observed.add(ref["sha256"])
            require(db.execute("SELECT count(*) FROM blobs").fetchone()[0] == len(observed),
                    "unreferenced evidence")
            require(db.execute("PRAGMA quick_check").fetchall() == [("ok",)], "database integrity check failed")
            return {"head": head, "entries": len(items), "objects": len(observed), "bytes_checked": True}

        def summary(rec):
            i = rec["id"]
            category = "received-unreviewed" if rec["kind"] == "received" else "recorded"
            return {**rec, "superseded_by": replaced.get(i), "review_ids": reviews.get(i, []),
                    "source_status": category}

        if action in ("show", "export", "restore"):
            require(key in items, "unknown record")
            rec = items[key]
            if action == "restore":
                return {"head": head, **restore(db, rec, target)}
            if action == "export":
                require(key not in replaced, "export the current correction instead")
                return {"head": head, **export(db, rec, target)}
            for ref in rec["evidence"]:
                blob(db, ref)
            return {"head": head, "record": summary(rec), "bytes_checked": True}
        require(1 <= limit <= 100 and offset >= 0, "limit must be 1..100 and offset must be nonnegative")
        require(not offset or expected is not None, "supply the previous head for pagination")
        if query is not None:
            require(query.strip(), "provide a search term")
        def normal(s):
            return unicodedata.normalize("NFKC", s).casefold()
        hits = []
        for rec in reversed(list(items.values())):
            if topic and rec["topic"] != topic:
                continue
            if action == "resume" and rec["id"] in replaced:
                continue
            if query and not any(normal(query) in normal(str(v)) for v in rec.values()):
                continue
            hits.append(summary(rec))
        stop = min(offset + limit, len(hits))
        return {"head": head, "found": len(hits), "more": stop < len(hits),
                "next_offset": stop if stop < len(hits) else None,
                "records": hits[offset:stop], "bytes_checked": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--head", help="refuse to mix two archive revisions")
    subs = parser.add_subparsers(dest="action", required=True)
    subs.add_parser("init")
    subs.add_parser("verify")
    for name in ("add", "receive"):
        cmd = subs.add_parser(name)
        cmd.add_argument("draft", type=Path)
        cmd.add_argument("--apply", metavar="PLAN")
        if name == "receive":
            cmd.add_argument("--id", required=True)
    for name in ("find", "resume"):
        cmd = subs.add_parser(name)
        if name == "find":
            cmd.add_argument("query")
        cmd.add_argument("--topic", required=name == "resume")
        cmd.add_argument("--limit", type=int, default=10)
        cmd.add_argument("--offset", type=int, default=0)
    for name in ("show", "export", "restore"):
        cmd = subs.add_parser(name)
        cmd.add_argument("key")
        if name in ("export", "restore"):
            cmd.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "init":
            require(args.head is None, "init creates an empty archive")
            result = init(args.db)
        elif args.action in ("add", "receive"):
            require(args.action == "add" or args.id.strip(), "supply a new local ID")
            result = add(args.db, args.draft, args.apply, getattr(args, "id", None), args.head)
        else:
            result = view(args.db, args.action, expected=args.head, key=getattr(args, "key", None),
                          query=getattr(args, "query", None), topic=getattr(args, "topic", None),
                          target=getattr(args, "out", None), limit=getattr(args, "limit", 10),
                          offset=getattr(args, "offset", 0))
    except (ValueError, OSError, sqlite3.Error, RuntimeError, TypeError, KeyError, OverflowError) as exc:
        parser.error(str(exc) if isinstance(exc, Invalid) else "cannot complete operation, check the files and format")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())

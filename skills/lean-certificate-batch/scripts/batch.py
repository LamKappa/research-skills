#!/usr/bin/env python3
"""Read the bundled standard, initialize a local policy, start a batch or replay its receipt."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
from contextlib import contextmanager

KEYS = {"version", "sha256", "document", "selector", "lean_commit",
        "audit_sha256", "permitted_axioms"}
VERSION = re.compile(r"v[0-9]+(?:\.[0-9]+)*")
DIGEST = re.compile("[0-9a-f]{64}")
MAX_METADATA = 1024 * 1024
MAX_DOCUMENT = 16 * 1024 * 1024
MAX_AUDIT = 64 * 1024 * 1024
STANDARD = Path(__file__).resolve().parents[1] / "standard"
STANDARD_FILES = ("CertificateRules.v1.0.md", "CertificateAudit.lean")
PERMITTED = ["propext", "Quot.sound", "Classical.choice"]
RELEASE = r"4\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?"
SELECTOR = re.compile(r"(?:leanprover/lean4:)?v?(" + RELEASE + r")")
BANNER = re.compile(r"Lean \(version (" + RELEASE + r"), [^,\n]+, commit ([a-f0-9]{40}), [^()\r\n]+\)")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def check_binding(version, digest):
    require(isinstance(version, str) and VERSION.fullmatch(version)
            and isinstance(digest, str) and DIGEST.fullmatch(digest),
            "Supply an exact version and a lowercase SHA-256 digest of the full document.")


def clean_text(value):
    return isinstance(value, str) and bool(value.strip()) and not any(ord(c) < 32 for c in value)


def relative(name):
    require(clean_text(name) and "\\" not in name and ":" not in name
            and all(p not in ("", ".", "..") and not p.startswith(".") for p in name.split("/")),
            "Use a visible relative path within the rules directory.")
    return name


def metadata(data):
    require(isinstance(data, dict) and set(data) == KEYS, "Unexpected receipt fields.")
    check_binding(data["version"], data["sha256"])
    require(all(clean_text(data[k]) for k in KEYS - {"permitted_axioms"})
            and DIGEST.fullmatch(data["audit_sha256"])
            and isinstance(data["permitted_axioms"], list)
            and all(clean_text(v) for v in data["permitted_axioms"])
            and len(set(data["permitted_axioms"])) == len(data["permitted_axioms"]),
            "Invalid toolchain, audit or axiom metadata.")
    relative(data["document"])
    return data


def parse_json(raw):
    def unique(pairs):
        result = dict(pairs)
        require(len(result) == len(pairs), "Duplicate JSON fields make the binding ambiguous.")
        return result

    try:
        return json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                          parse_constant=lambda _: require(False, "Invalid numeric constant."))
    except RecursionError as exc:
        raise ValueError("Excessive JSON nesting.") from exc


def parse_metadata(raw):
    require(len(raw) <= MAX_METADATA, "Oversized metadata.")
    return metadata(parse_json(raw))


def stamp(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


@contextmanager
def parent_dir(root, name):
    """Open existing path components without following links. Keep the parent descriptor."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(root, flags)
    try:
        for part in Path(name).parts[:-1]:
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd, Path(name).name
    finally:
        os.close(fd)


def receipt_path(name):
    name = os.fspath(name)
    require(clean_text(name) and "\\" not in name and not Path(name).is_absolute()
            and ".." not in Path(name).parts and name.rsplit("/", 1)[-1] not in {"", "."},
            "Choose a relative receipt filename under the current working directory.")
    return name


def read_file(root, name, limit):
    with parent_dir(root, name) as (parent, leaf):
        fd = os.open(leaf, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, "rb") as stream:
            before = os.fstat(fd)
            require(stat.S_ISREG(before.st_mode) and before.st_size <= limit,
                    "Expected a bounded ordinary file.")
            data = stream.read(before.st_size + 1)
            after = os.fstat(fd)
            current = os.stat(leaf, dir_fd=parent, follow_symlinks=False)
            require(len(data) == before.st_size and stamp(before) == stamp(after) == stamp(current),
                    "Input changed during the read.")
            require(stamp((root / name).lstat()) == stamp(current)
                    and (root / name).resolve(strict=True) == root / name,
                    "Input path changed during the read.")
            return data


def read_record(name):
    return parse_metadata(read_file(Path.cwd(), receipt_path(name), MAX_METADATA))


def save_record(name, info):
    raw = (json.dumps(metadata(info), ensure_ascii=False, indent=2) + "\n").encode()
    require(len(raw) <= MAX_METADATA, "Receipt exceeds its read-back limit.")
    with parent_dir(Path.cwd(), receipt_path(name)) as (parent, leaf):
        tmp = ".receipt-" + secrets.token_hex(16)
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(tmp, leaf, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        finally:
            os.unlink(tmp, dir_fd=parent)
    require(read_record(name) == info, "Receipt changed after creation.")


def rules_root(folder):
    require(clean_text(os.fspath(folder)), "Choose an explicit rules directory.")
    here = Path(folder).expanduser()
    require(here.is_dir() and not here.is_symlink(), "Missing or linked rules directory.")
    return here.resolve(strict=True)


def standard_files():
    """Verify the public template before printing or installing it. Never use a local fallback."""
    raw = read_file(STANDARD, "manifest.json", MAX_METADATA)
    profile = parse_json(raw)
    require(isinstance(profile, dict) and set(profile) == {"schema", "version", "document",
            "sha256", "audit", "audit_sha256", "permitted_axioms"}
            and profile["schema"] == "certificate-standard/v1" and profile["version"] == "v1.0"
            and (profile["document"], profile["audit"]) == STANDARD_FILES
            and profile["permitted_axioms"] == PERMITTED, "Unexpected public profile.")
    body = read_file(STANDARD, profile["document"], MAX_DOCUMENT)
    audit = read_file(STANDARD, profile["audit"], MAX_AUDIT)
    require(body and sha(body) == profile["sha256"] and audit and sha(audit) == profile["audit_sha256"],
            "Bundled standard or audit digest mismatch. Restore the verified package.")
    require(read_file(STANDARD, "manifest.json", MAX_METADATA) == raw, "Public profile changed.")
    return profile, body, audit


def compiler_identity(banner, selector):
    """Consume the caller-supplied Lean banner as text, never as a command."""
    require(isinstance(banner, str) and clean_text(banner.strip()), "Supply the complete lean --version output.")
    actual = BANNER.fullmatch(banner.strip())
    selected = SELECTOR.fullmatch(selector) if isinstance(selector, str) else None
    require(actual and selected and selected[1] == actual[1],
            "Expected matching, pinned Lean 4 versions and a full compiler commit. "
            "For custom selectors use the manual directory procedure.")
    return actual[2]


def initialize(folder, banner, selector=None):
    """Create one project-owned copy. Existing directories and user files are never merged."""
    profile, body, audit = standard_files()
    pin_file = Path.cwd() / "lean-toolchain"
    if pin_file.exists() or pin_file.is_symlink():
        pinned = read_file(Path.cwd(), "lean-toolchain", 1024).decode("utf-8").strip()
        require(selector is None or selector == pinned, "Explicit selector conflicts with lean-toolchain.")
        selector = pinned
    require(selector is not None, "Supply the actual release selector or initialize beside lean-toolchain.")
    revision = compiler_identity(banner, selector)
    info = metadata({**{k:profile[k] for k in ("version", "sha256", "document", "audit_sha256", "permitted_axioms")},
                     "selector":selector, "lean_commit":revision})
    row = {**info, "audit":profile["audit"]}
    index = {"schema":"certificate-rules/v1", "active":row["version"], "versions":[row]}
    index_bytes = (json.dumps(index, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    target = receipt_path(folder)
    require(all(not part.startswith(".") for part in Path(target).parts),
            "Use a new visible directory for the policy.")
    require(not (Path.cwd() / target).resolve().is_relative_to(STANDARD.parent),
            "Choose a project directory outside this skill.")
    with parent_dir(Path.cwd(), target) as (parent, name):
        try:
            os.mkdir(name, mode=0o700, dir_fd=parent)
        except FileExistsError:
            raise ValueError("The target directory already exists. Keep its policy and receipts.") from None
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=parent)
        try:
            # Write the activation index last. An incomplete directory has no usable active entry.
            for filename, data in ((row["document"], body), (row["audit"], audit), ("index.json", index_bytes)):
                dest = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                               0o600, dir_fd=fd)
                with os.fdopen(dest, "wb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            require(os.path.samestat(os.fstat(fd), os.stat(name, dir_fd=parent, follow_symlinks=False)),
                    "Policy directory changed during creation.")
        finally:
            os.close(fd)
    installed, text = from_directory(target)
    require(installed == info and text.encode("utf-8") == body, "Policy read-back failed.")
    return {"created":target, "rules":info, "compiler_identity":"supplied banner", "batch_started":False}


def verify_compiler(info, banner):
    if banner is not None:
        require(compiler_identity(banner, info["selector"]) == info["lean_commit"],
                "The supplied compiler commit differs from the recorded revision.")


def describe(folder, version, document, audit, selector, lean_commit, axioms):
    root = rules_root(folder)
    document, audit = relative(document), relative(audit)
    require(document != audit and "index.json" not in (document, audit),
            "Keep the rules, audit material and index in separate files.")
    body = read_file(root, document, MAX_DOCUMENT)
    code = read_file(root, audit, MAX_AUDIT)
    require(body.decode("utf-8").strip() and code, "Empty rules or audit file.")
    entry = metadata(dict(version=version, sha256=sha(body), document=document, selector=selector,
                          lean_commit=lean_commit, audit_sha256=sha(code), permitted_axioms=axioms))
    return {**entry, "audit": audit}


def from_directory(folder, pinned=None, expected=None):
    root = rules_root(folder)
    raw = read_file(root, "index.json", MAX_METADATA)
    index = parse_json(raw)
    require(isinstance(index, dict) and set(index) == {"schema", "active", "versions"}
            and index["schema"] == "certificate-rules/v1" and isinstance(index["versions"], list),
            "Expected a certificate-rules/v1 index.")
    by_id = {}
    for row in index["versions"]:
        require(isinstance(row, dict) and set(row) == KEYS | {"audit"}, "Invalid rules entry.")
        info = metadata({k: v for k, v in row.items() if k != "audit"})
        audit = relative(row["audit"])
        require(info["document"] != audit and "index.json" not in (info["document"], audit),
                "The document, audit and index need distinct paths.")
        require(info["version"] not in by_id, "Duplicate version in index.")
        by_id[info["version"]] = (info, audit)
    require(isinstance(index["active"], str) and index["active"] in by_id, "Unknown active version.")
    selected = index["active"] if pinned is None else pinned[0]
    require(selected in by_id, "Recorded version unavailable. Do not substitute the current version.")
    info, audit = by_id[selected]
    validate_selection(info, pinned, expected)
    body = read_file(root, info["document"], MAX_DOCUMENT)
    code = read_file(root, audit, MAX_AUDIT)
    require(body and sha(body) == info["sha256"], "Rules digest mismatch.")
    require(code and sha(code) == info["audit_sha256"], "Audit digest mismatch.")
    require(read_file(root, "index.json", MAX_METADATA) == raw
            and read_file(root, info["document"], MAX_DOCUMENT) == body
            and read_file(root, audit, MAX_AUDIT) == code, "Rules changed during inspection.")
    text = body.decode("utf-8")
    require(text.strip(), "Empty rules document.")
    return info, text


def matches_header(header, info):
    lines = header.splitlines()
    if len(lines) < 2:
        return False
    words = [word for word in lines[0].split() if word != "·".encode()]
    return (words[-2:] == [info["version"].encode(), info["document"].encode()]
            and lines[1].split() == [b"SHA-256", info["sha256"].encode()])


def executable_reader(program):
    """A custom reader is opt-in. There is no search for executable files or shell evaluation."""
    command = Path(program)
    require(command.is_absolute() and command.is_file() and command.resolve(strict=True) == command
            and os.access(command, os.X_OK), "Choose the absolute path of a trusted reader, without links.")
    identity = stamp(command.lstat())
    env = {"PATH": os.defpath, "PYTHONNOUSERSITE": "1", "PYTHONUTF8": "1",
           "PYTHONDONTWRITEBYTECODE": "1", "LANG": "C"}

    def query(*args):
        require(stamp(command.lstat()) == identity and command.resolve(strict=True) == command,
                "The configured reader changed.")
        job = subprocess.run([str(command), "problem", "rules", *args], cwd=command.parent,
                             env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
                             shell=False)
        require(stamp(command.lstat()) == identity, "Reader changed during execution.")
        require(job.returncode == 0, "The configured reader rejected the request.")
        require(len(job.stdout) <= MAX_DOCUMENT + MAX_METADATA, "Oversized reader response.")
        return job.stdout
    return query


def validate_selection(info, pinned, expected):
    if pinned is not None:
        require((info["version"], info["sha256"]) == pinned, "Original version or rules digest differs.")
    if expected is not None:
        require(info == expected, "The original toolchain, audit or trust settings differ.")


def from_reader(query, pinned=None, expected=None):
    args = ["--at", pinned[0], "--expect", pinned[1]] if pinned is not None else []
    info = parse_metadata(query(*args, "--json"))
    validate_selection(info, pinned, expected)
    if pinned is not None:
        raw = query(*args)
    else:
        for attempt in range(3):
            try:
                raw = query("--expect", info["sha256"])
                break
            except ValueError:
                if attempt == 2:
                    raise
                after = parse_metadata(query("--json"))
                if after == info:
                    raise
                info = after
    header, sep, body = raw.partition(b"\n\n")
    require(sep and body and len(body) <= MAX_DOCUMENT and sha(body) == info["sha256"]
            and matches_header(header, info), "Incomplete or inconsistent reader response.")
    require(parse_metadata(query(*args, "--json")) == info, "Reader metadata changed during inspection.")
    text = body.decode("utf-8")
    require(text.strip(), "Empty rules document.")
    return info, text


def load(*, folder="certificate-rules", reader=None, pinned=None, expected=None):
    if pinned is not None:
        check_binding(*pinned)
    if reader is not None:
        return from_reader(executable_reader(reader), pinned, expected)
    return from_directory(folder, pinned, expected)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    show = sub.add_parser("standard", allow_abbrev=False, help="print the full bundled public standard")
    show.add_argument("--json", action="store_true", help="include the portable profile and complete rules")
    setup = sub.add_parser("init", allow_abbrev=False, help="create a new rules directory for a pinned Lean 4 project")
    setup.add_argument("--rules-dir", default="certificate-rules", help="a new project-relative directory")
    setup.add_argument("--selector", help="pinned release selector, default read from lean-toolchain here")
    setup.add_argument("--lean-version", required=True, help="full output of lean --version from the selected SDK")
    for action in ("start", "replay"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        src = cmd.add_mutually_exclusive_group()
        src.add_argument("--rules-dir", default="certificate-rules",
                         help="local policy directory, default ./certificate-rules")
        src.add_argument("--reader", help="absolute path to a trusted executable implementing problem rules")
        cmd.add_argument("--record", help="receipt relative to the current directory, never overwritten")
        cmd.add_argument("--json", action="store_true", help="print the complete rules and binding as JSON")
        cmd.add_argument("--lean-version", help="check supplied lean --version output against this binding")
        if action == "replay":
            cmd.add_argument("--at", help="recorded version, paired with --expect")
            cmd.add_argument("--expect", help="recorded lowercase SHA-256 of the complete rules")
    describe_cmd = sub.add_parser("describe", allow_abbrev=False,
                                  help="print metadata for a policy entry without publishing it")
    describe_cmd.add_argument("--rules-dir", default="certificate-rules")
    for key in ("version", "document", "audit", "selector", "lean-commit"):
        describe_cmd.add_argument("--" + key, required=True)
    describe_cmd.add_argument("--axiom", action="append", default=[])
    a = parser.parse_args(argv)
    try:
        if a.action == "standard":
            profile, raw, _ = standard_files()
            if a.json:
                raw = (json.dumps({"profile":profile,"body":raw.decode("utf-8")}, ensure_ascii=False) + "\n").encode()
            sys.stdout.buffer.write(raw)
            return
        if a.action == "init":
            result = initialize(a.rules_dir, a.lean_version, a.selector)
            sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
            return
        if a.action == "describe":
            entry = describe(a.rules_dir, a.version, a.document, a.audit, a.selector, a.lean_commit, a.axiom)
            print(json.dumps(entry, ensure_ascii=False, indent=2))
            return
        opts = {"folder":a.rules_dir, "reader":a.reader}
        if a.action == "start":
            if a.record is not None:
                with parent_dir(Path.cwd(), receipt_path(a.record)) as (parent, leaf):
                    try:
                        os.stat(leaf, dir_fd=parent, follow_symlinks=False)
                    except FileNotFoundError:
                        pass
                    else:
                        raise ValueError("Receipt exists. Check its batch and use replay.")
            info, body = load(**opts)
            verify_compiler(info, a.lean_version)
            if a.record is not None:
                save_record(a.record, info)
        elif a.record is not None:
            require(a.at is None and a.expect is None, "Choose a receipt or supply both --at and --expect.")
            original = read_record(a.record)
            info, body = load(pinned=(original["version"], original["sha256"]), expected=original, **opts)
            require(read_record(a.record) == original, "Receipt changed during replay.")
        else:
            info, body = load(pinned=(a.at, a.expect), **opts)
        if a.action == "replay":
            verify_compiler(info, a.lean_version)
        if a.json:
            output = json.dumps({"rules": info, "body": body}, ensure_ascii=False) + "\n"
        else:
            output = json.dumps(info, ensure_ascii=False, separators=(",", ":")) + "\n\n" + body
        sys.stdout.buffer.write(output.encode("utf-8"))
    except (OSError, ValueError, subprocess.TimeoutExpired, RuntimeError) as exc:
        message = str(exc) if type(exc) == ValueError else type(exc).__name__
        parser.exit(1, f"Cannot verify the batch rules. {message}\n")


if __name__ == "__main__":
    main()

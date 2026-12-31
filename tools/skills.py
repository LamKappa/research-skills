#!/usr/bin/env python3
"""Check, install or package a selection from a Research Skills checkout."""
import argparse
from hashlib import sha256
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_STORED


ROOT = Path(__file__).resolve().parents[1]
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z0-9.-]+)?")
LICENSES = {"MIT", "Apache-2.0", "MIT OR Apache-2.0"}


class Invalid(ValueError):
    pass


def require(test, message):
    if not test:
        raise Invalid(message)


def digest(data):
    return sha256(data).hexdigest()


def canonical(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def unique(pairs):
    result = {}
    for k, v in pairs:
        require(k not in result, "duplicate catalog key")
        result[k] = v
    return result


def safe_file(root, name):
    require(isinstance(name, str) and len(name) <= 220 and all(
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", piece) and not piece.endswith(".")
        for piece in name.split("/")), "invalid catalog path")
    path = root / name
    require(path.resolve(strict=True) == path and path.is_file()
            and path.stat().st_size <= 2_000_000, f"invalid file {name}")
    return path.read_bytes()


def verify(root=ROOT):
    root = root.resolve(strict=True)
    items = json.loads(safe_file(root, "catalog.json"), object_pairs_hook=unique)
    require(set(items) == {"schema", "version", "skills"} and items["schema"] == 1
            and VERSION.fullmatch(items["version"]), "invalid catalog header")
    skills = items["skills"]
    require(isinstance(skills, dict) and skills, "empty catalog")
    payloads = {}
    for name, detail in skills.items():
        require(len(name) <= 64 and SLUG.fullmatch(name), "invalid skill name")
        require(set(detail) == {"license", "files"} and detail["license"] in LICENSES, "invalid metadata")
        entries = detail["files"]
        require(isinstance(entries, dict) and {"SKILL.md", "LICENSE", "agents/openai.yaml"} <= set(entries),
                f"incomplete catalog for {name}")
        seen, content = set(), {}
        for filename, stamp in sorted(entries.items()):
            require(filename.casefold() not in seen, f"ambiguous path in {name}")
            seen.add(filename.casefold())
            key = f"skills/{name}/{filename}"
            data = safe_file(root, key)
            require(digest(data) == stamp, f"digest mismatch in {key}")
            content[filename] = data
        front = content["SKILL.md"].decode().split("---\n", 2)
        require(len(front) == 3 and front[0] == "" and front[2].strip(), f"invalid entry for {name}")
        header = front[1].splitlines()
        require("name: " + name in header and "license: " + detail["license"] in header,
                f"incorrect name or license for {name}")
        require(any(s.startswith("description: ") and 0 < len(s[13:].strip('" ')) <= 1024 for s in header),
                f"invalid description for {name}")
        require("$" + name in content["agents/openai.yaml"].decode(), f"wrong invocation for {name}")
        for filename, data in content.items():
            if not filename.endswith(".md"):
                continue
            for target in markdown_links(data.decode()):
                check_link(filename, target, content)
        payloads[name] = content

    actual = set()
    for path in (root / "skills").rglob("*"):
        rel = path.relative_to(root / "skills")
        require(not path.is_symlink(), "links are not allowed in skills")
        if "__pycache__" in rel.parts or path.name == ".DS_Store":
            continue
        if not path.is_dir():
            actual.add(rel.as_posix())
    require(actual == {f"{name}/{path}" for name, files in payloads.items() for path in files},
            "unexpected skill files, check catalog.json")
    return items, payloads


def markdown_links(text):
    in_code = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_code = not in_code
        elif not in_code:
            yield from re.findall(r"\[[^]\n]*\]\(([^)\s]+)\)", line)


def check_link(filename, target, files):
    if target.startswith(("https://", "#")):
        return
    parts = list(PurePosixPath(filename).parent.parts)
    path = target.split("#")[0]
    require(not path.startswith(("/", "\\")) and ":" not in path, "unsafe link target")
    for bit in path.split("/"):
        if bit == "..":
            require(parts, "link outside skill")
            parts.pop()
        elif bit != ".":
            parts.append(bit)
    require("/".join(parts) in files, f"broken link from {filename} to {target}")


def archive(name, files):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as dest:
        for path, data in sorted(files.items()):
            member = ZipInfo(f"{name}/{path}", (1980, 1, 1, 0, 0, 0))
            member.create_system = 3
            member.external_attr = (stat.S_IFREG | 0o644) << 16
            dest.writestr(member, data)
    with ZipFile(buffer, "r") as check:
        require(check.namelist() == [f"{name}/{p}" for p in sorted(files)], "invalid ZIP contents")
        for path, data in files.items():
            require(check.read(f"{name}/{path}") == data, "archive verification failed")
    return buffer.getvalue()


def build(version, selected, payloads, output):
    packages = {f"{name}-{version}.zip": archive(name, payloads[name]) for name in sorted(selected)}
    sums = {filename: digest(content) for filename, content in packages.items()}
    packages["SHA256SUMS"] = "".join(f"{value}  {name}\n" for name, value in sums.items()).encode()
    output.mkdir(mode=0o700)
    for filename, content in packages.items():
        with (output / filename).open("xb") as stream:
            stream.write(content)
        require((output / filename).read_bytes() == content, "output verification failed")
    return sums


def ensure_destination(project, name):
    project = project.expanduser().resolve(strict=True)
    require(project.is_dir() and project != ROOT and not project.is_relative_to(ROOT / "skills"),
            "choose an existing target project outside this skill distribution")
    if name == "cowork":
        for base in (project, *project.parents):
            marker = base / ".codex/cowork.paused"
            require(not marker.exists() and not marker.is_symlink(), "Cowork is paused in that project")
    parent = project
    for part in (".agents", "skills"):
        parent = parent / part
        require(not parent.is_symlink() and (not parent.exists() or parent.is_dir())
                and parent.resolve() == parent, "unsafe project skill path")
    destination = parent / name
    require(not destination.exists() and not destination.is_symlink(), "a skill with that name already exists")
    return destination


def install(project, name, files, apply=None):
    require(SLUG.fullmatch(name), "invalid selection")
    destination = ensure_destination(project, name)
    plan = digest(canonical([str(destination), {p: digest(d) for p, d in files.items()}]))
    summary = {"skill": name, "files": len(files), "destination": str(destination), "plan": plan,
               "installed": False}
    if apply is None:
        return summary
    require(plan == apply, "plan changed, preview again")
    destination.parent.mkdir(parents=True, exist_ok=True)
    ensure_destination(project, name)
    temp = Path(tempfile.mkdtemp(prefix=".install-", dir=destination.parent))
    try:
        for rel, value in files.items():
            file = temp / rel
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as stream:
                stream.write(value)
            require(safe_file(temp, rel) == value, "installation read-back failed")
        require(ensure_destination(project, name) == destination, "destination changed")
        temp.rename(destination)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    summary["installed"] = True
    return summary


def test(selected):
    with tempfile.TemporaryDirectory(prefix="skill-tests-") as directory:
        work = Path(directory)
        home = work / "home"
        home.mkdir()
        env = {"HOME": str(home), "TMPDIR": str(work), "PYTHONDONTWRITEBYTECODE": "1",
               "PATH": os.pathsep.join([str(Path(sys.executable).parent), os.defpath]), "LANG": "en_US.UTF-8"}
        for name in [*sorted(selected), "distribution"]:
            suite = ROOT / "tests" / name
            require(suite.is_dir() and any(suite.glob("test_*.py")), f"missing tests for {name}")
            print(f"\nTesting {name}", file=sys.stderr, flush=True)
            subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", str(suite)],
                           check=True, cwd=work, env=env)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for key in ("check", "build", "test"):
        command = actions.add_parser(key)
        if key != "check":
            command.add_argument("--skill", action="append", help="repeat for a subset")
        if key == "build":
            command.add_argument("--out", type=Path, required=True, help="a new directory")
    cmd = actions.add_parser("install")
    cmd.add_argument("name")
    cmd.add_argument("--project", type=Path, required=True)
    cmd.add_argument("--apply", metavar="PLAN", help="use the digest from a reviewed preview")
    args = parser.parse_args()
    try:
        catalog, payloads = verify()
        selected = [args.name] if args.action == "install" else getattr(args, "skill", None) or list(payloads)
        require(set(selected) <= payloads.keys() and len(set(selected)) == len(selected), "invalid selection")
        status = {"version": catalog["version"], "skills": sorted(selected)}
        if args.action == "build":
            require(not args.out.resolve().is_relative_to(ROOT / "skills"), "choose output outside skills")
            status["archives"] = build(catalog["version"], selected, payloads, args.out)
        elif args.action == "install":
            status = install(args.project, args.name, payloads[args.name], args.apply)
        elif args.action == "test":
            test(selected)
            status["tests"] = "passed"
        elif args.action == "check":
            status["verified_files"] = sum(map(len, payloads.values()))
        print(json.dumps(status, indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc) if isinstance(exc, Invalid) else "check inputs, existing paths and test output")


if __name__ == "__main__":
    main()

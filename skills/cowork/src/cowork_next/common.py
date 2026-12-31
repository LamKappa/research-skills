from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
import unicodedata
import uuid
from typing import Any


class CoworkError(Exception):
    """An expected validation, consistency or policy failure."""


def require(condition: Any, message: str) -> None:
    if not condition:
        raise CoworkError(message)


def require_active(root: Path) -> None:
    """Check the owner marker before opening project data, even from a nested cwd."""
    resolved = root.expanduser().resolve()
    for parent in (resolved, *resolved.parents):
        try:
            (parent / ".codex" / "cowork.paused").lstat()
        except FileNotFoundError:
            continue
        except OSError:
            raise CoworkError("cannot verify Cowork pause status") from None
        raise CoworkError("Cowork paused by project owner")


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def loads(value: str | None, default: Any = None) -> Any:
    return json.loads(value) if value else default


def digest(value: Any) -> str:
    raw = value if isinstance(value, bytes) else dumps(value).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def uid(prefix: str) -> str:
    return prefix + "_" + uuid.uuid4().hex[:24]


def ident(value: Any, name: str = "id", limit: int = 128) -> str:
    require(isinstance(value, str) and 0 < len(value) <= limit, f"invalid {name}")
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:@/+-]*", value), f"unsafe {name}")
    require(".." not in value and not value.endswith("/"), f"unsafe {name}")
    return value


def text(value: Any, name: str, limit: int, *, empty: bool = False) -> str:
    require(isinstance(value, str), f"{name} must be text")
    value = value.strip()
    require((empty or bool(value)) and len(value) <= limit, f"{name} empty or exceeds {limit} characters")
    require(not any(unicodedata.category(c) in {"Cc", "Cf", "Cs"} and c not in "\n\t" for c in value),
            f"control or bidi characters forbidden in {name}")
    return value


def tokens(value: Any, name: str, maximum: int = 32) -> list[str]:
    require(isinstance(value, list) and len(value) <= maximum, f"{name} must be a bounded list")
    return sorted(set(ident(v, name) for v in value))


def bounded_int(value: Any, name: str, lo: int, hi: int) -> int:
    require(type(value) is int and lo <= value <= hi, f"{name} must be {lo}..{hi}")
    return value


def safe_path(root: Path, relative: str, *, must_exist: bool = False) -> Path:
    """Reject symlinks inside managed/referenced paths; root aliases are canonicalized."""
    require(isinstance(relative, str) and bool(relative), "path is required")
    rel = Path(relative)
    require(not rel.is_absolute() and ".." not in rel.parts, "path must stay inside project")
    root = root.resolve()
    current = root
    for part in rel.parts:
        current = current / part
        require(not current.is_symlink(), f"symlink not allowed: {current}")
    resolved = current.resolve()
    require(resolved.is_relative_to(root), "path escaped project")
    if must_exist:
        require(resolved.is_file(), f"missing regular file: {relative}")
    return resolved


def relative_ref(value: str) -> str:
    text(value, "reference", 600)
    require(not Path(value).is_absolute() and ".." not in Path(value.split("#", 1)[0]).parts,
            "reference must be project-relative")
    return value


def atomic_write(path: Path, data: bytes, mode: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    require(not path.is_symlink(), "refuse symlink destination")
    old_mode = (path.stat().st_mode & 0o777) if path.exists() else 0o600
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, old_mode if mode is None else mode)
        os.replace(tmp, path)
        # Best effort directory fsync; not a claim of cross-file atomicity.
        try:
            dfd = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)
        except OSError:
            pass
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def rowdict(row: Any) -> dict[str, Any] | None:
    return dict(row) if row is not None else None

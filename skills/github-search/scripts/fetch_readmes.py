#!/usr/bin/env python3
"""Fetch a bounded batch of public repository READMEs at exact commits."""

import argparse
from base64 import b64decode, b64encode
from contextlib import suppress
from datetime import datetime, timezone
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
from stat import S_ISREG
from tempfile import NamedTemporaryFile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, build_opener

# Isolated Python does not put the script directory on the import path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from search_repositories import NoRedirect

API = "https://api.github.com"
MAX_REPOS = 12
MAX_RESPONSE = 2_000_000
MANIFEST_VERSION = 2
RETRYABLE = {"rate_limited", "network_error", "server_error", "access_restricted"}
PENDING = {"pending", "skipped_repo_budget", "skipped_after_stop"} | RETRYABLE


def timestamp():
    return datetime.now(timezone.utc).isoformat()


def fingerprint(data):
    return sha256(json.dumps(data, sort_keys=True, ensure_ascii=True,
                             separators=(",", ":")).encode()).hexdigest()


def selection(values, size):
    if values is None:
        return None
    if (not isinstance(values, (list, tuple)) or not values
            or any(type(i) is not int or not 1 <= i <= size for i in values)
            or len(values) != len(set(values))):
        raise ValueError("candidate positions must be unique integers in the saved audit")
    return sorted(values)



def validate_saved(out, audit, folder):
    if (not isinstance(out, dict) or out.get("format_version") != MANIFEST_VERSION
            or out.get("search_fingerprint") != fingerprint(audit)):
        raise ValueError("manifest version or search audit does not match")
    rows, order, runs = (out.get(k) for k in ("candidates", "triage_order", "runs"))
    if not all(isinstance(x, list) for x in (rows, order, runs)) or len(rows) != len(audit["repositories"]):
        raise ValueError("malformed resume manifest")
    if not all(isinstance(r, dict) for r in rows + runs + order):
        raise ValueError("malformed resume manifest")

    selected = selection(out.get("selected_candidates"), len(rows))
    chosen = None if selected is None else set(selected)
    expected = []
    for idx, (row, item) in enumerate(zip(rows, audit["repositories"]), 1):
        if row.get("candidate") != idx or not isinstance(row.get("status"), str):
            raise ValueError("malformed candidate mapping")
        if isinstance(item, dict) and any(row.get(k) != item.get(k) for k in (
                "full_name", "id", "page", "observed_rank")):
            raise ValueError("candidate identity differs from saved search")
        if (row["status"] == "not_selected") != (chosen is not None and idx not in chosen):
            raise ValueError("saved candidate selection does not match its statuses")
        filename = f"{idx:04d}.md"
        path = folder / filename
        if row["status"] == "readme_fetched":
            if (row.get("local_file") != filename or path.is_symlink() or not path.is_file()
                    or path.stat().st_size > MAX_RESPONSE
                    or sha256(path.read_bytes()).hexdigest() != row.get("file_digest")
                    or not re.fullmatch(r"[0-9a-f]{40}", str(row.get("commit", "")))
                    or not isinstance(row.get("path"), str)
                    or row.get("pinned_url") != pinned_url(
                        row.get("full_name"), row.get("commit"), row.get("path"))):
                raise ValueError(f"saved README differs or is missing for candidate {idx}")
            expected.append({"file": len(expected) + 1, "candidate": idx, "local_file": filename})
        elif path.exists() or path.is_symlink():
            raise ValueError(f"unexpected existing README for candidate {idx}; not overwritten")
    if expected != order:
        raise ValueError("saved triage mapping does not match candidate files")
    if (type(out.get("request_count")) is not int or type(out.get("attempted_repos")) is not int):
        raise ValueError("malformed resume counters")


def get_json(opener, path):
    request = Request(API + path, headers={"Accept": "application/vnd.github+json",
                                           "User-Agent": "github-search-skill"})
    with opener.open(request, timeout=20) as response:
        body = response.read(MAX_RESPONSE + 1)
    if len(body) > MAX_RESPONSE:
        raise ValueError("response_size_limit")
    value = json.loads(body)
    if not isinstance(value, dict):
        raise ValueError("expected_json_object")
    return value


def readme(record):
    path, encoded = record.get("path"), record.get("content")
    if not isinstance(path, str) or not isinstance(encoded, str):
        raise ValueError("invalid_readme_response")
    if ("\\" in path or any(ord(c) < 32 for c in path)
            or any(part in ("", ".", "..") for part in path.split("/"))):
        raise ValueError("invalid_readme_path")
    p = PurePosixPath(path)
    if p.name.casefold() != "readme" and p.suffix.casefold() not in (".md", ".markdown"):
        raise ValueError("unsupported_readme_format")
    if record.get("encoding") != "base64" or record.get("type") != "file":
        raise ValueError("unsupported_readme_encoding")
    blob = b64decode("".join(encoded.split()), validate=True)
    blob.decode("utf-8-sig")
    if len(blob) > 900_000 or b"\0" in blob:
        raise ValueError("unsupported_readme_size_or_format")
    return path, blob


def pinned_url(name, commit, path):
    return f"https://github.com/{name}/blob/{commit}/{quote(path, safe='/')}"



def cache_entry(cache, repo_id, name, commit):
    identity = {"repo_id": repo_id, "repo": name.casefold(), "commit": commit}
    return cache / ("readme-v1-" + fingerprint(identity) + ".json"), identity


def cache_read(entry, identity):
    if entry.is_symlink():
        return None, "invalid"
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(entry, flags), "rb") as stream:
            if not S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None, "invalid"
            payload = stream.read(MAX_RESPONSE + 1)
        if len(payload) > MAX_RESPONSE:
            return None, "invalid"
        value = json.loads(payload)
        if not isinstance(value, dict) or value.get("identity") != identity:
            return None, "invalid"
        path, blob = readme(value)
        if value.get("file_digest") != sha256(blob).hexdigest():
            return None, "invalid"
        return (path, blob), "hit"
    except FileNotFoundError:
        return None, "miss"
    except (OSError, ValueError):
        return None, "invalid"


def cache_write(entry, identity, path, blob):
    value = {"identity": identity, "path": path, "type": "file", "encoding": "base64",
             "content": b64encode(blob).decode("ascii"), "file_digest": sha256(blob).hexdigest()}
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=entry.parent,
                                prefix=".github-readme-", delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(value, stream, ensure_ascii=True)
        temporary.replace(entry)
        return True
    except OSError:
        return False
    finally:
        if temporary is not None:
            with suppress(OSError):
                temporary.unlink(missing_ok=True)



def repo_name(value):
    return (isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", value)
            and value.split("/")[-1] not in (".", ".."))


def fetch(audit, limit, folder, opener=None, resume=False, cache=None, candidates=None):
    if (not isinstance(audit, dict) or audit.get("source") != "github-rest-repository-search"
            or not isinstance(audit.get("repositories"), list)):
        raise ValueError("expected search_repositories.py audit JSON")
    if not 1 <= limit <= MAX_REPOS:
        raise ValueError("invalid repository budget")
    candidates = selection(candidates, len(audit["repositories"]))
    if resume:
        if folder.is_symlink() or not folder.is_dir():
            raise ValueError("resume requires the original evidence directory")
    else:
        folder.mkdir()
    lock_path = folder / ".run.lock"
    if lock_path.is_symlink():
        raise ValueError("run lock cannot be a symbolic link")
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(lock_path, flags, 0o600), "r+b") as lock:
        if not S_ISREG(os.fstat(lock.fileno()).st_mode):
            raise ValueError("run lock is not a regular file")
        try:
            flock(lock, LOCK_EX | LOCK_NB)
        except BlockingIOError:
            raise ValueError("another fetch already has this evidence directory locked") from None
        return fetch_locked(audit, limit, folder, opener, resume, cache, candidates)


def fetch_locked(audit, limit, folder, opener, resume, cache, candidates):
    if cache is not None:
        if cache.resolve() == folder.resolve() or cache.resolve().is_relative_to(folder.resolve()):
            raise ValueError("choose a separate cache directory outside the evidence folder")
        if cache.is_symlink():
            raise ValueError("cache directory cannot be a symbolic link")
        cache.mkdir(exist_ok=True)
    opener = opener or build_opener(NoRedirect())
    manifest = folder / "manifest.json"
    if resume:
        if manifest.is_symlink():
            raise ValueError("manifest cannot be a symbolic link")
        out = json.loads(manifest.read_text(encoding="utf-8"))
        validate_saved(out, audit, folder)
        if candidates is not None and out.get("selected_candidates") != candidates:
            raise ValueError("cannot change candidate selection when resuming")
    else:
        rows, seen = [], set()
        out = {"format_version": MANIFEST_VERSION, "search_fingerprint": fingerprint(audit),
               "source_search": {k: audit.get(k) for k in
                                 ("query", "status", "checked_at_utc", "flags", "pages", "sort")},
               "checked_at_utc": timestamp(), "authentication": "anonymous",
               "request_count": 0, "attempted_repos": 0, "candidates": rows, "triage_order": [],
               "stop_reason": None, "runs": [], "selected_candidates": candidates}
        chosen = None if candidates is None else set(candidates)
        for idx, item in enumerate(audit["repositories"], 1):
            row = {"candidate": idx, "status": "invalid_candidate"}
            rows.append(row)
            if isinstance(item, dict):
                row.update({k: item.get(k) for k in ("full_name", "id", "page", "observed_rank")})
            if chosen is not None and idx not in chosen:
                row["status"] = "not_selected"
                continue
            if not isinstance(item, dict):
                continue
            name, rid = row["full_name"], row["id"]
            if not repo_name(name) or type(rid) is not int or rid < 1:
                continue
            if item.get("private", False) is not False or item.get("visibility", "public") != "public":
                row["status"] = "not_public"
            elif rid in seen:
                row["status"] = "duplicate_candidate"
            else:
                seen.add(rid)
                row["status"] = "pending"

    def save():
        temporary = None
        try:
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=folder,
                                    prefix=".manifest-", delete=False) as stream:
                temporary = Path(stream.name)
                print(json.dumps(out, ensure_ascii=True, indent=2), file=stream)
            temporary.replace(manifest)
        finally:
            if temporary is not None:
                with suppress(OSError):
                    temporary.unlink(missing_ok=True)

    def get(path):
        out["request_count"] += 1
        current_run["request_count"] += 1
        return get_json(opener, path)

    out["stop_reason"] = None
    current_run = {"started_at_utc": timestamp(), "repo_budget": limit,
                   "attempted_repos": 0, "request_count": 0, "status": "in_progress"}
    if cache is not None:
        current_run["readme_cache"] = {k: 0 for k in ("hit", "miss", "invalid", "write_error")}
    out["runs"].append(current_run)
    save()
    order = out["triage_order"]
    for row in out["candidates"]:
        if row["status"] not in PENDING:
            continue
        if out["stop_reason"]:
            if row["status"] not in RETRYABLE:
                row["status"] = "skipped_after_stop"
            continue
        if current_run["attempted_repos"] >= limit:
            if row["status"] not in RETRYABLE:
                row["status"] = "skipped_repo_budget"
            continue
        # Clear per-attempt fields; completed rows are never touched.
        for k in ("http_status", "failed_at", "retry-after", "x-ratelimit-reset",
                  "x-ratelimit-remaining", "commit", "default_branch", "detail"):
            row.pop(k, None)
        idx, name, rid = row["candidate"], row["full_name"], row["id"]
        current_run["attempted_repos"] += 1
        out["attempted_repos"] += 1
        phase = "repository"
        try:
            current = get("/repos/" + name)
            if current.get("private") is not False or current.get("visibility", "public") != "public":
                row["status"] = "not_public"
                save()
                continue
            if current.get("id") != rid or str(current.get("full_name", "")).casefold() != name.casefold():
                row["status"] = "repository_identity_changed"
                save()
                continue
            branch = current.get("default_branch")
            if not isinstance(branch, str) or not branch or any(
                    p in ("", ".", "..") for p in branch.split("/")):
                raise ValueError("invalid_default_branch")
            base = "/repos/" + name
            phase = "commit"
            ref = get(base + "/git/ref/" + quote("heads/" + branch, safe="/"))
            obj = ref.get("object")
            if not isinstance(obj, dict) or not isinstance(obj.get("sha"), str):
                raise ValueError("invalid_commit_ref")
            sha = obj["sha"]
            if (ref.get("ref") != "refs/heads/" + branch or obj.get("type") != "commit"
                    or not re.fullmatch(r"[0-9a-f]{40}", sha)):
                raise ValueError("invalid_commit_ref")
            row.update(commit=sha, default_branch=branch)
            phase = "readme"
            payload, source = None, "github"
            if cache is not None:
                entry, identity = cache_entry(cache, rid, name, sha)
                payload, lookup = cache_read(entry, identity)
                current_run["readme_cache"][lookup] += 1
            if payload is not None:
                path, blob = payload
                source = "pinned_cache"
            else:
                path, blob = readme(get(base + "/readme?" + urlencode({"ref": sha})))
                if cache is not None and not cache_write(entry, identity, path, blob):
                    current_run["readme_cache"]["write_error"] += 1
            filename = f"{idx:04d}.md"
            with (folder / filename).open("xb") as stream:
                stream.write(blob)
            row.update(status="readme_fetched", local_file=filename, path=path, readme_source=source,
                       file_digest=sha256(blob).hexdigest(),
                       pinned_url=pinned_url(name, sha, path))
            order.append({"file": len(order) + 1, "candidate": idx, "local_file": filename})
        except HTTPError as err:
            row.update(http_status=err.code, failed_at=phase)
            for key in ("Retry-After", "X-RateLimit-Remaining", "X-RateLimit-Reset"):
                if err.headers and key in err.headers:
                    row[key.lower()] = err.headers[key]
            err.close()
            status = "http_error"
            if err.code == 429 or (err.code == 403 and (
                "retry-after" in row or row.get("x-ratelimit-remaining") == "0"
            )):
                status = out["stop_reason"] = "rate_limited"
            elif err.code in (401, 403):
                status = out["stop_reason"] = "access_restricted"
            elif 500 <= err.code < 600:
                status = out["stop_reason"] = "server_error"
            elif err.code == 404:
                status = phase + "_unavailable"
            row["status"] = status
        except (URLError, TimeoutError, ConnectionError):
            row.update(status="network_error", failed_at=phase)
            out["stop_reason"] = "network_error"
        except ValueError as err:
            row.update(status="unsupported_or_invalid_response", failed_at=phase)
            # Do not echo raw API text or local credential-bearing details.
            if re.fullmatch(r"[a-z_]{1,80}", str(err)):
                row["detail"] = str(err)

        save()
    out["fetched_all_candidates"] = all(
        r["status"] in ("readme_fetched", "duplicate_candidate") for r in out["candidates"])
    out["fetched_all_selected"] = all(
        r["status"] in ("readme_fetched", "duplicate_candidate", "not_selected") for r in out["candidates"])
    out["not_selected_candidates"] = sum(r["status"] == "not_selected" for r in out["candidates"])
    out["pending_candidates"] = sum(r["status"] in PENDING for r in out["candidates"])
    current_run.update(status="ended", stop_reason=out["stop_reason"],
                       ended_at_utc=timestamp(), pending_candidates=out["pending_candidates"])
    save()
    return out


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("search_json", type=Path)
    cli.add_argument("output_folder", type=Path, help="new folder, or same folder for --resume")
    cli.add_argument("--repos", type=int, choices=range(1, MAX_REPOS + 1), default=5)
    cli.add_argument("--resume", action="store_true", help="continue the exact saved search")
    cli.add_argument("--cache", type=Path, help="opt-in shared cache for pinned public README bytes")
    cli.add_argument("--candidate", metavar="N", type=int, action="append",
                     help="fetch only these 1-based positions in the original audit; repeat as needed")
    args = cli.parse_args()
    try:
        with args.search_json.open(encoding="utf-8") as stream:
            out = fetch(json.load(stream), args.repos, args.output_folder, resume=args.resume, cache=args.cache,
                    candidates=args.candidate)
    except (ValueError, OSError) as err:
        cli.error(str(err))
    print(json.dumps({k: out[k] for k in
                      ("request_count", "fetched_all_candidates", "fetched_all_selected",
                       "not_selected_candidates", "pending_candidates", "stop_reason", "triage_order")}))
    return 0 if out["fetched_all_selected"] else 2


if __name__ == "__main__":
    raise SystemExit(main())

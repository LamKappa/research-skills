#!/usr/bin/env python3
"""Run a trusted Python computation in exact, resumable half-open blocks."""
import argparse
from contextlib import contextmanager
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import stat
import subprocess
import sys
import tempfile


MAX_BYTES = 2 * 1024 * 1024
MAX_BLOCKS = 10000
MAX_TOTAL = 64 * 1024 * 1024
FORMAT = "computation/1"


class Invalid(ValueError):
    pass


def require(value, message):
    if not value:
        raise Invalid(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def unique(pairs):
    out = {}
    for tag, value in pairs:
        require(tag not in out, "duplicate result key")
        out[tag] = value
    return out


def decode(raw):
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    encode(obj)  # Reject NaN, infinities and lone surrogates.
    return obj


def read(path, maximum=MAX_BYTES):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_size <= maximum, "invalid or oversized file")
    with path.open("rb") as stream:
        initial = os.fstat(stream.fileno())
        raw = stream.read(maximum + 1)
        closing = os.fstat(stream.fileno())
    final = path.lstat()
    stamps = {(s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
              for s in (st, initial, closing, final)}
    require(len(stamps) == 1 and len(raw) == st.st_size, "input changed while reading")
    return raw


def persist(path, value):
    raw = encode(value) + b"\n"
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".saving-", delete=False) as f:
            temp = Path(f.name)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.link(temp, path)  # Never replace a concurrent result.
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)
    require(read(path, MAX_TOTAL + MAX_BYTES) == raw, "write did not round-trip")


@contextmanager
def writer(root):
    try:
        import fcntl
    except ImportError:
        raise Invalid("writing checkpoints requires a POSIX file lock") from None
    require(root.is_dir() and not root.is_symlink(), "expected an ordinary results directory")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def execute(source, request, timeout):
    """The supplied script is trusted. A disposable cwd is not an OS sandbox."""
    with tempfile.TemporaryDirectory(prefix="calculation-") as directory:
        cwd = Path(directory)
        code = cwd / "job.py"
        code.write_bytes(source)
        require(code.read_bytes() == source, "script copy failed")
        env = {"HOME": str(cwd), "TMPDIR": str(cwd), "PATH": os.defpath,
               "LANG": "C", "LC_ALL": "C"}
        with tempfile.TemporaryFile(dir=cwd) as output:
            try:
                result = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(code)],
                                        input=encode(request), cwd=cwd, env=env, timeout=timeout,
                                        stdout=output, stderr=subprocess.DEVNULL, shell=False)
            except subprocess.TimeoutExpired:
                raise Invalid("child timed out, check its state before resuming") from None
            require(result.returncode == 0, f"script exited with code {result.returncode}")
            output.seek(0)
            raw = output.read(MAX_BYTES + 1)
            require(len(raw) <= MAX_BYTES, "per-block result exceeds 2 MiB")
            return decode(raw)


def fingerprint(filename):
    h = hashlib.sha256()
    with Path(filename).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def validate_plan(plan):
    require(isinstance(plan, dict) and set(plan) == {
        "format", "program", "input", "checker", "start", "stop", "size", "combine", "runtime"},
        "invalid plan")
    require(plan["format"] == FORMAT and plan["combine"] in {"sum-int", "sum-rational", "collect"},
            "unsupported plan")
    for k in ("input", "program", "checker"):
        if k == "checker" and plan[k] is None:
            continue
        require(isinstance(plan[k], str) and re.fullmatch("[a-f0-9]{64}", plan[k]), "invalid file digest")
    require(all(type(plan[k]) is int for k in ("start", "stop", "size")), "bounds must be integers")
    start, stop, size = plan["start"], plan["stop"], plan["size"]
    require(start < stop and size > 0 and (stop - start + size - 1) // size <= MAX_BLOCKS,
            "expected 1..10000 nonempty blocks")
    return [(i, min(i + size, stop)) for i in range(start, stop, size)]


def make_plan(program, raw_input, checker, start, stop, size, combine):
    plan = {"format": FORMAT, "program": digest(program), "input": digest(raw_input),
            "checker": digest(checker) if checker is not None else None,
            "start": start, "stop": stop, "size": size, "combine": combine,
            "runtime": {"python": platform.python_version(), "implementation": platform.python_implementation(),
                        "binary": fingerprint(sys.executable), "system": platform.system(),
                        "machine": platform.machine(), "runner": fingerprint(__file__)}}
    validate_plan(plan)
    return plan


def fraction(value):
    require(isinstance(value, str) and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:/[1-9][0-9]*)?", value),
            "expected an integer or rational as a string")
    return Fraction(value)


def combine_values(values, mode):
    if mode == "sum-int":
        require(all(type(v) is int for v in values), "expected exact integer results")
        return sum(values)
    if mode == "sum-rational":
        return str(sum((fraction(v) for v in values), Fraction()))
    return values


def block(plan_hash, idx, bounds, value):
    data = {"plan": plan_hash, "index": idx, "start": bounds[0], "stop": bounds[1], "value": value}
    return {"block": data, "digest": digest(encode(data))}


def summary(plan, values, stamps):
    result = combine_values(values, plan["combine"])
    body = {"plan": digest(encode(plan)), "blocks": len(stamps),
            "start": plan["start"], "stop": plan["stop"], "ordered_digests": digest(encode(stamps)),
            "result": result, "checker": plan["checker"], "check": "passed" if plan["checker"] else "not_run"}
    return {"summary": body, "digest": digest(encode(body))}


def scan(root, expected=None):
    require(root.is_dir() and not root.is_symlink(), "choose an ordinary output directory")
    manifest = decode(read(root / "plan.json"))
    require(isinstance(manifest, dict) and set(manifest) == {"plan", "digest"}, "invalid manifest")
    plan = manifest["plan"]
    blocks = validate_plan(plan)
    token = digest(encode(plan))
    require(token == manifest["digest"] and (expected is None or token == expected),
            "program, input, checker, runtime or plan changed")
    allowed = {"plan.json", "result.json"} | {f"block-{i:05d}.json" for i in range(len(blocks))}
    for path in root.iterdir():
        require(not path.is_symlink() and path.is_file()
                and (path.name in allowed or path.name.startswith(".saving-")), "unexpected output entry")
    values, stamps, total = [], [], 0
    for i, bounds in enumerate(blocks):
        path = root / f"block-{i:05d}.json"
        if not path.exists():
            continue
        require(i == len(values), "gap in completed blocks")
        obj = decode(read(path, MAX_BYTES + 1024))
        value = obj["block"]["value"]
        canonical = block(token, i, bounds, value)
        require(encode(canonical) == encode(obj), "incorrect block bounds, plan or digest")
        total += len(encode(value))
        require(total <= MAX_TOTAL, "combined block storage exceeds 64 MiB")
        values.append(value)
        stamps.append(obj["digest"])
    combine_values(values, plan["combine"])
    final = root / "result.json"
    if final.exists():
        require(len(blocks) == len(values), "result without full coverage")
        require(encode(decode(read(final, MAX_TOTAL + MAX_BYTES))) == encode(summary(plan, values, stamps)),
                "stored result does not match blocks")
    return plan, blocks, values, stamps, final.exists()


def describe(plan, blocks, values, stamps, finished):
    out = {"status": "complete" if finished else "partial", "plan": digest(encode(plan)),
           "completed_blocks": len(values), "total_blocks": len(blocks),
           "next_start": blocks[len(values)][0] if len(values) < len(blocks) else None}
    if finished:
        record = summary(plan, values, stamps)
        result = record["summary"]["result"]
        out.update(result_digest=record["digest"], check=record["summary"]["check"])
        if len(encode(result)) <= 4096:
            out["result"] = result
        else:
            out["result_file"] = "result.json"
    return out


def calculate(args):
    require(math.isfinite(args.timeout) and args.timeout > 0, "provide a positive per-call timeout")
    require(args.limit is None or args.limit > 0, "limit must be positive")
    program, raw = read(args.program), read(args.input)
    checker = read(args.checker) if args.checker else None
    input_data = decode(raw)
    plan = make_plan(program, raw, checker, args.start, args.stop, args.size, args.combine)
    token = digest(encode(plan))
    root = args.out
    if not args.resume:
        root.mkdir(mode=0o700)
    with writer(root):
        if not args.resume:
            persist(root / "plan.json", {"plan": plan, "digest": token})
        old, blocks, values, stamps, done = scan(root, token)
        if done:
            return describe(old, blocks, values, stamps, True)
        total = sum(len(encode(v)) for v in values)
        start_at = len(values)
        for i in range(start_at, len(blocks)):
            if args.limit is not None and i - start_at >= args.limit:
                break
            a, b = blocks[i]
            value = execute(program, {"input": input_data, "start": a, "stop": b}, args.timeout)
            combine_values([value], args.combine)
            total += len(encode(value))
            require(total <= MAX_TOTAL, "combined block storage exceeds 64 MiB")
            obj = block(token, i, (a, b), value)
            persist(root / f"block-{i:05d}.json", obj)
            values.append(value)
            stamps.append(obj["digest"])
        if len(values) == len(blocks):
            finished = summary(plan, values, stamps)
            if checker is not None:
                verdict = execute(checker, {"input": input_data, "start": plan["start"], "stop": plan["stop"],
                                            "result": finished["summary"]["result"]}, args.timeout)
                require(verdict is True, "separate check did not return JSON true")
            current = scan(root, token)
            require(current[3] == stamps and not current[4], "block data changed during computation")
            persist(root / "result.json", finished)
        return describe(*scan(root, token))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action", required=True)
    cmd = commands.add_parser("run", help="execute a trusted program, including on resume")
    cmd.add_argument("--program", required=True, type=Path)
    cmd.add_argument("--input", required=True, type=Path)
    cmd.add_argument("--checker", type=Path)
    cmd.add_argument("--out", required=True, type=Path)
    cmd.add_argument("--combine", choices=["sum-int", "sum-rational", "collect"], required=True)
    for name in ("start", "stop", "size"):
        cmd.add_argument("--" + name, type=int, required=True)
    cmd.add_argument("--timeout", type=float, default=120)
    cmd.add_argument("--limit", type=int, help="stop after this many new chunks")
    cmd.add_argument("--resume", action="store_true")
    verify = commands.add_parser("verify", help="check local saved results without executing code")
    verify.add_argument("--out", required=True, type=Path)
    verify.add_argument("--plan", help="expected plan digest")
    args = cli.parse_args()
    try:
        report = calculate(args) if args.action == "run" else describe(*scan(args.out, args.plan))
    except (OSError, ValueError, RuntimeError, OverflowError, KeyError, TypeError) as exc:
        cli.error(str(exc) if isinstance(exc, Invalid) else "check inputs, permissions and saved output")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "complete" else 3


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Build only the bundled packing example in a new directory using a trusted Lean 4 SDK."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parent))
import batch
import check_audit

PACKAGE = Path(__file__).resolve().parents[1]
EXAMPLE = PACKAGE / "examples/packing"
SOURCE_FILES = ["Task.lean", "Checker.lean", "Instance.lean", "Consumer.lean", "Review.lean", "scope.json"]
require = batch.require


def ordinary_binary(path):
    require(path.is_absolute() and path.is_file() and path.resolve(strict=True) == path
            and os.access(path, os.X_OK), "Select a trusted, installed compiler by its real absolute path.")
    require(path.name == "lean" and (path.parent.parent / "lib/lean/Init.olean").is_file(),
            "Select the SDK's bin/lean directly, not a toolchain proxy.")


def fingerprint(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def write(path, data):
    with path.open("xb") as f:
        f.write(data)
    require(path.read_bytes() == data, "Output read-back failed.")


def run(lean, target, replay=False):
    ordinary_binary(lean)
    checker = lean.with_name("leanchecker")
    if replay:
        require(checker.resolve() == checker and checker.is_file() and os.access(checker, os.X_OK),
                "The requested replay needs leanchecker in the selected SDK.")
    tools = [lean, checker] if replay else [lean]
    identities = {p.name:fingerprint(p) for p in tools}
    source = {name:batch.read_file(EXAMPLE, name, batch.MAX_METADATA) for name in SOURCE_FILES}
    scope = check_audit.check_scope(batch.parse_json(source["scope.json"]))
    require(scope["modules"] == [Path(p).stem for p in SOURCE_FILES[:4]], "Check the example manifest.")
    batch.standard_files()
    require(not target.resolve().is_relative_to(PACKAGE), "Choose an output directory outside the skill.")
    target.mkdir(mode=0o700)
    root = target.resolve(strict=True)
    for folder in ("home","tmp"):
        (root / folder).mkdir(mode=0o700)
    env = {"HOME":str(root/"home"), "TMPDIR":str(root/"tmp"),
           "PATH":str(lean.parent) + os.pathsep + os.defpath, "LEAN_PATH":str(root),
           "LEAN_NUM_THREADS":"1", "LANG":"C"}
    steps = []
    def command(name, exe, *args, timeout=180):
        start = monotonic()
        process = subprocess.run([exe,*args], env=env, cwd=root, timeout=timeout,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, shell=False)
        log = root / (name+".log")
        write(log, process.stdout)
        steps.append({"command":[exe.name,*args], "exit_code":process.returncode,
                      "wall_seconds":round(monotonic()-start, 6), "log":log.name,
                      "log_sha256":batch.sha(process.stdout)})
        require(process.returncode == 0, f"Check {log.name} in the output directory.")
        return process.stdout

    banner = command("version", lean, "--version").decode("utf-8").strip()
    actual = batch.BANNER.fullmatch(banner)
    require(actual, "Unrecognized Lean release banner.")
    selector = "leanprover/lean4:v"+actual[1]
    batch.compiler_identity(banner, selector)
    write(root / "lean-toolchain", (selector+"\n").encode())
    original = Path.cwd()
    try:
        os.chdir(root)
        batch.initialize("certificate-rules", banner)
        pin, text = batch.load()
        batch.verify_compiler(pin, banner)
        batch.save_record("rules.json", pin)
        require(batch.sha(text.encode()) == pin["sha256"], "Rules binding failed.")
        audit = batch.read_file(root, "certificate-rules/CertificateAudit.lean", batch.MAX_DOCUMENT)
        require(batch.sha(audit) == pin["audit_sha256"], "Unexpected audit source.")
        source["CertificateAudit.lean"] = audit
        for name, raw in source.items():
            write(root / name, raw)
        for mod in [*scope["modules"], "CertificateAudit", "Review"]:
            command(mod, lean, "-j1", "-DwarningAsError=true", "-o", mod+".olean", mod+".lean")
        review = check_audit.verify(pin, source["scope.json"], (root/"Review.log").read_bytes(),
                                    steps[-1]["exit_code"], banner)
        write(root/"audit.json", check_audit.canonical(review)+b"\n")
        if replay:
            replay_log = command("kernel-replay", checker, "-v", "--fresh", "Consumer", timeout=600)
            require(b"replaying Consumer with --fresh" in replay_log, "Missing kernel replay acknowledgement.")
        require(batch.read_record("rules.json") == pin, "Receipt changed.")
        batch.load(pinned=(pin["version"], pin["sha256"]),expected=pin)
        require(all(batch.read_file(root,name,batch.MAX_METADATA)==raw for name,raw in source.items()),
                "Example sources changed during the run.")
        require(identities == {p.name:fingerprint(p) for p in tools},
                "A selected tool changed during the run.")
        result = {"schema":"packing-example/v1","tools":identities,
                  "runner_sha256":fingerprint(Path(__file__)),
                  "dependencies":"bundled Lean libraries only","selector":selector,"lean_commit":pin["lean_commit"],
                  "standard":pin["version"],"standard_sha256":pin["sha256"],
                  "sources":{k:batch.sha(v) for k,v in source.items()},
                  "compiled_files":{p.name:batch.sha(p.read_bytes()) for p in sorted(root.glob("*.olean*"))},
                  "steps":steps,"audit_sha256":review["summary_sha256"],
                  "kernel_replay":"fresh Consumer" if replay else "not requested",
                  "conclusion":"The packaged instance has an optimal allocation within six boxes.",
                  "limits":"Local example only. No independent review or benchmark claim."}
        write(root/"run.json", check_audit.canonical(result)+b"\n")
        return {"result":"example_checked","selector":selector,"policy":pin["version"],
                "modules":review["modules"],"axioms_by_root":review["axioms_by_root"],
                "replay":result["kernel_replay"],"records":["rules.json","audit.json","run.json"]}
    finally:
        os.chdir(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lean", required=True, type=Path, help="absolute path to the installed SDK's bin/lean")
    parser.add_argument("--out", required=True, type=Path, help="new, private output directory")
    parser.add_argument("--replay", action="store_true", help="also run the SDK's leanchecker --fresh Consumer")
    args = parser.parse_args()
    try:
        output = run(args.lean,args.out,args.replay)
        print(json.dumps(output, indent=2, ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"Example incomplete. {reason}\n")


if __name__ == "__main__":
    main()

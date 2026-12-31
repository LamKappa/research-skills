#!/usr/bin/env python3
"""Select a project-local Lean/Beam guide without installing or changing a toolchain."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tomllib

SUFFIX = ".exe" if os.name == "nt" else ""
VERSION = r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?"
PIN = re.compile(r"^(?:leanprover/lean4:)?v?(" + VERSION + r")$")
SELECTOR = re.compile(r"[a-zA-Z0-9][A-Za-z0-9_.+-]*(?:/[A-Za-z0-9_.+-]+:[A-Za-z0-9_.+-]+)?")
SKILL = Path(__file__).resolve().parents[1]


class Problem(Exception):
    pass


@dataclass(frozen=True)
class Project:
    root: Path
    selector: str | None
    pin: str | None


def version_of(selector):
    match = PIN.fullmatch(selector or "")
    return match[1] if match else None


def inspect_project(start):
    path = Path(start).expanduser().resolve(strict=True)
    if path.is_file():
        path = path.parent
    package = None
    for folder in (path, *path.parents):
        if package is None and any((folder / f).is_file() for f in ("lakefile.lean", "lakefile.toml")):
            package = folder
        pin = folder / "lean-toolchain"
        if pin.is_symlink():
            raise Problem("toolchain_file_is_a_link")
        if pin.exists():
            if not pin.is_file() or pin.stat().st_size > 512:
                raise Problem("invalid_toolchain_file")
            selector = pin.read_text(encoding="utf-8-sig").strip()
            if not SELECTOR.fullmatch(selector) or ".." in selector:
                raise Problem("invalid_toolchain_selector")
            return Project(package or folder, selector, version_of(selector))
        if (folder / ".git").exists():
            break
    if package is not None:
        return Project(package, None, None)
    raise Problem("no_lean_project")


def matches(left, right):
    return left == right or bool(version_of(left) and version_of(left) == version_of(right))


def elan_home():
    home = os.environ.get("ELAN_HOME")
    if home and not Path(home).is_absolute():
        raise Problem("relative_elan_home")
    return Path(home) if home else Path.home() / ".elan"


def selector_for(project):
    env = os.environ.get("ELAN_TOOLCHAIN")
    home = elan_home()
    settings_path = home / "settings.toml"
    settings = {}
    if settings_path.is_file():
        if settings_path.stat().st_size > 1024 * 1024:
            raise Problem("unexpected_elan_settings")
        settings = tomllib.loads(settings_path.read_text(encoding="utf-8"))
    overrides = settings.get("overrides", {})
    if not isinstance(overrides, dict):
        raise Problem("unexpected_elan_settings")
    override = next((overrides[str(p)] for p in (project.root, *project.root.parents)
                     if str(p) in overrides), None)
    selected = env or override or project.selector or settings.get("default_toolchain")
    if selected is not None:
        if not isinstance(selected, str) or not SELECTOR.fullmatch(selected) or ".." in selected:
            raise Problem("invalid_elan_selection")
        if project.selector and not matches(project.selector, selected):
            raise Problem("elan_override_conflicts_with_project")
    return selected


def executable(p):
    return p.is_file() and os.access(p, os.X_OK)


def installed_sdk(selector):
    if not selector:
        return None
    names = [selector.replace("/", "--").replace(":", "---")]
    if v := version_of(selector):
        names.extend(["leanprover--lean4---v" + v, "leanprover--lean4---" + v])
    for name in dict.fromkeys(names):
        sdk = elan_home() / "toolchains" / name
        if sdk.is_dir():
            return sdk.resolve(strict=True)
    return None


def from_path(name, project):
    # Only absolute PATH entries outside the project are candidates.
    for part in os.environ.get("PATH", "").split(os.pathsep):
        if not part or not Path(part).is_absolute():
            continue
        file = Path(part) / (name + SUFFIX)
        if not executable(file):
            continue
        actual = file.resolve(strict=True)
        if file.is_relative_to(project.root) or actual.is_relative_to(project.root):
            raise Problem("project_command_requires_explicit_selection")
        if (file.parent.resolve() == (elan_home() / "bin").resolve()
                or actual.name in {"elan", "elan.exe"}
                or any(p.is_file() and os.path.samefile(file, p)
                       for p in (file.parent / ("elan" + SUFFIX), elan_home() / "bin" / ("elan" + SUFFIX)))):
            raise Problem("elan_proxy_requires_an_installed_sdk")
        return file
    return None


def commands(project, args):
    explicit = args.sdk or args.beam_command
    chosen = project.selector if explicit else selector_for(project)
    sdk = Path(args.sdk).expanduser().resolve(strict=True) if args.sdk else (
        None if args.beam_command else installed_sdk(chosen))
    if not explicit and chosen and not version_of(chosen) and not sdk:
        raise Problem("unresolved_named_toolchain")
    if args.beam_command:
        binary = Path(args.beam_command[0]).expanduser()
        if not binary.is_absolute():
            binary = project.root / binary
        beam = [str(binary), *args.beam_command[1:]]
        origin = "explicit-command"
    elif sdk:
        beam = [str(sdk / "bin" / ("lean-beam" + SUFFIX))]
        origin = "explicit-sdk" if args.sdk else "installed-elan-toolchain"
    else:
        path = from_path("lean-beam", project)
        if path is None:
            raise Problem("beam_not_installed")
        beam = [str(path)]
        origin = "path"
    if not executable(Path(beam[0])):
        raise Problem("beam_missing_in_selected_installation")
    if not explicit and Path(beam[0]).resolve().is_relative_to(project.root):
        raise Problem("project_command_requires_explicit_selection")
    if args.lean:
        lean = Path(args.lean).expanduser()
        if not lean.is_absolute():
            lean = project.root / lean
    elif sdk:
        lean = sdk / "bin" / ("lean" + SUFFIX)
    elif args.beam_command:
        lean = None
    else:
        lean = from_path("lean", project)
    if lean and not executable(lean):
        raise Problem("missing_compiler")
    if not args.beam_command and not lean:
        raise Problem("missing_compiler")
    if not explicit and lean and (lean.resolve().is_relative_to(project.root)
                                 or lean.resolve().name in {"elan", "elan.exe"}):
        raise Problem("compiler_requires_explicit_selection")
    return origin, beam, lean, chosen


def invoke(argv, root):
    try:
        process = subprocess.run(argv, cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, timeout=15, check=False, shell=False)
    except subprocess.TimeoutExpired:
        raise Problem("probe_timed_out") from None
    if len(process.stdout) > 2 * 1024 * 1024:
        raise Problem("unexpected_probe_output")
    return process.returncode, process.stdout.decode("utf-8", errors="replace")


def lean_info(text):
    if not isinstance(text, str):
        return None, None
    found = re.search(r"\b(?:[Vv]ersion\s+|[Ll]ean\s+v?)(" + VERSION + r")(?=[,\s)]|$)", text)
    if not found:
        found = PIN.fullmatch(text.strip())
    commit = re.search(r"\bcommit\s+([0-9a-fA-F]{7,64})\b", text)
    return found[1] if found else None, commit[1].lower() if commit else None


def cli_identity(text):
    fields = {}
    for row in text.splitlines():
        key, sep, value = row.partition(":")
        if sep and key.strip().lower() in {"source commit", "bundled lean"}:
            k = key.strip().lower().replace(" ", "_")
            if k in fields:
                raise Problem("ambiguous_beam_identity")
            fields[k] = value.strip()
    return fields


def check_versions(identity, project, compiler=None, selected=None, bound=False):
    if not isinstance(identity, dict):
        raise Problem("missing_beam_identity")
    bundled, build = lean_info(identity.get("bundled_lean"))
    compiler_version, compiler_build = lean_info(compiler)
    if not bundled or (compiler is not None and not compiler_version):
        raise Problem("missing_lean_identity")
    if project.pin and project.pin != bundled:
        raise Problem("project_and_beam_disagree")
    if version_of(selected) and version_of(selected) != bundled:
        raise Problem("selected_toolchain_and_beam_disagree")
    if project.selector and not project.pin and not bound:
        raise Problem("named_toolchain_needs_explicit_identity_check")
    if not project.pin and not compiler_version and not bound:
        raise Problem("missing_project_lean_identity")
    if compiler_version and compiler_version != bundled:
        raise Problem("compiler_and_beam_disagree")
    if build and compiler_build and not (build.startswith(compiler_build) or compiler_build.startswith(build)):
        raise Problem("lean_builds_disagree")
    return {"status": "guide_selected", "lean": bundled,
            "compiler_checked": bool(compiler_version), "workspace_checked": False}


def from_help(page):
    """Accept only complete, compatible CLI signatures from this executable."""
    lines = [line.strip() for line in page.splitlines() if line.strip().startswith("lean-beam ")]
    def one(pattern):
        found = [line for line in lines if re.search(pattern, line)]
        if len(found) != 1:
            raise Problem("no_matching_guide")
        return found[0]

    one(r" serve$")
    one(r" status$")
    one(r" stop$")
    one(r" run-at <path> <version> <line> <character> .*(--stdin|<text\.\.\.>)")
    sync = one(r" sync <path>(?: |$)")
    if sync.endswith(" sync <path> [+all-diagnostics]"):
        return ["+all-diagnostics"]
    if sync.endswith(" sync <path> [--diagnostics errors|all]"):
        return ["--diagnostics", "all"]
    raise Problem("unknown_sync_signature")


def from_schema(tools):
    """Only offer the subset supported by a complete workspace-aware schema."""
    methods = {t["name"]: t.get("inputSchema") for t in tools if isinstance(t, dict)}
    shapes = {
        "lean_sync": {"workspace", "path"},
        "lean_run_at": {"workspace", "path", "version", "line", "character", "text"},
        "lean_drop_workspace": {"workspace"},
    }
    for name, supplied in shapes.items():
        schema = methods.get(name)
        if not isinstance(schema, dict):
            raise Problem("no_matching_guide")
        props = schema.get("properties")
        required = schema.get("required")
        if (not isinstance(props, dict) or not isinstance(required, list)
                or not supplied.issubset(props) or not set(required).issubset(supplied)):
            raise Problem("unknown_workspace_signature")
        ws = props["workspace"]
        if (not isinstance(ws, dict) or "root" not in ws.get("properties", {})
                or set(ws.get("required", [])) != {"root"}):
            raise Problem("unknown_workspace_signature")
    props = methods["lean_sync"]["properties"]
    if "diagnostic_scope" in props and "diagnostics" in props:
        raise Problem("ambiguous_sync_signature")
    if "all" in props.get("diagnostics", {}).get("enum", []):
        return {"diagnostics": "all"}
    if ("all" in props.get("diagnostic_scope", {}).get("enum", [])
            and props.get("diagnostics_in_result", {}).get("type") == "boolean"):
        return {"diagnostics_in_result": True, "diagnostic_scope": "all"}
    raise Problem("unknown_sync_signature")


def mcp_report(project, payload):
    if not isinstance(payload, dict) or payload.get("nextCursor") or payload.get("error"):
        raise Problem("incomplete_tool_list")
    tools = payload.get("tools")
    if not isinstance(tools, list):
        raise Problem("incomplete_tool_list")
    names = {t.get("name") if isinstance(t, dict) else t for t in tools if isinstance(t, (dict, str))}
    if "beam_version" not in names:
        raise Problem("missing_beam_version")
    if len(names) != len(tools) or not all(isinstance(t, str) for t in names):
        raise Problem("ambiguous_tool_list")
    result = check_versions(payload.get("version"), project)
    result.update(source="mcp")
    if "beam_skill" in names:
        result.update(guide="native", guide_request="beam_skill")
    else:
        result.update(guide="mcp-schema", guide_request="references/compatibility.md",
                      sync_fields=from_schema(tools))
    return result


def detect(args):
    project = inspect_project(args.project)
    if args.mcp:
        raw = sys.stdin.buffer.read(65537)
        if len(raw) > 65536:
            raise Problem("unexpected_probe_output")
        return mcp_report(project, json.loads(raw)), None
    origin, beam, lean, chosen = commands(project, args)
    report = {"status": "located", "source": origin, "project_version": project.pin,
              "workspace_checked": False}
    if args.show_paths:
        report.update(root=str(project.root), beam_argv=beam, lean=str(lean) if lean else None)
    if not args.probe:
        return report, None
    code, version = invoke(beam + ["version"], project.root)
    if code:
        raise Problem("beam_version_failed")
    compiler = None
    if lean:
        code, compiler = invoke([str(lean), "--version"], project.root)
        if code:
            raise Problem("lean_version_failed")
    identity = cli_identity(version)
    # Validate identities before loading any guide, including the compatibility page.
    report.update(check_versions(identity, project, compiler, chosen, origin == "installed-elan-toolchain"))
    code, guide = invoke(beam + ["skill"], project.root)
    if code == 0:
        if not re.search(r"(?im)^#.+\blean\b", guide):
            raise Problem("unexpected_native_guide")
        report.update(guide="native")
    else:
        try:
            failure = json.loads(guide)
        except ValueError:
            failure = {}
        error = failure.get("error", {}) if isinstance(failure, dict) else {}
        if (not isinstance(error, dict) or error.get("code") != "invalidParams"
                or not re.fullmatch(r"unknown command ['`]skill['`]", str(error.get("message")))):
            raise Problem("guide_request_failed")
        status, help_text = invoke(beam + ["--help"], project.root)
        if status:
            raise Problem("guide_and_help_unavailable")
        flags = from_help(help_text)
        report.update(guide="cli-help", sync_args=flags)
        guide = (SKILL / "references" / "compatibility.md").read_text(encoding="utf-8")
        guide = "Use these arguments for full diagnostics on this CLI session within the selected project\n\n`" + " ".join(flags) + "`\n\n" + guide
    return report, guide


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--project", default=".", help="project root, file or subdirectory")
    p.add_argument("--probe", action="store_true", help="execute trusted version and guide commands")
    p.add_argument("--show-paths", action="store_true", help="report local paths for the operator")
    p.add_argument("--print-guide", action="store_true", help="print the selected Markdown instead of JSON")
    p.add_argument("--lean", help="compiler executable, paired with an explicit Beam command")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--sdk", help="an existing SDK directory")
    choice.add_argument("--mcp", action="store_true", help="classify a tools/version JSON object from stdin")
    choice.add_argument("--beam-command", nargs=argparse.REMAINDER, help="trusted executable and fixed args, last option")
    args = p.parse_args()
    if args.beam_command == [] or (args.lean and not args.beam_command):
        p.error("use --lean with an explicit --beam-command and its arguments")
    if args.print_guide and (not args.probe or args.mcp):
        p.error("--print-guide needs a CLI --probe")
    if not args.project.strip() or args.sdk == "":
        p.error("supply a project and valid installation")
    try:
        report, guide = detect(args)
    except Problem as exc:
        report = {"status": "check_needed", "reason": str(exc)}
    except (OSError, ValueError, RuntimeError, TypeError, AttributeError, KeyError):
        report = {"status": "check_needed", "reason": "unreadable_configuration_or_installation"}
    if args.print_guide and guide:
        print(guide.rstrip())
    else:
        print(json.dumps(report, ensure_ascii=False))
    return 2 if report["status"] == "check_needed" else 0


if __name__ == "__main__":
    sys.exit(main())

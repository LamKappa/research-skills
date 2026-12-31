import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[2] / "skills/lean-beam/scripts/detect.py"
sys.path.insert(0, str(SCRIPT.parent))
import detect


class Discovery(unittest.TestCase):
    def setUp(self):
        tree = tempfile.TemporaryDirectory()
        self.addCleanup(tree.cleanup)
        self.root = Path(tree.name).resolve()
        self.project = self.root / "Foreign project 示例"
        self.start = self.project / "Sub"
        self.start.mkdir(parents=True)
        (self.project / "lakefile.toml").write_text('name = "Mini"')
        (self.project / ".git").mkdir()
        self.pin = self.project / "lean-toolchain"
        self.pin.write_text("leanprover/lean4:v4.36.0\n")
        self.elan = self.root / "home/.elan"
        self.bin = self.elan / "toolchains/leanprover--lean4---v4.36.0/bin"
        self.bin.mkdir(parents=True)
        self.stamp = self.project / "called"
        self.payload = {"tools": ["beam_version", {"name": "beam_skill"}],
                        "version": {"bundled_lean": "Lean (version 4.36.0, generic)"}}

    def cli(self, *args, rc=0, payload=None, **env):
        run = subprocess.run([sys.executable, "-B", SCRIPT, "--project", self.start, *args],
                             timeout=10, capture_output=True, text=True,
                             input=json.dumps(payload) if payload else None,
                             env={"HOME": str(self.elan.parent), "ELAN_HOME": str(self.elan),
                                  "PATH": os.defpath, "PYTHONDONTWRITEBYTECODE": "1", **env})
        self.assertEqual(run.returncode, rc, (run.stderr, run.stdout))
        self.assertNotIn(str(self.root), run.stdout)
        self.assertNotIn("Traceback", run.stderr)
        return json.loads(run.stdout)

    def sdk(self, v="4.36.0", source="f" * 40, guide=True, compiler=None):
        lean = self.bin / "lean"
        beam = self.bin / "lean-beam"
        lean.write_text(f'#!/bin/sh\necho "Lean (version {compiler or v}, generic, commit aaaaaaa)"\n')
        page = 'echo "# Lean Beam Guide"' if guide else 'exit 2'
        beam.write_text(f'''#!/bin/sh
touch called
case "$1" in
version) echo 'source commit: {source}'
         echo 'bundled Lean: Lean (version {v}, generic, commit aaaaaaa)' ;;
skill) {page} ;;
*) exit 99 ;;
esac
''')
        for exe in (lean, beam):
            exe.chmod(0o700)

    def test_detect_without_execution_then_read_native_guide(self):
        self.sdk()
        self.assertEqual(self.cli()["status"], "located")
        self.assertFalse(self.stamp.exists())
        result = self.cli("--probe")
        self.assertTrue(self.stamp.exists())
        self.assertEqual(result["guide"], "native")
        self.assertTrue(result["compiler_checked"])
        self.assertFalse(result["workspace_checked"])

    def test_missing_sdk_no_download(self):
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "beam_missing_in_selected_installation")
        self.pin.write_text("leanprover/lean4:v4.50.1")
        self.assertEqual(self.cli("--probe", rc=2, PATH="")["reason"], "beam_not_installed")

    def test_project_pin_and_compiler_mismatches(self):
        self.sdk(v="4.36.0-rc1")
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "project_and_beam_disagree")
        self.sdk(compiler="4.37.0")
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "compiler_and_beam_disagree")

    def test_same_version_different_build(self):
        project = detect.inspect_project(self.start)
        with self.assertRaisesRegex(detect.Problem, "builds_disagree"):
            detect.check_versions({"bundled_lean": "Lean (version 4.36.0, commit aaaaaaa)"}, project,
                                 "Lean (version 4.36.0, commit bbbbbbb)")

    def test_override_conflict(self):
        self.sdk()
        self.assertEqual(self.cli("--probe", rc=2, ELAN_TOOLCHAIN="v4.36.0-rc2")["reason"],
                         "elan_override_conflicts_with_project")
        self.assertFalse(self.stamp.exists())
        (self.elan / "settings.toml").write_text(f'[overrides]\n"{self.project}" = "v4.37.0"\n')
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "elan_override_conflicts_with_project")
        self.assertFalse(self.stamp.exists())

    def test_unexplained_guide_failure_stops(self):
        self.sdk(guide=False)
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "guide_request_failed")

    def test_help_is_checked_by_signature(self):
        text = """lean-beam [--root PATH] serve
lean-beam [--root PATH] status
lean-beam --root PATH stop
lean-beam [--root PATH] run-at <path> <version> <line> <character> (--stdin | <text...>)
lean-beam [--root PATH] sync <path> [+all-diagnostics]
"""
        self.assertEqual(detect.from_help(text), ["+all-diagnostics"])
        modern = text.replace("+all-diagnostics", "--diagnostics errors|all")
        self.assertEqual(detect.from_help(modern), ["--diagnostics", "all"])
        for bad in (text + modern, text.replace("sync ", "bad "), text.replace("run-at", "run-at-handle"),
                    text.replace("+all-diagnostics", "--unrecognized")):
            with self.assertRaises(detect.Problem):
                detect.from_help(bad)

    def test_mcp_version_is_not_the_sync_schema(self):
        def signature(name, fields):
            props = {field: {} for field in fields}
            props["workspace"] = {"properties": {"root": {"type": "string"}}, "required": ["root"]}
            return {"name": name, "inputSchema": {"properties": props, "required": list(props)}}
        sync = signature("lean_sync", ["path"])
        tools = [sync, signature("lean_run_at", ["path", "line", "character", "text", "version"]),
                 signature("lean_drop_workspace", [])]
        props = sync["inputSchema"]["properties"]
        props["diagnostics"] = {"enum": ["errors", "all"]}
        self.assertEqual(detect.from_schema(tools), {"diagnostics": "all"})
        props["diagnostic_scope"] = props.pop("diagnostics")
        props["diagnostics_in_result"] = {"type":"boolean"}
        self.assertEqual(detect.from_schema(tools), {"diagnostic_scope":"all", "diagnostics_in_result":True})
        sync["inputSchema"]["required"].append("unexpected")
        with self.assertRaises(detect.Problem):
            detect.from_schema(tools)

    def test_mcp_does_not_use_cli(self):
        self.sdk()
        self.assertEqual(self.cli("--mcp", payload=self.payload)["guide_request"], "beam_skill")
        self.payload["nextCursor"] = "not-finished"
        self.assertEqual(self.cli("--mcp", rc=2, payload=self.payload)["reason"], "incomplete_tool_list")
        self.payload.pop("nextCursor")
        self.payload["tools"] = ["beam_version"]
        self.assertEqual(self.cli("--mcp", rc=2, payload=self.payload)["reason"], "no_matching_guide")
        self.assertFalse(self.stamp.exists())

    def test_project_wrapper_explicit_only(self):
        self.sdk()
        wrapper = self.project / "tools"
        wrapper.write_text(f'#!/bin/sh\n[ "$1" = "beam" ] || exit 1\nshift\nexec "{self.bin}/lean-beam" "$@"\n')
        wrapper.chmod(0o700)
        out = self.cli("--probe", "--lean", self.bin / "lean", "--beam-command", "./tools", "beam")
        self.assertEqual(out["source"], "explicit-command")

    def test_named_version_needs_alignment(self):
        self.sdk()
        self.pin.write_text("my-lean")
        named = self.elan / "toolchains/my-lean"
        named.symlink_to(self.bin.parent, target_is_directory=True)
        self.assertEqual(self.cli("--probe")["guide"], "native")
        named.unlink()
        self.assertEqual(self.cli("--probe", rc=2)["reason"], "unresolved_named_toolchain")

    def test_project_path_binary_needs_explicit_choice(self):
        self.pin.write_text("v4.37.0")
        binary = self.project / "lean-beam"
        binary.write_text("#!/bin/sh\ntouch called\n")
        binary.chmod(0o700)
        result = self.cli("--probe", PATH=str(self.project), rc=2)
        self.assertEqual(result["reason"], "project_command_requires_explicit_selection")
        self.assertFalse(self.stamp.exists())

    def test_no_parent_project_leak(self):
        (self.project / "lakefile.toml").unlink()
        self.pin.unlink()
        (self.project.parent / "lean-toolchain").write_text("v4.36.0")
        self.assertEqual(self.cli(rc=2)["reason"], "no_lean_project")

    def test_invalid_selector_cannot_name_a_file(self):
        self.pin.write_text("../../something")
        self.assertEqual(self.cli(rc=2)["reason"], "invalid_toolchain_selector")

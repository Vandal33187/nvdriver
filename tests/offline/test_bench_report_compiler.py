"""The cargo benchmark reports must name the compiler of the tree they built."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOLS = Path(__file__).resolve().parents[2] / "tools"
COMMIT = "a" * 40
# One "time,counts..." sample per binary that each tool's own checks accept.
SAMPLES = {
    "bench_native_program": {"baseline-bin": "1.0,234,1192", "candidate": "1.0,14,1192"},
    "bench_mmu_arena_zero": {"baseline-bin": "1.0,64,4096,1", "candidate": "1.0,1,4096,1"},
}


class ReportCompilerTests(unittest.TestCase):
    def report(self, name, root, caller):
        """Run one tool from `caller` on a stand-in tree, with no real build."""
        main = runpy.run_path(str(TOOLS / f"{name}.py"))["main"]
        tool = main.__globals__
        source = root / tool["SRC"]
        source.parent.mkdir(parents=True)
        source.write_text("source")
        harness = root / f"{name}.rs"
        harness.write_text("harness")
        built_in = []

        def build(cmd, cwd):
            built_in.append(Path(cwd))
            binary = Path(cmd[cmd.index("--target-dir") + 1]) / "release/examples" / name
            binary.parent.mkdir(parents=True)
            binary.write_text("binary")

        def run(cmd, **_):
            if cmd[:3] == ["git", "worktree", "add"]:
                (Path(cmd[-2]) / "src/nvidia").mkdir(parents=True)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def check_output(cmd, cwd=None, text=False, **_):
            if cmd[0] == "rustc":
                # rustup picks the toolchain from the working directory.
                out = f"rustc of {Path(cwd or caller)}"
            elif cmd[:2] == ["git", "rev-parse"]:
                out = COMMIT
            elif cmd[:2] == ["git", "show"]:
                out = "source"
            elif cmd[1] == "verify":
                out = "ok\n" * 40
            else:
                out = SAMPLES[name][Path(cmd[0]).name]
            return out if text else out.encode()

        stdout = io.StringIO()
        with (
            patch.dict(tool, {"ROOT": root, "HARNESS": harness, "_run_cargo_build": build,
                              "run_process_group": run}),
            patch.object(subprocess, "run", run),
            patch.object(subprocess, "check_output", check_output),
            patch("os.sched_setaffinity"),
            patch("platform.platform", return_value="host"),
            patch.object(sys, "argv", [name, "base", "--pairs", "1"]),
            contextlib.redirect_stdout(stdout),
        ):
            main()
        self.assertEqual(len(built_in), 2)
        self.assertEqual(built_in[1], root)
        return json.loads(stdout.getvalue())

    def test_compiler_is_read_in_the_built_tree(self):
        for name in SAMPLES:
            with self.subTest(tool=name), tempfile.TemporaryDirectory() as tmp:
                root, caller = Path(tmp) / "tree", Path(tmp) / "elsewhere"
                root.mkdir()
                caller.mkdir()
                self.assertEqual(self.report(name, root, caller)["rustc"], f"rustc of {root}")


if __name__ == "__main__":
    unittest.main()

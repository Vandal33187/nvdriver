"""An interrupted compile_and_run() leaves no temporary directory and no process behind."""

import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

if __package__:
    from . import processes, stop_signals
else:
    import processes
    import stop_signals

# compile_and_run() with a stand-in for the host rlib build, which this test does not need
CALLER = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import _pmu_bringup_harness as harness
harness.ROOT = Path(sys.argv[2])
harness.compile_and_run("fn main() {}", "probe")
"""


class InterruptedCompileAndRun(unittest.TestCase):
    def interrupt(self, compiler: str) -> None:
        """SIGTERM for compile_and_run() while the stand-in goes on, started by this RUSTC script."""
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "tools").mkdir()
            (root / "tools/ensure_host_rlibs.py").write_text("print('rlibs')\n")
            scratch = root / "scratch"
            scratch.mkdir()
            processes.write_stand_in(root / "stand-in", root)
            rustc = root / "rustc"
            rustc.write_text(f"#!/bin/sh\n{compiler}\n")
            rustc.chmod(0o755)
            caller = subprocess.Popen(
                [sys.executable, "-c", CALLER, str(Path(__file__).parent), str(root)],
                env={**os.environ, "TMPDIR": str(scratch), "RUSTC": str(rustc), "TEST_ROOT": str(root),
                     "TEST_APART": "0"},
                preexec_fn=stop_signals.by_default)
            try:
                processes.wait_until((root / "stuck.ready").exists)
                self.assertEqual(len(list(scratch.iterdir())), 1)
                caller.terminate()
                self.assertEqual(caller.wait(20), -signal.SIGTERM)
                self.assertEqual(list(scratch.iterdir()), [])
                self.assertFalse(processes.end_by_pid_file(root / "stuck", root), "the child process went on")
            finally:
                caller.kill()
                caller.wait(10)
                processes.end_by_pid_file(root / "stuck", root)

    def test_sigterm_during_the_compile(self):
        self.interrupt('exec "$TEST_ROOT/stand-in"')

    def test_sigterm_during_the_run(self):
        # rustc gets "-o RUNNER" last
        self.interrupt('for runner; do :; done; cp "$TEST_ROOT/stand-in" "$runner"')


if __name__ == "__main__":
    unittest.main()

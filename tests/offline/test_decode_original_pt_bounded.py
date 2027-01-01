import contextlib
import io
import json
import runpy
import signal
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock


SCRIPT = Path(__file__).resolve().parents[2] / "tools/decode_original_pt_bounded.py"
main = runpy.run_path(str(SCRIPT))["main"]
EARLIER = {".txt": "earlier decode\n", ".stderr": "earlier errors\n", ".json": "{}\n"}
ERROR = "instruction trace error code 6: mismatch\n"


class BoundedPtCliTests(unittest.TestCase):
    def test_cli_limits_stop_consuming_mock_output(self):
        cases = (
            (1, 3, "line_limit", ["sample\n", ERROR], 1, 0),
            (5, 2, "error_limit", [ERROR, "sample\n", ERROR, ERROR], 3, 2),
        )
        for max_lines, max_errors, stop, lines, count, errors in cases:
            with self.subTest(stop=stop), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "decode.txt"
                child = mock.Mock(stdout=io.StringIO("".join(lines)))
                child.wait.return_value = -signal.SIGINT
                with mock.patch.object(subprocess, "Popen", return_value=child) as launch:
                    with contextlib.redirect_stdout(io.StringIO()):
                        main([
                            "--input", "synthetic.data", "--kallsyms", "synthetic.syms",
                            "--output", str(output), "--max-lines", str(max_lines),
                            "--max-errors", str(max_errors), "--time", "1.0,2.0",
                        ])
                launch.assert_called_once()
                command = launch.call_args.args[0]
                self.assertEqual(command[command.index("--time") + 1], "1.0,2.0")
                child.send_signal.assert_called_once_with(signal.SIGINT)
                self.assertEqual(output.read_text(), "".join(lines[:count]))
                report = json.loads(output.with_suffix(".json").read_text())
                self.assertEqual((report["stop"], report["output_lines"], report["trace_errors"]),
                                 (stop, count, errors))

    def run_over_earlier_decode(self, popen):
        """Run over an earlier decode's three files; return what was raised, stderr and the files."""
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "decode.txt"
            for suffix, text in EARLIER.items():
                output.with_suffix(suffix).write_text(text)
            stderr = io.StringIO()
            with mock.patch.object(subprocess, "Popen", side_effect=popen):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(stderr):
                    with self.assertRaises((SystemExit, KeyboardInterrupt)) as raised:
                        main(["--input", "synthetic.data", "--kallsyms", "synthetic.syms",
                              "--output", str(output)])
            files = {path.name: path.read_text() for path in Path(tmp).iterdir()}
        return raised.exception, stderr.getvalue(), files

    def test_run_without_a_decode_keeps_the_earlier_one(self):
        def interrupted():
            yield "sample\n"
            raise KeyboardInterrupt

        def failing_perf(_command, *, stderr, **_kwargs):
            stderr.write("failed to open synthetic.data\n")
            stderr.flush()
            return mock.Mock(stdout=io.StringIO(""), wait=mock.Mock(return_value=255))

        def interrupted_perf(*_args, **_kwargs):
            lines = interrupted()
            return mock.Mock(stdout=mock.MagicMock(__iter__=lambda _self: lines),
                             wait=mock.Mock(return_value=-signal.SIGINT))

        earlier = {f"decode{suffix}": text for suffix, text in EARLIER.items()}
        cases = (
            ("perf missing", FileNotFoundError("perf"), "failed to launch perf: perf", ""),
            ("perf fails", failing_perf, 255, "failed to open synthetic.data\n"),
            ("interrupted", interrupted_perf, None, ""),
        )
        for name, popen, code, message in cases:
            with self.subTest(name):
                raised, stderr, files = self.run_over_earlier_decode(popen)
                self.assertEqual(getattr(raised, "code", None), code)
                self.assertIn(message, stderr)
                self.assertEqual(files, earlier)

    def test_decode_cut_short_by_a_failure_is_still_written(self):
        child = mock.Mock(stdout=io.StringIO("sample\n"), wait=mock.Mock(return_value=1))
        raised, _stderr, files = self.run_over_earlier_decode(lambda *_a, **_k: child)
        self.assertEqual(raised.code, 1)
        self.assertEqual(sorted(files), ["decode.json", "decode.stderr", "decode.txt"])
        self.assertEqual((files["decode.txt"], files["decode.stderr"]), ("sample\n", ""))
        report = json.loads(files["decode.json"])
        self.assertEqual((report["exit_code"], report["output_lines"]), (1, 1))


if __name__ == "__main__":
    unittest.main()

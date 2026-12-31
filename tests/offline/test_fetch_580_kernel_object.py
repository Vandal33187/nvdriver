"""Paths given to tools/fetch_580_kernel_object.sh from a directory other than the repository root."""
import hashlib
import io
import os
import re
import shlex
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = "tools/fetch_580_kernel_object.sh"
OBJECT = b"stand-in kernel object\n"
MEMBER = "kernel/nvidia/nv-kernel.o_binary"
# The archive in the stand-in installer is not compressed, so the test does not need zstd.
ZSTD = "#!/bin/sh\nexec cat\n"
CURL = '#!/bin/sh\nwhile [ "$#" -gt 1 ]; do [ "$1" != -o ] || out=$2; shift; done\nexec cp "$INSTALLER" "$out"\n'


class FetchKernelObjectPaths(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.repo = self.temp / "check out"
        self.work = self.temp / "work dir"
        self.work.mkdir()
        # A copy, so nothing is written to this checkout; only the expected digest differs.
        text, count = re.subn(r"(?m)^DIGEST=[0-9a-f]{64}$", "DIGEST=" + hashlib.sha256(OBJECT).hexdigest(),
                              (ROOT / SCRIPT).read_text(encoding="utf-8"))
        self.assertEqual(count, 1)
        self.script = self.repo / SCRIPT
        self.script.parent.mkdir(parents=True)
        self.script.write_text(text, encoding="utf-8")
        self.installer = self.temp / "installer.run"
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as tar:
            info = tarfile.TarInfo(MEMBER)
            info.size = len(OBJECT)
            tar.addfile(info, io.BytesIO(OBJECT))
        self.installer.write_bytes(b"#!/bin/sh\nskip=3\n" + archive.getvalue())
        self.bin = self.temp / "bin"
        self.bin.mkdir()
        for name, body in (("zstd", ZSTD), ("curl", CURL)):
            (self.bin / name).write_text(body, encoding="utf-8")
            (self.bin / name).chmod(0o755)

    def fetch(self, *args, cwd=None, script=None, **env):
        clean = {k: v for k, v in os.environ.items() if k not in ("RUN_FILE", "URL", "CDPATH")}
        clean.update(env, PATH=f"{self.bin}{os.pathsep}{os.environ['PATH']}", INSTALLER=str(self.installer))
        return subprocess.run(["sh", str(script or self.script), *args], cwd=cwd or self.work, env=clean,
                              capture_output=True, text=True, check=False, timeout=60)

    def assert_fetched(self, proc, out):
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual((out / "nv-kernel.o_binary").read_bytes(), OBJECT)

    def repo_entries(self):
        return sorted(p.name for p in self.repo.iterdir())

    def test_relative_out_dir_is_the_callers(self):
        self.assert_fetched(self.fetch("my out", RUN_FILE=str(self.installer)), self.work / "my out")
        self.assertEqual(self.repo_entries(), ["tools"])

    def test_relative_run_file_is_the_callers(self):
        (self.work / "my installer.run").write_bytes(self.installer.read_bytes())
        out = self.temp / "absolute out"
        self.assert_fetched(self.fetch(str(out), RUN_FILE="my installer.run"), out)

    def test_download_goes_to_the_callers_out_dir(self):
        self.assert_fetched(self.fetch("out"), self.work / "out")
        self.assertEqual(sorted(p.name for p in (self.work / "out").iterdir()),
                         ["NVIDIA-Linux-x86_64-580.178.04.run", "nv-kernel.o_binary"])
        self.assertEqual(self.repo_entries(), ["tools"])

    def test_default_out_dir_stays_in_the_checkout(self):
        # CDPATH makes a plain `cd` print the directory, which must not end up in a path.
        for cwd, script in ((self.work, self.script), (self.repo, SCRIPT)):
            with self.subTest(cwd=cwd.name):
                proc = self.fetch(cwd=cwd, script=script, RUN_FILE=str(self.installer), CDPATH=str(self.repo))
                out = self.repo / "target/stock-580.178.04"
                self.assert_fetched(proc, out)
                (out / "nv-kernel.o_binary").unlink()
        self.assertEqual(list(self.work.iterdir()), [])

    def test_next_command_works_from_the_callers_directory(self):
        proc = self.fetch("my out", RUN_FILE=str(self.installer))
        line = [x for x in proc.stdout.splitlines() if x.startswith("next: ")]
        self.assertEqual(len(line), 1, proc.stdout + proc.stderr)
        argv = shlex.split(line[0].removeprefix("next: "))
        self.assertEqual(argv[:2], ["python3", str(self.repo / "tools/extract_gv100_firmware.py")])
        self.assertTrue((self.work / argv[argv.index("--rm-object") + 1]).is_file(), argv)


if __name__ == "__main__":
    unittest.main()

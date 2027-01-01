"""The Kepler 470 oracles find `tmp/470extract` in their own checkout when no path is given."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
EXTRACT = Path("tmp/470extract/kernel")
# Tool, its option, its environment variable, its path under EXTRACT, and its exit code for a skip.
SLOT_MAP = ("generate_kepler_hal_slot_map.py", "--rm-object", "NV_RS_KEPLER_470_OBJECT",
            "nvidia/nv-kernel.o_binary", 77)
MMU = ("generate_kepler_mmu_v1_oracle.py", "--uvm-dir", "NV_RS_470_UVM_SRC", "nvidia-uvm", 2)
FILES = (
    "nvidia/nv-kernel.o_binary",
    "nvidia-uvm/uvm_kepler_mmu.c",
    "nvidia-uvm/uvm_mmu.h",
    "nvidia-uvm/uvm_hal_types.h",
    "nvidia-uvm/uvm_push_macros.h",
    "nvidia-uvm/hwref/kepler/gk104/dev_mmu.h",
    "common/inc/nvmisc.h",
)


def make_extract(kernel: Path) -> None:
    """Write placeholder 470 files: a tool that finds them stops at the SHA-256 check."""
    for name in FILES:
        path = kernel / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("placeholder\n", encoding="utf-8")


class Kepler470DefaultPathTest(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.main = self.base / "checkout"
        self.elsewhere = self.base / "elsewhere"
        self.elsewhere.mkdir()

    def run_tool(self, checkout: Path, tool: str, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
        shutil.copytree(ROOT / "tools", checkout / "tools", dirs_exist_ok=True,
                        ignore=lambda _dir, names: [n for n in names if n != tool and not n.startswith("_")])
        clean = {k: v for k, v in os.environ.items() if not k.startswith("NV_RS_")}
        return subprocess.run(
            [sys.executable, str(checkout / "tools" / tool), "--check", *args],
            cwd=self.elsewhere, env={**clean, **env}, capture_output=True, text=True, timeout=60, check=False,
        )

    def assert_reached(self, result: subprocess.CompletedProcess[str]) -> None:
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("SHA-256 mismatch", result.stderr)

    def test_omitted_path_uses_the_extract_in_the_checkout(self) -> None:
        make_extract(self.main / EXTRACT)
        for tool, *_ in (SLOT_MAP, MMU):
            with self.subTest(tool=tool):
                self.assert_reached(self.run_tool(self.main, tool))

    def test_worktree_under_tmp_uses_the_main_checkout(self) -> None:
        make_extract(self.main / EXTRACT)
        for tool, *_ in (SLOT_MAP, MMU):
            with self.subTest(tool=tool):
                self.assert_reached(self.run_tool(self.main / "tmp/worktree", tool))

    def test_missing_extract_is_still_a_skip_that_names_the_checkout(self) -> None:
        for tool, _option, _env, relative, skipped in (SLOT_MAP, MMU):
            with self.subTest(tool=tool):
                result = self.run_tool(self.main, tool)
                self.assertEqual(result.returncode, skipped, result.stderr)
                self.assertIn(str(self.main / EXTRACT / relative), result.stderr)

    def test_option_and_environment_still_replace_the_default(self) -> None:
        other = self.base / "other"
        make_extract(other)
        for tool, option, env, relative, _skipped in (SLOT_MAP, MMU):
            path = str(other / relative)
            with self.subTest(tool=tool, by="option"):
                self.assert_reached(self.run_tool(self.main, tool, option, path))
            with self.subTest(tool=tool, by="environment"):
                self.assert_reached(self.run_tool(self.main, tool, **{env: path}))


if __name__ == "__main__":
    unittest.main()

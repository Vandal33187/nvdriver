"""Offline guard against deprecated system_wq / system_unbound_wq usage."""

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from gsp_rpc_profile import mask  # noqa: E402

KERNEL_OPEN = ROOT / "kernel-open"
WQ_HEADER = KERNEL_OPEN / "nvidia/nv_rs_wq.h"

_DEPRECATED_WQ_RE = re.compile(r"\b(system_wq|system_unbound_wq)\b")


def deprecated_wq_uses(source: str) -> list[tuple[int, str]]:
    """(line, name) of each deprecated workqueue in the code of `source`; comments and literals do not count."""
    code = mask(source)  # same length and line breaks as `source`, so the lines are those of the file
    return [(code.count("\n", 0, m.start()) + 1, m.group(1)) for m in _DEPRECATED_WQ_RE.finditer(code)]


class WorkqueueCompatTests(unittest.TestCase):
    def test_shared_wq_header_defines_both_wrappers(self) -> None:
        header = WQ_HEADER.read_text(encoding="utf-8")
        self.assertIn("#ifdef NV_RS_HAVE_SYSTEM_DFL_WQ", header)
        self.assertIn("#define NV_RS_SYSTEM_DFL_WQ system_dfl_wq", header)
        self.assertIn("#define NV_RS_SYSTEM_DFL_WQ system_unbound_wq", header)
        self.assertIn("#ifdef NV_RS_HAVE_SYSTEM_PERCPU_WQ", header)
        self.assertIn("#define NV_RS_SYSTEM_PERCPU_WQ system_percpu_wq", header)
        self.assertIn("#define NV_RS_SYSTEM_PERCPU_WQ system_wq", header)

    def test_no_direct_deprecated_system_wq_in_kernel_open(self) -> None:
        offenders: list[str] = []
        for path in sorted(KERNEL_OPEN.rglob("*")):
            if (
                path.suffix not in {".c", ".h"}
                or path.name.endswith(".mod.c")
                or path == WQ_HEADER
            ):
                continue
            rel = path.relative_to(ROOT)
            for line, name in deprecated_wq_uses(path.read_text(encoding="utf-8")):
                offenders.append(f"{rel}:{line}: {name}")
        self.assertEqual(
            offenders,
            [],
            "Use NV_RS_SYSTEM_PERCPU_WQ / NV_RS_SYSTEM_DFL_WQ from nv_rs_wq.h:\n"
            + "\n".join(offenders),
        )

    def test_reported_line_counts_the_lines_of_comments(self) -> None:
        source = (
            "/* SPDX header\n"
            " * that names system_wq\n"
            " */\n"
            "#include <linux/workqueue.h>\n"
            "// system_unbound_wq in a line comment\n"
            "static void f(void) /* one line */\n"
            "{\n"
            "\tqueue_work(system_wq, &w);\n"
            "\t/* two\n"
            "\t * lines */ queue_work(system_unbound_wq, &w);\n"
            "}\n"
        )
        self.assertEqual(deprecated_wq_uses(source), [(8, "system_wq"), (10, "system_unbound_wq")])

    def test_vm_build_scripts_copy_shared_wq_header(self) -> None:
        for rel in ("tools/vm/build_guest_test.sh", "tools/vm/test_acpi_psr.sh"):
            text = (ROOT / rel).read_text(encoding="utf-8")
            self.assertIn("nv_rs_wq.h", text, f"{rel} must copy nv_rs_wq.h")


if __name__ == "__main__":
    unittest.main()

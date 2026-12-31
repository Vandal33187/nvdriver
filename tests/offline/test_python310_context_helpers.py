"""The offline tests support Python 3.10, which has no unittest enterContext helpers (they are new in 3.11)."""
import ast
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
NEW_IN_311 = {"enterContext", "enterClassContext", "enterModuleContext", "enterAsyncContext"}


def context_helper_uses(tests):
    """`file:line name` of every use of a helper that Python 3.10 lacks, in the test files below `tests`."""
    uses = []
    for path in sorted(tests.rglob("test_*.py")):
        source = path.read_text(encoding="utf-8")
        if not any(name in source for name in NEW_IN_311):
            continue
        calls = sorted((node.lineno, node.attr) for node in ast.walk(ast.parse(source))
                       if isinstance(node, ast.Attribute) and node.attr in NEW_IN_311)
        uses += [f"{path.relative_to(tests)}:{line} {name}" for line, name in calls]
    return uses


class Python310ContextHelperTests(unittest.TestCase):
    def test_no_test_file_needs_python_311_context_helpers(self):
        self.assertEqual(context_helper_uses(ROOT / "tests"), [], "use addCleanup or a with statement instead")

    def test_scan_reports_a_call_and_ignores_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "test_call.py").write_text("# enterContext\nself.enterContext(x)\n", encoding="utf-8")
            (Path(tmp) / "test_text.py").write_text("name = 'enterContext'\n", encoding="utf-8")
            self.assertEqual(context_helper_uses(Path(tmp)), ["test_call.py:2 enterContext"])


if __name__ == "__main__":
    unittest.main()

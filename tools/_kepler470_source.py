"""Default location of the extracted 470.256.02 kernel files for the Kepler oracles."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def default_470_path(relative: str) -> Path:
    """Return `tmp/470extract/kernel/<relative>` of this checkout.

    A worktree under `<main>/tmp/` has no copy of its own, so the parent directories are tried next.
    When no copy exists, return this checkout's path so the caller can name it.
    """
    suffix = Path("tmp/470extract/kernel") / relative
    candidates = [base / suffix for base in (ROOT, *ROOT.parents)]
    return next((path for path in candidates if path.exists()), candidates[0])

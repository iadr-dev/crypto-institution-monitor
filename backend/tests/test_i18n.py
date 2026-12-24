"""The UI's language tables stay in step (the check itself is a Node script, as the UI is plain JS)."""

import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "check_i18n.mjs"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_every_language_table_has_the_same_keys():
    result = subprocess.run([shutil.which("node"), str(SCRIPT)], capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr

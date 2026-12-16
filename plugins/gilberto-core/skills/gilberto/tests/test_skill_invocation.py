"""The documented bootstrap command must work outside the skill directory."""
import os
import re
import subprocess
import sys

import pytest
from pathlib import Path


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX shell example")
def test_documented_bootstrap_finds_script_from_arbitrary_directory(tmp_path):
    skill_dir = Path(__file__).resolve().parents[1]
    text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
    installed = tmp_path / "installed skill"
    installed.symlink_to(skill_dir, target_is_directory=True)
    command = re.search(r"```bash\n([^\n]+)", text).group(1).split(" [", 1)[0]
    result = subprocess.run(
        ["sh", "-c", f"{command} --help"], cwd=tmp_path,
        env={**os.environ, "GILBERTO_SKILL_DIR": str(installed)},
        capture_output=True, text=True,
    )
    assert result.returncode == 0, result.stderr
    assert "--target-path" in result.stdout

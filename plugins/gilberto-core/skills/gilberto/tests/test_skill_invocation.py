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


def _routing_row(text, starts):
    return next(line for line in text.splitlines() if line.startswith(f"| {starts}"))


def test_no_vault_setup_row_offers_fresh_or_restore_before_bootstrap():
    """AC7: with no vault, setup asks fresh vs restore; the routing row must not go straight to Bootstrap."""
    skill_dir = Path(__file__).resolve().parents[1]
    row = _routing_row((skill_dir / "SKILL.md").read_text(encoding="utf-8"), "Set up a vault, none exists").lower()
    assert "restore" in row and "fresh" in row and "setup restore" in row


def test_eval_covers_the_no_vault_choice():
    """The no-vault eval must grade that the fresh-or-restore question is asked, not skip it."""
    skill_dir = Path(__file__).resolve().parents[1]
    text = (skill_dir / "gilberto.eval.yaml").read_text(encoding="utf-8")
    block = text.split("- id: setup-no-vault", 1)[1].split("\n  - id:", 1)[0].lower()
    assert "restore" in block and "fresh" in block

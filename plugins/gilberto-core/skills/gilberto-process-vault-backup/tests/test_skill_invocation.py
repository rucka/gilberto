"""The documented command works outside the installed skill directory."""
import os
import re
import subprocess
import sys
from pathlib import Path
import pytest


@pytest.mark.skipif(sys.platform == 'win32', reason='POSIX shell example')
def test_documented_command_uses_installed_directory_with_spaces(tmp_path):
    skill_dir = Path(__file__).resolve().parents[1]
    installed = tmp_path / 'installed skill'
    installed.symlink_to(skill_dir, target_is_directory=True)
    text = (skill_dir / 'SKILL.md').read_text(encoding='utf-8')
    command = re.search(r'```bash\n([^\n]+)', text).group(1).split(' <', 1)[0]
    result = subprocess.run(['sh', '-c', f'{command} --help'], cwd=tmp_path,
                            env={**os.environ, 'GILBERTO_BACKUP_SKILL_DIR': str(installed),
                                 'GILBERTO_CORE_SKILLS': str(skill_dir.parent)},
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert 'recover' in result.stdout

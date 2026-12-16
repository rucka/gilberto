"""Stable entry for the scheduled backup job (stdlib only; copied to ~/.gilberto/ by `schedule`).
Usage: backup-launcher.py <script hint> <args...>. Runs the newest installed gilberto-process-vault-backup/script.py that
lives next to the hinted one, so a plugin update that removes the hinted version never breaks the job silently."""
import os
import re
import subprocess
import sys

SKILL = os.path.join("skills", "gilberto-process-vault-backup", "script.py")


def _key(path):
    return [int(n) for n in re.findall(r"\d+", path)], path


def find(hint):
    """Newest script among the plugin dirs next to the hinted one (hint = <plugin>/skills/<skill>/script.py)."""
    plugin = os.path.abspath(hint)
    for _ in range(3):
        plugin = os.path.dirname(plugin)
    parent = os.path.dirname(plugin)
    names = os.listdir(parent) if os.path.isdir(parent) else []
    found = [c for c in (os.path.join(parent, n, SKILL) for n in names) if os.path.isfile(c)]
    return max(found, key=_key) if found else None


def main(argv):
    script = find(argv[0])
    if not script:
        sys.stderr.write(f"gilberto-process-vault-backup script not found near {argv[0]}; reinstall the gilberto-core plugin and run schedule again\n")
        return 1
    return subprocess.run([sys.executable, script, *argv[1:]]).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

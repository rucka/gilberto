import datetime
import os

from . import vault_io
from .atomic_write import atomic_write

TASKS = "journey/tasks.md"


def append_task(root, line):
    """Append `line` to journey/tasks.md (created with `type: tasks` header if missing); exact-line dedupe, atomic. -> True when written."""
    path = vault_io.resolve(root, TASKS)
    text = open(path, encoding="utf-8").read() if os.path.isfile(path) else f"---\ntype: tasks\ncreated: {datetime.date.today().isoformat()}\n---\n\n# Tasks\n"
    if line in text.splitlines():
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    atomic_write(path, text.rstrip("\n") + "\n" + line + "\n")
    return True

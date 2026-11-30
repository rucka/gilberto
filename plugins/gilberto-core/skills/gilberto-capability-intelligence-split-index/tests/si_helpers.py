import importlib.util
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"


def load():
    spec = importlib.util.spec_from_file_location("split_cap", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

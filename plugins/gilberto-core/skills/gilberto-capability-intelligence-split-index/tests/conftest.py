import importlib.util
import sys
from pathlib import Path

_spec = importlib.util.spec_from_file_location("si_helpers", Path(__file__).resolve().parent / "si_helpers.py")
_helpers = importlib.util.module_from_spec(_spec)
sys.modules["si_helpers"] = _helpers  # by name, not sys.path: a path entry would shadow sibling skills' `conftest`
_spec.loader.exec_module(_helpers)

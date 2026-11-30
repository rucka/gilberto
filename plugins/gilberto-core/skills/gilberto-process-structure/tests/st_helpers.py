import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
REPO = HERE.parents[3]
SEED = REPO / "packages" / "vault-bootstrap" / "seed"
PLUGINS = REPO / "plugins"
sys.path.insert(0, str(HERE.parent))

CAP = "gilberto-capability-intelligence"
PDF = b"%PDF-1.4\n\x00\xff\xfe binary \r\n\x80"


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


structure = load(HERE / "script.py", "structure_script")


def tree(root):
    return {str(p.relative_to(root)): (p.read_bytes() if p.is_file() else None) for p in sorted(root.rglob("*"))}

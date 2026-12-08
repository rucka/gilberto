import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


def _core_skills():
    """Core skills dir (hosts `_lib`): `$GILBERTO_CORE_SKILLS`, else the sibling `gilberto-core` plugin; None when absent."""
    for d in (os.environ.get("GILBERTO_CORE_SKILLS"), os.path.join(_HERE, "..", "..", "..", "gilberto-core", "skills")):
        if d and os.path.isfile(os.path.join(d, "_lib", "connector.py")):
            return os.path.abspath(d)


CORE_SKILLS = _core_skills()
if CORE_SKILLS and CORE_SKILLS not in sys.path:
    sys.path.insert(0, CORE_SKILLS)

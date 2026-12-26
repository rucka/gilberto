import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from _lib import entities  # noqa: E402


def main(argv=None, env=None):
    return entities.main("network-refresh-index", argv, env)


if __name__ == "__main__":
    sys.exit(main())

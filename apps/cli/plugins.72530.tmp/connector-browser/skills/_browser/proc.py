import subprocess

from _lib.connector import ConnectorError


def run(argv, timeout, env=None):
    """-> (returncode, stdout, stderr); the one place that spawns a backend process (tests replace it)."""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, check=False, env=env)
    except subprocess.TimeoutExpired:
        raise ConnectorError("provider", reason="timeout", command=argv[0])
    except FileNotFoundError:
        raise ConnectorError("provider", reason=f"{argv[0]} not installed")
    return p.returncode, p.stdout, p.stderr

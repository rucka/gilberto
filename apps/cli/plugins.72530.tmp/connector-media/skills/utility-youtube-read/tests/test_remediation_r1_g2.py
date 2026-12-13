import importlib.util

from yt_helpers import SCRIPT, URL, fixture

CORE = SCRIPT.parents[3] / "gilberto-core" / "skills"
TIMED_OUT = OSError("yt-dlp timed out")


def _fetch_timeout():
    spec = importlib.util.spec_from_file_location("capability_fetch_r1g2", CORE / "gilberto-capability-fetch" / "script.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    return fetch.TIMEOUT


def _spent(mod, ytdlp, run, fail):
    """Run the utility with a yt-dlp that times out per `fail`; -> (code, out, worst-case seconds: every timed-out call burns its whole timeout + backoff sleeps)."""
    r = ytdlp(meta=None, vtt=fixture("manual.vtt"), fail=fail)
    spent = []
    inner = r.__call__
    mod._runner = lambda argv, cwd, timeout: (spent.append(timeout if r.fail and r.fail[0] is not None else 0), inner(argv, cwd, timeout))[1]
    mod._sleep = spent.append
    code, out, _ = run(f"--url={URL}")
    return code, out, sum(spent)


# r0-3 / AC6 — metadata + subtitle calls each time out twice then succeed: all timeouts + backoff fit capability-fetch's whole-utility TIMEOUT
def test_worst_case_timeouts_and_backoff_fit_fetch_timeout(mod, ytdlp, run):
    code, out, spent = _spent(mod, ytdlp, run, [TIMED_OUT, TIMED_OUT, None, TIMED_OUT, TIMED_OUT, None])
    assert code == 0, out
    assert spent < _fetch_timeout(), spent


# r0-3 / AC6 — a yt-dlp that always times out: retries exhaust within fetch's budget and the utility returns a typed provider error
def test_persistent_timeout_returns_typed_provider_within_fetch_timeout(mod, ytdlp, run):
    code, out, spent = _spent(mod, ytdlp, run, [TIMED_OUT] * 3)
    assert code == 1 and out == {"errors": [{"code": "provider"}]}
    assert spent < _fetch_timeout(), spent

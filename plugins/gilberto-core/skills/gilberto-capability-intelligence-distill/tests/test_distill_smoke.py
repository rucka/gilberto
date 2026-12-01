import json
import os
import subprocess
import sys

from distill_helpers import DAY, FAKE, GOLDEN, SCRIPT, result


def test_subprocess_scan_then_apply(vault, tmp_path):
    """scan | agent result | apply, through the real CLI; summarize replaced by the fixture stand-in (#114 not in base)."""
    # SUMMARIZE is a module constant: run a thin wrapper that points it at the stand-in.
    wrapper = tmp_path / "w.py"
    wrapper.write_text(f"import runpy,sys\nsys.argv[0]={str(SCRIPT)!r}\nimport importlib.util as u\ns=u.spec_from_file_location('d',{str(SCRIPT)!r})\nm=u.module_from_spec(s);s.loader.exec_module(m)\nm.SUMMARIZE={str(FAKE)!r}\nsys.exit(m.main())\n")
    env = {**os.environ, "GILBERTO_ROOT": str(vault), "FAKE_TOPICS": json.dumps(GOLDEN["topics"])}
    run = lambda *a, stdin=None: subprocess.run([sys.executable, str(wrapper), *a], env=env, input=stdin, capture_output=True, text=True)
    scan = run("scan", f"--date={DAY}")
    assert scan.returncode == 0 and json.loads(scan.stdout) == GOLDEN
    link = json.loads(scan.stdout)["topics"][0]["sources"][0]["entities"][0]["link"]
    data = result(todos=[{"todo": "ship it", "link": link}])
    out = run("apply", f"--date={DAY}", stdin=json.dumps(data))
    assert out.returncode == 0 and json.loads(out.stdout)["written"] == [f"- [ ] ship it — [[{link}|e1]]"]
    assert run("apply", f"--date={DAY}", stdin=json.dumps(data)).returncode == 0
    assert (vault / "journey" / "tasks.md").read_text().count("ship it") == 1

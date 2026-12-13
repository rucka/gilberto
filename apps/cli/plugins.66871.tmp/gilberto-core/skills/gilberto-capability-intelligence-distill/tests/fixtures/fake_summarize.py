"""Stand-in for the summarize select (#114): echoes window + FAKE_TOPICS; FAKE_EXIT forces a failing exit."""
import json
import os
import sys

a = dict(x.lstrip("-").split("=", 1) for x in sys.argv[1:])
topics = json.loads(os.environ.get("FAKE_TOPICS", "[]"))
if os.environ.get("FAKE_EXIT"):
    print(json.dumps({"status": "error", "window": None, "topics": [], "skipped": [], "errors": [{"code": "BOOM"}]}))
    sys.exit(int(os.environ["FAKE_EXIT"]))
print(json.dumps({"status": "ok", "window": {"since": a["since"], "until": a["until"]}, "topics": topics, "skipped": [], "errors": []}))

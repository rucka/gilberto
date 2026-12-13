import os
import sys
from pathlib import Path

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, result, vault_io
from _lib.connector import ConnectorError

import reddit_api
import reddit_auth
import reddit_link


def _run(argv, env):
    parser = result.ArgParser(prog="utility-reddit-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
        root = vault_io.vault_root(env)
    except result.MechanicError:
        raise ConnectorError("provider", reason="Expected --url and --profile in a vault") from None
    community, thread = reddit_link.parse(args.url)
    token, agent = reddit_auth.get_token(root, args.profile)
    reddit_api.confirm_thread(token, agent, community, thread)
    title = f"r/{community} · {thread}" if community else f"Reddit thread · {thread}"
    body = f"# {title}\n\n<{args.url}>\n\n## Notes\n\n"
    return [{"id": f"reddit:{args.profile}:{thread}",
             "markdown": connector.normalize_item(body, args.url, f"reddit:{args.profile}")}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))

import hashlib
import http.client
import json
import os
import ssl
import sys
from pathlib import Path
from urllib.parse import quote

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, frontmatter, result
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

LIMIT = 1024 * 1024


def _path(url):
    path = url.removeprefix("internxt://")
    if (path == url or not path.startswith("/") or not path.isprintable()
            or any(c in path for c in "\\%?#:")
            or any(part in ("", ".", "..") for part in path[1:].split("/"))):
        raise ConnectorError("provider", reason="expected a Drive path like internxt:///Projects/Brief.md")
    if Path(path).suffix.lower() not in (".md", ".txt"):
        raise ConnectorError("provider", reason="expected a .md or .txt file")
    return path


def _download(path, port, cert):
    # The CLI encodes 127.0.0.1 as a DNS name. Verify the chain against its
    # local certificate only and require an exact peer match before the GET.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.load_verify_locations(cadata=cert)
    conn = http.client.HTTPSConnection("127.0.0.1", port, context=context, timeout=20)
    try:
        conn.connect()
        if conn.sock.getpeercert(binary_form=True) != ssl.PEM_cert_to_DER_cert(cert):
            raise ConnectorError("auth", reason="unexpected Internxt WebDAV certificate")
        conn.request("GET", quote(path))
        response = conn.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason="check internxt login and WebDAV access")
        if response.status == 404:
            raise ConnectorError("not-found", reason="check the Drive path")
        if response.status == 429:
            raise ConnectorError("rate-limit", reason="try again later")
        if response.status >= 500:
            raise OSError("WebDAV unavailable")
        if response.status != 200:
            raise ConnectorError("provider", reason=f"unexpected WebDAV status {response.status}")
        size = response.length
        data = response.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise ConnectorError("provider", reason="document exceeds 1 MiB")
        if size is not None and len(data) != size:
            raise OSError("incomplete document")
        return data
    finally:
        conn.close()


def _run(argv, env):
    parser = result.ArgParser(prog="utility-internxt-read")
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="expected --url and --profile=default")
    path = _path(args.url)
    if args.profile != "default":
        raise ConnectorError("profile-unresolved", reason="use default for the active Internxt account")
    try:
        port = int(env.get("GILBERTO_INTERNXT_PORT", "3005"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ConnectorError("provider", reason="invalid WebDAV port")
    try:
        cert = (Path(env["HOME"]) / ".internxt-cli/certs/cert.crt").read_text(encoding="ascii")
    except (OSError, KeyError, UnicodeError):
        raise ConnectorError("auth", reason="run internxt login and internxt webdav enable")
    try:
        data = connector.retry(lambda: _download(path, port, cert))
    except (ssl.SSLError, ValueError):
        raise ConnectorError("auth", reason="check the local Internxt WebDAV certificate")
    except (OSError, http.client.HTTPException):
        raise ConnectorError("provider", reason="check internxt webdav status and the local HTTPS port")
    try:
        body = data.decode("utf-8-sig")
    except UnicodeError:
        raise ConnectorError("provider", reason="expected UTF-8 text")
    if "\0" in body:
        raise ConnectorError("provider", reason="expected a text document")
    md = frontmatter.dump({"title": Path(path).stem}, body)
    item = connector.normalize_item(md, args.url, "internxt:default")
    return [{"id": hashlib.sha256(data).hexdigest(), "markdown": item}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))

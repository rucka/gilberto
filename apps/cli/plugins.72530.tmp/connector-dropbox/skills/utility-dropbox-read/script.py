import hashlib
import http.client
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, frontmatter, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

LIMIT = 1024 * 1024
_FILE_LINK = re.compile(
    r"https://(?:www\.)?dropbox\.com/(?:scl/fi|s)/[A-Za-z0-9_-]+/"
    r"([^/?#\\\s]+)(?:\?[^#\\\s]+)?"
)


def _valid_link(link):
    match = _FILE_LINK.fullmatch(link) if isinstance(link, str) else None
    if not match or not link.isprintable() or re.search(r"%(?![0-9a-fA-F]{2})", link):
        return False
    try:
        name = unquote(match[1], errors="strict")
    except UnicodeError:
        return False
    return name.isprintable() and name not in (".", "..") and "/" not in name and "\\" not in name


def _resolve(url, profile):
    alias = re.fullmatch(r"dropbox:///([a-z0-9][a-z0-9_-]*)", url)
    if not alias:
        raise ConnectorError("provider", reason="use a registered alias like dropbox:///brief")
    if not profile or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profile):
        raise ConnectorError("profile-unresolved", reason="select a Dropbox profile")
    try:
        secret = json.loads(secrets.get("dropbox", profile))
        token = secret["token"]
        if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise ValueError
    except (ConnectorError, OSError, TypeError, KeyError, ValueError):
        raise ConnectorError("auth", reason="register a Dropbox token for this profile") from None
    links = secret.get("links")
    link = links.get(alias[1]) if isinstance(links, dict) else None
    if not _valid_link(link):
        raise ConnectorError("provider", reason="register a Dropbox shared file link for this alias")
    return token, link


def _check_status(response):
    status = response.status
    if status == 200:
        return
    tag = None
    if status == 409:
        try:
            tag = json.loads(response.read(8192))["error"][".tag"]
        except (KeyError, TypeError, ValueError, RecursionError):
            pass
    if status in (401, 403) or tag == "shared_link_access_denied":
        raise ConnectorError("auth", reason="check the token and access to a password-free file")
    if status == 404 or tag == "shared_link_not_found":
        raise ConnectorError("not-found", reason="register a current Dropbox file link")
    if status == 429:
        raise ConnectorError("rate-limit", reason="try again later")
    if status == 408 or status >= 500:
        raise OSError("Dropbox unavailable")
    raise ConnectorError("provider", reason="check that the link shares one downloadable file")


def _document(response):
    try:
        metadata = json.loads(response.getheader("Dropbox-API-Result"))
        name, size = metadata["name"], metadata["size"]
        if metadata[".tag"] != "file" or not isinstance(name, str) or type(size) is not int or size < 0:
            raise ValueError
    except (KeyError, TypeError, ValueError, RecursionError):
        raise ConnectorError("provider", reason="invalid Dropbox file metadata, check the link") from None
    if Path(name).suffix.lower() not in (".md", ".txt"):
        raise ConnectorError("provider", reason="select a .md or .txt file")
    length = response.length
    if size > LIMIT or (length is not None and length > LIMIT):
        raise ConnectorError("provider", reason="select a document up to 1 MiB")
    data = response.read(LIMIT + 1)
    if len(data) > size:
        raise ConnectorError("provider", reason="file exceeds reported size, check the link")
    if len(data) != size or (length is not None and len(data) != length):
        raise OSError("incomplete Dropbox download")
    return data


def _download(token, link):
    conn = http.client.HTTPSConnection("content.dropboxapi.com", timeout=20)
    try:
        conn.request("POST", "/2/sharing/get_shared_link_file", headers={
            "Authorization": f"Bearer {token}",
            "Dropbox-API-Arg": json.dumps({"url": link}),
        })
        response = conn.getresponse()
        _check_status(response)
        return _document(response)
    except http.client.HTTPException:
        raise OSError("Dropbox connection failed") from None
    finally:
        conn.close()


def _run(argv, env):
    parser = result.ArgParser(prog="utility-dropbox-read")
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="supply --url and --profile") from None
    token, link = _resolve(args.url, args.profile)
    try:
        data = connector.retry(lambda: _download(token, link))
    except OSError:
        raise ConnectorError("provider", reason="check connectivity and retry the download") from None
    try:
        body = data.decode("utf-8-sig")
    except UnicodeError:
        raise ConnectorError("provider", reason="select a UTF-8 document") from None
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", body):
        raise ConnectorError("provider", reason="select a text document without binary data")
    profile = f"dropbox:{args.profile}"
    markdown = connector.normalize_item(frontmatter.dump({}, body), args.url, profile)
    return [{"id": f"{profile}:{hashlib.sha256(data).hexdigest()}", "markdown": markdown}]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))

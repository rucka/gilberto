import http.client
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit
from zoneinfo import ZoneInfo

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector, integrations, secrets, vault_io
from _lib.connector import ConnectorError
from _lib.result import ArgParser, MechanicError
from _lib.url_validate import validate_url

PROVIDER = "search-console"
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def _validate_property(site):
    if site.startswith("sc-domain:"):
        host = site.removeprefix("sc-domain:")
    else:
        url = urlsplit(validate_url(site))
        if "?" in site or "#" in site or url.netloc.endswith(":") or re.search(r"%(?![0-9a-fA-F]{2})", site):
            raise ValueError
        host = url.hostname
    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or labels[-1].isdigit():
        raise ValueError
    for label in labels:
        if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?", label):
            raise ValueError


def _date(value):
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError
    return date.fromisoformat(value)


def parse_source(source):
    try:
        site, start, end = source.split("|")
        _validate_property(site)
        last = _date(end)
        if (last - _date(start)).days != 6 or last > datetime.now(ZoneInfo("America/Los_Angeles")).date():
            raise ValueError
    except (ValueError, MechanicError):
        raise ConnectorError("provider", reason="expected property and seven inclusive Pacific dates") from None
    return site, start, end


def _count(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is not int or value < 0:
        raise ValueError
    return value


def digest(week, profile, data):
    site, start, end = week
    try:
        if not isinstance(data, dict) or "error" in data or data.get("responseAggregationType", "byProperty") != "byProperty":
            raise ValueError
        metadata = data.get("metadata", {})
        rows = data.get("rows", [])
        if not isinstance(metadata, dict) or not isinstance(rows, list):
            raise ValueError
        if "firstIncompleteDate" in metadata and _date(metadata["firstIncompleteDate"]) <= _date(end):
            return []
        if not rows:
            return []
        seen = set()
        clicks = impressions = 0
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("keys"), list):
                raise ValueError
            day, = row["keys"]
            if not _date(start) <= _date(day) <= _date(end) or day in seen:
                raise ValueError
            seen.add(day)
            clicks += _count(row["clicks"])
            impressions += _count(row["impressions"])
    except (KeyError, ValueError):
        raise ConnectorError("provider", reason="invalid Search Analytics response") from None

    source = "|".join(week)
    account = f"search-console:{profile}"
    body = (
        f"# Search Console · Web · {site}\n\n"
        f"{start} to {end} (inclusive, Pacific)\n\n"
        f"- Clicks: {clicks}\n- Impressions: {impressions}\n"
    )
    return [{"id": f"{account}|{source}", "markdown": connector.normalize_item(body, source, account)}]


def _throttled(body):
    try:
        errors = json.loads(body)["error"]["errors"]
        return any(e["reason"] in ("quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded") for e in errors)
    except (ValueError, KeyError, TypeError):
        return False


def _post(host, path, body, headers, site=None):
    def request():
        conn = http.client.HTTPSConnection(host, timeout=10)
        try:
            conn.request("POST", path, body, headers)
            response = conn.getresponse()
            status, content = response.status, response.read()
        except http.client.HTTPException:
            raise OSError from None
        finally:
            conn.close()
        if status >= 500 or status == 408:
            raise OSError
        if status == 429 or (status == 403 and _throttled(content)):
            raise ConnectorError("rate-limit")
        if site and status == 403:
            raise ConnectorError("auth", property=site, fix="Check Search Console property permissions.")
        if status in (401, 403) or (not site and status == 400):
            raise ConnectorError("auth", fix="Reauthorize this profile with webmasters.readonly.")
        if site and status == 404:
            raise ConnectorError("not-found", property=site)
        if status != 200:
            raise ConnectorError("provider")
        return json.loads(content)

    try:
        return connector.retry(request)
    except (OSError, ValueError, RecursionError):
        raise ConnectorError("provider", reason="Search Console request failed") from None


def _token(env, profile):
    try:
        path = integrations.integration_path(vault_io.vault_root(env), PROVIDER, profile)
        if not path or not profile:
            raise ValueError
        config = integrations.validate_integration(path)
        expected = (PROVIDER, profile, f"keychain:gilberto/{PROVIDER}/{profile}")
        if (config["provider"], config["profile"], config["secret"]) != expected:
            raise ValueError
    except (MechanicError, KeyError, OSError, ValueError):
        raise ConnectorError("profile-unresolved") from None

    try:
        info = json.loads(secrets.get(PROVIDER, profile))
        fields = {k: info[k] for k in ("client_id", "client_secret", "refresh_token")}
        if info["scopes"] != [SCOPE] or not all(isinstance(v, str) and v.strip() for v in fields.values()):
            raise ValueError
        form = urlencode(dict(fields, grant_type="refresh_token", scope=SCOPE))
    except (ConnectorError, KeyError, TypeError, ValueError, OSError):
        raise ConnectorError("auth", fix="Check this profile's read-only OAuth secret.") from None

    data = _post("oauth2.googleapis.com", "/token", form, {"Content-Type": "application/x-www-form-urlencoded"})
    token = data.get("access_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token) or data.get("scope", SCOPE) != SCOPE:
        raise ConnectorError("auth", fix="Reauthorize this profile with webmasters.readonly.")
    return token


def _run(argv, env):
    parser = ArgParser(prog="utility-search-console-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except MechanicError:
        raise ConnectorError("provider", reason="Expected --url and --profile.") from None
    week = parse_source(args.url)
    site, start, end = week
    token = _token(env, args.profile)
    path = f"/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    query = dict(startDate=start, endDate=end, type="web", aggregationType="byProperty",
                 dimensions=["date"], dataState="all")
    data = _post("www.googleapis.com", path, json.dumps(query), headers, site)
    return digest(week, args.profile, data)


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))

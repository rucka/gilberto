import http.client
import json
import os
import re
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

PROVIDER = "analytics"
SOURCE = re.compile(
    r"https://((?:eu|us)\.posthog\.com)/project/([1-9][0-9]*)/insights/([1-9][0-9]*)"
    r"\?date_from=([0-9]{4}-[0-9]{2}-[0-9]{2})&date_to=([0-9]{4}-[0-9]{2}-[0-9]{2})"
)


def _source(url):
    match = SOURCE.fullmatch(url)
    if not match:
        raise ConnectorError("provider")
    host, project, insight, start, end = match.groups()
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end)
    except ValueError:
        raise ConnectorError("provider") from None
    if last - first != timedelta(days=6):
        raise ConnectorError("provider")
    return host, project, insight, first, last


def _key(root, profile, account):
    try:
        path = integrations.integration_path(os.path.realpath(root), PROVIDER, profile)
        config = integrations.validate_integration(path) if path else {}
    except result.MechanicError:
        raise ConnectorError("profile-unresolved") from None
    if not profile or config.get("provider") != PROVIDER or config.get("profile") != profile:
        raise ConnectorError("profile-unresolved")
    if config.get("accounts") != [account] or config.get("secret") != f"keychain:gilberto/{PROVIDER}/{profile}":
        raise ConnectorError("auth")
    try:
        key = secrets.get(PROVIDER, profile)
    except (ConnectorError, OSError, ValueError):
        raise ConnectorError("auth") from None
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]+", key):
        raise ConnectorError("auth")
    return key


def _get(host, path, key):
    conn = http.client.HTTPSConnection(host, timeout=15)
    try:
        conn.request("GET", path, headers={"Authorization": f"Bearer {key}"})
        response = conn.getresponse()
        if 500 <= response.status < 600:
            raise OSError("transient provider failure")
        if response.status != 200:
            codes = {401: "auth", 403: "auth", 404: "not-found", 429: "rate-limit"}
            raise ConnectorError(codes.get(response.status, "provider"))
        report = json.loads(response.read())
        if not isinstance(report, dict) or key in json.dumps(report):
            raise ConnectorError("provider")
        return report
    finally:
        conn.close()


def _verify_period(report, first, last):
    # A project-local week can be shorter or longer than 168 hours across DST.
    try:
        zone = ZoneInfo(report["timezone"])
        period = report["resolved_date_range"]
        start = datetime.fromisoformat(period["date_from"])
        end = datetime.fromisoformat(period["date_to"])
        if start.tzinfo is None or end.tzinfo is None:
            raise ConnectorError("provider")
        if start.astimezone(zone) != datetime.combine(first, time.min, zone):
            raise ConnectorError("provider")
        if end.astimezone(zone).replace(microsecond=0) != datetime.combine(last, time(23, 59, 59), zone):
            raise ConnectorError("provider")
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        raise ConnectorError("provider") from None


def read_insight(root, url, profile):
    host, project, insight, first, last = _source(url)
    key = _key(root, profile, f"https://{host}/project/{project}")
    dates = {"date_from": first.isoformat(), "date_to": last.isoformat()}
    query = urlencode({"refresh": "force_blocking", "filters_override": json.dumps(dates)})
    path = f"/api/projects/{project}/insights/{insight}/?{query}"
    try:
        report = connector.retry(lambda: _get(host, path, key))
    except (OSError, http.client.HTTPException, ValueError, RecursionError):
        raise ConnectorError("provider") from None
    if str(report.get("id")) != insight or report.get("deleted") or report.get("hasMore"):
        raise ConnectorError("provider")
    status = report.get("query_status")
    if status is not None and (not isinstance(status, dict) or status.get("complete") is not True or status.get("error")):
        raise ConnectorError("provider")
    _verify_period(report, first, last)
    return report

import os
import re
import sys
from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
from _lib import connector
from _lib.connector import ConnectorError
from _lib.result import MechanicError
from _lib.url_validate import validate_url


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

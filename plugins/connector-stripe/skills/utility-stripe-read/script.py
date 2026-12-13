import http.client
import json
import os
import re
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlencode

CORE = Path(__file__).resolve().parents[3] / "gilberto-core/skills"
sys.path.insert(0, os.environ.get("GILBERTO_CORE_SKILLS") or str(CORE))
try:
    from _lib import connector, integrations, result, secrets, vault_io
    from _lib.connector import ConnectorError
except ImportError:
    print(json.dumps({"errors": [{"code": "provider", "reason": "set GILBERTO_CORE_SKILLS"}]}))
    sys.exit(1)

ENDPOINT = "/v1/balance_transactions"
SOURCE = f"https://api.stripe.com{ENDPOINT}"
PROCEEDS = {
    "charge", "charge_failure", "refund", "refund_failure", "partial_capture_reversal",
    "dispute", "dispute_reversal",
}
ZERO_DECIMAL = {"bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga", "pyg", "rwf", "vnd", "vuv", "xaf", "xof", "xpf"}
THREE_DECIMAL = {"bhd", "jod", "kwd", "omr", "tnd"}


def _key(env, profile):
    try:
        path = integrations.integration_path(vault_io.vault_root(env), "stripe", profile) if profile else None
    except result.MechanicError:
        path = None
    if not path:
        raise ConnectorError("profile-unresolved", reason="select a configured Stripe profile")
    try:
        config = integrations.validate_integration(path)
    except result.MechanicError:
        raise ConnectorError("auth", reason="check the Stripe integration file") from None
    if (config.get("provider") != "stripe" or config.get("profile") != profile
            or config.get("secret") != f"keychain:gilberto/stripe/{profile}"):
        raise ConnectorError("auth", reason="check Stripe provider, profile and keychain reference")
    try:
        key = secrets.resolve(config["secret"])
    except (ConnectorError, OSError, ValueError):
        key = None
    if not isinstance(key, str) or not key or not key.isascii() or not key.isprintable():
        raise ConnectorError("auth", reason="configure a restricted Stripe key for this profile")
    return key


def _request(key, params, timeout):
    connection = http.client.HTTPSConnection("api.stripe.com", timeout=timeout)
    try:
        connection.request("GET", f"{ENDPOINT}?{urlencode(params)}", headers={"Authorization": f"Bearer {key}"})
        response = connection.getresponse()
        if response.status in (401, 403):
            raise ConnectorError("auth", reason="check Stripe key and balance transaction read access")
        if response.status == 404:
            raise ConnectorError("not-found", reason="check Stripe account access")
        if response.status == 429:
            delay = response.getheader("Retry-After", "").strip()
            seconds = int(delay[:6]) if delay.isascii() and delay.isdigit() else 0
            raise ConnectorError("rate-limit", reason="retry Stripe later", retry_after=seconds)
        if 500 <= response.status < 600:
            raise OSError
        if response.status != 200:
            raise ConnectorError("provider", reason="Stripe request failed")
        return json.loads(response.read())
    except (ValueError, RecursionError):
        raise ConnectorError("provider", reason="invalid Stripe response") from None
    finally:
        connection.close()


def _page(key, params, deadline):
    for attempt in range(3):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ConnectorError("provider", reason="Stripe read timed out")
        try:
            return _request(key, params, min(10, remaining))
        except ConnectorError as error:
            if error.code != "rate-limit":
                raise
            failure = error
        except (OSError, http.client.HTTPException):
            failure = ConnectorError("provider", reason="check Stripe availability and retry")
        delay = max(0.5 * 2**attempt, failure.extra.get("retry_after", 0))
        if attempt == 2 or time.monotonic() + delay >= deadline:
            raise failure
        time.sleep(delay)


def _validate(row):
    match row:
        case {"object": "balance_transaction", "id": str(uid), "currency": str(currency),
              "reporting_category": str(category), "created": created, "net": net}:
            if (type(created) is int and type(net) is int and re.fullmatch(r"[a-z]{3}", currency)
                    and re.fullmatch(r"[a-z_]+", category) and re.fullmatch(r"txn_[A-Za-z0-9_-]+", uid)):
                return
    raise ConnectorError("provider", reason="invalid Stripe balance transaction")


def read_week(env, profile, now):
    deadline = time.monotonic() + 115  # Reserve five seconds for output before Fetch times out.
    key = _key(env, profile)
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    monday = today - timedelta(days=today.weekday())
    start, end = int((monday - timedelta(weeks=1)).timestamp()), int(monday.timestamp())
    params = {"created[gte]": start, "created[lt]": end, "limit": 100}
    rows, cursors = [], set()
    while True:
        match _page(key, params, deadline):
            case {"object": "list", "url": url, "data": list(data), "has_more": bool(more)} if url == ENDPOINT:
                pass
            case _:
                raise ConnectorError("provider", reason="incomplete Stripe page")
        if not data and (more or cursors):
            raise ConnectorError("provider", reason="Stripe pagination stalled")
        for row in data:
            _validate(row)
            if start <= row["created"] < end:
                rows.append(row)
        if not more:
            return start, end, rows
        if data[-1]["id"] in cursors:
            raise ConnectorError("provider", reason="Stripe pagination stalled")
        params["starting_after"] = data[-1]["id"]
        cursors.add(params["starting_after"])


def _amount(currency, net):
    if currency in ZERO_DECIMAL:
        return f"{net:+d}"
    digits = 3 if currency in THREE_DECIMAL else 2
    whole, fraction = divmod(abs(net), 10**digits)
    sign = "-" if net < 0 else "+"
    amount = f"{sign}{whole}.{fraction:0{digits}d}"
    # Stripe still encodes ISK and UGX in hundredths for compatibility.
    return amount.removesuffix(".00") if currency in {"isk", "ugx"} else amount


def digest(profile, start, end, rows):
    totals, seen = {}, set()
    for row in rows:
        if row["reporting_category"] not in PROCEEDS or row["id"] in seen:
            continue
        seen.add(row["id"])
        currency = row["currency"]
        totals[currency] = totals.get(currency, 0) + row["net"]

    first, last = (datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ") for t in (start, end))
    lines = [f"- {code.upper()} {_amount(code, net)}" for code, net in sorted(totals.items())]
    body = f"# Stripe — Net payment proceeds\n\nUTC week from {first} (inclusive) to {last} (exclusive)\n\n"
    body += "\n".join(lines or ["No matching transactions"]) + "\n"
    account = f"stripe:{profile}"
    return {"id": f"{account}:{start}", "markdown": connector.normalize_item(body, SOURCE, account)}


def _run(argv, env):
    parser = result.ArgParser(prog="utility-stripe-read", allow_abbrev=False)
    parser.add_argument("--url", required=True)
    parser.add_argument("--profile")
    try:
        args = parser.parse_args(argv)
    except result.MechanicError:
        raise ConnectorError("provider", reason="expected --url and --profile") from None
    if args.url != SOURCE:
        raise ConnectorError("provider", reason=f"use {SOURCE}")
    return [digest(args.profile, *read_week(env, args.profile, datetime.now(UTC)))]


if __name__ == "__main__":
    sys.exit(connector.run_utility(_run, sys.argv[1:], os.environ))

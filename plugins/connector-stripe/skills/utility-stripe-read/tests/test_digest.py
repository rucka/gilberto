import runpy
import sys
from datetime import datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "script.py"
sys.path.insert(0, str(SCRIPT.parents[3] / "gilberto-core/skills"))
from _lib import frontmatter

START = int(datetime.fromisoformat("2025-12-29T00:00:00Z").timestamp())
WEEK = 7 * 86400


def movement(uid, category, net, currency="usd"):
    return {
        "object": "balance_transaction", "id": f"txn_{uid}", "reporting_category": category,
        "created": START, "currency": currency, "net": net, "amount": net + 300, "fee": 300,
        "description": "private customer details",
    }


def digest(rows, profile="work", start=START):
    return runpy.run_path(str(SCRIPT))["digest"](profile, start, start + WEEK, rows)


def test_overlapping_pages_yield_one_private_digest_with_signed_proceeds():
    refund = movement("B", "refund", -2000)
    first = [movement("A", "charge", 9700), refund]
    second = [
        refund, movement("C", "dispute", -1500), movement("D", "dispute_reversal", 1500),
        movement("E", "charge", 500, "jpy"), movement("F", "payout", -5000),
        movement("G", "transfer", 100), movement("H", "other_adjustment", 50, "eur"),
    ]
    item = digest(first + second)
    assert set(item) == {"id", "markdown"}
    assert "private customer details" not in str(item) and "txn_" not in str(item)
    metadata, body = frontmatter.parse(item["markdown"])
    assert metadata["source_profile"] == "stripe:work"
    assert metadata["type"] == "intelligence-source"
    assert metadata["source"] and metadata["created"]
    assert "Net payment proceeds" in body and "Stripe" in body
    assert "2025-12-29T00:00:00Z" in body and "2026-01-05T00:00:00Z" in body
    assert "- USD +77.00" in body.splitlines() and "- JPY +500" in body.splitlines()
    assert "EUR" not in body


def test_reversals_and_losses_retain_currency_precision_and_active_zero():
    rows = [
        movement("A", "charge", 901), movement("B", "charge_failure", -901),
        movement("C", "refund_failure", 1230, "kwd"), movement("D", "partial_capture_reversal", -5, "eur"),
        movement("E", "dispute", -500, "isk"), movement("F", "dispute_reversal", 700, "ugx"),
        movement("G", "charge", 9007199254740993, "gbp"),
    ]
    body = frontmatter.parse(digest(rows)["markdown"])[1]
    for total in ("USD +0.00", "KWD +1.230", "EUR -0.05", "ISK -5", "UGX +7", "GBP +90071992547409.93"):
        assert f"- {total}" in body.splitlines()
    assert "No matching transactions" not in body


@pytest.mark.parametrize("rows", [[], [movement("A", "payout", -500)]])
def test_complete_week_without_eligible_activity(rows):
    body = frontmatter.parse(digest(rows)["markdown"])[1]
    assert "No matching transactions" in body and "USD" not in body


def test_fetch_identity_depends_only_on_profile_and_week():
    key = digest([])["id"]
    assert isinstance(key, str) and key
    assert digest([movement("A", "charge", 1)])["id"] == key
    other = digest([], profile="home")
    assert frontmatter.parse(other["markdown"])[0]["source_profile"] == "stripe:home"
    assert len({key, other["id"], digest([], start=START + WEEK)["id"]}) == 3

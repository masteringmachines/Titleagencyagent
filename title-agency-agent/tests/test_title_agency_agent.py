import json
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import title_agency_agent as ta  # noqa: E402

BUYER = dict(ta.DEMO)


def items(f):
    return " | ".join(i["item"] for i in ta.requirements(f))


def test_buyer_purchase_requirements():
    t = items(BUYER)
    assert "Owner's policy" in t and "Lender's policy" in t
    assert "curative plan" in t
    assert "recorded releases" in t          # old-mortgage issue mapped
    assert "estoppel" in t                   # HOA issue mapped
    assert "remote online notarization" in t  # remote closing
    assert "by day 15 of 45" in t            # commitment deadline = days/3


def test_cash_buyer_has_no_lender_policy():
    f = dict(BUYER, financing="cash", known_issues=[], needs_remote_closing=False)
    t = items(f)
    assert "Lender's policy" not in t and "Owner's policy" in t


def test_refinance_and_1031_and_commercial():
    assert "right of rescission" in items(dict(BUYER, role="owner", transaction_type="refinance", known_issues=[]))
    assert "45-day" in items(dict(BUYER, transaction_type="1031 exchange", known_issues=[]))
    assert "ALTA/NSPS" in items(dict(BUYER, property_type="commercial", known_issues=[]))


def test_weights_sum_to_100_and_follow_priorities():
    base = ta.weights({})
    assert abs(sum(w for _, w in base.values()) - 100) < 0.5
    speed = ta.weights({"priorities": ["fast closing"]})
    assert speed["turnaround"][1] > base["turnaround"][1]
    assert "remote" in ta.weights({"needs_remote_closing": True})


def test_compare_ranks_and_flags():
    quotes = json.loads((Path(__file__).resolve().parents[1] / "examples" / "quotes_example.json").read_text())
    rows = ta.compare(quotes, BUYER)
    assert rows[-1]["name"] == "Budget Closings"
    budget = next(r for r in rows if r["name"] == "Budget Closings")
    flags = " ".join(budget["flags"])
    assert "underwriter" in flags and "escrow/closing" in flags and "Weak on" in flags
    assert "Budget Closings" in ta.format_comparison(rows)


def test_package_and_rfq():
    md = ta.build_package(BUYER)
    assert "## What you need from the title agency" in md and "Request-for-quote" in md
    e = ta.rfq_email(BUYER)
    assert "Cook County" in e["subject"] and "$425,000" in e["body"]


def text(t):
    return NS(type="text", text=t)


def tool(i, n, a):
    return NS(type="tool_use", id=i, name=n, input=a)


def resp(b, s):
    return NS(content=b, stop_reason=s)


def test_interview_flow(tmp_path):
    it = iter([
        resp([text("Are you buying, selling, refinancing or lending?")], "end_turn"),
        resp([tool("a", "record_fields", {"fields": {"role": "buyer", "transaction_type": "purchase",
              "property_type": "condo", "location": "Austin, TX", "close_by_days": 30, "financing": "cash", "junk": 1}}),
              tool("b", "finish_interview", {"summary": "Cash condo buyer."})], "tool_use"),
        resp([text("Thanks, building your brief.")], "end_turn"),
    ])

    class C:
        class messages:
            @staticmethod
            def create(**kw):
                return next(it)

    answers = iter(["buying a condo in Austin, cash, 30 days, my ssn is 123-45-6789"])
    out = []
    f, paths = ta.run_interview(C, ask=lambda p: next(answers), say=out.append, out_dir=tmp_path)
    assert "junk" not in f and f["role"] == "buyer"
    assert paths["brief"].exists() and paths["quotes"].exists()
    assert any("removed" in str(o) for o in out)

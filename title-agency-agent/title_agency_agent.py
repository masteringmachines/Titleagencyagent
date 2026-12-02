#!/usr/bin/env python3
"""title_agency_agent - hire the right title agency and spell out what you need from them.

An AI interview learns your deal (who you are, property, state, timeline, known title
problems, priorities). Deterministic code then produces:

  1. A requirements list: exactly what the title agency must deliver, and why
  2. Vetting questions to ask every agency
  3. A ready-to-send request-for-quote (RFQ) email
  4. A weighted scorecard, tuned to your priorities
  5. `compare`: rank the quotes/ratings you collect, with red flags

Usage:
  python title_agency_agent.py demo                    # no API key needed; sample deal
  export ANTHROPIC_API_KEY=sk-ant-...
  python title_agency_agent.py interview               # AI interview -> package in ./title_briefs/
  python title_agency_agent.py brief record.json       # rebuild package from a saved record
  python title_agency_agent.py compare quotes.json --brief record.json

Not legal advice. Title rules, fees and endorsements vary by state: verify with a local
real estate attorney or your lender. Only dependency (interview only): pip install anthropic
"""
import argparse
import datetime as dt
import json
import os
import re
import statistics
import sys
from pathlib import Path

MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
OUT_DIR = Path(os.getenv("OUT_DIR", "./title_briefs"))
MAX_TURNS = 30

# ------------------------------------------------------------------ interview fields
FIELDS = {
    "role": ("who is hiring: buyer, seller, lender, investor, developer, attorney, or refinancing owner", True),
    "transaction_type": ("purchase, sale, refinance, construction loan, 1031 exchange, or other", True),
    "property_type": ("single-family, condo, multifamily, commercial, land, or new construction", True),
    "location": ("state and county/city of the property", True),
    "close_by_days": ("days until the target closing date (number)", True),
    "financing": ("cash or loan (and loan type if known)", True),
    "price": ("purchase price or loan amount in USD (number)", False),
    "known_issues": ("known or suspected title problems in the person's words: liens, old mortgages, probate, HOA, easements, boundary, tax sale, contractor work, etc. (list of strings)", False),
    "priorities": ("what matters most: price, speed, communication, accuracy, claims reliability, security (list of strings)", False),
    "needs_remote_closing": ("true/false: any party who cannot attend in person", False),
    "buyer_is_entity": ("true/false: buying or selling through an LLC, trust, or company", False),
    "notes": ("anything else important", False),
}

# ------------------------------------------------------------------ requirements
def _lower(f, k):
    return str(f.get(k, "")).lower()


def _issue_asks(issues):
    text = " ".join(str(i).lower() for i in (issues or []))
    rules = [
        (("lien", "judgment", "unpaid", "mortgage", "deed of trust", "release", "satisf"),
         "Payoff letters and recorded releases/satisfactions for every lien or old mortgage, with an owner and ETA for each"),
        (("probate", "heir", "deceased", "inherit", "living trust", "estate of"),
         "Probate/estate/trust documents (letters of administration, court orders, heirship or trust certification) cleared before closing"),
        (("hoa", "condo", "assessment", "association"),
         "HOA/condo estoppel or assessment letter showing dues, special assessments and violations"),
        (("easement", "boundary", "encroach", "survey", "fence", "access"),
         "Survey review and exception wording for easements, encroachments and boundary; which can be insured over, and at what cost"),
        (("tax", "foreclos", "delinquent"),
         "Tax certificate and redemption/foreclosure history reviewed, with extra scrutiny of any foreclosure or tax-sale chain of title"),
        (("mechanic", "contractor", "permit", "construction", "renovat"),
         "Mechanics'-lien exposure handled: contractor lien waivers, permit history, and an affidavit/indemnity process"),
        (("divorce", "spouse", "marital", "quitclaim"),
         "Spousal or marital-interest releases/signatures needed to convey; review of any quitclaim or divorce-decree transfer"),
    ]
    return [ask for keys, ask in rules if any(k in text for k in keys)]


def requirements(f):
    """Return a list of {group, item, why, level} describing what the agency must deliver."""
    days = int(float(f.get("close_by_days") or 30))
    commit_day = max(3, round(days / 3))
    role, tx, ptype = _lower(f, "role"), _lower(f, "transaction_type"), _lower(f, "property_type")
    fin = _lower(f, "financing")
    has_loan = bool(fin) and "cash" not in fin
    items = []

    def add(group, item, why, level="must"):
        items.append({"group": group, "item": item, "why": why, "level": level})

    # Core search and commitment
    add("Search & commitment", "Full search and examination of the chain of title back to a root of title, covering liens, judgments, taxes, easements and open mortgages",
        "Everything else depends on what the search finds")
    add("Search & commitment", f"Title commitment (Schedule A, B-I requirements, B-II exceptions) delivered by day {commit_day} of {days}",
        "Early delivery leaves time to cure problems before closing")
    add("Search & commitment", "Legible copies of every recorded document cited as an exception or requirement",
        "You cannot judge an exception you cannot read")
    add("Search & commitment", "Name of the title insurance underwriter and who issues the policy",
        "The underwriter, not the agency, pays claims")

    # Policies
    if has_loan:
        add("Policies", "Lender's policy in the form and amount the lender's closing instructions require",
            "Required to fund the loan")
    if tx in ("purchase",) or role in ("buyer", "investor", "developer"):
        add("Policies", "Owner's policy for the full purchase price on the current ALTA form, with extended coverage if available (removes standard exceptions such as survey and parties-in-possession)",
            "The lender's policy protects the lender, not you")
    if tx == "sale" or role == "seller":
        add("Policies", "Clarify who selects and pays for title in your state, and any seller-paid owner's policy customs",
            "Practice varies by state; on RESPA-covered loans a seller generally cannot require the buyer to use a particular title insurer", "should")
    add("Policies", "Itemized endorsement list with prices, and which are available in your state",
        "Endorsements fill gaps in the base policy", "should")

    # Closing mechanics
    add("Closing & funds", "Funds held in a segregated escrow/trust account; wire instructions confirmed by phone call-back to a known number",
        "Wire fraud is the biggest practical risk in closings")
    add("Closing & funds", "Draft settlement statement for review at least 3 business days before closing, then a reconciled final",
        "Catches fee errors before money moves")
    add("Closing & funds", "Recording of deed/mortgage within 1 business day of closing, with recorded copies and confirmation sent to you",
        "Your protection starts when the documents are recorded")
    add("Closing & funds", "Final policy issued by a stated deadline after closing (ask for it in writing)",
        "Policies are often delayed without a deadline", "should")
    add("Closing & funds", "Closing protection letter (where available in your state)",
        "Covers fraud or misappropriation by the agency's closer", "should")

    # Problem-specific
    issues = f.get("known_issues") or []
    if issues:
        add("Curing problems", "Written curative plan: each issue, the document or action needed, who owns it, and the ETA",
            "Known issues are the usual cause of delayed closings")
        for ask in _issue_asks(issues):
            add("Curing problems", ask, "Specific to the issues you described")

    if "new construction" in ptype or "construction" in tx:
        add("Construction", "Mechanics'-lien coverage and a date-down before closing; draw disbursement and lien-waiver handling if there is a construction loan",
            "Unpaid contractors can file liens that predate your policy")
    if any(k in ptype for k in ("commercial", "multifamily", "land")) or role in ("investor", "developer"):
        add("Commercial coverage", "Coordination with an ALTA/NSPS survey and pricing for relevant endorsements (e.g. restrictions/encroachments, zoning, access, tax parcel, same-as-survey, environmental lien); confirm availability in your state",
            "Commercial deals need more than the base policy")
    if "condo" in ptype:
        add("Condo/HOA", "Condo/PUD endorsements where applicable, plus HOA estoppel and assessment letter",
            "Association debts can follow the unit", "should")
    if "refinance" in tx:
        add("Refinance", "Payoff of the existing loan and tracking of the recorded satisfaction; on a primary-residence refinance, disbursement only after the 3-day right of rescission",
            "Old liens left open create double-lien problems")
    if "1031" in tx:
        add("1031 exchange", "Experience coordinating with your qualified intermediary, and a closing schedule that respects the 45-day identification and 180-day completion deadlines",
            "A missed deadline can disqualify the exchange")
    if f.get("buyer_is_entity") is True:
        add("Entity", "Review of entity documents: formation, good standing, signing authority and resolutions",
            "Defective authority can invalidate a conveyance")
    if f.get("needs_remote_closing") is True:
        add("Remote closing", "Mobile notary and/or remote online notarization available in the property's state, with secure e-signing and overnight document handling",
            "A party who cannot attend will otherwise delay closing")
    if days <= 21:
        add("Timeline", "Written turnaround commitments for search, commitment and closing, plus a named backup closer",
            "Your timeline leaves little slack")
    return items


# ------------------------------------------------------------------ vetting questions
def vetting_questions(f):
    q = {
        "Credentials & coverage": [
            "Are you licensed in the property's state, and what is your license number?",
            "Which underwriter(s) do you write for, and what is their financial strength rating?",
            "Do you carry errors & omissions insurance and a fidelity bond? At what limits?",
            "Are you ALTA Best Practices certified (or assessed), and can you share the current results?",
        ],
        "Local search quality": [
            "Do you own or share a title plant for this county, or order searches from a third party?",
            "How many closings have you done in this county in the past year?",
            "Who examines the title: an in-house examiner or a contractor? Can I speak to them about issues?",
        ],
        "Fees": [
            "Please give an itemized estimate: search/exam, premiums, endorsements, escrow/closing, recording, courier, e-sign, notary, wire fees, and anything else.",
            "Which fees are regulated or promulgated in this state, and which can you negotiate?",
            "What would raise the final cost above your estimate?",
        ],
        "Process & timeline": [
            "How many business days to deliver the commitment after you receive the order?",
            "Who is my single point of contact, and what is their backup?",
            "Can you meet my target closing date? What would put it at risk?",
        ],
        "Security & funds": [
            "How do you protect against wire fraud and verify instructions?",
            "Are escrow funds held in a segregated trust account? How often is it reconciled?",
            "How do you transmit documents securely (portal, encryption)?",
        ],
        "Claims & track record": [
            "Do you offer a closing protection letter?",
            "What happens if a claim arises after closing: who do I call, and how are claims handled?",
            "Can you give two recent references from deals like mine?",
        ],
    }
    if f.get("known_issues"):
        q["Fixing my specific issues"] = [
            "Have you cleared problems like these before? What did it take and how long?",
            "What is your process and fee for curative work?",
        ]
    if f.get("needs_remote_closing") is True:
        q["Remote closing"] = [
            "Do you offer mobile notaries or remote online notarization in this state? Any extra fees?",
        ]
    if any(k in _lower(f, "property_type") for k in ("commercial", "multifamily", "land")):
        q["Commercial"] = [
            "Which ALTA endorsements are available here and what do they cost?",
            "How do you coordinate surveys and zoning reports?",
        ]
    return q


# ------------------------------------------------------------------ scorecard
BASE_WEIGHTS = {
    "underwriter_claims": ("Underwriter strength & claims handling", 15),
    "credentials": ("Licensing, E&O/fidelity coverage, ALTA Best Practices", 15),
    "local_search": ("Local search capability", 15),
    "cost": ("Total cost (auto-scored from itemized fees)", 20),
    "turnaround": ("Turnaround & ability to hit closing date", 15),
    "communication": ("Communication & responsiveness", 10),
    "security": ("Wire-fraud & data security practices", 10),
}
BOOSTS = {"price": ("cost", 10), "speed": ("turnaround", 10), "communication": ("communication", 8),
          "accuracy": ("local_search", 8), "claims": ("underwriter_claims", 8), "security": ("security", 8)}
PRIORITY_WORDS = {
    "price": ("price", "cost", "fee", "cheap"), "speed": ("speed", "fast", "quick", "turnaround", "timeline"),
    "communication": ("communic", "respons"), "accuracy": ("accura", "thorough", "quality"),
    "claims": ("claim", "underwrit", "reliab"), "security": ("secur", "fraud"),
}


def norm_priorities(raw):
    out = []
    for p in raw or []:
        p = str(p).lower()
        for key, words in PRIORITY_WORDS.items():
            if any(w in p for w in words) and key not in out:
                out.append(key)
    return out


def weights(f):
    """Return {criterion: (label, weight)} normalised to sum 100."""
    w = {k: [lab, float(v)] for k, (lab, v) in BASE_WEIGHTS.items()}
    for p in norm_priorities(f.get("priorities")):
        crit, bump = BOOSTS[p]
        w[crit][1] += bump
    if f.get("needs_remote_closing") is True:
        w["remote"] = ["Remote/mobile closing capability", 10.0]
    total = sum(v[1] for v in w.values())
    return {k: (lab, round(v * 100 / total, 1)) for k, (lab, v) in w.items()}


# ------------------------------------------------------------------ RFQ + package
def rfq_email(f):
    must = [i["item"] for i in requirements(f) if i["level"] == "must"][:8]
    loc, ptype = f.get("location", "[location]"), f.get("property_type", "property")
    days = f.get("close_by_days", "[x]")
    price = f"${float(f['price']):,.0f}" if f.get("price") else "[price]"
    body = [
        "Hello,",
        "",
        f"I'm looking for title and closing services for a {f.get('transaction_type', 'transaction')} of a {ptype} in {loc}. "
        f"Target closing is in about {days} days; value is roughly {price}; financing: {f.get('financing', '[cash/loan]')}.",
        "",
        "Please send an itemized written quote within 2 business days. I need:",
        *[f"  - {m}" for m in must],
        "",
        "Please also answer: which underwriter you write for, your E&O/fidelity coverage, whether you are ALTA Best Practices "
        "certified, how you prevent wire fraud, and your expected turnaround for the commitment.",
        "Please list endorsements, recording fees, transfer taxes and any other fees separately so I can compare quotes.",
    ]
    if f.get("known_issues"):
        body += ["", "Issues I already know about: " + "; ".join(map(str, f["known_issues"])) + ". Please include your plan for these."]
    body += ["", "Thank you,", "[Your name]  [phone]"]
    return {"subject": f"Quote request: title & closing services, {ptype}, {loc}", "body": "\n".join(body)}


def build_package(f):
    reqs = requirements(f)
    md = ["# Title Agency Hiring Brief", ""]
    md += ["## Your deal", ""]
    for k in FIELDS:
        v = f.get(k)
        if v not in (None, "", []):
            md.append(f"- **{k.replace('_', ' ')}**: {', '.join(map(str, v)) if isinstance(v, list) else v}")
    md += ["", "## What you need from the title agency", ""]
    for level, label in (("must", "Must have"), ("should", "Should have")):
        rows = [r for r in reqs if r["level"] == level]
        if rows:
            md += [f"### {label}", ""]
            group = None
            for r in rows:
                if r["group"] != group:
                    group = r["group"]
                    md.append(f"**{group}**")
                md.append(f"- {r['item']}  \n  _Why: {r['why']}_")
            md.append("")
    md += ["## Questions to ask every agency", ""]
    for g, qs in vetting_questions(f).items():
        md += [f"**{g}**"] + [f"- {x}" for x in qs] + [""]
    e = rfq_email(f)
    md += ["## Request-for-quote email (copy, edit, send to 3+ agencies)", "", f"**Subject:** {e['subject']}", "", "```", e["body"], "```", ""]
    md += ["## Scorecard weights (tuned to your priorities)", "", "| Criterion | Weight |", "|---|---|"]
    md += [f"| {lab} | {wt}% |" for lab, wt in weights(f).values()]
    md += ["", "Rate each agency 1-5 per criterion (cost is scored automatically from fees), then run:",
           "`python title_agency_agent.py compare quotes.json --brief record.json`", ""]
    md += ["## Notes and limits", "",
           "- This is a planning aid, not legal advice. Rules vary by state: confirm with a local real estate attorney or your lender.",
           "- In some states (for example Texas, Florida and New Mexico) title insurance premiums are set or filed by regulators, so price differences show up mainly in escrow/closing fees and endorsements.",
           "- On loans covered by RESPA, a seller generally cannot require the buyer to use a particular title insurer.",
           "- Never send SSNs, bank logins or card numbers by email. Verify wire instructions by calling a number you already trust.", ""]
    return "\n".join(md)


def quotes_template(f):
    crit = [k for k in weights(f) if k != "cost"]
    return {
        "_help": "Rate each criterion 1-5 (5 best). Fees in USD. Add red_flags as plain text. Cost is auto-scored.",
        "agencies": [
            {"name": f"Agency {c}", "ratings": {k: None for k in crit},
             "fees": {"title_search_exam": None, "owner_policy": None, "lender_policy": None, "endorsements": None,
                      "escrow_closing": None, "recording": None, "other": None},
             "red_flags": []}
            for c in "ABC"
        ],
    }


# ------------------------------------------------------------------ compare
def compare(quotes, f=None):
    w = weights(f or {})
    ags = quotes["agencies"]
    totals = {a["name"]: sum(v for v in (a.get("fees") or {}).values() if isinstance(v, (int, float))) for a in ags}
    positive = [t for t in totals.values() if t > 0]
    cheapest = min(positive) if positive else None
    med = statistics.median(positive) if len(positive) >= 2 else None
    rows = []
    for a in ags:
        ratings, missing, flags = dict(a.get("ratings") or {}), [], list(a.get("red_flags") or [])
        t = totals[a["name"]]
        ratings["cost"] = round(5 * cheapest / t, 2) if cheapest and t > 0 else None
        score = 0.0
        for k, (lab, wt) in w.items():
            r = ratings.get(k)
            if r is None:
                missing.append(k)
                r = 3  # unrated criteria are treated as neutral
            score += wt * float(r) / 5
            if k in ("credentials", "security") and ratings.get(k) is not None and float(ratings[k]) <= 2:
                flags.append(f"Weak on {lab}: potential deal-breaker")
        if t <= 0:
            flags.append("No fee data: cannot score cost")
        elif med and t < 0.6 * med:
            flags.append("Quote far below the median: confirm what is excluded")
        if not (a.get("fees") or {}).get("escrow_closing"):
            flags.append("No escrow/closing fee listed: ask for an all-in figure")
        rows.append({"name": a["name"], "score": round(score, 1), "total_fees": t, "missing": missing, "flags": flags})
    return sorted(rows, key=lambda r: -r["score"])


def format_comparison(rows):
    out = [f"{'RANK':<5}{'AGENCY':<24}{'SCORE':>7}{'TOTAL FEES':>14}  NOTES"]
    for i, r in enumerate(rows, 1):
        notes = list(r["flags"])
        if r["missing"]:
            notes.append("unrated (assumed neutral 3): " + ", ".join(r["missing"]))
        out.append(f"{i:<5}{r['name'][:23]:<24}{r['score']:>7}{('$' + format(r['total_fees'], ',.0f')):>14}  {'; '.join(notes)}")
    out.append("\nScore is out of 100. Highest score is not automatically best: read the flags and verify references.")
    return "\n".join(out)


# ------------------------------------------------------------------ AI interview
SSN = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
CARD = re.compile(r"\b(?:\d[ -]?){13,16}\b")


def redact(text):
    clean = CARD.sub("[REDACTED]", SSN.sub("[REDACTED]", text))
    return clean, clean != text


def system_prompt():
    fl = "\n".join(f"- {k}{' (REQUIRED)' if req else ''}: {d}" for k, (d, req) in FIELDS.items())
    return f"""You are an advisor helping someone hire a title agency (title insurance and escrow/closing company) for a real estate transaction in the United States.
Your job is to learn their situation so the tool can produce a precise list of what the agency must deliver.

Fields to learn:
{fl}

Rules:
- Ask ONE short, plain-English question at a time. Explain jargon briefly if you use it.
- Record facts with record_fields as soon as you learn them, in the same turn as your next question. Never invent values.
- Ask whether they know of any problems with the property's title (liens, old mortgages, an estate or probate, HOA debts, boundary or easement disputes, contractor work, past foreclosure or tax sale). It is fine if they don't know.
- When all REQUIRED fields are recorded and you have asked about issues and priorities, thank them and call finish_interview with a 2-sentence summary.
- You are not a lawyer: do not give legal advice. Never ask for SSNs, bank or card numbers.
- Begin by asking whether they are buying, selling, refinancing, or lending."""


TOOLS = [
    {"name": "record_fields", "description": "Record structured facts learned from the user's latest message.",
     "input_schema": {"type": "object", "properties": {"fields": {"type": "object"}}, "required": ["fields"]}},
    {"name": "finish_interview", "description": "End the interview once all required fields are recorded.",
     "input_schema": {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}},
]


class Interview:
    def __init__(self, client):
        self.client, self.fields, self.summary, self.done = client, {}, None, False
        self.messages = []

    def missing(self):
        return [k for k, (_, req) in FIELDS.items() if req and k not in self.fields]

    def _tool(self, name, args):
        if name == "record_fields":
            new = {k: v for k, v in (args.get("fields") or {}).items() if k in FIELDS and v not in (None, "", [])}
            self.fields.update(new)
            return f"Recorded {sorted(new)}. Missing required: {self.missing() or 'none'}"
        if name == "finish_interview":
            if self.missing():
                return f"Cannot finish. Missing required fields: {self.missing()}"
            self.summary, self.done = args.get("summary", ""), True
            return "Interview closed."
        return f"Unknown tool {name}"

    def step(self, user_text):
        self.messages.append({"role": "user", "content": user_text or "Begin the conversation."})
        said = []
        for _ in range(6):
            resp = self.client.messages.create(model=MODEL, max_tokens=700, system=system_prompt(),
                                               tools=TOOLS, messages=self.messages)
            self.messages.append({"role": "assistant", "content": resp.content})
            said += [b.text for b in resp.content if b.type == "text" and b.text.strip()]
            if resp.stop_reason != "tool_use":
                break
            self.messages.append({"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": b.id, "content": self._tool(b.name, b.input)}
                for b in resp.content if b.type == "tool_use"]})
        return "\n".join(said).strip()


def save_package(f, summary=None, out_dir=None):
    out = Path(out_dir or OUT_DIR)
    out.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    record = {"created": dt.datetime.now().isoformat(timespec="seconds"), "summary": summary, "fields": f}
    paths = {
        "record": out / f"record-{stamp}.json",
        "brief": out / f"brief-{stamp}.md",
        "quotes": out / f"quotes-template-{stamp}.json",
    }
    paths["record"].write_text(json.dumps(record, indent=2, ensure_ascii=False))
    paths["brief"].write_text(build_package(f))
    paths["quotes"].write_text(json.dumps(quotes_template(f), indent=2))
    return paths


def run_interview(client, ask=input, say=print, out_dir=None):
    iv = Interview(client)
    say("\n[Title agency hiring assistant]  (type /done to finish early)\n")
    say(f"Agent: {iv.step(None)}\n")
    for _ in range(MAX_TURNS):
        if iv.done:
            break
        try:
            text = ask("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("/done", "/quit"):
            break
        if not text:
            continue
        text, red = redact(text)
        if red:
            say("(Sensitive number removed before sending. Please don't share SSNs or card numbers.)")
        say(f"\nAgent: {iv.step(text)}\n")
    if iv.missing():
        say(f"\nNote: still missing {', '.join(iv.missing())}; defaults will be used where possible.")
    paths = save_package(iv.fields, iv.summary, out_dir)
    say("\nSaved:\n" + "\n".join(f"  {k}: {p}" for k, p in paths.items()))
    return iv.fields, paths


DEMO = {
    "role": "buyer", "transaction_type": "purchase", "property_type": "single-family",
    "location": "Cook County, IL", "close_by_days": 45, "financing": "conventional loan", "price": 425000,
    "known_issues": ["seller says an old mortgage was paid off but never released", "HOA with possible unpaid assessments"],
    "priorities": ["accuracy", "communication"], "needs_remote_closing": True,
}


def make_client():
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("Set ANTHROPIC_API_KEY first (or try: python title_agency_agent.py demo).")
    try:
        import anthropic
    except ImportError:
        sys.exit("pip install anthropic")
    return anthropic.Anthropic()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("interview")
    sub.add_parser("demo")
    b = sub.add_parser("brief")
    b.add_argument("record")
    c = sub.add_parser("compare")
    c.add_argument("quotes")
    c.add_argument("--brief", help="record JSON, so weights match your priorities")
    a = ap.parse_args()

    if a.cmd == "interview":
        run_interview(make_client())
    elif a.cmd == "demo":
        paths = save_package(DEMO, "Demo deal")
        print(paths["brief"].read_text())
        print(f"\n(Files written to {paths['brief'].parent})")
    elif a.cmd == "brief":
        f = json.loads(Path(a.record).read_text())["fields"]
        print(build_package(f))
    elif a.cmd == "compare":
        f = json.loads(Path(a.brief).read_text())["fields"] if a.brief else {}
        print(format_comparison(compare(json.loads(Path(a.quotes).read_text()), f)))


if __name__ == "__main__":
    main()

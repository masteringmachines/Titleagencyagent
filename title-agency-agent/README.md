# Title Agency Agent

Hiring a title agency (title insurance + escrow/closing) is easy to get wrong because buyers
rarely know what to ask for. This lightweight Python tool interviews you about your deal, then
produces everything you need to hire well:

1. **What you need from the agency**: deliverables tailored to your deal (must-have vs should-have, each with the reason)
2. **Vetting questions** to ask every agency
3. **A request-for-quote email** you can send to 3+ agencies
4. **A weighted scorecard** tuned to your priorities (price, speed, accuracy, ...)
5. **`compare`**: ranks the quotes you collect and flags problems (very low quotes, missing escrow fees, weak credentials/security)

The interview uses Claude; requirements, scoring and comparison are deterministic Python, so every
recommendation is auditable and easy to change.

## Quick start

```bash
pip install -r requirements.txt
python title_agency_agent.py demo            # no API key needed
export ANTHROPIC_API_KEY=sk-ant-...
python title_agency_agent.py interview       # writes record, brief and quote template to ./title_briefs/
python title_agency_agent.py compare quotes.json --brief title_briefs/record-<stamp>.json
```

See `examples/quotes_example.json` for the quote format. Rate criteria 1-5; cost is scored
automatically from the itemized fees (cheapest total gets 5). Unrated criteria count as neutral (3) and are flagged.

## What it adapts to

Role (buyer, seller, lender, investor), purchase/refinance/1031/construction, property type,
cash vs loan, known title problems (old mortgages, probate, HOA, easements, tax sale, contractors, divorce),
LLC buyers, remote closings, and tight timelines.

## Customising

Edit `requirements()`, `vetting_questions()` and `BASE_WEIGHTS` in `title_agency_agent.py`.

## Limits

Planning aid, not legal advice. Title practices, regulated fees and endorsement availability vary by state, so confirm with a local
real estate attorney or your lender. SSN-like and card-like numbers are stripped from interview input before it is sent to the model.
Generated briefs contain deal details and are git-ignored.

## Tests

```bash
pip install -r requirements-dev.txt && pytest -q
```

Tests use a scripted fake model; no API key needed.

## License

MIT

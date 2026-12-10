from src.tenant_deduper import AccountRecord, Match, decide_review


def test_similar_account_is_sent_to_review() -> None:
    incoming = AccountRecord("acct-new", "Northstar Billing", "Invoices for SaaS teams")
    existing = AccountRecord("acct-001", "Northstar Billing", "Invoices for SaaS teams")
    decision = decide_review((Match(existing.account_id, 0.93),), 0.86)

    assert incoming.name.replace(" ", "") == "NorthstarBilling"
    assert decision.review is True
    assert decision.matches[0].account_id == "acct-001"

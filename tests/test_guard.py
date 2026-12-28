"""The properties that make this server safe to point at real data."""

from datetime import timedelta

import pytest

from fake_notion import DB_CLIENTS, DB_TASKS
from notion_guard.service import GuardError

REASON = "Statement reconciled, closing the task"


def propose(service):
    return service.propose_update("p1", {"Status": "Closed", "Hours": 4}, REASON)


def test_proposing_writes_nothing(service, notion):
    proposal = propose(service)
    assert notion.writes == []
    assert proposal["status"] == "pending"
    assert proposal["changes"] == {
        "Status": {"from": "Open", "to": "Closed"}, "Hours": {"from": 3, "to": 4}}
    assert "payload" not in proposal


def test_apply_is_refused_until_a_person_approves(service, store, notion):
    proposal = propose(service)
    with pytest.raises(GuardError, match="waiting for a person"):
        service.apply(proposal["id"])
    assert notion.writes == []
    assert store.audit_log()[0]["event"] == "apply_refused"


def test_approved_proposal_is_applied_once(service, store, notion):
    proposal = propose(service)
    store.decide(proposal["id"], approve=True, actor="ana")
    result = service.apply(proposal["id"])
    assert result["status"] == "applied"
    assert notion.writes == [("update", "p1", {
        "Status": {"status": {"name": "Closed"}}, "Hours": {"number": 4}})]
    with pytest.raises(GuardError, match="is applied"):
        service.apply(proposal["id"])
    assert len(notion.writes) == 1


def test_rejected_proposal_cannot_be_applied(service, store, notion):
    proposal = propose(service)
    store.decide(proposal["id"], approve=False, actor="ana")
    with pytest.raises(GuardError, match="is rejected"):
        service.apply(proposal["id"])
    assert notion.writes == []


def test_approval_expires(service, store, notion, clock):
    proposal = propose(service)
    store.decide(proposal["id"], approve=True, actor="ana")
    clock.now += timedelta(hours=25)
    with pytest.raises(GuardError, match="is expired"):
        service.apply(proposal["id"])
    assert notion.writes == []


def test_apply_is_refused_if_the_page_changed_after_the_proposal(service, store, notion):
    proposal = propose(service)
    store.decide(proposal["id"], approve=True, actor="ana")
    notion.touch("p1")
    with pytest.raises(GuardError, match="edited after"):
        service.apply(proposal["id"])
    assert notion.writes == []


def test_databases_off_the_allowlist_are_read_only(service, notion):
    with pytest.raises(GuardError, match="read only"):
        service.propose_update("c1", {"Name": "Acme Inc"}, REASON)
    with pytest.raises(GuardError, match="read only"):
        service.propose_create(DB_CLIENTS, {"Name": "New client"}, REASON)
    assert notion.writes == []


def test_allowlist_is_checked_again_at_apply_time(service, store, notion):
    proposal = propose(service)
    store.decide(proposal["id"], approve=True, actor="ana")
    service.settings = type(service.settings)(token="x", writable=frozenset())
    with pytest.raises(GuardError, match="read only"):
        service.apply(proposal["id"])
    assert notion.writes == []


@pytest.mark.parametrize("changes, message", [
    ({"Total": 10}, "type 'formula' cannot be written"),
    ({"Hours": "four"}, "numeric value"),
    ({"Done": "yes"}, "true or false"),
    ({"Nope": 1}, "no property named 'Nope'"),
    ({}, "no changes"),
    ({"Status": "Open"}, "already has those values"),
])
def test_bad_changes_are_refused_before_a_proposal_exists(service, store, changes, message):
    with pytest.raises(GuardError, match=message):
        service.propose_update("p1", changes, REASON)
    assert store.list(None) == []


def test_a_reason_is_required(service):
    with pytest.raises(GuardError, match="reason"):
        service.propose_update("p1", {"Hours": 9}, "fix")


def test_create_needs_a_title_and_goes_through_approval(service, store, notion):
    with pytest.raises(GuardError, match="title property 'Name'"):
        service.propose_create(DB_TASKS, {"Hours": 2}, REASON)
    proposal = service.propose_create(
        DB_TASKS, {"Name": "Send close report", "Due": "2026-12-30/2026-12-31"}, REASON)
    assert notion.writes == []
    store.decide(proposal["id"], approve=True, actor="ana")
    service.apply(proposal["id"])
    kind, _, payload = notion.writes[0]
    assert kind == "create"
    assert payload["Due"] == {"date": {"start": "2026-12-30", "end": "2026-12-31"}}


def test_audit_log_records_the_whole_life_of_a_proposal(service, store):
    proposal = propose(service)
    store.decide(proposal["id"], approve=True, actor="ana")
    service.apply(proposal["id"])
    events = [(row["event"], row["actor"]) for row in reversed(store.audit_log())]
    assert events == [("proposed", "agent"), ("approved", "ana"), ("applied", "agent")]


def test_only_pending_proposals_can_be_decided(service, store):
    proposal = propose(service)
    store.decide(proposal["id"], approve=False, actor="ana")
    with pytest.raises(ValueError, match="only pending"):
        store.decide(proposal["id"], approve=True, actor="ana")

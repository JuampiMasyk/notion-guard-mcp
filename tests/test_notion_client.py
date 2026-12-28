"""The HTTP client, exercised against a mock transport instead of the network."""

import json

import httpx
import pytest

from notion_guard.notion import NotionClient, NotionError


def client(handler, sleeps=None):
    sleeps = [] if sleeps is None else sleeps
    return NotionClient("secret_test", transport=httpx.MockTransport(handler), sleep=sleeps.append)


def test_token_is_required():
    with pytest.raises(ValueError, match="NOTION_TOKEN"):
        NotionClient("")


def test_sends_auth_and_version_headers():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return httpx.Response(200, json={"id": "p1"})

    client(handler).get_page("p1")
    assert seen["authorization"] == "Bearer secret_test"
    assert seen["notion-version"] == "2022-06-28"


def test_query_follows_cursors_until_the_limit():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        first = "start_cursor" not in body
        rows = [{"id": f"r{len(bodies)}-{i}"} for i in range(body["page_size"])]
        return httpx.Response(200, json={
            "results": rows, "has_more": first, "next_cursor": "c2" if first else None})

    rows = client(handler).query_database("db", {"property": "Done"}, 150)
    assert len(rows) == 150
    assert [b["page_size"] for b in bodies] == [100, 50]
    assert bodies[1]["start_cursor"] == "c2"
    assert bodies[0]["filter"] == {"property": "Done"}


def test_stops_when_there_are_no_more_results():
    def handler(request):
        return httpx.Response(200, json={"results": [{"id": "a"}], "has_more": False})

    assert len(client(handler).search("x", 50)) == 1


def test_rate_limit_waits_and_retries():
    calls, sleeps = [], []

    def handler(request):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"Retry-After": "2"}, json={"message": "slow"})
        return httpx.Response(200, json={"id": "p1"})

    assert client(handler, sleeps).get_page("p1") == {"id": "p1"}
    assert sleeps == [2.0, 2.0]


def test_rate_limit_gives_up_after_the_retries():
    def handler(request):
        return httpx.Response(429, json={"message": "rate limited"})

    with pytest.raises(NotionError, match="429: rate limited"):
        client(handler).get_page("p1")


def test_errors_carry_the_notion_message():
    def handler(request):
        return httpx.Response(404, json={"message": "Could not find page"})

    with pytest.raises(NotionError, match="404: Could not find page") as info:
        client(handler).get_page("nope")
    assert info.value.status == 404


def test_update_and_create_send_the_expected_bodies():
    sent = []

    def handler(request):
        sent.append((request.method, request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"id": "p1"})

    notion = client(handler)
    notion.update_page("p1", {"Done": {"checkbox": True}})
    notion.create_page("db1", {"Name": {"title": []}})
    assert sent == [
        ("PATCH", "/v1/pages/p1", {"properties": {"Done": {"checkbox": True}}}),
        ("POST", "/v1/pages", {"parent": {"database_id": "db1"},
                               "properties": {"Name": {"title": []}}}),
    ]

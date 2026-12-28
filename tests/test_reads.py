from fake_notion import DB_CLIENTS, DB_TASKS


def test_search_returns_pages_and_databases(service):
    results = service.search("re")
    titles = {r["title"] for r in results}
    assert "Reconcile bank account" in titles
    assert all(set(r) == {"type", "id", "title", "url"} for r in results)


def test_describe_database_reports_types_options_and_write_access(service):
    tasks = service.describe_database(DB_TASKS)
    assert tasks["writable"] is True
    assert tasks["properties"]["Status"] == {
        "type": "status", "options": ["Open", "In review", "Closed"]}
    assert service.describe_database(DB_CLIENTS)["writable"] is False


def test_query_returns_plain_values(service):
    rows = service.query_database(DB_TASKS, {"property": "Status", "status": {"equals": "Open"}})
    assert len(rows) == 1
    assert rows[0]["properties"] == {
        "Name": "Reconcile bank account", "Status": "Open", "Hours": 3, "Due": "2026-12-05",
        "Done": False, "Tags": ["close"], "Total": 42}


def test_limit_is_clamped(service, notion):
    assert len(service.query_database(DB_TASKS, limit=0)) == 1
    assert len(service.query_database(DB_TASKS, limit=10_000)) == 3


def test_get_page_renders_content_and_skips_empty_blocks(service):
    page = service.get_page("p1")
    assert page["content"] == "## Steps\n[x] Download statement"

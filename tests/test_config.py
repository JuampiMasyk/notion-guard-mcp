from notion_guard.cli import check
from notion_guard.config import Settings, load_env_file


def test_env_file_is_loaded_without_overriding_real_variables(tmp_path):
    file = tmp_path / ".env"
    file.write_text("# comment\nNOTION_TOKEN=from_file\nNOTION_GUARD_WRITABLE = 'abc-123'\n\nbroken line\n")
    env = {"NOTION_TOKEN": "from_environment"}

    added = load_env_file(file, env)

    assert added == 1
    assert env["NOTION_TOKEN"] == "from_environment"
    assert Settings.from_env(env).writable == frozenset({"abc123"})


def test_missing_env_file_is_not_an_error(tmp_path):
    assert load_env_file(tmp_path / "nope.env", {}) == 0


def test_check_describes_writable_database_without_printing_the_token(service):
    settings = Settings(token="secret_test_token", writable=service.settings.writable)

    text = "\n".join(check(service, settings))

    assert "writable=True" in text
    assert "first rows: 3" in text
    assert "secret_test_token" not in text


def test_check_reports_missing_token(service):
    assert check(service, Settings()) == ["NOTION_TOKEN is not set"]

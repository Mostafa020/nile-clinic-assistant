from datetime import date

from app.core.config import Settings
from app.services.agent import is_yes
from app.services.search import rrf
from app.services.tools import parse_time, resolve_day


def test_rrf_rewards_chunks_both_lists_like():
    assert rrf([[1, 2, 3], [3, 4, 1]])[:2] == [1, 3]


def test_is_yes_only_at_the_start():
    assert is_yes("yes")
    assert is_yes("نعم")
    assert not is_yes("no need to ask, just book it")
    assert not is_yes("I said yes earlier")


def test_resolve_day_weekday_and_date():
    sunday = date(2026, 12, 20)
    days = resolve_day("sunday", today=sunday)
    assert days[0] == sunday and all(d.weekday() == 6 for d in days)
    assert resolve_day("2026-12-24") == date(2026, 12, 24)
    assert "error" in resolve_day("someday")


def test_parse_time():
    assert parse_time("18:00").hour == 18
    assert "error" in parse_time("8 pm")


def test_settings_fail_early_on_bad_overlap(tmp_path):
    import pytest
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="x", LLM_BASE_URL="x", LLM_API_KEY="x", LLM_MODEL="x", CHUNK_SIZE=200,
                 CHUNK_OVERLAP=100, _env_file=None)

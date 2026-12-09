"""Tests for the resolve_date tool. No AI involved, so these use no API quota.

Run from the email-agent folder:
    python -m pytest -v
"""
from app.tools.dates import resolve_date

SENT = "2026-11-30T10:30"  # a Monday


def test_full_date_with_year():
    assert resolve_date("by 10 December 2026, 5:00 PM", SENT) == "2026-12-10"


def test_month_first_format():
    assert resolve_date("December 9, 2026", SENT) == "2026-12-09"


def test_iso_date():
    assert resolve_date("2026-12-15", SENT) == "2026-12-15"


def test_date_without_year_uses_sent_year():
    assert resolve_date("by 11 December", SENT) == "2026-12-11"


def test_date_without_year_rolls_to_next_year_if_past():
    assert resolve_date("by 5 January", SENT) == "2027-01-05"


def test_tomorrow_uses_sent_date_not_today():
    assert resolve_date("tomorrow afternoon", SENT) == "2026-12-01"


def test_this_friday():
    assert resolve_date("this Friday", SENT) == "2026-12-04"


def test_plain_weekday():
    assert resolve_date("by Friday", SENT) == "2026-12-04"


def test_next_friday_is_following_week():
    assert resolve_date("next Friday", SENT) == "2026-12-11"


def test_in_n_days():
    assert resolve_date("in 3 days", SENT) == "2026-12-03"


def test_vague_words_return_none():
    for vague in ["next week", "soon", "when you get a chance", "before the guest lecture next week"]:
        assert resolve_date(vague, SENT) is None, vague


def test_empty_input_returns_none():
    assert resolve_date(None, SENT) is None
    assert resolve_date("", SENT) is None


def test_relative_date_without_sent_date_returns_none():
    assert resolve_date("tomorrow", None) is None


def test_impossible_date_returns_none():
    assert resolve_date("31 February 2027", SENT) is None

"""Tests for latest_message: older quoted messages must be cut off."""
from app.tools.thread import latest_message


def test_cuts_original_message_block():
    body = "Please send the final slides by 11 December.\n\nSophie\n\n-----Original Message-----\nFrom: Daniel\nOld text by 8 December"
    result = latest_message(body)
    assert "11 December" in result
    assert "8 December" not in result


def test_cuts_on_wrote_line():
    body = "Sounds good.\n\nOn Tue, 8 Dec 2026, Daniel Kim wrote:\n> old message"
    assert latest_message(body) == "Sounds good."


def test_keeps_email_without_thread():
    body = "Hi,\nPlease reply by Friday.\nThanks"
    assert latest_message(body) == body

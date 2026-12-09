"""Keep only the newest message of an email thread.

Older quoted messages often contain old deadlines that are already done.
Cutting them off in plain Python is more reliable than asking the LLM to ignore them.
"""
import re

# Lines that usually start a quoted older message
QUOTE_MARKERS = [
    r"^-{2,}\s*original message\s*-{2,}",   # -----Original Message-----
    r"^on .+ wrote:\s*$",                    # On Tue, 8 Dec, Daniel wrote:
    r"^from:\s.+",                           # a new From: header inside the body
    r"^>",                                   # > quoted line
]


def latest_message(body: str) -> str:
    """Return the body text above the first quoted older message."""
    lines = body.splitlines()
    for i, line in enumerate(lines):
        if any(re.match(p, line.strip(), re.IGNORECASE) for p in QUOTE_MARKERS):
            return "\n".join(lines[:i]).strip()
    return body.strip()

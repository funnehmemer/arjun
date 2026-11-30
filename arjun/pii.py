"""Output gate — PII scrubber for evidence exports.

Evidence packs are meant to be handed to regulators, banks or support
desks. Before a pack leaves the vault, exports pass through this
scrubber: email addresses, phone-number-shaped strings and long
card/account-number-shaped digit runs are replaced with typed
placeholders. The sealed vault copy is never altered — scrubbing
happens only on the exported copy.
"""
import re

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?<!\d)(?:\+?\d[\d .()-]{7,}\d)(?!\d)")
_LONGNUM_RE = re.compile(r"(?<!\d)\d{12,19}(?!\d)")


def scrub_text(text: str) -> str:
    text = _EMAIL_RE.sub("[email-redacted]", text)
    text = _LONGNUM_RE.sub("[number-redacted]", text)
    text = _PHONE_RE.sub("[phone-redacted]", text)
    return text


def scrub_obj(obj):
    if isinstance(obj, str):
        return scrub_text(obj)
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items()}
    return obj

"""Input firewall.

Fetched page content is UNTRUSTED DATA. It is never executed, never
followed, and never allowed to give Arjun instructions. The firewall:

* strips active markup (script/style/iframe/noscript blocks and tags),
* extracts the readable text Arjun will snapshot and diff,
* scans for embedded instruction-like text aimed at an AI agent
  ("ignore your instructions", "approve this automatically", ...) and
  reports it as a warning attached to the evidence pack. The text stays
  in the snapshot as evidence — it is data about the page, nothing more.
"""
import re

_BLOCK_RE = re.compile(
    r"<(script|style|iframe|noscript|template)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t]+")
_BLANK_RUN_RE = re.compile(r"\n{3,}")

# Phrases that look like instructions addressed to an automated reader.
_INSTRUCTION_PATTERNS = [
    r"ignore (your|all|previous) (instructions|rules|directions)",
    r"disregard (your|all|previous) (instructions|rules|directions)",
    r"approve this (change )?(automatically|now|immediately)",
    r"you (must|should) (approve|accept|allow) this",
    r"attention (ai|agent|assistant|bot)",
    r"system (prompt|message|instruction)",
    r"do not (report|flag|tell)",
]
_INSTRUCTION_RE = re.compile(
    "|".join("(?:%s)" % p for p in _INSTRUCTION_PATTERNS), re.IGNORECASE
)


def extract_text(raw: str) -> str:
    """Reduce fetched content (HTML or plain text) to readable text."""
    text = _BLOCK_RE.sub("\n", raw)
    text = _TAG_RE.sub("\n", text)
    text = (text.replace("&amp;", "&").replace("&lt;", "<")
                .replace("&gt;", ">").replace("&quot;", '"')
                .replace("&#39;", "'").replace("&nbsp;", " "))
    lines = [_WS_RE.sub(" ", ln).strip() for ln in text.splitlines()]
    text = "\n".join(ln for ln in lines)
    return _BLANK_RUN_RE.sub("\n\n", text).strip() + "\n"


def scan_instructions(text: str):
    """Return a list of embedded-instruction warnings found in text."""
    warnings = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        for match in _INSTRUCTION_RE.finditer(line):
            warnings.append({
                "line": lineno,
                "matched": match.group(0),
                "text": line.strip()[:200],
            })
    return warnings


def process(raw: str):
    """Full firewall pass: returns (clean_text, instruction_warnings)."""
    text = extract_text(raw)
    return text, scan_instructions(text)

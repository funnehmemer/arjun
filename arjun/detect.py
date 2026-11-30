"""Change detection: fingerprint comparison + unified diff."""
import difflib


def diff_texts(before: str, after: str, name: str):
    """Return (unified_diff_lines, added_lines, removed_lines)."""
    before_lines = before.splitlines()
    after_lines = after.splitlines()
    diff = list(difflib.unified_diff(
        before_lines, after_lines,
        fromfile="%s (before)" % name, tofile="%s (after)" % name,
        lineterm=""))
    added = [ln[1:] for ln in diff
             if ln.startswith("+") and not ln.startswith("+++")]
    removed = [ln[1:] for ln in diff
               if ln.startswith("-") and not ln.startswith("---")]
    return diff, added, removed

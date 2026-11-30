"""Deterministic rules check.

The user's rules are plain data (``rules.json``): each rule is a literal
substring or, when prefixed with ``re:``, a regular expression, plus a
severity (``block`` or ``warn``) and a human message. Rules are checked
against the lines a change ADDS — the question is never "does this page
contain X" but "did this change introduce X".

No model is involved in the default mode: the same input always yields
the same verdicts, which is what makes the verdict presentable as
evidence.
"""
import re


def _matches(rule: dict, line: str) -> bool:
    pattern = rule.get("match", "")
    if pattern.startswith("re:"):
        return re.search(pattern[3:], line, re.IGNORECASE) is not None
    return pattern.lower() in line.lower()


def check_rules(rules: list, added_lines):
    """Evaluate rules against added lines. Returns a list of verdicts."""
    verdicts = []
    for rule in rules:
        hits = [ln for ln in added_lines if _matches(rule, ln)]
        if hits:
            verdicts.append({
                "rule_id": rule.get("id", "?"),
                "severity": rule.get("severity", "warn"),
                "message": rule.get("message", ""),
                "matched_lines": hits,
            })
    return verdicts


def summarize(verdicts):
    """Overall verdict: BLOCK if any block rule fired, else WARN/CLEAN."""
    if any(v["severity"] == "block" for v in verdicts):
        return "BLOCK"
    if verdicts:
        return "WARN"
    return "CLEAN"

#!/usr/bin/env python3
"""Removed-lines rules test — committed evidence for REVIEW_PACKET.md.

A T&C sentinel that only scans *added* lines reads a change that
silently DELETES a protection clause as CLEAN. This test proves the
removal path: the baseline page contains the promise "We will never
sell your personal data."; the update deletes that sentence and adds
nothing objectionable. With a rule guarding the promise wording, the
check must produce a BLOCK verdict driven by a verdict labelled
``direction: "removed"`` — not CLEAN.

Run:  python3 tests/test_removed_lines.py
Exit: 0 = pass, 1 = fail.
"""
import json
import os
import re
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

V1 = """<!DOCTYPE html>
<html>
<head><title>AcmeCloud — Terms (v1)</title></head>
<body>
<h1>AcmeCloud Terms of Service</h1>
<p>We will never sell your personal data.</p>
<p>We keep your files encrypted at rest.</p>
<p>These terms apply to all accounts.</p>
</body>
</html>
"""

V2 = """<!DOCTYPE html>
<html>
<head><title>AcmeCloud — Terms (v2)</title></head>
<body>
<h1>AcmeCloud Terms of Service</h1>
<p>We keep your files encrypted at rest.</p>
<p>These terms apply to all accounts.</p>
<p>Last updated this month.</p>
</body>
</html>
"""

RULES = {
    "version": 1,
    "rules": [
        {
            "id": "keep-no-sale-promise",
            "severity": "block",
            "match": "never sell your personal data",
            "message": "the promise to never sell personal data "
                       "was deleted",
        },
    ],
}


def run_cli(home, *argv):
    proc = subprocess.run(
        [sys.executable, "-m", "arjun", "--home", home, *argv],
        cwd=REPO, capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout + proc.stderr


def expect(cond, label, detail=""):
    print("%s %s %s" % ("PASS" if cond else "FAIL", label, detail))
    if not cond:
        raise AssertionError(label + " " + detail)


def main():
    tmp = tempfile.mkdtemp(prefix="arjun-removaltest-")
    home = os.path.join(tmp, "home")
    page = os.path.join(tmp, "page.html")
    with open(page, "w", encoding="utf-8") as fh:
        fh.write(V1)

    rc, _ = run_cli(home, "init")
    expect(rc == 0, "init")
    with open(os.path.join(home, "rules.json"), "w",
              encoding="utf-8") as fh:
        json.dump(RULES, fh, indent=2)
    rc, _ = run_cli(home, "add", "--name", "acmecloud",
                    "--source", page)
    expect(rc == 0, "add target")
    rc, _ = run_cli(home, "snapshot")
    expect(rc == 0, "snapshot v1 baseline")

    rc, out = run_cli(home, "check")
    expect(rc == 0, "unchanged page reads no-change (rules not run)",
           "rc=%d" % rc)

    with open(page, "w", encoding="utf-8") as fh:
        fh.write(V2)
    rc, out = run_cli(home, "check")
    print("     check output: %s"
          % [ln for ln in out.splitlines() if "CHANGE" in ln][0])
    expect(rc == 2, "check exits 2 (change detected)", "rc=%d" % rc)
    expect("removed:" in out,
           "removal verdict labelled in CLI output")
    match = re.search(r"evidence pack ([0-9a-f]+) awaiting approval",
                      out)
    expect(match is not None, "evidence pack created")
    pack_id = match.group(1)

    with open(os.path.join(home, "pending", pack_id + ".json"),
              encoding="utf-8") as fh:
        pack = json.load(fh)
    print("     overall verdict: %s (must not be CLEAN)"
          % pack["overall_verdict"])
    expect(pack["overall_verdict"] == "BLOCK",
           "deleting a protection clause verdicts BLOCK, not CLEAN")
    removals = [v for v in pack["verdicts"]
                if v.get("direction") == "removed"]
    expect(any(v["severity"] == "block" for v in removals),
           "a block verdict with direction=removed is in the pack",
           json.dumps(removals))

    print("TEST RESULT: PASS (removed protection clause fires BLOCK)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

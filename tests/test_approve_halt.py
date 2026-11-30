#!/usr/bin/env python3
"""Approve-under-halt test — committed evidence for REVIEW_PACKET.md.

The kill switch must gate approvals, not just checks and fetches:
with HALT engaged, ``arjun approve`` must refuse with exit code 3 and
seal nothing; after ``resume``, the same approve succeeds.

Second scenario (TOCTOU): the halt lands *while the operator sits at
the interactive confirmation prompt* — after the entry check has
already passed. ``approve`` re-checks the switch immediately before
sealing, so answering "accept" at that point must still refuse with
exit 3 and seal nothing.

Run:  python3 tests/test_approve_halt.py
Exit: 0 = pass, 1 = fail.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1 = os.path.join(REPO, "demo", "pages", "terms-v1.html")
V2 = os.path.join(REPO, "demo", "pages", "terms-v2.html")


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
    tmp = tempfile.mkdtemp(prefix="arjun-approvehalt-")
    home = os.path.join(tmp, "home")
    page = os.path.join(tmp, "page.html")
    shutil.copyfile(V1, page)

    rc, _ = run_cli(home, "init")
    expect(rc == 0, "init")
    rc, _ = run_cli(home, "add", "--name", "examplecloud",
                    "--source", page)
    expect(rc == 0, "add target")
    rc, _ = run_cli(home, "snapshot")
    expect(rc == 0, "snapshot v1 baseline")
    shutil.copyfile(V2, page)
    rc, out = run_cli(home, "check")
    expect(rc == 2, "check exits 2 (change detected)", "rc=%d" % rc)
    pack_id = re.search(
        r"evidence pack ([0-9a-f]+) awaiting approval", out).group(1)
    print("     pending pack: %s" % pack_id)

    rc, _ = run_cli(home, "halt")
    expect(rc == 0, "halt engaged")
    rc, out = run_cli(home, "approve", "--pack", pack_id,
                      "--decision", "accept")
    print("     approve under halt: %s" % out.strip())
    print("     approve exit code: %d (expected 3)" % rc)
    expect(rc == 3, "approve refuses under halt with exit 3")
    expect("HALTED" in out, "approve prints HALTED under halt")
    expect(os.path.exists(os.path.join(home, "pending",
                                       pack_id + ".json")),
           "pack still pending — nothing was sealed")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "0 sealed pack" in out,
           "chain still empty after refused approval")

    rc, _ = run_cli(home, "resume")
    expect(rc == 0, "resume")
    rc, out = run_cli(home, "approve", "--pack", pack_id,
                      "--decision", "accept")
    expect(rc == 0, "approve succeeds after resume")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "1 sealed pack" in out,
           "chain verifies with the sealed pack")

    # TOCTOU: halt lands while the interactive prompt is open.
    with open(page, "a", encoding="utf-8") as fh:
        fh.write("\nYet another quiet edit by the service.\n")
    rc, out = run_cli(home, "check")
    expect(rc == 2, "second check exits 2 (change detected)",
           "rc=%d" % rc)
    pack2_id = re.search(
        r"evidence pack ([0-9a-f]+) awaiting approval", out).group(1)
    print("     second pending pack: %s" % pack2_id)

    proc = subprocess.Popen(
        [sys.executable, "-m", "arjun", "--home", home, "approve",
         "--pack", pack2_id],
        cwd=REPO, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    captured = []

    def drain():
        while True:
            ch = proc.stdout.read(1)
            if not ch:
                break
            captured.append(ch)

    reader = threading.Thread(target=drain, daemon=True)
    reader.start()
    deadline = time.monotonic() + 15
    while "approve this change?" not in "".join(captured):
        if time.monotonic() > deadline:
            proc.kill()
            raise AssertionError("approve prompt never appeared")
        time.sleep(0.05)
    print("     prompt is open; engaging halt before answering")
    rc, _ = run_cli(home, "halt")
    expect(rc == 0, "halt engaged while prompt open")
    proc.stdin.write("accept\n")
    proc.stdin.flush()
    proc.stdin.close()
    rc = proc.wait(timeout=15)
    reader.join(timeout=5)
    out = "".join(captured)
    print("     approve answered under halt: %s" % out.strip())
    print("     approve exit code: %d (expected 3)" % rc)
    expect(rc == 3, "approve refuses when halt lands mid-prompt")
    expect("HALTED" in out, "approve prints HALTED on mid-prompt halt")
    expect(os.path.exists(os.path.join(home, "pending",
                                       pack2_id + ".json")),
           "second pack still pending — seal was blocked")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "1 sealed pack" in out,
           "chain still holds only the first pack")

    rc, _ = run_cli(home, "resume")
    expect(rc == 0, "resume after TOCTOU scenario")
    rc, _ = run_cli(home, "approve", "--pack", pack2_id,
                    "--decision", "accept")
    expect(rc == 0, "second approve succeeds after resume")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "2 sealed pack" in out,
           "chain verifies with both packs")

    print("TEST RESULT: PASS (approve is gated by the kill switch)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

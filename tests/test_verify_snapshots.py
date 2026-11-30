#!/usr/bin/env python3
"""Verify-re-hashes-snapshots test — evidence for REVIEW_PACKET.md.

``arjun verify`` used to check the hash chain and the sealed pack
files only; the snapshot files a pack *references* were never
re-read, so editing the stored before/after texts left verification
green. This test drives the real CLI in a throwaway home (snapshot
v1, swap in v2, check, approve) and then attacks the snapshot store:

A) appending to the stored *after* snapshot must break verify:
   BROKEN, exit 1, "snapshot hash mismatch" naming seq 1;
B) deleting the stored *before* snapshot must break verify:
   BROKEN, exit 1, "snapshot missing" naming the file;
C) with the files restored byte-for-byte, verify is OK again.

Run:  python3 tests/test_verify_snapshots.py
Exit: 0 = pass, 1 = fail.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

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
    tmp = tempfile.mkdtemp(prefix="arjun-verifysnap-")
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
    rc, _ = run_cli(home, "approve", "--pack", pack_id,
                    "--decision", "accept", "--by", "snap-test")
    expect(rc == 0, "approve seals the pack")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK on the untouched vault")

    with open(os.path.join(home, "vault", pack_id + ".json"),
              encoding="utf-8") as fh:
        pack = json.load(fh)
    store = os.path.join(home, "snapshots", pack["target"])
    after_path = os.path.join(store,
                              pack["after_fingerprint"] + ".txt")
    before_path = os.path.join(store,
                               pack["before_fingerprint"] + ".txt")
    expect(os.path.exists(after_path) and os.path.exists(before_path),
           "both referenced snapshot files exist in the store")

    # A) tamper the stored after snapshot
    with open(after_path, "rb") as fh:
        after_bytes = fh.read()
    with open(after_path, "a", encoding="utf-8") as fh:
        fh.write("\nEdited in the store after the fact.\n")
    rc, out = run_cli(home, "verify")
    print("     verify with tampered snapshot: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 on a tampered snapshot")
    expect("BROKEN" in out and "seq 1" in out
           and "after snapshot hash mismatch" in out,
           "BROKEN report names the entry and the snapshot mismatch")
    expect("Traceback" not in out, "no traceback on tampered snapshot")

    with open(after_path, "wb") as fh:
        fh.write(after_bytes)
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK again after restoring the snapshot")

    # B) delete the stored before snapshot
    with open(before_path, "rb") as fh:
        before_bytes = fh.read()
    os.remove(before_path)
    rc, out = run_cli(home, "verify")
    print("     verify with missing snapshot: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 on a missing snapshot")
    expect("BROKEN" in out and "before snapshot missing" in out
           and pack["before_fingerprint"][:12] in out,
           "BROKEN report names the missing snapshot file")
    expect("Traceback" not in out, "no traceback on missing snapshot")

    with open(before_path, "wb") as fh:
        fh.write(before_bytes)
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK again after restoring the missing file")

    print("TEST RESULT: PASS (verify re-hashes pack snapshots)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

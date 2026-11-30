#!/usr/bin/env python3
"""Vault tamper test — committed evidence for REVIEW_PACKET.md.

Drives the real CLI in a throwaway home: snapshot the bundled demo v1
page, swap in the quietly-rewritten v2, ``check`` (expect exit 2 and a
pending evidence pack), ``approve`` (accept), ``verify`` (expect the
chain to verify, exit 0). Then the sealed pack in the vault is edited
by hand — its ``overall_verdict`` rewritten from BLOCK to CLEAN — and
``verify`` is run again: it must report BROKEN with exit code 1.

Run:  python3 tests/test_tamper.py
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
    tmp = tempfile.mkdtemp(prefix="arjun-tampertest-")
    home = os.path.join(tmp, "home")
    page = os.path.join(tmp, "page.html")
    shutil.copyfile(V1, page)

    rc, _ = run_cli(home, "init")
    expect(rc == 0, "init")
    rc, _ = run_cli(home, "add", "--name", "examplecloud",
                    "--source", page)
    expect(rc == 0, "add target")
    rc, out = run_cli(home, "snapshot")
    expect(rc == 0, "snapshot v1 baseline", out.strip().splitlines()[0])

    shutil.copyfile(V2, page)
    rc, out = run_cli(home, "check")
    expect(rc == 2, "check exits 2 (change detected)", "rc=%d" % rc)
    match = re.search(r"evidence pack ([0-9a-f]+) awaiting approval",
                      out)
    expect(match is not None, "evidence pack created")
    pack_id = match.group(1)
    print("     pack id: %s" % pack_id)

    rc, out = run_cli(home, "approve", "--pack", pack_id,
                      "--decision", "accept", "--by", "tamper-test")
    expect(rc == 0, "approve seals the pack")

    rc, out = run_cli(home, "verify")
    print("     verify before tamper: %s" % out.strip())
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK before tampering", "rc=%d" % rc)

    vault_pack = os.path.join(home, "vault", pack_id + ".json")
    with open(vault_pack, encoding="utf-8") as fh:
        pack = json.load(fh)
    print("     tampering: overall_verdict %s -> CLEAN"
          % pack["overall_verdict"])
    pack["overall_verdict"] = "CLEAN"
    with open(vault_pack, "w", encoding="utf-8") as fh:
        json.dump(pack, fh, indent=2, sort_keys=True)

    rc, out = run_cli(home, "verify")
    print("     verify after tamper: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 after tampering", "rc=%d" % rc)
    expect("BROKEN" in out and "pack hash mismatch" in out,
           "verify reports BROKEN pack hash mismatch")

    print("TEST RESULT: PASS (tampered pack breaks verification)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Verify-robustness test — committed evidence for REVIEW_PACKET.md.

``arjun verify`` is the tool a user runs *because* they suspect
tampering, so it must never answer corruption with a traceback:

A) a malformed line appended to ``chain.jsonl`` must produce a BROKEN
   report naming the line number, exit code 1, no traceback;
B) editing a sealed pack's ``pack_id`` field (which is excluded from
   the pack hash, so hashing alone cannot see it) must be caught by
   the chain-entry/pack identity assertion: BROKEN, exit 1;
C) corrupting the sealed pack FILE itself (invalid JSON on disk) must
   produce a BROKEN report, exit 1, no traceback — the pack parse is
   on the verify path too;
D) the seal path must refuse cleanly on a corrupt chain: with a
   second pack pending and ``chain.jsonl`` corrupted, ``approve``
   prints ``ERROR:``, exits 1, no traceback, and seals nothing.

Run:  python3 tests/test_verify_robustness.py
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
    tmp = tempfile.mkdtemp(prefix="arjun-verifyrobust-")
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
                    "--decision", "accept", "--by", "robust-test")
    expect(rc == 0, "approve seals the pack")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK on the intact chain")

    chain_path = os.path.join(home, "vault", "chain.jsonl")
    with open(chain_path, "rb") as fh:
        chain_bytes = fh.read()

    # A) corrupt chain line
    with open(chain_path, "a", encoding="utf-8") as fh:
        fh.write("{this is not json\n")
    rc, out = run_cli(home, "verify")
    print("     verify with corrupt line: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 on a corrupt chain line")
    expect("BROKEN" in out and "chain line 2" in out,
           "BROKEN report names the corrupt line")
    expect("Traceback" not in out, "no traceback on corrupt chain")

    with open(chain_path, "wb") as fh:
        fh.write(chain_bytes)
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK again after restoring the chain")

    # B) pack_id tampering (invisible to the pack hash by design)
    vault_pack = os.path.join(home, "vault", pack_id + ".json")
    with open(vault_pack, "rb") as fh:
        pack_bytes = fh.read()
    with open(vault_pack, encoding="utf-8") as fh:
        pack = json.load(fh)
    pack["pack_id"] = "0000000000000000"
    with open(vault_pack, "w", encoding="utf-8") as fh:
        json.dump(pack, fh, indent=2, sort_keys=True)
    rc, out = run_cli(home, "verify")
    print("     verify with forged pack_id: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 on a forged pack_id")
    expect("pack_id mismatch" in out,
           "identity assertion catches the forged pack_id")
    expect("Traceback" not in out, "no traceback on forged pack_id")

    with open(vault_pack, "wb") as fh:
        fh.write(pack_bytes)
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK again after restoring the pack")

    # C) the sealed pack file itself is corrupt JSON
    with open(vault_pack, "w", encoding="utf-8") as fh:
        fh.write("{this pack is not json")
    rc, out = run_cli(home, "verify")
    print("     verify with corrupt pack file: %s" % out.strip())
    print("     verify exit code: %d (expected 1)" % rc)
    expect(rc == 1, "verify exits 1 on a corrupt pack file")
    expect("BROKEN" in out and "not valid JSON" in out,
           "BROKEN report names the corrupt pack file")
    expect("Traceback" not in out, "no traceback on corrupt pack file")

    with open(vault_pack, "wb") as fh:
        fh.write(pack_bytes)
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "hash chain OK" in out,
           "verify OK again after restoring the pack file")

    # D) seal path refuses cleanly on a corrupt chain
    with open(page, "a", encoding="utf-8") as fh:
        fh.write("\nAn extra paragraph the service added later.\n")
    rc, out = run_cli(home, "check")
    expect(rc == 2, "second check exits 2 (change detected)",
           "rc=%d" % rc)
    pack2_id = re.search(
        r"evidence pack ([0-9a-f]+) awaiting approval", out).group(1)
    with open(chain_path, "a", encoding="utf-8") as fh:
        fh.write("{corrupt chain again\n")
    rc, out = run_cli(home, "approve", "--pack", pack2_id,
                      "--decision", "accept", "--by", "robust-test")
    print("     approve with corrupt chain: %s" % out.strip())
    print("     approve exit code: %d (expected 1)" % rc)
    expect(rc == 1, "approve exits 1 on a corrupt chain")
    expect("ERROR:" in out and "refusing to seal" in out,
           "approve prints a clean ERROR on a corrupt chain")
    expect("Traceback" not in out, "no traceback on corrupt-chain seal")
    expect(os.path.exists(os.path.join(home, "pending",
                                       pack2_id + ".json")),
           "second pack still pending — nothing was sealed")

    with open(chain_path, "wb") as fh:
        fh.write(chain_bytes)
    rc, _ = run_cli(home, "approve", "--pack", pack2_id,
                    "--decision", "accept", "--by", "robust-test")
    expect(rc == 0, "approve succeeds after restoring the chain")
    rc, out = run_cli(home, "verify")
    expect(rc == 0 and "2 sealed pack" in out,
           "verify OK with both packs sealed")

    print("TEST RESULT: PASS (verify reports corruption, never crashes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

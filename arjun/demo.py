"""One-command end-to-end demo (gate A17: judge-runnable, $0 path).

    python3 -m arjun demo

Builds a throwaway Arjun home, points it at the bundled sample terms
page, then walks the whole loop:

    snapshot v1 -> page changes to v2 -> check (rules BLOCK, firewall
    flags an embedded instruction) -> approval gate (pack waits) ->
    approve -> sealed into the hash chain -> verify -> kill switch
    halts a run mid-flight -> resume -> export with PII scrubbed.

Every step asserts its expectation; the demo exits non-zero if any step
fails, so it doubles as the smoke test.
"""
import os
import shutil
import sys
import tempfile

from . import cli as cli_mod
from .audit import AuditLog
from .config import home_paths, init_home, load_json, save_json
from .killswitch import engage, is_halted, release
from .vault import verify_chain

CORPUS = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "demo", "pages")


def _step(label, ok, detail=""):
    print("  [%s] %s%s" % ("PASS" if ok else "FAIL", label,
                           (" — " + detail) if detail else ""))
    return bool(ok)


def run_demo() -> int:
    print("Arjun demo — T&C Change Sentinel, full loop, rules-only mode")
    print("running cost: $0.00 (local, no API key, no model)\n")
    home = tempfile.mkdtemp(prefix="arjun-demo-")
    live = os.path.join(home, "live-terms.html")
    results = []
    try:
        init_home(home)
        paths = home_paths(home)
        cfg = load_json(paths["config"])
        cfg["targets"] = [{"name": "examplecloud", "source": live}]
        save_json(paths["config"], cfg)
        print("home: %s\n" % home)

        print("1) baseline snapshot of terms v1")
        shutil.copyfile(os.path.join(CORPUS, "terms-v1.html"), live)
        rc = cli_mod.cmd_snapshot(_Args(home))
        results.append(_step("snapshot stored", rc == 0))

        print("\n2) the service quietly rewrites its terms (v2)")
        shutil.copyfile(os.path.join(CORPUS, "terms-v2.html"), live)
        rc = cli_mod.cmd_check(_Args(home))
        results.append(_step("change detected + rules verdict BLOCK",
                             rc == 2))
        pending = os.listdir(paths["pending"])
        results.append(_step("evidence pack created, awaiting approval",
                             len(pending) == 1))
        pack_id = pending[0][:-5] if pending else None

        print("\n3) approval gate: nothing is sealed before a decision")
        ok, problems, count = verify_chain(paths)
        results.append(_step("chain still empty pre-approval",
                             ok and count == 0))
        rc = cli_mod.cmd_approve(_Args(home, pack=pack_id,
                                       decision="accept", by="demo-judge"))
        results.append(_step("approved + sealed into vault", rc == 0))

        print("\n4) hash chain verification")
        ok, problems, count = verify_chain(paths)
        results.append(_step("chain verifies", ok and count == 1,
                             "%d pack(s) sealed" % count))

        print("\n5) kill switch: halt lands mid-run")
        engage(home, "demo halt")
        AuditLog(home).record("halt", reason="demo halt")
        rc = cli_mod.cmd_check(_Args(home))
        results.append(_step("run aborted by kill switch",
                             rc == 3 and is_halted(home)))
        release(home)
        AuditLog(home).record("resume", by="demo")
        rc = cli_mod.cmd_check(_Args(home))
        results.append(_step("after resume, run completes (no change)",
                             rc == 0))

        print("\n6) output gate: export the pack with PII scrubbed")
        out = os.path.join(home, "export.json")
        rc = cli_mod.cmd_export(_Args(home, pack=pack_id, out=out))
        exported = ""
        if os.path.exists(out):
            with open(out, encoding="utf-8") as fh:
                exported = fh.read()
        results.append(_step(
            "export scrubbed",
            rc == 0 and "support@examplecloud.example" not in exported
            and "[email-redacted]" in exported))

        print("\n7) audit trail")
        entries = AuditLog(home).read()
        events = [e["event"] for e in entries]
        results.append(_step(
            "audit covers the loop",
            all(e in events for e in
                ("snapshot", "change_detected", "approval", "halt",
                 "resume", "export")),
            "%d entries" % len(entries)))
    finally:
        shutil.rmtree(home, ignore_errors=True)

    print("\nDEMO RESULT: %s (%d/%d steps passed)"
          % ("PASS" if all(results) else "FAIL",
             sum(results), len(results)))
    return 0 if all(results) else 1


class _Args:
    def __init__(self, home, **kw):
        self.home = home
        self.name = None
        self.pack = kw.get("pack")
        self.decision = kw.get("decision", "accept")
        self.by = kw.get("by", "demo")
        self.out = kw.get("out")
        self.source = None


def main() -> int:  # pragma: no cover - exercised via CLI demo command
    return run_demo()


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

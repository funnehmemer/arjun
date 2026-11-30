"""Arjun command-line interface.

    python3 -m arjun [--home DIR] <command>

Commands:
    init       create a home directory (config + default rules)
    add        watch a target: --name NAME --source URL-or-path
    snapshot   fetch all targets and store accepted baselines
    check      fetch, detect changes, run rules, build evidence packs
               (exit 2 = change detected, 3 = halted by kill switch)
    watch      poll the targets on an interval, running the check flow
               each cycle (first cycle establishes any missing baseline;
               changes become pending packs, never auto-approved;
               exit 3 = halted, Ctrl-C stops cleanly)
    approve    decide a pending pack: --pack ID --decision accept|reject
               (omit --decision to be prompted — the approval gate)
    halt       engage the kill switch (stops pending + in-flight work)
    resume     release the kill switch
    verify     validate the evidence vault hash chain
    export     write a PII-scrubbed copy of a sealed pack
    audit      print the audit trail
    status     show targets, baselines, pending packs, chain, cost
    demo       run the bundled end-to-end demo / smoke test

Every run prints its running cost: $0.00 in the default rules-only
local mode.
"""
import argparse
import json
import os
import sys
import time

from .audit import AuditLog
from .config import home_paths, init_home, load_json, save_json
from .detect import diff_texts
from .fetch import FetchError, fetch
from .firewall import process as firewall_process
from .killswitch import Halted, check_halt, engage, is_halted, release
from .pii import scrub_obj
from .rules import check_rules, summarize
from .snapshot import (fingerprint, get_baseline, load_snapshot,
                       save_snapshot, set_baseline)
from .trappack import get_adapter
from .vault import (VaultError, create_pack, load_pack, seal_pack,
                    verify_chain)

COST_LINE = "running cost: $0.00 (local, rules-only mode)"


def _paths(args):
    return home_paths(args.home)


def _audit(args):
    return AuditLog(args.home)


def cmd_init(args) -> int:
    init_home(args.home)
    _audit(args).record("init", home=args.home)
    print("Arjun home ready at %s" % args.home)
    print(COST_LINE)
    return 0


def cmd_add(args) -> int:
    paths = _paths(args)
    init_home(args.home)
    cfg = load_json(paths["config"])
    cfg["targets"] = [t for t in cfg["targets"] if t["name"] != args.name]
    cfg["targets"].append({"name": args.name, "source": args.source})
    save_json(paths["config"], cfg)
    _audit(args).record("watch_add", name=args.name, source=args.source)
    print("watching %s -> %s" % (args.name, args.source))
    return 0


def _targets(args, cfg):
    if args.name:
        return [t for t in cfg["targets"] if t["name"] == args.name]
    return cfg["targets"]


def cmd_snapshot(args) -> int:
    paths = _paths(args)
    cfg = load_json(paths["config"])
    try:
        for target in _targets(args, cfg):
            check_halt(args.home, "snapshot")
            text, warnings = firewall_process(fetch(target["source"],
                                                    args.home))
            fp = save_snapshot(paths["snapshots"], target["name"], text)
            set_baseline(paths["snapshots"], target["name"], fp,
                         target["source"])
            _audit(args).record("snapshot", name=target["name"],
                                fingerprint=fp,
                                firewall_warnings=len(warnings))
            print("%s: baseline %s" % (target["name"], fp[:12]))
    except Halted as exc:
        _audit(args).record("run_halted", where="snapshot")
        print("HALTED: %s" % exc)
        return 3
    except FetchError as exc:
        _audit(args).record("fetch_error", where="snapshot",
                            error=str(exc))
        print("ERROR: %s" % exc)
        return 1
    print(COST_LINE)
    return 0


def _check_target(args, paths, cfg, rules, adapter, target,
                  watch_reported=None):
    """Run one target through fetch -> detect -> rules -> pending pack.

    Returns "changed", "nochange", "nobaseline" or "baseline". Raises
    Halted or FetchError; the caller decides what they mean (``check``
    aborts the run, ``watch`` stops on the kill switch but logs a
    fetch error and keeps watching the other targets).

    In watch mode (``watch_reported`` is a dict) three things differ:
    a target with no baseline yet gets one established exactly like
    ``snapshot`` does; unchanged targets stay quiet (no per-cycle
    verdict spam); and a change that already produced a pending pack
    in this watch session is not reported again — that pack waits for
    a human decision, so re-detecting it every cycle would only spam
    duplicate packs.
    """
    watching = watch_reported is not None
    check_halt(args.home, "watch" if watching else "check")
    name = target["name"]
    baseline = get_baseline(paths["snapshots"], name)
    if baseline is None and not watching:
        print("%s: no baseline yet — run snapshot first" % name)
        return "nobaseline"
    text, warnings = firewall_process(fetch(target["source"],
                                            args.home))
    fp = fingerprint(text)
    if baseline is None:
        save_snapshot(paths["snapshots"], name, text)
        set_baseline(paths["snapshots"], name, fp, target["source"])
        _audit(args).record("snapshot", name=name, fingerprint=fp,
                            firewall_warnings=len(warnings))
        print("%s: baseline %s" % (name, fp[:12]))
        return "baseline"
    if fp == baseline["fingerprint"]:
        if not watching:
            print("%s: no change" % name)
        return "nochange"
    if watching and watch_reported.get(name) == fp:
        return "nochange"  # already reported; pack awaits a decision
    before = load_snapshot(paths["snapshots"], name,
                           baseline["fingerprint"]) or ""
    diff, added, removed = diff_texts(before, text, name)
    save_snapshot(paths["snapshots"], name, text)
    verdicts = check_rules(rules, added, "added") \
        + check_rules(rules, removed, "removed")
    overall = summarize(verdicts)
    pack = {
        "target": name,
        "source": target["source"],
        "before_fingerprint": baseline["fingerprint"],
        "after_fingerprint": fp,
        "before_text": before,
        "after_text": text,
        "diff": diff,
        "verdicts": verdicts,
        "overall_verdict": overall,
        "firewall_warnings": warnings,
        "trappack_findings": adapter.inspect({"target": name}),
        "mode": cfg.get("mode", "rules-only"),
    }
    pid = create_pack(paths["pending"], pack)
    if watching:
        watch_reported[name] = fp
    _audit(args).record("change_detected", name=name, pack=pid,
                        verdict=overall,
                        firewall_warnings=len(warnings))
    print("%s: CHANGE DETECTED — verdict %s — evidence pack %s "
          "awaiting approval" % (name, overall, pid))
    for v in verdicts:
        print("  [%s] %s: %s" % (v["severity"].upper(),
                                 v["rule_id"], v["message"]))
    for w in warnings:
        print("  [firewall] embedded instruction ignored as data "
              "(line %s): %s" % (w["line"], w["matched"]))
    return "changed"


def cmd_check(args) -> int:
    paths = _paths(args)
    cfg = load_json(paths["config"])
    rules = load_json(paths["rules"]).get("rules", [])
    adapter = get_adapter(cfg)
    changed = False
    try:
        for target in _targets(args, cfg):
            if _check_target(args, paths, cfg, rules, adapter,
                             target) == "changed":
                changed = True
    except Halted as exc:
        _audit(args).record("run_halted", where="check")
        print("HALTED: %s" % exc)
        return 3
    except FetchError as exc:
        _audit(args).record("fetch_error", where="check",
                            error=str(exc))
        print("ERROR: %s" % exc)
        return 1
    print(COST_LINE)
    return 2 if changed else 0


def _sleep_poll(home: str, seconds: float) -> None:
    """Sleep in short slices so a HALT lands mid-interval, not after."""
    deadline = time.monotonic() + seconds
    while True:
        check_halt(home, "watch")
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        time.sleep(min(0.25, remaining))


def cmd_watch(args) -> int:
    paths = _paths(args)
    cfg = load_json(paths["config"])
    rules = load_json(paths["rules"]).get("rules", [])
    adapter = get_adapter(cfg)
    targets = _targets(args, cfg)
    reported = {}
    audit = _audit(args)
    audit.record("watch_start", interval=args.interval,
                 max_cycles=args.max_cycles, targets=len(targets))
    print("watching %d target(s) every %gs — the HALT file or Ctrl-C "
          "stops the watch" % (len(targets), args.interval))
    cycle = 0
    try:
        while True:
            cycle += 1
            changed = 0
            for target in targets:
                try:
                    outcome = _check_target(args, paths, cfg, rules,
                                            adapter, target, reported)
                except FetchError as exc:
                    audit.record("fetch_error", where="watch",
                                 name=target["name"], error=str(exc))
                    print("%s: ERROR: %s" % (target["name"], exc))
                    continue
                if outcome == "changed":
                    changed += 1
            audit.record("watch_cycle", cycle=cycle, changed=changed)
            if args.max_cycles and cycle >= args.max_cycles:
                audit.record("watch_stop", reason="max-cycles",
                             cycles=cycle)
                print("watch stopped — %d cycle(s) completed" % cycle)
                print(COST_LINE)
                return 0
            _sleep_poll(args.home, args.interval)
    except Halted as exc:
        audit.record("run_halted", where="watch")
        print("HALTED: %s" % exc)
        return 3
    except KeyboardInterrupt:
        audit.record("watch_stop", reason="sigint", cycles=cycle)
        print("\nwatch stopped by operator (SIGINT) — %d cycle(s) "
              "completed" % cycle)
        print(COST_LINE)
        return 0


def cmd_approve(args) -> int:
    paths = _paths(args)
    try:
        check_halt(args.home, "approve")
    except Halted as exc:
        _audit(args).record("run_halted", where="approve")
        print("HALTED: %s" % exc)
        return 3
    try:
        pack = load_pack(paths["pending"], args.pack)
    except VaultError as exc:
        print("ERROR: %s" % exc)
        return 1
    if pack is None:
        print("no pending pack %s" % args.pack)
        return 1
    decision = args.decision
    if decision is None:
        print("pack %s: %s — verdict %s"
              % (pack["pack_id"], pack["target"], pack["overall_verdict"]))
        answer = input("approve this change? [accept/reject]: ").strip()
        decision = answer if answer in ("accept", "reject") else "reject"
    # Re-check the kill switch immediately before sealing: a halt that
    # landed while the operator sat at the confirmation prompt must
    # still block the seal.
    try:
        check_halt(args.home, "approve")
    except Halted as exc:
        _audit(args).record("run_halted", where="approve")
        print("HALTED: %s" % exc)
        return 3
    try:
        entry = seal_pack(paths, pack, decision, args.by or "operator")
    except VaultError as exc:
        print("ERROR: %s" % exc)
        return 1
    _audit(args).record("approval", pack=pack["pack_id"],
                        decision=decision, by=args.by or "operator",
                        chain_seq=entry["seq"])
    if decision == "accept":
        set_baseline(paths["snapshots"], pack["target"],
                     pack["after_fingerprint"], pack["source"])
    print("pack %s %s — sealed as chain entry #%s (%s)"
          % (pack["pack_id"],
             "accepted" if decision == "accept" else "rejected",
             entry["seq"], entry["entry_hash"][:12]))
    return 0


def cmd_halt(args) -> int:
    engage(args.home, getattr(args, "reason", "") or "")
    _audit(args).record("halt", reason=getattr(args, "reason", "") or "")
    print("kill switch ENGAGED — pending and in-flight work will stop")
    return 0


def cmd_resume(args) -> int:
    if release(args.home):
        _audit(args).record("resume", by=args.by or "operator")
        print("kill switch released")
    else:
        print("kill switch was not engaged")
    return 0


def cmd_verify(args) -> int:
    paths = _paths(args)
    ok, problems, count = verify_chain(paths)
    _audit(args).record("verify", ok=ok, packs=count)
    if ok:
        print("hash chain OK — %d sealed pack(s), all hashes recompute"
              % count)
        return 0
    for problem in problems:
        print("BROKEN: %s" % problem)
    return 1


def cmd_export(args) -> int:
    paths = _paths(args)
    try:
        pack = (load_pack(paths["vault"], args.pack)
                or load_pack(paths["pending"], args.pack))
    except VaultError as exc:
        print("ERROR: %s" % exc)
        return 1
    if pack is None:
        print("no pack %s" % args.pack)
        return 1
    scrubbed = scrub_obj(pack)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(scrubbed, fh, indent=2, sort_keys=True)
    _audit(args).record("export", pack=args.pack, out=args.out)
    print("exported scrubbed pack %s -> %s" % (args.pack, args.out))
    return 0


def cmd_audit(args) -> int:
    for entry in _audit(args).read():
        print(json.dumps(entry, sort_keys=True))
    return 0


def cmd_status(args) -> int:
    paths = _paths(args)
    cfg = load_json(paths["config"])
    ok, _, count = verify_chain(paths)
    print("home: %s" % args.home)
    print("mode: %s | model hook: %s | trappack: %s"
          % (cfg.get("mode"), cfg.get("model_hook", {}).get("enabled"),
             cfg.get("trappack", {}).get("enabled")))
    print("kill switch: %s" % ("ENGAGED" if is_halted(args.home)
                               else "released"))
    for target in cfg["targets"]:
        base = get_baseline(paths["snapshots"], target["name"])
        print("  %s -> %s (baseline %s)"
              % (target["name"], target["source"],
                 base["fingerprint"][:12] if base else "none"))
    pending = sorted(os.listdir(paths["pending"])) \
        if os.path.isdir(paths["pending"]) else []
    print("pending packs: %s" % (", ".join(p[:-5] for p in pending)
                                 if pending else "none"))
    print("sealed packs: %d (chain %s)" % (count, "OK" if ok else "BROKEN"))
    print(COST_LINE)
    return 0


def cmd_demo(args) -> int:
    from .demo import run_demo
    return run_demo()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="arjun", description="Arjun — T&C Change Sentinel")
    parser.add_argument("--home", default=os.environ.get(
        "ARJUN_HOME", os.path.join(os.getcwd(), "arjun-home")),
        help="Arjun home directory (default: ./arjun-home)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init")
    p = sub.add_parser("add")
    p.add_argument("--name", required=True)
    p.add_argument("--source", required=True)
    p = sub.add_parser("snapshot")
    p.add_argument("--name")
    p = sub.add_parser("check")
    p.add_argument("--name")
    p = sub.add_parser("watch")
    p.add_argument("--name")
    p.add_argument("--interval", type=float, default=60.0,
                   help="seconds between cycles (default: 60)")
    p.add_argument("--max-cycles", type=int, default=0,
                   help="stop after N cycles (default: 0 = no limit)")
    p = sub.add_parser("approve")
    p.add_argument("--pack", required=True)
    p.add_argument("--decision", choices=["accept", "reject"])
    p.add_argument("--by", default="operator")
    p = sub.add_parser("halt")
    p.add_argument("--reason", default="")
    p = sub.add_parser("resume")
    p.add_argument("--by", default="operator")
    sub.add_parser("verify")
    p = sub.add_parser("export")
    p.add_argument("--pack", required=True)
    p.add_argument("--out", required=True)
    sub.add_parser("audit")
    sub.add_parser("status")
    sub.add_parser("demo")
    return parser


_COMMANDS = {
    "init": cmd_init, "add": cmd_add, "snapshot": cmd_snapshot,
    "check": cmd_check, "watch": cmd_watch, "approve": cmd_approve,
    "halt": cmd_halt,
    "resume": cmd_resume, "verify": cmd_verify, "export": cmd_export,
    "audit": cmd_audit, "status": cmd_status, "demo": cmd_demo,
}


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return _COMMANDS[args.command](args)

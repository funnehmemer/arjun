"""Evidence vault with a SHA-256 hash chain.

When a change is detected, Arjun builds an evidence pack: before/after
snapshots, the diff, the rule verdicts, the firewall warnings. The pack
sits in ``pending/`` until a human decides. On approval (accept *or*
reject — both are decisions worth evidencing) the pack is sealed into
the vault and appended to the hash chain:

    pack_hash  = sha256(canonical JSON of the pack, excluding pack_id)
    entry_hash = sha256(prev_hash || pack_hash || decision)

Each chain entry therefore commits to the pack's exact contents and to
every entry before it. ``arjun verify`` recomputes the whole chain and
every pack hash; any tampering with a sealed pack or the chain itself
breaks verification at the exact entry that changed. Verification then
goes one level deeper: for every pack that proved authentic, the
snapshot files the pack references (its before/after fingerprints in
the snapshot store) are re-hashed and compared against the recorded
fingerprints, so tampering with — or deleting — a stored snapshot
breaks verification too, naming the entry and the file.
"""
import hashlib
import json
import os
from datetime import datetime, timezone

from .snapshot import fingerprint as _snapshot_fingerprint
from .snapshot import load_snapshot as _load_snapshot

GENESIS = "0" * 64


class VaultError(Exception):
    """A pack or chain file is corrupt — a clean error, never a crash."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def pack_hash(pack: dict) -> str:
    return hashlib.sha256(canonical(pack)).hexdigest()


def create_pack(pending_dir: str, pack: dict) -> str:
    pack = dict(pack)
    pack.setdefault("created_at", _now())
    pack.setdefault("status", "pending")
    pid = pack_hash(pack)[:16]
    pack["pack_id"] = pid
    dest = os.path.join(pending_dir, pid + ".json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(pack, fh, indent=2, sort_keys=True)
    return pid


def load_pack(directory: str, pack_id: str):
    """Load a pack file. Returns None when the file does not exist.

    Raises VaultError when the file exists but is not a valid JSON
    object — callers on the verify/seal/export paths turn that into a
    BROKEN report or a clean ``ERROR:`` line, never a traceback.
    """
    path = os.path.join(directory, pack_id + ".json")
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            pack = json.load(fh)
    except (ValueError, UnicodeDecodeError) as exc:
        raise VaultError("pack file %s is not valid JSON (%s)"
                         % (path, exc))
    if not isinstance(pack, dict):
        raise VaultError("pack file %s is not a JSON object" % path)
    return pack


def seal_pack(paths: dict, pack: dict, decision: str, decided_by: str) -> dict:
    """Move a pending pack into the vault and append its chain entry."""
    entries, problems = _read_chain_lenient(paths["chain"])
    if problems:
        raise VaultError(
            "refusing to seal — chain file %s is corrupt: %s"
            % (paths["chain"], "; ".join(problems)))
    prev_hash = entries[-1]["entry_hash"] if entries else GENESIS
    sealed = dict(pack)
    sealed["status"] = "accepted" if decision == "accept" else "rejected"
    sealed["approval"] = {
        "decision": decision,
        "decided_by": decided_by,
        "decided_at": _now(),
    }
    body = {k: v for k, v in sealed.items() if k != "pack_id"}
    ph = pack_hash(body)
    entry_hash = hashlib.sha256(
        (prev_hash + ph + decision).encode("utf-8")).hexdigest()
    entry = {
        "seq": len(entries) + 1,
        "pack_id": sealed["pack_id"],
        "pack_hash": ph,
        "prev_hash": prev_hash,
        "entry_hash": entry_hash,
        "decision": decision,
        "sealed_at": _now(),
    }
    dest = os.path.join(paths["vault"], sealed["pack_id"] + ".json")
    with open(dest, "w", encoding="utf-8") as fh:
        json.dump(sealed, fh, indent=2, sort_keys=True)
    with open(paths["chain"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, sort_keys=True) + "\n")
    pending_path = os.path.join(paths["pending"], sealed["pack_id"] + ".json")
    if os.path.exists(pending_path):
        os.remove(pending_path)
    return entry


def _read_chain_lenient(chain_path: str):
    """Parse chain entries for verification; never raises.

    Returns (entries, problems). Malformed lines and entries with
    missing or mistyped fields become problems carrying their 1-based
    line number, so a corrupt chain file yields a BROKEN report from
    ``arjun verify`` instead of a traceback.
    """
    entries, problems = [], []
    if not os.path.exists(chain_path):
        return entries, problems
    required = ("seq", "pack_id", "pack_hash", "prev_hash",
                "entry_hash", "decision")
    text_fields = ("pack_id", "pack_hash", "prev_hash", "entry_hash",
                   "decision")
    with open(chain_path, encoding="utf-8") as fh:
        for lineno, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                problems.append("chain line %d: malformed JSON" % lineno)
                continue
            if not isinstance(entry, dict):
                problems.append("chain line %d: not a JSON object"
                                % lineno)
                continue
            missing = [k for k in required if k not in entry]
            if missing:
                problems.append(
                    "chain line %d: entry missing field(s) %s"
                    % (lineno, ", ".join(missing)))
                continue
            mistyped = [k for k in text_fields
                        if not isinstance(entry[k], str)]
            if mistyped:
                problems.append(
                    "chain line %d: field(s) %s not string(s)"
                    % (lineno, ", ".join(mistyped)))
                continue
            entries.append(entry)
    return entries, problems


def _verify_pack_snapshots(paths: dict, entry: dict, pack: dict):
    """Re-hash the snapshot files one sealed pack references.

    A pack references two files in the snapshot store — the before
    and after texts, under the fingerprints recorded in the pack.
    A missing file or a file whose content no longer hashes to the
    recorded fingerprint is a problem naming the chain entry, the
    target, the side and the file. Returns a list of problems.
    """
    problems = []
    target = pack.get("target")
    if not isinstance(target, str):
        return problems
    store = paths["snapshots"]
    for side in ("before", "after"):
        fp = pack.get(side + "_fingerprint")
        if not isinstance(fp, str):
            continue  # the pack references no snapshot on this side
        path = os.path.join(store, target, fp + ".txt")
        text = _load_snapshot(store, target, fp)
        if text is None:
            problems.append(
                "seq %s: %s snapshot missing (target %s, fingerprint "
                "%s, file %s)"
                % (entry["seq"], side, target, fp[:12], path))
            continue
        actual = _snapshot_fingerprint(text)
        if actual != fp:
            problems.append(
                "seq %s: %s snapshot hash mismatch (target %s, pack "
                "records fingerprint %s, file %s hashes to %s)"
                % (entry["seq"], side, target, fp[:12], path,
                   actual[:12]))
    return problems


def verify_chain(paths: dict):
    """Recompute every pack hash and chain link. Returns (ok, problems).

    Two phases, in order: first the chain itself — every pack hash,
    chain link and pack identity — then, for each pack that proved
    authentic, the snapshot files it references are re-hashed (see
    :func:`_verify_pack_snapshots`). A pack that fails phase one is
    not trusted as a reference for phase two.
    """
    entries, problems = _read_chain_lenient(paths["chain"])
    prev_hash = GENESIS
    authentic = []
    for entry in entries:
        try:
            pack = load_pack(paths["vault"], entry["pack_id"])
        except VaultError as exc:
            problems.append("seq %s: %s" % (entry["seq"], exc))
            continue
        if pack is None:
            problems.append("seq %s: pack %s missing from vault"
                            % (entry["seq"], entry["pack_id"]))
            continue
        pack_ok = True
        if pack.get("pack_id") != entry["pack_id"]:
            problems.append(
                "seq %s: pack_id mismatch (chain names %s, pack file "
                "contains %s)"
                % (entry["seq"], entry["pack_id"], pack.get("pack_id")))
            pack_ok = False
        body = {k: v for k, v in pack.items() if k != "pack_id"}
        ph = pack_hash(body)
        if ph != entry["pack_hash"]:
            problems.append("seq %s: pack hash mismatch (tampered pack?)"
                            % entry["seq"])
            pack_ok = False
        expected = hashlib.sha256(
            (prev_hash + entry["pack_hash"] + entry["decision"])
            .encode("utf-8")).hexdigest()
        if expected != entry["entry_hash"]:
            problems.append("seq %s: chain link mismatch" % entry["seq"])
        if entry["prev_hash"] != prev_hash:
            problems.append("seq %s: prev_hash does not match chain"
                            % entry["seq"])
        prev_hash = entry["entry_hash"]
        if pack_ok:
            authentic.append((entry, pack))
    for entry, pack in authentic:
        problems.extend(_verify_pack_snapshots(paths, entry, pack))
    return (not problems), problems, len(entries)

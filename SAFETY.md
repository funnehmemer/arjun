# Safety — Arjun

Every claim in this document is enforced in code and names the
mechanism and the committed test that proves it. Arjun's default mode
has **no model on the verdict path at all** — the verdicts come from a
deterministic rules engine — so none of this rests on "we told the
model to be careful."

The four safety-bonus mechanisms:

| Bonus item | Mechanism (in code) | Proven by |
|---|---|---|
| Guardrails | Input firewall treats fetched pages as untrusted data; SSRF/size/deadline fetch guards; nothing is sealed without a human approval decision; PII output gate on exports | `tests/test_fetch_guards.py`, `tests/test_approve_halt.py`, demo steps 2/3/6 |
| Live monitoring | `watch` polls every target on an interval, logs each cycle and fetch error to the audit trail, and surfaces changes as pending packs — never auto-approves | `tests/test_watch.py` |
| Kill switch | A `HALT` file in the Arjun home, polled between targets, mid-interval, and *inside* fetches on a one-second read cycle — an in-flight fetch is aborted mid-run, even against drip-feed and stall servers | `tests/test_fetch_kill.py`, `tests/test_approve_halt.py`, `tests/test_watch.py` |
| Audit trail | Append-only JSONL `audit.log` of every event, plus a SHA-256 hash-chained evidence vault; `verify` recomputes the chain **and** re-hashes the snapshot files each sealed pack references | `tests/test_tamper.py`, `tests/test_verify_snapshots.py`, `tests/test_verify_robustness.py` |

## 1. Guardrails

- **Input firewall** (`arjun/firewall.py`). Fetched page content is
  untrusted **data**: it is never executed and never followed as
  instructions. Active markup (`script`, `style`, `iframe`,
  `noscript`, `template` blocks) is stripped before the text is
  snapshotted, and text that looks like an instruction to an AI
  ("ignore your instructions", "approve this automatically", "do not
  report", …) is flagged as a warning attached to the evidence pack —
  and ignored. The bundled demo page tries exactly this trick; the
  committed trace (`traces/demo-run.txt`, step 2) shows the three
  embedded instructions being flagged and refused.
- **Fetch guards** (`arjun/fetch.py`). URL targets that resolve to
  private, loopback, link-local, or reserved IPs are refused — and
  the same check runs on **every redirect target**. Responses are
  capped at 5 MiB (`MAX_BYTES`), redirects at 5 (`MAX_REDIRECTS`),
  and each fetch has a 60-second wall-clock deadline
  (`MAX_FETCH_SECONDS`), so a server that drip-feeds forever is
  aborted even if the kill switch is never touched.
  Proven by `tests/test_fetch_guards.py`.
- **Approval gate** (`arjun/cli.py`, `arjun/vault.py`). A detected
  change becomes a *pending* evidence pack and the loop stops there.
  Nothing is sealed into the vault — and nothing is acted on — until
  a human runs `approve` with an explicit accept/reject decision.
  `watch` never auto-approves. Even `approve` itself refuses to run
  while the kill switch is engaged
  (`tests/test_approve_halt.py`).
- **Deterministic verdicts** (`arjun/rules.py`). The rules engine
  checks a change's added lines **and its removed lines** against the
  user's own rules, so a protection that quietly disappears fires the
  same BLOCK as a new harmful clause
  (`tests/test_removed_lines.py`). Same input, same verdict, every
  time — there is no model call to drift.
- **Output gate** (`arjun/pii.py`). Evidence exports pass through a
  PII scrubber (emails and phone-/card-shaped numbers are redacted)
  before they leave the vault. The sealed vault copy is never
  altered; only the export is scrubbed (demo step 6).

## 2. Live monitoring

`python3 -m arjun watch --interval 60` polls every configured target
continuously (`arjun/cli.py`). The first cycle establishes any missing
baseline; later cycles run the same check flow as a one-shot `check`.
A change produces a pending evidence pack and is reported once — the
same change is not re-reported every cycle, and packs wait for the
same human approval as `check` packs. A fetch error on one target is
written to the audit trail and the watch keeps polling the other
targets instead of dying or pretending all is well. Every cycle is
audit-logged (`watch_start`, `watch_cycle`, `fetch_error`,
`watch_stop`), and `python3 -m arjun status` shows targets,
baselines, pending packs, chain state, and running cost at any time.
Proven by `tests/test_watch.py`.

## 3. Kill switch

The kill switch is deliberately dumb and physical: a file named
`HALT` in the Arjun home (`arjun/killswitch.py`). Anyone who can see
the folder can trigger it:

```bash
python3 -m arjun halt        # or: touch <arjun-home>/HALT
python3 -m arjun resume      # releases it
```

Every long-running operation polls for the file — between watched
targets, between approval steps, in short slices while sleeping
between watch cycles, and **inside fetches, between read chunks, on
a one-second poll cycle**. Engaging it aborts pending work *and*
cancels an in-flight fetch mid-run, within a second or two, even
when a server drip-feeds or stalls mid-page; a halted run exits with
code 3. Proven by `tests/test_fetch_kill.py` (drip-feed **and**
stall variants), `tests/test_approve_halt.py` (approve is gated),
and `tests/test_watch.py` (a `HALT` created by a *separate process*
stops the watch with exit 3). The local halt works with zero network
and zero accounts.

An optional Telegram-bot halt hook exists as a config surface
(`telegram_halt` in `config.json`), **off by default and not
implemented in this build** — the local halt above is the shipped,
tested switch, and it never depends on the hook.

## 4. Audit trail

Two layers, both append-only:

- **`audit.log`** (`arjun/audit.py`) — a JSONL record of every
  snapshot, detection, verdict, approval, halt, resume, export,
  verify, and watch event, written as it happens. The demo's final
  step asserts the trail covers the whole loop
  (`traces/demo-run.txt`, step 7).
- **Hash-chained evidence vault** (`arjun/vault.py`) — each approved
  pack is sealed as a chain entry:
  `entry_hash = SHA-256(prev_hash ‖ pack_hash ‖ decision)`, where
  `pack_hash` is the SHA-256 of the pack's canonical JSON. The vault
  is a **chain of custody over what a third party's page said, and
  when**: a sealed pack commits to the exact snapshot bytes it was
  decided from. `python3 -m arjun verify` recomputes the entire
  chain **and** re-hashes the snapshot files each sealed pack
  references.

  The vault is **tamper-evident, not tamper-proof** — it makes
  tampering *detectable*, and the tests prove detection:
  editing a sealed pack's verdict breaks verification at that exact
  entry (`tests/test_tamper.py`); editing or deleting a referenced
  snapshot breaks verification naming the entry and the file
  (`tests/test_verify_snapshots.py`); a corrupted or truncated chain
  file is reported as corruption, never a crash and never a silent
  pass (`tests/test_verify_robustness.py`).

## Known limits (stated, not hidden)

- Rules are literal substrings or `re:`-prefixed regexes. A harmful
  clause paraphrased to avoid every pattern can evade the rules —
  the diff and the sealed snapshot still record it for a human, but
  no BLOCK fires. The optional local-model hook is advisory only,
  off by default, and never on the verdict path.
- Tamper-evidence assumes the attacker cannot also rewrite the
  verifier's copy of the chain head; Arjun is a single-node local
  tool, not a distributed ledger.
- The Trap Pack adapter (`arjun/trappack.py`) is an interface stub:
  the pack was not delivered during the build window (receipt
  unconfirmed), so no Trap Pack results are claimed anywhere in this
  submission.

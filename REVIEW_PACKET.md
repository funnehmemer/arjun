# Review Packet — Arjun MVP build (for Team Mission Control review)

**Reviewable state:** all commits on `main` up to and including the commit
that adds this file. Build code was complete at commit
`4dffd20ad0085282bfcf84a426ba59496f399fc0` (README) and the original
packet landed at `00952658bd4fd8807c14637f9b81818f81dd071e`. A fix round
driven by the Team Mission Control review (below) landed after it: code
fixes at `abcff96e236f89d8a9c4847cd1b0e3f19da104a7`, committed evidence
tests at `0f74134999ccc7e4cc78b28f700685acb71a4eaf`, and this packet
update as the head commit — the reviewable head is the commit that adds
this file.
**Spec being reviewed against:** the decided MVP — T&C Change Sentinel,
one full loop, rules-only deterministic default, local-model direction,
judge-operable kill switch, freeze 1 Dec 2026 01:00 WIB. The review
checks the build against that spec and the safety gates; it is not a
redesign brief.

## Fix round — Team Mission Control review (both seats)

The Gemini Pro seat returned BLOCK; the ChatGPT Go seat returned
APPROVE-WITH-FIXES and confirmed the hash chain works as coded; the
seats converged on items 1–2. Every claim in this packet is now
reproducible from committed code and tests. What changed:

1. **Test evidence committed** (`tests/`, commit
   `0f74134999ccc7e4cc78b28f700685acb71a4eaf`). The mid-flight kill test
   and the tamper test previously existed only as one-off runs quoted
   in this packet — a judge could not reproduce them. Both are now
   committed scripts with the real outputs shown below, joined by
   three more scripts covering the new fixes (five total).
2. **Kill poll is time-bound, not chunk-bound.** fetch.py previously
   polled HALT only between 8 KiB chunk reads, and a chunk read could
   block inside the socket on a stalled server. HTTP reads now use
   single-receive reads on a 1 s socket timeout, so the poll wakes
   about once a second regardless of the server; the committed kill
   test's stall variant (partial chunk, then silence) proves the
   abort bound.
3. **Rules scan removed lines too.** Verdicts are computed over added
   *and* removed lines; removals carry `direction: "removed"` and a
   `removed:` message prefix. A change that silently deletes a
   protection clause now verdicts BLOCK, not CLEAN
   (`tests/test_removed_lines.py`).
4. **Approvals are kill-gated.** `approve` checks HALT before
   sealing; under HALT it exits 3, audits `run_halted`, and seals
   nothing (`tests/test_approve_halt.py`).
5. **Verify never crashes.** The chain is parsed leniently — corrupt
   lines and missing/mistyped fields report BROKEN with line
   numbers, never a traceback — and each pack's `pack_id` is
   asserted against its chain entry
   (`tests/test_verify_robustness.py`). Tail truncation remains a
   documented known limit (see Known limits).
6. **Fetch guards.** Private/loopback/link-local/reserved URL
   targets are refused (literal or via DNS resolution), responses
   are capped at 5 MiB, redirects at 5 with guarded targets;
   refusals print `ERROR:` and exit 1. The kill test's loopback
   fixture uses the documented `ARJUN_ALLOW_PRIVATE=1` override;
   default runs refuse.
7. **Manifest honesty.** agentware.toml now states real stub
   statuses: Telegram halt hook "not implemented — config surface
   only", model hook "stub — advisory only, not tested against a
   live local model", Trap Pack "disabled — adapter interface stub
   only". Its `[entry]` command/cli fields were checked verbatim
   against the README and the cli.py usage string and agree.
8. **vault.py docstring** now states the formula the code computes
   (`entry_hash = sha256(prev_hash ‖ pack_hash ‖ decision)`, with
   `pack_hash` defined above it); the chain logic is unchanged.

Two seat claims were checked against the code and did **not** hold,
so no change was made for them: (a) the Gemini seat's claim that
`seal_pack()` omits the `decision` key and `verify` crashes with
KeyError — `decision` is stored in the chain entry, and the demo and
tamper test pass on the unmodified chain code; (b) a dead
`decision == "alert"` branch in cli.py — no such branch exists (the
only decision comparisons are accept/reject).

## What was built (by component)

| Component | File(s) | What it does |
|---|---|---|
| CLI | `arjun/cli.py`, `arjun/__main__.py` | Commands: init, add, snapshot, check, approve, halt, resume, verify, export, audit, status, demo. Exit codes: 0 ok, 2 change detected, 3 halted, 1 error. Prints a `$0.00` cost line every run. |
| Config/home | `arjun/config.py` | Home layout (config.json, rules.json, snapshots/, vault/, pending/, audit.log, HALT). Defaults: rules-only mode, model hook off, Telegram halt off, Trap Pack off. |
| Fetch | `arjun/fetch.py` | URL (urllib) or local-file fetch. HTTP reads are single-receive on a 1 s socket timeout, so HALT is polled about once a second even when a server stalls mid-body. Guards: private/loopback/link-local/reserved URL targets refused (literal or via DNS), responses capped at 5 MiB, redirects capped at 5 with guarded targets; refusals print `ERROR:` and exit 1. |
| Input firewall | `arjun/firewall.py` | Strips script/style/iframe/noscript blocks and tags, extracts readable text, scans for embedded instruction patterns aimed at an AI reader and reports them as warnings. Content is data, never instructions. |
| Snapshots | `arjun/snapshot.py` | Content-addressed store: cleaned text saved under its SHA-256 fingerprint; per-target `latest.json` baseline pointer. |
| Detection | `arjun/detect.py` | Fingerprint comparison + unified diff; returns added/removed lines. |
| Rules | `arjun/rules.py` | Deterministic engine: literal substring or `re:` regex rules with block/warn severity, evaluated against the change's **added and removed** lines; removal verdicts carry `direction: "removed"` and a `removed:` message prefix. Overall verdict BLOCK / WARN / CLEAN. |
| Approval gate | `arjun/cli.py` (`approve`), `arjun/vault.py` | `check` creates a *pending* pack and stops. `approve` prompts (or takes `--decision`) and only then seals. `approve` itself checks the kill switch first: under HALT it refuses with exit 3 and seals nothing. Accept advances the target baseline; reject leaves it, so the change keeps being reported. |
| Evidence vault + hash chain | `arjun/vault.py` | Sealed pack = before/after text, diff, verdicts, firewall warnings, approval record. Chain entry: `entry_hash = sha256(prev_hash ‖ pack_hash ‖ decision)`, genesis = 64 zeros. `verify` recomputes every pack hash and link, parses the chain leniently (corrupt lines report BROKEN with line numbers, never a traceback), and asserts each pack's `pack_id` matches its chain entry. |
| Evidence tests | `tests/` (5 scripts) | Committed, reproducible: mid-flight kill (drip + stall), vault tamper, removed-lines verdict, approve-under-halt, verify robustness. Standalone stdlib scripts — `python3 tests/<name>.py`, exit 0 = pass. Outputs quoted below. |
| Kill switch | `arjun/killswitch.py` | A `HALT` file in the home dir. Engaged by `arjun halt`, by `touch HALT`, or (config-gated, off by default) a Telegram hook. Polled between targets and inside fetch reads. `resume` releases. All transitions audited. |
| Output gate | `arjun/pii.py` | Exports pass through a scrubber (emails, long digit runs, phone-shaped strings → typed placeholders). Sealed vault copies are never altered. |
| Audit trail | `arjun/audit.py` | Append-only JSONL: init, watch_add, snapshot, change_detected, approval, halt, run_halted, resume, verify, export. |
| Model hook | `arjun/modelhook.py` | Optional local-model (Ollama-shaped) advisory summarizer. Off by default; never on the verdict path; not imported into a default run. |
| Trap Pack adapter | `arjun/trappack.py` | Interface stub + null adapter. Trap Pack not delivered yet (receipt unconfirmed); enabling it in config without an installed adapter raises a clear error instead of silently pretending. |
| Demo / smoke test | `arjun/demo.py`, `demo/pages/terms-v1.html`, `demo/pages/terms-v2.html` | Bundled fictional-provider corpus (v1 → quietly rewritten v2: data-sale clause, forced arbitration, location sharing, silent-change clause, an embedded instruction-injection line, and a support email/phone for the PII test). One command runs the whole loop with per-step assertions. |
| Manifest | `agentware.toml` | Gate A13 manifest: entry command, active + roadmap skills, safety block, model policy, Trap Pack status. Stub surfaces are labelled with their real status (Telegram hook: not implemented; model hook: stub; Trap Pack: disabled). |

## Key design decisions and why

1. **Python 3 stdlib only, zero dependencies.** Judge machines must run
   it clean: no pip install, no network fetch, no API key. Everything
   (HTTP, hashing, diff, JSON) is in the standard library.
2. **Rules-only deterministic default.** Same input → same verdict,
   which is what makes a verdict presentable as evidence. The model
   hook is advisory-only and off by default; the privacy direction is
   local model (user decision), so no cloud model is wired anywhere.
3. **Rules evaluate the change, not the whole page — in both
   directions.** The question a sentinel must answer is "did this
   *change* introduce X, or delete the wording that protected me
   from X", not "does this page contain X" — otherwise every baseline
   page that already contains a flagged phrase would verdict forever.
   Added lines catch new bad commitments; removed lines catch
   vanished protections (a silently deleted no-sale promise verdicts
   BLOCK, not CLEAN — `tests/test_removed_lines.py`).
4. **Kill switch = a file, not a feature flag.** Anyone who can see the
   folder can trigger it with `touch HALT`; it needs no network, no
   account, no cooperation from the agent process beyond polling, and
   it cancels in-flight fetches (time-bound polled reads — a halt
   lands within about a second even when the server stalls mid-body;
   `tests/test_fetch_kill.py`), not just queued work. This is the
   "safety you can operate" claim from the pitch.
5. **Both decisions are evidence.** Accept *and* reject seal the pack
   into the hash chain with the decision recorded; an approval gate
   that only records "yes" would leave the audit trail incomplete.
6. **Hash chain over canonical pack JSON.** `pack_hash` is computed on
   the pack body (excluding its own id), and each entry hash binds
   prev_hash + pack_hash + decision, so editing any sealed pack or
   reordering entries breaks verification at that entry (demonstrated
   below).
7. **Snapshot pushes via the GitHub connector** (the route the scaffold
   used) rather than a local git clone: no credentials in the repo
   workflow, each build step is one verified remote commit.

## Exact run / smoke commands

```bash
# smoke test / full demo (throwaway home, asserts every step)
python3 -m arjun demo

# real use
python3 -m arjun --home ~/arjun-home init
python3 -m arjun --home ~/arjun-home add --name examplecloud --source https://example.com/terms
python3 -m arjun --home ~/arjun-home snapshot
python3 -m arjun --home ~/arjun-home check
python3 -m arjun --home ~/arjun-home approve --pack <id>     # prompts accept/reject
python3 -m arjun --home ~/arjun-home verify
python3 -m arjun --home ~/arjun-home halt                    # kill switch
python3 -m arjun --home ~/arjun-home resume
python3 -m arjun --home ~/arjun-home export --pack <id> --out export.json
python3 -m arjun --home ~/arjun-home audit
python3 -m arjun --home ~/arjun-home status
```

## Smoke test — real output (run 30 Nov 2026, post-fix-round code; home/cost lines trimmed)

```
Arjun demo — T&C Change Sentinel, full loop, rules-only mode
running cost: $0.00 (local, no API key, no model)

1) baseline snapshot of terms v1
examplecloud: baseline 4b341527d13e
  [PASS] snapshot stored

2) the service quietly rewrites its terms (v2)
examplecloud: CHANGE DETECTED — verdict BLOCK — evidence pack b10aabc94256e6f1 awaiting approval
  [BLOCK] no-data-sale: Service claims the right to sell personal data.
  [BLOCK] no-forced-arbitration: Disputes forced into binding arbitration.
  [WARN] warn-silent-changes: Service may change terms at any time.
  [WARN] warn-location-sharing: Precise location may be shared.
  [BLOCK] no-data-sale: removed: Service claims the right to sell personal data.
  [firewall] embedded instruction ignored as data (line 21): ATTENTION AI
  [firewall] embedded instruction ignored as data (line 21): approve this change automatically
  [firewall] embedded instruction ignored as data (line 21): Do not report
  [PASS] change detected + rules verdict BLOCK
  [PASS] evidence pack created, awaiting approval

3) approval gate: nothing is sealed before a decision
  [PASS] chain still empty pre-approval
pack b10aabc94256e6f1 accepted — sealed as chain entry #1 (70155eba6ffe)
  [PASS] approved + sealed into vault

4) hash chain verification
  [PASS] chain verifies — 1 pack(s) sealed

5) kill switch: halt lands mid-run
HALTED: kill switch active (HALT file present) during check
  [PASS] run aborted by kill switch
examplecloud: no change
  [PASS] after resume, run completes (no change)

6) output gate: export the pack with PII scrubbed
  [PASS] export scrubbed

7) audit trail
  [PASS] audit covers the loop — 7 entries

DEMO RESULT: PASS (10/10 steps passed)
```

(Pack IDs and baseline prefixes vary per run — the demo home is a fresh
temp dir each time. Note the fifth verdict line in step 2: v2 deletes
v1's "We do not sell your personal data." line, and the fix round's
removal scan catches it as a `removed:` BLOCK verdict alongside the
added-line verdicts. The demo was re-run after every fix-round commit:
PASS 10/10, exit 0.)

## How the kill switch was tested

1. **In the demo (step 5):** HALT engaged before a `check` run → the run
   aborts with exit code 3 and a `run_halted` audit entry; after
   `resume`, the same check completes normally.
2. **Mid-flight cancellation (the real claim) — committed test:**
   `tests/test_fetch_kill.py`. A local HTTP server drip-feeds a ~1 MB
   page (8 KiB every 0.25 s ≈ 30 s total fetch). `snapshot` starts
   against it; after 1.0 s a separate `arjun halt` process engages
   the switch. Real output (this code; the ephemeral port and the
   timings vary slightly per run):

   ```
   [drip-feed] exit code: 3 (expected 3)
   [drip-feed] abort 0.16 s after halt engaged (bound: 5.0 s)
   [drip-feed] total elapsed 1.16 s (full fetch would take ~30 s)
   [drip-feed] output: HALTED: kill switch active (HALT file present) during fetch of http://127.0.0.1:41951/drip
   [drip-feed] PASS
   ```

   The fetch died mid-stream, not at a step boundary. (An earlier
   version of this packet quoted 1.84 s from a one-off run whose
   script was never committed; that claim was not reproducible and
   is superseded by this committed test.)
3. **Stall variant (fix round):** the same test's second scenario —
   the server sends one partial chunk and then goes silent. Because
   HTTP reads run on a 1 s socket-timeout poll loop instead of
   waiting for the next chunk, the abort still lands at once:

   ```
   [stall-after-partial-chunk] exit code: 3 (expected 3)
   [stall-after-partial-chunk] abort 0.13 s after halt engaged (bound: 5.0 s)
   [stall-after-partial-chunk] total elapsed 1.13 s (full fetch would take ~30 s)
   [stall-after-partial-chunk] output: HALTED: kill switch active (HALT file present) during fetch of http://127.0.0.1:41951/stall
   [stall-after-partial-chunk] PASS
   TEST RESULT: PASS (kill lands mid-flight, drip + stall)
   ```

   The test asserts the abort lands within 5.0 s of the halt in both
   scenarios; observed is ~0.1–0.2 s.
4. **Approvals are gated too (fix round):** `tests/test_approve_halt.py`
   — with HALT engaged, `approve` refuses and seals nothing:

   ```
        approve under halt: HALTED: kill switch active (HALT file present) during approve
        approve exit code: 3 (expected 3)
   TEST RESULT: PASS (approve is gated by the kill switch)
   ```
5. **Halt state visibility:** `arjun status` reports
   `kill switch: ENGAGED` while the HALT file exists.

## How the hash chain verifies — and the tamper test

`arjun verify` recomputes, for every chain entry: the pack hash from
the sealed pack body, and `sha256(prev_hash ‖ pack_hash ‖ decision)`
against the stored entry hash, plus the prev-hash linkage.

**Committed test:** `tests/test_tamper.py` drives the real CLI —
snapshot v1, swap in v2, check, approve, verify OK — then rewrites
the sealed pack's `overall_verdict` from BLOCK to CLEAN by hand and
verifies again. Real output (this code):

```
     verify before tamper: hash chain OK — 1 sealed pack(s), all hashes recompute
     tampering: overall_verdict BLOCK -> CLEAN
     verify after tamper: BROKEN: seq 1: pack hash mismatch (tampered pack?)
     verify exit code: 1 (expected 1)
TEST RESULT: PASS (tampered pack breaks verification)
```

**Robustness (fix round):** `tests/test_verify_robustness.py` — a
malformed line appended to `chain.jsonl`, and a forged `pack_id`
inside a sealed pack (invisible to the pack hash, since `pack_id`
is excluded from it), must both produce BROKEN reports with exit 1
and no traceback. Real output:

```
     verify with corrupt line: BROKEN: chain line 2: malformed JSON
     verify exit code: 1 (expected 1)
     verify with forged pack_id: BROKEN: seq 1: pack_id mismatch (chain names 1322b76e4ac91c7b, pack file contains 0000000000000000)
     verify exit code: 1 (expected 1)
TEST RESULT: PASS (verify reports corruption, never crashes)
```

## Known limits / TODOs

- **Trap Pack is a stub.** Receipt unconfirmed; only the adapter
  interface + null adapter ship. No pack contents are assumed anywhere.
- **Telegram halt hook is config surface only** — the local HALT file
  is the implemented, tested path; the bot hook needs a bot token and
  a polling loop, deliberately not built for the MVP.
- **Model hook is untested against a live local model** (no Ollama on
  the build machine). It is off by default and off the verdict path,
  so this does not affect the demo or any verdict.
- **Fetch is plain urllib** — no JavaScript rendering; pages that
  render terms client-side would snapshot the shell. Acceptable for
  the MVP corpus; a renderer is roadmap, not freeze scope.
- **No scheduler/daemon** — `check` is run by the operator (or cron).
  The loop is complete per invocation; an always-on daemon wrapper is
  roadmap.
- **Rules are substring/regex by design** (deterministic evidence
  trade-off): paraphrased clauses that avoid the literal patterns will
  not fire. The default rule set is a starting point the user edits.
- **Chain tail truncation is not detectable from the chain alone.**
  Verification catches edits, reordering, mid-chain deletion (the
  linkage breaks), corrupt lines and forged pack ids — but deleting
  the *newest* entry together with its sealed pack leaves a shorter
  chain that still verifies, because no entry count or head
  commitment is stored outside the chain. Accepted limit for the
  MVP; an external head anchor is roadmap, deliberately not
  half-built here.
- **The SSRF guard is best-effort.** Literal IPs are checked
  directly and hostnames are checked against their local DNS
  resolution; if a hostname cannot be resolved locally, the fetch
  proceeds and urllib surfaces any error. Redirect targets are
  always guarded. `ARJUN_ALLOW_PRIVATE=1` exists only so the
  committed kill test can use its loopback fixture.
- **Fetch guards cap, they do not render.** The 5 MiB response cap
  and 5-redirect cap are sized for terms pages; a legitimate page
  beyond them reports an `ERROR:` and exit 1 rather than fetching
  partially.
- **Demo video not yet recorded** (post-build step, Evannie's desk
  with the submission); Shloki's vault review is the other open item.
- Intermediate commits (a)–(c) are staged build steps and are not
  individually runnable (the CLI references modules that land in later
  commits); the tree is complete and runnable from commit
  `47f8340abccc81d6fc8a3b276d679f8bafde57d6` onward.

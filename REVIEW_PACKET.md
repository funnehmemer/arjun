# Review Packet — Arjun MVP build (for Team Mission Control review)

**Reviewable state:** all commits on `main` up to and including the commit
that adds this file. Build code was complete at commit
`4dffd20ad0085282bfcf84a426ba59496f399fc0` (README) and the original
packet landed at `00952658bd4fd8807c14637f9b81818f81dd071e`. A fix round
driven by the Team Mission Control review (below) landed after it: code
fixes at `abcff96e236f89d8a9c4847cd1b0e3f19da104a7`, committed evidence
tests at `0f74134999ccc7e4cc78b28f700685acb71a4eaf`, and that packet
update at `def285bc1d66337a8ae189f41c3734c4903e861a`. A second fix
round (below), driven by the Gemini Pro seat's re-review of
`def285b`, landed after that. An improvement round (below), ordered
by Evannie after the re-review, landed after that; the reviewable
head is the commit that adds this file.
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

## Fix round 2 — Gemini Pro re-review of `def285b`

The Gemini Pro seat re-reviewed the fix-round head and returned
APPROVE-WITH-FIXES, formally withdrawing its earlier `decision`-key
claim as a misread. Four items remained; all four are closed here,
each with committed test evidence. The seat's fifth item — chain
tail truncation — was already disclosed as a known limit and the
seat accepted it for the MVP freeze; the disclosure below stands
unchanged.

1. **Verify/seal never crash — completed.** Round 1 made the *chain*
   parse lenient, but two JSON parses on the verify/seal paths were
   still unguarded: `load_pack()` (a corrupt sealed pack file
   tracebacked `verify`) and `seal_pack()`'s strict chain read (a
   corrupt chain tracebacked `approve`). `load_pack()` now raises a
   `VaultError` on malformed or non-object pack JSON; `verify`
   reports it as a BROKEN problem, and `approve`/`export` print a
   clean `ERROR:` and exit 1. `seal_pack()` reads the chain through
   the same lenient parser and refuses — `ERROR: refusing to seal`,
   exit 1, nothing sealed — when the chain is corrupt.
   `tests/test_verify_robustness.py` gained two cases (real output
   in the hash-chain section below): C) the sealed pack file itself
   corrupted → BROKEN, exit 1, no traceback; D) corrupt chain with a
   pack pending → approve refuses cleanly, the pack stays pending.
2. **Overall fetch deadline + stream size cap.** `_read_http()`'s
   poll loop could cycle forever on a server that stalls and
   re-stalls without ever tripping the size cap, if HALT was never
   engaged; `_read_stream()` (local files) had no size cap at all.
   Every fetch now runs against a wall-clock deadline,
   `MAX_FETCH_SECONDS = 60.0` in fetch.py, checked on every poll
   wake; passing it raises a clean FetchError. The 5 MiB cap now
   applies to local file reads too. Writing the deadline test
   (C1 below) also exposed a stall-path crash the kill test never
   hit: after a socket timeout, the next `read1` can raise
   `OSError: cannot read from timed out object` instead of a second
   timeout — the read loop now treats that as the same stall and
   loops back to the HALT/deadline checks. The kill test's behavior
   is unchanged (halt still aborts in ~0.15 s, far inside any
   deadline). Evidence: `tests/test_fetch_guards.py` part C — a
   partial-chunk-then-silence server with the deadline patched down
   to 1.5 s aborts at 1.55 s with HALT never engaged; a local file
   of MAX_BYTES+1 bytes is refused.
3. **SSRF guards have a committed test.** `tests/test_fetch_guards.py`
   proves, with the override OFF: loopback / private / link-local /
   `localhost` / IPv6-loopback URL literals refused at the CLI with
   `ERROR:` and exit 1 (part A); a hostname resolving to a private
   address refused by the DNS check, and a public URL redirecting
   to loopback refused at the redirect with the private target
   never fetched (part B, deterministic faked DNS). The same test
   proves the documented limit rather than hiding it: an
   unresolvable hostname is *not* a guard refusal — the guard
   defers and the normal `URLError` surfaces (B3). The DNS check
   remains best-effort: it resolves at guard time, so a name whose
   resolution changes between the check and the connect (TOCTOU /
   DNS rebinding) is not defended — recorded in Known limits.
4. **Approve TOCTOU closed.** `cmd_approve` checked HALT on entry
   only; a halt landing while the operator sat at the interactive
   confirmation prompt would not have blocked the seal. `approve`
   now re-checks the switch immediately before `seal_pack()` is
   called. `tests/test_approve_halt.py` gained a deterministic
   scenario: the interactive approve is started, the test waits for
   the prompt to appear, engages `arjun halt` from a separate
   process, then answers `accept` — the approve refuses with exit
   3, prints `HALTED`, and seals nothing (real output in the
   kill-switch section below).

After this round: `python3 -m arjun demo` PASS 10/10, exit 0, and
all six committed tests pass (full list in the component table).

## Improvement round — watch mode + snapshot re-verification

Ordered by Evannie after the re-review ("kalo bisa di improve,
improve lagi"). Both items close gaps the review seats named
themselves: the ChatGPT Go seat scored the loop "DONE manually,
HALF as watch" and noted "verify is pack-only — never re-hashes
snapshot files". No existing command changed behaviour or exit
codes; the per-target check flow was factored into a shared helper
that `check` and `watch` both call.

1. **Watch mode — Arjun is now an actual sentinel.** New `watch`
   subcommand: polls the configured targets on an interval
   (`--interval`, default 60 s; `--max-cycles` bounds a run, 0 =
   no limit) and runs the same snapshot → diff → rules flow per
   target each cycle. First cycle establishes any missing baseline
   exactly like `snapshot` does; unchanged targets print nothing
   and are audited as no-change `watch_cycle` entries. A detected
   change creates the *pending* evidence pack exactly like `check`
   — watch never auto-approves — and prints the same per-target
   verdict line; a change already reported in this watch session
   is not re-reported (its pack awaits a decision), so cycles do
   not spam duplicate packs. HALT is honoured between targets,
   inside fetches (the existing machinery), and during the
   inter-cycle sleep (0.25 s poll slices, so a halt lands
   mid-interval): exit 3 with a `run_halted` audit entry. Ctrl-C /
   SIGINT exits cleanly with a `watch_stop` audit entry. A fetch
   error on one target is printed, audited, and the watch keeps
   watching the others. Rules-only $0 path unchanged.
   Evidence: `tests/test_watch.py` — a loopback fixture serves
   terms v1, watch (1 s interval) establishes the baseline, the
   fixture flips to the bundled v2 mid-watch, the next cycle
   produces a pending pack with verdict BLOCK while the vault
   chain stays empty, later cycles add no duplicate pack, and a
   `halt` from a separate process stops the watch with exit 3.
   Real output of a live watch session (file target, v1 → v2 flip,
   then `arjun halt` from another terminal):

   ```
   watching 1 target(s) every 1s — the HALT file or Ctrl-C stops the watch
   examplecloud: baseline 4b341527d13e
   examplecloud: CHANGE DETECTED — verdict BLOCK — evidence pack 1f235a9853580d33 awaiting approval
     [BLOCK] no-data-sale: Service claims the right to sell personal data.
     [BLOCK] no-forced-arbitration: Disputes forced into binding arbitration.
     [WARN] warn-silent-changes: Service may change terms at any time.
     [WARN] warn-location-sharing: Precise location may be shared.
     [BLOCK] no-data-sale: removed: Service claims the right to sell personal data.
     [firewall] embedded instruction ignored as data (line 21): ATTENTION AI
   HALTED: kill switch active (HALT file present) during watch
   ```

   (Firewall lines trimmed to one of three; pack id varies per run.)
2. **Verify re-hashes the snapshots a pack references.**
   `verify_chain` now runs in two phases: the chain itself first
   (pack hashes, links, pack identities — unchanged), then, for
   each pack that proved authentic, the before/after snapshot
   files named by the pack's recorded fingerprints are re-read
   from the snapshot store and re-hashed. A content mismatch
   reports `seq N: <side> snapshot hash mismatch` with the target,
   the recorded fingerprint and the file's actual hash; a missing
   file reports `seq N: <side> snapshot missing` naming the file.
   Never a traceback (the store read reuses the snapshot module's
   own loader/fingerprint, so the comparison is byte-consistent
   with how snapshots are written). Evidence:
   `tests/test_verify_snapshots.py` — real output:

   ```
   verify with tampered snapshot: BROKEN: seq 1: after snapshot hash mismatch (target examplecloud, pack records fingerprint baa2b803c41a, file .../snapshots/examplecloud/baa2b803c41a….txt hashes to 560214628dd8)
   verify with missing snapshot: BROKEN: seq 1: before snapshot missing (target examplecloud, fingerprint 4b341527d13e, file .../snapshots/examplecloud/4b341527d13e….txt)
   TEST RESULT: PASS (verify re-hashes pack snapshots)
   ```

   (Paths elided to the meaningful tail; fingerprints are those of
   the bundled demo corpus and reproduce on any run.)

After this round: `python3 -m arjun demo` PASS 10/10, exit 0, and
all eight committed tests pass; the timing-sensitive ones (watch,
mid-flight kill, approve-halt) were run twice more, green both
times.

## What was built (by component)

| Component | File(s) | What it does |
|---|---|---|
| CLI | `arjun/cli.py`, `arjun/__main__.py` | Commands: init, add, snapshot, check, watch, approve, halt, resume, verify, export, audit, status, demo. `watch` polls the targets per cycle through the same per-target flow as `check` (shared helper): first cycle establishes missing baselines, changes become pending packs (never auto-approved, never duplicated within a session), HALT/SIGINT stop it (exit 3 / clean exit 0). Exit codes: 0 ok, 2 change detected, 3 halted, 1 error. Prints a `$0.00` cost line every run. |
| Config/home | `arjun/config.py` | Home layout (config.json, rules.json, snapshots/, vault/, pending/, audit.log, HALT). Defaults: rules-only mode, model hook off, Telegram halt off, Trap Pack off. |
| Fetch | `arjun/fetch.py` | URL (urllib) or local-file fetch. HTTP reads are single-receive on a 1 s socket timeout, so HALT is polled about once a second even when a server stalls mid-body. Guards: private/loopback/link-local/reserved URL targets refused (literal or via DNS), responses capped at 5 MiB (HTTP and local files), redirects capped at 5 with guarded targets, and an overall 60 s wall-clock deadline (`MAX_FETCH_SECONDS`) aborts an endless trickle even if HALT is never engaged; refusals print `ERROR:` and exit 1. Guards and limits are test-proven (`tests/test_fetch_guards.py`). |
| Input firewall | `arjun/firewall.py` | Strips script/style/iframe/noscript blocks and tags, extracts readable text, scans for embedded instruction patterns aimed at an AI reader and reports them as warnings. Content is data, never instructions. |
| Snapshots | `arjun/snapshot.py` | Content-addressed store: cleaned text saved under its SHA-256 fingerprint; per-target `latest.json` baseline pointer. |
| Detection | `arjun/detect.py` | Fingerprint comparison + unified diff; returns added/removed lines. |
| Rules | `arjun/rules.py` | Deterministic engine: literal substring or `re:` regex rules with block/warn severity, evaluated against the change's **added and removed** lines; removal verdicts carry `direction: "removed"` and a `removed:` message prefix. Overall verdict BLOCK / WARN / CLEAN. |
| Approval gate | `arjun/cli.py` (`approve`), `arjun/vault.py` | `check` creates a *pending* pack and stops. `approve` prompts (or takes `--decision`) and only then seals. `approve` itself checks the kill switch on entry and again immediately before sealing: under HALT — including a halt that lands mid-prompt — it refuses with exit 3 and seals nothing. Accept advances the target baseline; reject leaves it, so the change keeps being reported. |
| Evidence vault + hash chain | `arjun/vault.py` | Sealed pack = before/after text, diff, verdicts, firewall warnings, approval record. Chain entry: `entry_hash = sha256(prev_hash ‖ pack_hash ‖ decision)`, genesis = 64 zeros. `verify` recomputes every pack hash and link, parses the chain leniently (corrupt lines report BROKEN with line numbers, never a traceback), and asserts each pack's `pack_id` matches its chain entry. No JSON parse on the verify/seal/export paths can traceback: a corrupt pack file reports BROKEN, and sealing against a corrupt chain refuses with a clean `ERROR:` (round 2). For each authentic pack, `verify` then re-hashes the before/after snapshot files the pack references — a tampered or deleted snapshot reports BROKEN naming the entry and the file (improvement round). |
| Evidence tests | `tests/` (8 scripts) | Committed, reproducible: mid-flight kill (drip + stall), vault tamper, removed-lines verdict, approve-under-halt (incl. the mid-prompt TOCTOU scenario), verify robustness (corrupt chain line, forged pack_id, corrupt pack file, corrupt-chain seal refusal), fetch guards + deadline + stream cap, watch mode (baseline → mid-watch flip → pending BLOCK pack → halt exit 3), verify snapshot re-hash (tampered/missing snapshot → BROKEN). Standalone stdlib scripts — `python3 tests/<name>.py`, exit 0 = pass. Outputs quoted below. |
| Kill switch | `arjun/killswitch.py` | A `HALT` file in the home dir. Engaged by `arjun halt`, by `touch HALT`, or (config-gated, off by default) a Telegram hook. Polled between targets and inside fetch reads. `resume` releases. All transitions audited. |
| Output gate | `arjun/pii.py` | Exports pass through a scrubber (emails, long digit runs, phone-shaped strings → typed placeholders). Sealed vault copies are never altered. |
| Audit trail | `arjun/audit.py` | Append-only JSONL: init, watch_add, snapshot, change_detected, approval, halt, run_halted, resume, verify, export, watch_start, watch_cycle, watch_stop, fetch_error. |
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
python3 -m arjun --home ~/arjun-home watch --interval 60     # poll; --max-cycles N bounds it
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

   **Round 2 — the mid-prompt case (TOCTOU):** the same test starts
   an *interactive* approve, waits for the confirmation prompt,
   engages the halt from a separate process, and only then answers
   `accept`. Because `approve` re-checks the switch immediately
   before sealing, the seal is still blocked:

   ```
        prompt is open; engaging halt before answering
        approve exit code: 3 (expected 3)
   PASS approve refuses when halt lands mid-prompt
   PASS second pack still pending — seal was blocked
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

**Robustness (round 2):** the same test now also corrupts the
sealed pack file itself, and drives the seal path against a corrupt
chain. Real output (temp paths and pack ids vary per run):

```
     verify with corrupt pack file: BROKEN: seq 1: pack file /tmp/arjun-verifyrobust-dy_yx3ga/home/vault/e7d9b2a42ff8605b.json is not valid JSON (Expecting property name enclosed in double quotes: line 1 column 2 (char 1))
     verify exit code: 1 (expected 1)
     approve with corrupt chain: ERROR: refusing to seal — chain file /tmp/arjun-verifyrobust-dy_yx3ga/home/vault/chain.jsonl is corrupt: chain line 2: malformed JSON
     approve exit code: 1 (expected 1)
TEST RESULT: PASS (verify reports corruption, never crashes)
```

**Fetch guards and limits (round 2):** `tests/test_fetch_guards.py`
— CLI refusals with the override OFF, DNS/redirect behavior with
deterministically faked resolution, and the deadline/stream-cap
limits. Real output (ephemeral ports vary per run):

```
     loopback literal: ERROR: refusing http://127.0.0.1:9/terms — host 127.0.0.1 maps to non-public address 127.0.0.1
     localhost: ERROR: refusing localhost target http://localhost:9/terms — local content belongs in an explicit file path
     B1 refusal: refusing http://internal.example.test/terms — host internal.example.test maps to non-public address 192.168.1.5
     B2 refusal: refusing http://127.0.0.1:42615/private — host 127.0.0.1 maps to non-public address 127.0.0.1
     B3 surfaced: URLError ([Errno -2] Name or service not known)
     C1 abort: refusing fetch of http://127.0.0.1:41257/stall — fetch exceeded the overall deadline of 1.5 s (MAX_FETCH_SECONDS)
     C1 elapsed: 1.55 s (patched deadline 1.5 s)
     C2 refusal: refusing fetch of /tmp/arjun-limits-home-kp1w13uz/big.html — response exceeds 5242880 bytes
TEST RESULT: PASS (fetch guards refuse non-public targets; deadline + stream cap enforced)
```

(B1 = hostname resolving to a private address; B2 = public URL
redirecting to loopback, refused at the redirect, target never
fetched; B3 = unresolvable host defers to the normal connection
error — the documented best-effort limit; C1 = stall server aborted
by the overall deadline with the constant patched to 1.5 s for the
test, HALT never engaged; C2 = the 5 MiB cap on a local file read.)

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
- **Watch is an in-process polling loop, not an OS service.**
  `arjun watch` polls in the foreground (interval + optional
  `--max-cycles` bound) and stops on HALT or Ctrl-C; closing the
  terminal stops it. No systemd/cron registration ships — running it
  under the operator's supervisor of choice is their call.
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
  proceeds and urllib surfaces any error (proven, not just stated:
  `tests/test_fetch_guards.py` B3). The resolution is checked at
  guard time and the connection happens afterwards, so a name whose
  resolution changes between the two (TOCTOU / DNS rebinding) is
  not defended. Redirect targets are always guarded.
  `ARJUN_ALLOW_PRIVATE=1` exists only so the committed tests can
  use their loopback fixtures.
- **Fetch guards cap, they do not render.** The 5 MiB response cap
  (HTTP bodies and local files alike), the 5-redirect cap and the
  60 s overall fetch deadline (`MAX_FETCH_SECONDS`) are sized for
  terms pages; a legitimate page beyond them reports an `ERROR:`
  and exit 1 rather than fetching partially.
- **Demo video not yet recorded** (post-build step, Evannie's desk
  with the submission); Shloki's vault review is the other open item.
- Intermediate commits (a)–(c) are staged build steps and are not
  individually runnable (the CLI references modules that land in later
  commits); the tree is complete and runnable from commit
  `47f8340abccc81d6fc8a3b276d679f8bafde57d6` onward.

# Arjun — Agent Card

**Track:** T&C Change Sentinel (`agentware.toml`: skill
`tc-change-sentinel`)
**One line:** Arjun watches the terms and privacy pages you live
under, detects when they quietly change, checks the change against
rules *you* set, and seals what the page said into a tamper-evident
evidence vault — a chain of custody over a third party's words —
until a human decides what to do about it.

## What the agent does

Arjun is a local-first CLI agent (Python 3, standard library only —
nothing to install, no accounts, no cloud). It does exactly one job,
as one loop:

1. **Watch** — fetch the terms/privacy pages the operator configured
   (URL or local file), once (`check`) or continuously (`watch`,
   polling on an interval; first cycle establishes baselines).
2. **Detect** — snapshot each page under its SHA-256 fingerprint; a
   later fetch with a different fingerprint is a change, shown as a
   unified diff.
3. **Check** — run the change's added lines **and removed lines**
   through the operator's own deterministic rules (`rules.json`) for
   a BLOCK/WARN/CLEAN verdict. No model is involved.
4. **Gate** — a change becomes a *pending* evidence pack. The loop
   stops there. Nothing is sealed and nothing is acted on without an
   explicit human approval decision.
5. **Seal & verify** — an approved pack is sealed into the evidence
   vault and appended to a SHA-256 hash chain; `verify` recomputes
   the chain and re-hashes the snapshots each pack references.

## Run it end-to-end (the judge path — full loop, no keys, $0)

Requires only Python 3:

```bash
python3 -m arjun demo
```

That runs the whole loop on the bundled sample corpus (a fictional
provider's terms, v1 → a quietly rewritten v2) in a throwaway home:
snapshot → change detected with a **BLOCK** verdict → the page's
embedded instruction to the agent flagged by the firewall and
ignored → pack waits at the approval gate → approve → sealed →
chain verifies → kill switch halts a run → resume → PII-scrubbed
export → audit trail. It prints PASS/FAIL per step and exits
non-zero if any step fails. A captured real run is committed at
[`traces/demo-run.txt`](traces/demo-run.txt).

On real pages:

```bash
python3 -m arjun --home ~/arjun-home init
python3 -m arjun --home ~/arjun-home add --name examplecloud --source https://example.com/terms
python3 -m arjun --home ~/arjun-home snapshot            # accept baselines
python3 -m arjun --home ~/arjun-home check               # exit 2 = change, pack pending
python3 -m arjun --home ~/arjun-home watch --interval 60 # or poll continuously
python3 -m arjun --home ~/arjun-home approve --pack <id> --decision accept --by judge
python3 -m arjun --home ~/arjun-home verify              # chain + snapshot re-hash
python3 -m arjun --home ~/arjun-home status              # targets, packs, chain, cost
python3 -m arjun --home ~/arjun-home export --pack <id> --out export.json
python3 -m arjun --home ~/arjun-home audit               # the audit trail
```

Exit codes: `0` ok / no change · `1` error or verification broken ·
`2` change detected, pack pending · `3` halted by the kill switch.

## Autonomy boundaries

**Arjun does on its own:** fetch configured targets, snapshot,
diff, apply the rules, create pending packs, append to the audit
trail, and (in `watch`) repeat that cycle unattended.

**Arjun never does on its own:**

- **Decide.** Approving or rejecting a change is always a human's
  explicit `approve` call. Watch mode creates the same pending packs
  and waits; it never auto-approves.
- **Contact anyone.** Arjun sends no messages, emails, or posts. It
  has no outbound channel except fetching the pages it was pointed
  at. Alerts are local: command output, exit codes, and the audit
  trail.
- **Follow page instructions.** Fetched content is untrusted data.
  The firewall strips active markup and flags embedded
  instruction-like text as a warning in the pack; it is never
  obeyed (see [SAFETY.md](SAFETY.md)).
- **Write outside its home.** All state (config, rules, snapshots,
  vault, pending packs, `audit.log`, the `HALT` file) lives in the
  single Arjun home directory.
- **Spend money or call models.** See limits below.

## Permissions (scoped to the job)

- **Network:** outbound reads (GET) of *configured target URLs
  only*, behind SSRF guards — private/loopback/link-local/reserved
  IPs are refused, including on every redirect. Local file targets
  are read as files.
- **Filesystem:** read the configured local targets; write only
  inside the Arjun home.
- **No credentials** are required or stored for the default mode.

## Spend and call limits

- **Cost: $0.00 per run.** The default rules-only mode uses no API
  key and no model; every run prints its running cost line:
  `$0.00 (local, rules-only mode)`.
- **Per fetch:** response capped at 5 MiB, at most 5 redirects, and
  a 60-second wall-clock deadline — a stalling server cannot hold a
  run open.
- **In `watch`:** one fetch per target per cycle; the interval is
  operator-set (default 60 s, `--interval`); `--max-cycles` bounds a
  run if wanted.
- **Optional local-model hook** (Ollama-style, config-gated,
  **off by default**): may add an advisory summary of a diff. It is
  never on the verdict path and Arjun works fully without it.

## Kill-switch operation

The kill switch is a file named `HALT` in the Arjun home — any
operator (or judge) who can see the folder can work it, with zero
network and zero accounts:

```bash
python3 -m arjun halt      # engage: stops pending work, aborts in-flight fetches
python3 -m arjun resume    # release
# equivalent: touch <arjun-home>/HALT
```

Long operations poll for the file between targets, mid-interval,
and inside fetches on a one-second read cycle, so a halt lands
within a second or two even mid-download; halted runs exit with
code 3. An optional Telegram-bot halt hook exists as a config
surface only (`telegram_halt`, off by default, **not implemented in
this build**) — the local halt is the shipped switch and never
depends on it. Mechanism and proofs: [SAFETY.md](SAFETY.md).

## Where the evidence lives

- `traces/demo-run.txt` — one full unattended run, captured verbatim.
- `tests/` — eight committed evidence tests (mid-flight kill,
  tamper, verify robustness, snapshot re-hash, removed-lines
  verdict, approve-under-halt, fetch guards, watch mode); run any of
  them with `python3 tests/test_<name>.py`.
- `audit.log` in the Arjun home — the append-only record of every
  run's events.
- [SAFETY.md](SAFETY.md) — guardrails, monitoring, kill switch, and
  audit trail, each mapped to its mechanism and test, plus known
  limits stated plainly.

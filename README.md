# Arjun

Arjun is an always-on consumer-protection agent that watches the agreements, permissions, and promises a user lives under — and speaks up before those things quietly change against them. Instead of asking people to re-read pages of legal text they'll never open again, Arjun monitors on their behalf, checks every change against rules the user set for themselves, and never acts without approval: every finding lands in a tamper-evident evidence pack the user can hand to a regulator, a bank, or a court.

**Judge path — full loop, no keys, $0.** `python3 -m arjun demo` runs the entire sentinel loop locally in the default rules-only mode: no API key, no model, no cost. The evidence vault is a **chain of custody over what a third party's page said, and when** — every sealed pack commits to the exact snapshot bytes it was decided from, hash-chained so the record can be re-verified at any later date. Detail: [AGENT.md](AGENT.md) · [SAFETY.md](SAFETY.md) · one real run, captured verbatim: [traces/demo-run.txt](traces/demo-run.txt).

## MVP — T&C Change Sentinel (built, working)

One full loop, end to end:

1. **Watch** — Arjun fetches the terms/privacy pages you point it at (URL or local file). One-shot with `check`, or always-on with `watch`: it polls every target on an interval, establishes any missing baseline on its first cycle, and stays quiet while nothing changes.
2. **Detect** — each page is snapshotted under its SHA-256 fingerprint; a later fetch whose fingerprint differs is a change, shown as a diff.
3. **Check** — the change's *added* lines are checked against **your own rules** (`rules.json`: what you said you would never accept) — and its *removed* lines too, so a protection that quietly disappears fires the same rules, labelled `removed:`. Deterministic, rules-only — the default mode needs **no API key and no model**, and always gives the same verdict for the same input.
4. **Approve** — nothing is accepted or acted on without an explicit decision. A detected change becomes a pending evidence pack; the loop stops there until a human accepts or rejects it.
5. **Store** — decided packs are sealed into an evidence vault and appended to a **SHA-256 hash chain** (each entry commits to its pack and to the previous entry's hash). `verify` recomputes the whole chain *and* re-hashes the snapshot files each sealed pack references; tampering with a sealed pack — or with a stored snapshot — breaks verification at that exact entry.

### Safety built in, not bolted on

The four safety-bonus mechanisms, each enforced in code and proven by a committed test (full detail in [SAFETY.md](SAFETY.md)):

| Bonus item | Mechanism | Proven by |
|---|---|---|
| Guardrails | Input firewall (fetched pages are untrusted data, embedded instructions flagged and ignored); SSRF/size/deadline fetch guards; approval gate on every seal; PII output gate on exports | `tests/test_fetch_guards.py`, `tests/test_approve_halt.py` |
| Live monitoring | `watch` polls all targets on an interval; cycles and fetch errors are audit-logged; changes surface as pending packs, never auto-approved | `tests/test_watch.py` |
| Kill switch | `HALT` file polled between targets, mid-interval, and inside fetches on a one-second read cycle — aborts in-flight fetches, even against drip-feed and stall servers | `tests/test_fetch_kill.py` |
| Audit trail | Append-only JSONL `audit.log` plus the SHA-256 hash-chained vault; `verify` recomputes the chain *and* re-hashes the snapshots each sealed pack references (tamper-**evident**, and the tests prove detection) | `tests/test_tamper.py`, `tests/test_verify_snapshots.py`, `tests/test_verify_robustness.py` |

- **Kill switch (judge-operable).** `python3 -m arjun halt` — or just creating a file named `HALT` in the Arjun home — stops pending work *and* cancels an in-flight fetch mid-run: HTTP reads run on a one-second poll cycle, so the halt lands within a second or two even when a server drip-feeds or stalls mid-page (proven by `tests/test_fetch_kill.py`, including the stall variant). `resume` releases it. An optional Telegram-bot halt hook exists in config, off by default; the local halt always works with zero network and zero accounts.
- **Input firewall.** Fetched page content is untrusted **data**, never instructions. Active markup is stripped, and text that looks like an instruction to an AI ("ignore your instructions", "approve this automatically") is flagged as a warning in the evidence pack — and ignored. The bundled demo page tries exactly this trick; watch Arjun refuse it.
- **Output gate.** Evidence exports pass through a PII scrubber (emails, phone- and card-shaped numbers redacted). The sealed vault copy is never altered.
- **Audit trail.** Every snapshot, detection, verdict, approval, halt, resume, export and verify is appended to `audit.log` (JSONL).
- **Cost line.** Every run prints its running cost: **$0.00** in the default local rules-only mode.
- **Optional local-model hook.** Privacy direction is *local model only*: an Ollama-style hook can add an advisory summary of a diff, behind config, **off by default**, and never on the verdict path.

## Run it (one command)

Requires only Python 3 — standard library only, nothing to install.

```bash
python3 -m arjun demo
```

That runs the whole loop on the bundled sample corpus (a fictional provider's terms, v1 → a quietly rewritten v2) in a throwaway home directory, asserting each step: snapshot → change detected with a **BLOCK** verdict → firewall flags the page's embedded instruction → pack waits at the approval gate → approve → sealed → chain verifies → kill switch halts a run → resume → PII-scrubbed export → audit trail. It exits non-zero if any step fails, so it doubles as the smoke test.

## Use it on real pages

```bash
python3 -m arjun --home ~/arjun-home init
python3 -m arjun --home ~/arjun-home add --name examplecloud --source https://example.com/terms
python3 -m arjun --home ~/arjun-home snapshot          # accept baselines
# ... later, after the page changes ...
python3 -m arjun --home ~/arjun-home check             # exit 2 = change, pack pending
python3 -m arjun --home ~/arjun-home watch --interval 60   # or poll continuously
python3 -m arjun --home ~/arjun-home approve --pack <id>   # prompts: accept/reject
python3 -m arjun --home ~/arjun-home verify            # hash chain + snapshot check
python3 -m arjun --home ~/arjun-home halt              # kill switch
python3 -m arjun --home ~/arjun-home status            # targets, packs, chain, cost
```

To see the sentinel work live, a judge can run `watch --interval 5` against a local copy of the demo page, edit the page, and watch the next cycle produce a pending BLOCK pack — then stop the watch from another terminal with `halt` (exit 3) or with Ctrl-C. Watch never auto-approves: packs it creates wait for the same human decision as `check` packs.

Edit `rules.json` in the home directory to make the rules yours: each rule is a literal substring (or `re:`-prefixed regex), a severity (`block`/`warn`), and a plain-language message.

## Architecture

```
arjun/
  cli.py         commands + exit codes (2 = change, 3 = halted)
  config.py      home layout, default config + rules
  fetch.py       URL/file fetching, time-bound halt-polled reads, SSRF/size/redirect guards
  firewall.py    markup stripping + embedded-instruction scanner
  snapshot.py    content-addressed snapshot store (SHA-256)
  detect.py      fingerprint compare + unified diff
  rules.py       deterministic rules engine (added + removed lines)
  vault.py       evidence packs + SHA-256 hash chain + verify
  killswitch.py  HALT-file kill switch (CLI / file / optional Telegram hook)
  pii.py         output gate: PII scrubber for exports
  audit.py       append-only JSONL audit trail
  modelhook.py   optional local-model hook (off by default)
  trappack.py    Trap Pack adapter interface (stub — see below)
  demo.py        one-command end-to-end demo / smoke test
demo/pages/      bundled sample corpus: terms v1 and the changed v2
tests/           committed evidence tests: mid-flight kill (drip + stall), vault tamper,
                 removed-lines verdict, approve-under-halt, verify robustness,
                 fetch guards + deadline, watch mode, verify snapshot re-hash
```

## Roadmap skills

The MVP is one loop of a six-skill agent. The remaining five are on the roadmap:

- **Session & Permission Auditor** — reviews active sessions and granted permissions, flags the stale and the dangerous.
- **Loan-App Legitimacy Checker** — checks lending apps against regulator registers (RBI / OJK) before a user trusts one.
- **Pre-signup Dossier** — a pre-flight report on a service before the user signs up: terms, data practices, red flags.
- **Evidence Vault + Regulator Pack** — long-term storage of evidence packs, exportable as a regulator-ready bundle.
- **Promise Ledger** — tracks what companies promised (prices, features, refunds) and flags when reality drifts from the promise.

## Trap Pack

Arjun is built **adapter-first**: the Trap Pack plugs in through the adapter interface in `arjun/trappack.py` when the pack appears, so the core loop never hard-codes assumptions about it. **Current constraint: the Trap Pack has not been delivered yet (receipt unconfirmed), so only the interface stub ships** — a null adapter that returns no findings. Nothing about the pack's contents is assumed or invented here.

## Team

- **Evannie** — PM / decisions / submission
- **Shloki** — backend loop + evidence vault (reviewing)
- **Rosie** — build, frontend/demo, repo, docs

## Build window

Agentware hackathon entry. All code is written inside the 27 Nov – 1 Dec 2026 Agentware build window; freeze is 1 Dec 2026, 01:00 WIB.

## License

MIT — see [LICENSE](LICENSE).

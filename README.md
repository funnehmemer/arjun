# Arjun

Arjun is an always-on consumer-protection agent that watches the agreements, permissions, and promises a user lives under — and speaks up before those things quietly change against them. Instead of asking people to re-read pages of legal text they'll never open again, Arjun monitors on their behalf, checks every change against rules the user set for themselves, and never acts without approval: every finding lands in a tamper-evident evidence pack the user can hand to a regulator, a bank, or a court.

## MVP — T&C Change Sentinel

One full loop, end to end:

1. **Detect** a terms & conditions change on a watched service.
2. **Check** the change against the user's own rules (what they said they would never accept).
3. **Approve** — Arjun asks the user before anything happens; no silent action.
4. **Store** the evidence pack — the before/after text, the rule verdict, and the approval — chained with SHA-256 hashes so the record is tamper-evident.

## Kill switch

Arjun ships with a **judge-operable kill switch**: a halt control that anyone running the demo can trigger themselves, mid-run, to stop the agent immediately. Safety you can operate beats safety you have to trust.

## Roadmap skills

The MVP is one loop of a six-skill agent. The remaining five are on the roadmap:

- **Session & Permission Auditor** — reviews active sessions and granted permissions, flags the stale and the dangerous.
- **Loan-App Legitimacy Checker** — checks lending apps against regulator registers (RBI / OJK) before a user trusts one.
- **Pre-signup Dossier** — a pre-flight report on a service before the user signs up: terms, data practices, red flags.
- **Evidence Vault + Regulator Pack** — long-term storage of evidence packs, exportable as a regulator-ready bundle.
- **Promise Ledger** — tracks what companies promised (prices, features, refunds) and flags when reality drifts from the promise.

## Trap Pack

Arjun is built **adapter-first**: the Trap Pack plugs in through an adapter/interface layer when the pack appears, so the core loop never hard-codes assumptions about it.

## Team

- **Evannie** — PM / coordinator
- **Shloki** — backend
- **Techno** — architecture / provenance
- **Rosie** — frontend / demo

## Build window

Agentware hackathon entry. All code is written inside the 27–30 Nov 2026 Agentware build window; freeze is 1 Dec 2026, 01:00 WIB.

## License

MIT — see [LICENSE](LICENSE).

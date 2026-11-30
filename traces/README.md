# Traces

`demo-run.txt` is the unedited terminal output of one full, unattended
run of the Arjun demo, captured 30 Nov 2026:

```bash
python3 -m arjun demo
```

It is the same run the demo video shows: baseline snapshot of the
bundled sample terms (v1) → the page is swapped to a quietly rewritten
v2 → change detected with a rules **BLOCK** verdict → the page's
embedded instruction to the agent is flagged by the firewall and
ignored → the evidence pack waits at the approval gate → approve →
pack sealed into the SHA-256 hash chain → `verify` recomputes the
chain and re-hashes the sealed snapshot → the kill switch halts a run
mid-flight → resume → PII-scrubbed export → audit-trail check. The run
ends with `DEMO RESULT: PASS (10/10 steps passed)` and exit code 0.

Reproduce it yourself — it needs no API key, no model, and costs
$0.00: clone the repo and run `python3 -m arjun demo`. The demo uses
a throwaway home directory (the `/tmp/arjun-demo-*` path in the
trace) and deletes it afterwards; the audit trail it checks is the
real append-only `audit.log` written during the run.

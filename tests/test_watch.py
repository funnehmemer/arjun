#!/usr/bin/env python3
"""Watch-mode test — committed evidence for REVIEW_PACKET.md.

A local fixture server serves the bundled terms v1 page. ``arjun
watch`` is started against it (1 s interval, bounded by
``--max-cycles`` so the test can never hang):

* cycle 1 must establish the v1 baseline (watch mode's first-cycle
  behaviour, exactly like ``snapshot``);
* the fixture then flips to the bundled v2 page — the quietly
  rewritten terms with the data-sale clause — and the next cycle
  must detect the change and create a *pending* evidence pack with
  a BLOCK verdict (watch never auto-approves: the vault chain must
  still be empty);
* further cycles must not spam duplicate packs for the same
  unapproved change;
* engaging the kill switch from a separate process must stop the
  watch with exit code 3.

The server is a loopback test fixture, so child processes run with
``ARJUN_ALLOW_PRIVATE=1`` (default runs refuse private/loopback URL
targets; local content normally belongs in explicit file paths).

Run:  python3 tests/test_watch.py
Exit: 0 = pass, 1 = fail.
"""
import glob
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V1 = os.path.join(REPO, "demo", "pages", "terms-v1.html")
V2 = os.path.join(REPO, "demo", "pages", "terms-v2.html")

with open(V1, "rb") as fh:
    V1_BYTES = fh.read()
with open(V2, "rb") as fh:
    V2_BYTES = fh.read()

STATE = {"body": V1_BYTES}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        body = STATE["body"]
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass


def expect(cond, label, detail=""):
    print("%s %s %s" % ("PASS" if cond else "FAIL", label, detail))
    if not cond:
        raise AssertionError(label + " " + detail)


def wait_for(predicate, timeout, label):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.2)
    raise AssertionError("timed out waiting for: %s" % label)


def run_cli(home, env, *argv):
    proc = subprocess.run(
        [sys.executable, "-m", "arjun", "--home", home, *argv],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stdout + proc.stderr


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        tmp = tempfile.mkdtemp(prefix="arjun-watchtest-")
        home = os.path.join(tmp, "home")
        env = dict(os.environ, ARJUN_ALLOW_PRIVATE="1")
        url = "http://127.0.0.1:%d/terms" % port

        rc, _ = run_cli(home, env, "init")
        expect(rc == 0, "init")
        rc, _ = run_cli(home, env, "add", "--name", "examplecloud",
                        "--source", url)
        expect(rc == 0, "add target")

        log_path = os.path.join(tmp, "watch.log")
        with open(log_path, "w", encoding="utf-8") as log:
            proc = subprocess.Popen(
                [sys.executable, "-m", "arjun", "--home", home,
                 "watch", "--interval", "1", "--max-cycles", "60"],
                cwd=REPO, env=env, stdout=log,
                stderr=subprocess.STDOUT, text=True)
            try:
                baseline = os.path.join(home, "snapshots",
                                        "examplecloud", "latest.json")
                wait_for(lambda: os.path.exists(baseline), 20,
                         "watch cycle 1 establishes the baseline")
                print("PASS watch cycle 1 established the v1 baseline")

                STATE["body"] = V2_BYTES
                pending_glob = os.path.join(home, "pending", "*.json")
                wait_for(lambda: len(glob.glob(pending_glob)) == 1,
                         30, "watch detects the v2 change")
                print("PASS watch detected the change on a later "
                      "cycle")

                pack_path = glob.glob(pending_glob)[0]
                with open(pack_path, encoding="utf-8") as fh:
                    pack = json.load(fh)
                expect(pack["overall_verdict"] == "BLOCK",
                       "pending pack verdict is BLOCK",
                       pack["overall_verdict"])
                expect(pack["status"] == "pending",
                       "pack is pending — watch never auto-approves")
                rc, out = run_cli(home, env, "verify")
                expect(rc == 0 and "0 sealed pack" in out,
                       "vault chain still empty — approval gate held")

                time.sleep(2.5)  # a few more cycles on the same change
                expect(len(glob.glob(pending_glob)) == 1,
                       "no duplicate packs for the unapproved change")

                rc, _ = run_cli(home, env, "halt")
                expect(rc == 0, "halt engaged from a separate process")
                rc = proc.wait(timeout=15)
            finally:
                if proc.poll() is None:
                    proc.kill()

        with open(log_path, encoding="utf-8") as fh:
            watch_out = fh.read()
        print("     watch exit code: %d (expected 3)" % rc)
        expect(rc == 3, "watch exits 3 when the kill switch lands")
        expect("CHANGE DETECTED" in watch_out
               and "verdict BLOCK" in watch_out,
               "watch printed the per-target verdict line")
        expect("HALTED" in watch_out, "watch printed HALTED")

        audit_path = os.path.join(home, "audit.log")
        with open(audit_path, encoding="utf-8") as fh:
            events = [json.loads(line)["event"]
                      for line in fh if line.strip()]
        for event in ("watch_start", "watch_cycle", "change_detected",
                      "run_halted"):
            expect(event in events, "audit records %s" % event)
        no_change = [e for e in
                     (json.loads(line) for line in
                      open(audit_path, encoding="utf-8") if line.strip())
                     if e["event"] == "watch_cycle" and e["changed"] == 0]
        expect(len(no_change) >= 1,
               "unchanged cycles are audited as no-change cycles")
    finally:
        server.shutdown()
    print("TEST RESULT: PASS (watch polls, detects, gates, halts)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

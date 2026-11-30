#!/usr/bin/env python3
"""Mid-flight kill-switch test — committed evidence for REVIEW_PACKET.md.

A local HTTP server drip-feeds a ~1 MB terms page over ~30 s.
``arjun snapshot`` is started against it; 1.0 s later a *separate*
process engages the kill switch (``arjun halt``). The in-flight
snapshot must abort with exit code 3 within a few seconds of the halt
— it must not wait for the fetch to finish.

Second variant: the server sends one partial chunk and then stalls
(no further bytes at all). The abort must still land within a few
seconds of the halt, proving the fetch poll is time-bound rather than
chunk-bound.

The server is a loopback test fixture, so child processes run with
``ARJUN_ALLOW_PRIVATE=1`` (default runs refuse private/loopback URL
targets; local content normally belongs in explicit file paths).

Run:  python3 tests/test_fetch_kill.py
Exit: 0 = pass, 1 = fail.
"""
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHUNK = 8192
DRIP_CHUNKS = 120          # 120 x 8 KiB = ~1 MB
DRIP_PAUSE = 0.25          # 120 x 0.25 s = ~30 s total fetch
ABORT_BOUND = 5.0          # seconds; abort must land well inside this


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def _send_head(self, total):
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(total))
        self.end_headers()

    def do_GET(self):
        try:
            if self.path == "/drip":
                self._send_head(CHUNK * DRIP_CHUNKS)
                block = b"x" * CHUNK
                for _ in range(DRIP_CHUNKS):
                    self.wfile.write(block)
                    self.wfile.flush()
                    time.sleep(DRIP_PAUSE)
            elif self.path == "/stall":
                self._send_head(CHUNK * DRIP_CHUNKS)
                self.wfile.write(b"x" * (CHUNK // 2))
                self.wfile.flush()
                time.sleep(30)  # partial chunk sent; then silence
            else:
                self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the client aborted mid-stream — that is the point


def run_cli(home, env, *argv):
    return subprocess.run(
        [sys.executable, "-m", "arjun", "--home", home, *argv],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=60)


def scenario(server_port, path, label):
    home = tempfile.mkdtemp(prefix="arjun-killtest-")
    env = dict(os.environ, ARJUN_ALLOW_PRIVATE="1")
    url = "http://127.0.0.1:%d%s" % (server_port, path)
    assert run_cli(home, env, "init").returncode == 0
    assert run_cli(home, env, "add", "--name", "t",
                   "--source", url).returncode == 0
    start = time.monotonic()
    proc = subprocess.Popen(
        [sys.executable, "-m", "arjun", "--home", home, "snapshot"],
        cwd=REPO, env=env, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True)
    time.sleep(1.0)
    halt_at = time.monotonic()
    assert run_cli(home, env, "halt").returncode == 0
    try:
        out, _ = proc.communicate(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        raise AssertionError("%s: snapshot did not abort within 30 s"
                             % label)
    abort_after_halt = time.monotonic() - halt_at
    total = time.monotonic() - start
    print("[%s] exit code: %d (expected 3)" % (label, proc.returncode))
    print("[%s] abort %.2f s after halt engaged (bound: %.1f s)"
          % (label, abort_after_halt, ABORT_BOUND))
    print("[%s] total elapsed %.2f s (full fetch would take ~30 s)"
          % (label, total))
    for line in out.splitlines():
        if "HALTED" in line:
            print("[%s] output: %s" % (label, line))
    assert proc.returncode == 3, "%s: expected exit 3, got %d" \
        % (label, proc.returncode)
    assert "HALTED" in out, "%s: no HALTED line in output" % label
    assert abort_after_halt < ABORT_BOUND, \
        "%s: abort took %.2f s after halt (bound %.1f s)" \
        % (label, abort_after_halt, ABORT_BOUND)
    print("[%s] PASS" % label)


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        scenario(port, "/drip", "drip-feed")
        scenario(port, "/stall", "stall-after-partial-chunk")
    finally:
        server.shutdown()
    print("TEST RESULT: PASS (kill lands mid-flight, drip + stall)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

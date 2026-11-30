#!/usr/bin/env python3
"""Fetch-guard test — committed evidence for REVIEW_PACKET.md.

Part A (CLI, guard override OFF): URL targets that are loopback,
private, link-local, ``localhost`` or IPv6-loopback literals must be
refused by ``arjun snapshot`` with ``ERROR:`` and exit 1 — before any
connection is attempted.

Part B (in-process, DNS faked deterministically): the guard also
fires on what a hostname *resolves to* —
  B1) a hostname resolving to a private address is refused;
  B2) a public URL that REDIRECTS to a loopback address is refused
      at the redirect, and the private target is never fetched;
  B3) an unresolvable hostname is NOT a guard refusal: the guard
      defers and the normal connection error (URLError) surfaces.
      This is the documented best-effort limit, proven rather than
      hidden.

Part C (in-process limits): the overall fetch deadline and the size
cap on local file reads —
  C1) a server that sends a partial chunk and then stalls forever is
      aborted by the overall deadline (MAX_FETCH_SECONDS, patched
      down for the test) even though HALT is never engaged;
  C2) a local file larger than MAX_BYTES is refused, proving the
      response cap applies to stream/file reads too.

Run:  python3 tests/test_fetch_guards.py
Exit: 0 = pass, 1 = fail.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from arjun import fetch as fetch_mod          # noqa: E402
from arjun.fetch import FetchError            # noqa: E402


def expect(cond, label, detail=""):
    print("%s %s %s" % ("PASS" if cond else "FAIL", label, detail))
    if not cond:
        raise AssertionError(label + " " + detail)


def clean_env():
    env = dict(os.environ)
    env.pop("ARJUN_ALLOW_PRIVATE", None)
    return env


def run_cli(home, *argv):
    proc = subprocess.run(
        [sys.executable, "-m", "arjun", "--home", home, *argv],
        cwd=REPO, env=clean_env(), capture_output=True, text=True,
        timeout=60)
    return proc.returncode, proc.stdout + proc.stderr


def part_a():
    refused = [
        ("http://127.0.0.1:9/terms", "loopback literal"),
        ("http://192.168.1.10/terms", "private literal"),
        ("http://169.254.169.254/terms", "link-local literal"),
        ("http://localhost:9/terms", "localhost"),
        ("http://[::1]:9/terms", "IPv6 loopback literal"),
    ]
    for url, label in refused:
        home = tempfile.mkdtemp(prefix="arjun-guards-")
        rc, _ = run_cli(home, "init")
        expect(rc == 0, "init (%s)" % label)
        rc, _ = run_cli(home, "add", "--name", "t", "--source", url)
        expect(rc == 0, "add target (%s)" % label)
        rc, out = run_cli(home, "snapshot", "--name", "t")
        print("     %s: %s" % (label, out.strip().splitlines()[0]
                               if out.strip() else "(no output)"))
        expect(rc == 1, "snapshot exits 1 (%s)" % label,
               "rc=%d" % rc)
        expect("ERROR:" in out and "refusing" in out,
               "clean ERROR refusal (%s)" % label)
        expect("Traceback" not in out, "no traceback (%s)" % label)


class FixtureHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    private_hits = []

    def log_message(self, *args):
        pass

    def do_GET(self):
        try:
            if self.path == "/start":
                port = self.server.server_address[1]
                self.send_response(302)
                self.send_header(
                    "Location", "http://127.0.0.1:%d/private" % port)
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif self.path == "/private":
                FixtureHandler.private_hits.append(self.path)
                body = b"secret loopback content"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/stall":
                body = b"x" * 4096
                self.send_response(200)
                self.send_header("Content-Length", str(10 * len(body)))
                self.end_headers()
                self.wfile.write(body)
                self.wfile.flush()
                time.sleep(30)  # partial body sent; then silence
            else:
                self.send_error(404)
        except (BrokenPipeError, ConnectionResetError):
            pass


def fake_addrinfo(mapping):
    """mapping(host, port) -> ip string, or raise gaierror."""
    def fake(host, port, family=0, type=0, proto=0, flags=0):
        ip = mapping(host, port)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "",
                 (ip, port if isinstance(port, int) else 0))]
    return fake


def part_b():
    home = tempfile.mkdtemp(prefix="arjun-guards-home-")
    real_getaddrinfo = socket.getaddrinfo
    os.environ.pop("ARJUN_ALLOW_PRIVATE", None)
    for var in ("http_proxy", "https_proxy", "HTTP_PROXY",
                "HTTPS_PROXY"):
        os.environ.pop(var, None)
    try:
        # B1) hostname resolving to a private address is refused.
        socket.getaddrinfo = fake_addrinfo(
            lambda host, port: "192.168.1.5")
        try:
            fetch_mod.fetch("http://internal.example.test/terms", home)
            raise AssertionError("B1: fetch was not refused")
        except FetchError as exc:
            print("     B1 refusal: %s" % exc)
            expect("non-public" in str(exc),
                   "B1 hostname-to-private refused by the DNS guard")

        # B2) redirect from a public URL to loopback is refused.
        server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
        server.daemon_threads = True
        port = server.server_address[1]
        threading.Thread(target=server.serve_forever,
                         daemon=True).start()
        try:
            def mapping(host, p, _port=port):
                # Guard lookups pass port=None -> answer with a public
                # IP so the entry URL passes; connection lookups pass
                # the real port -> land on the loopback fixture.
                if p is None:
                    return "93.184.216.34"
                return "127.0.0.1"
            socket.getaddrinfo = fake_addrinfo(mapping)
            try:
                fetch_mod.fetch(
                    "http://entry.example.test:%d/start" % port, home)
                raise AssertionError("B2: redirect was not refused")
            except FetchError as exc:
                print("     B2 refusal: %s" % exc)
                expect("non-public" in str(exc),
                       "B2 redirect-to-loopback refused by the guard")
            expect(FixtureHandler.private_hits == [],
                   "B2 private target was never fetched")
        finally:
            server.shutdown()

        # B3) unresolvable host: guard defers, URLError surfaces.
        def boom(host, port, family=0, type=0, proto=0, flags=0):
            raise socket.gaierror(-2, "Name or service not known")
        socket.getaddrinfo = boom
        try:
            fetch_mod.fetch("http://nonexistent.example.test/terms",
                            home)
            raise AssertionError("B3: fetch unexpectedly succeeded")
        except FetchError:
            raise AssertionError(
                "B3: guard refused an unresolvable host instead of "
                "deferring to the connection error")
        except urllib.error.URLError as exc:
            print("     B3 surfaced: URLError (%s)" % exc.reason)
            expect(True, "B3 unresolvable host proceeds to a normal "
                         "connection error (documented limit)")
    finally:
        socket.getaddrinfo = real_getaddrinfo


def part_c():
    home = tempfile.mkdtemp(prefix="arjun-limits-home-")

    # C1) stall server + short deadline, HALT never engaged.
    server = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    server.daemon_threads = True
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real_deadline = fetch_mod.MAX_FETCH_SECONDS
    os.environ["ARJUN_ALLOW_PRIVATE"] = "1"  # loopback fixture only
    try:
        fetch_mod.MAX_FETCH_SECONDS = 1.5
        start = time.monotonic()
        try:
            fetch_mod.fetch("http://127.0.0.1:%d/stall" % port, home)
            raise AssertionError("C1: stalled fetch was not aborted")
        except FetchError as exc:
            elapsed = time.monotonic() - start
            print("     C1 abort: %s" % exc)
            print("     C1 elapsed: %.2f s (patched deadline 1.5 s)"
                  % elapsed)
            expect("overall deadline" in str(exc),
                   "C1 stalled fetch aborted by the overall deadline")
            expect(elapsed < 10.0,
                   "C1 abort landed shortly after the deadline",
                   "elapsed=%.2f" % elapsed)
    finally:
        fetch_mod.MAX_FETCH_SECONDS = real_deadline
        os.environ.pop("ARJUN_ALLOW_PRIVATE", None)
        server.shutdown()

    # C2) local file larger than MAX_BYTES is refused.
    big = os.path.join(home, "big.html")
    with open(big, "wb") as fh:
        fh.write(b"x" * (fetch_mod.MAX_BYTES + 1))
    try:
        fetch_mod.fetch(big, home)
        raise AssertionError("C2: oversized file was not refused")
    except FetchError as exc:
        print("     C2 refusal: %s" % exc)
        expect("exceeds" in str(exc),
               "C2 size cap applies to local file reads")


def main():
    part_a()
    part_b()
    part_c()
    print("TEST RESULT: PASS (fetch guards refuse non-public targets; "
          "deadline + stream cap enforced)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

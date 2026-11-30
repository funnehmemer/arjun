"""Fetching watched sources — with a kill switch inside the read loop.

A source is either an http(s) URL or a local file path (the demo corpus
and offline judging use local files).

HTTP reads are *time-bound*, not chunk-bound: the socket timeout is one
second and the body is consumed with single-receive reads, so when a
server drip-feeds or stalls mid-body the loop still wakes about once a
second, polls the HALT file, and aborts within a second or two of the
kill switch engaging — it never waits for a full chunk to arrive or for
a long socket timeout to expire. Local files are read in chunks with a
HALT poll between chunks (a local read cannot stall on a network).

Basic fetch guards (SSRF / resource limits):

* URL targets that are private, loopback, link-local, reserved or
  multicast IPs — written literally or reached by DNS resolution — are
  refused. Local content belongs in explicit local file paths. (The
  committed kill-switch test sets ``ARJUN_ALLOW_PRIVATE=1`` to use its
  loopback test fixture; default runs refuse.)
* Responses are capped at ``MAX_BYTES``; more than that is an error.
* Redirects are capped at ``MAX_REDIRECTS``, and every redirect target
  passes the same IP guard.
"""
import ipaddress
import os
import socket
import urllib.parse
import urllib.request

from .killswitch import check_halt

CHUNK = 8192
POLL_TIMEOUT = 1.0            # seconds per socket read attempt
MAX_BYTES = 5 * 1024 * 1024   # 5 MiB response cap
MAX_REDIRECTS = 5


class FetchError(Exception):
    """A fetch was refused by a guard or exceeded a limit."""


def _ip_blocked(ip_text: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_text)
    except ValueError:
        return False
    return (ip.is_private or ip.is_loopback or ip.is_link_local
            or ip.is_reserved or ip.is_multicast or ip.is_unspecified)


def _guard_url(url: str) -> None:
    """Refuse URL targets that point at non-public addresses."""
    if os.environ.get("ARJUN_ALLOW_PRIVATE") == "1":
        return
    host = urllib.parse.urlparse(url).hostname
    if not host:
        raise FetchError("cannot parse a host from %s" % url)
    if host.lower() == "localhost":
        raise FetchError(
            "refusing localhost target %s — local content belongs in "
            "an explicit file path" % url)
    try:
        ipaddress.ip_address(host)
        candidates = [host]
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except (socket.gaierror, UnicodeError):
            return  # unresolvable here; urlopen surfaces the error
        candidates = sorted({info[4][0] for info in infos})
    for candidate in candidates:
        if _ip_blocked(candidate):
            raise FetchError(
                "refusing %s — host %s maps to non-public address %s"
                % (url, host, candidate))


class _GuardedRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Cap redirects and run the IP guard on every redirect target."""

    def __init__(self):
        self._count = 0

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self._count += 1
        if self._count > MAX_REDIRECTS:
            raise FetchError("refusing %s — more than %d redirects"
                             % (req.full_url, MAX_REDIRECTS))
        _guard_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers,
                                        newurl)


def _read_http(resp, home: str, where: str) -> bytes:
    """Read an HTTP body one receive at a time, polling HALT on stalls.

    ``read1`` returns after at most one socket receive, and the socket
    timeout is POLL_TIMEOUT, so a server that sends a partial chunk and
    then stalls wakes this loop about once a second instead of trapping
    it inside a blocking read.
    """
    chunks = []
    total = 0
    while True:
        check_halt(home, where)
        try:
            data = resp.read1(CHUNK)
        except (socket.timeout, TimeoutError):
            continue  # stalled or slow server: loop back, poll HALT
        if not data:
            break
        chunks.append(data)
        total += len(data)
        if total > MAX_BYTES:
            raise FetchError("refusing %s — response exceeds %d bytes"
                             % (where, MAX_BYTES))
    return b"".join(chunks)


def _read_stream(stream, home: str, where: str) -> bytes:
    chunks = []
    while True:
        check_halt(home, where)
        data = stream.read(CHUNK)
        if not data:
            break
        chunks.append(data)
    return b"".join(chunks)


def fetch(source: str, home: str) -> str:
    """Fetch a source and return its decoded text.

    Raises Halted (kill switch) or FetchError (guard refusal / limit).
    """
    check_halt(home, "fetch of %s" % source)
    if source.startswith(("http://", "https://")):
        _guard_url(source)
        req = urllib.request.Request(
            source, headers={"User-Agent": "Arjun-Sentinel/0.1"})
        opener = urllib.request.build_opener(_GuardedRedirectHandler())
        with opener.open(req, timeout=POLL_TIMEOUT) as resp:
            raw = _read_http(resp, home, "fetch of %s" % source)
    else:
        path = source if os.path.isabs(source) else os.path.abspath(source)
        with open(path, "rb") as fh:
            raw = _read_stream(fh, home, "fetch of %s" % source)
    return raw.decode("utf-8", errors="replace")

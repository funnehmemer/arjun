"""Fetching watched sources — with a kill switch inside the read loop.

A source is either an http(s) URL or a local file path (the demo corpus
and offline judging use local files). Reads happen in chunks and the
HALT file is polled between chunks, so engaging the kill switch cancels
an in-flight fetch mid-run instead of waiting for it to finish.
"""
import os
import urllib.request

from .killswitch import check_halt

CHUNK = 8192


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
    """Fetch a source and return its decoded text. Raises Halted."""
    check_halt(home, "fetch of %s" % source)
    if source.startswith(("http://", "https://")):
        req = urllib.request.Request(
            source, headers={"User-Agent": "Arjun-Sentinel/0.1"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = _read_stream(resp, home, "fetch of %s" % source)
    else:
        path = source if os.path.isabs(source) else os.path.abspath(source)
        with open(path, "rb") as fh:
            raw = _read_stream(fh, home, "fetch of %s" % source)
    return raw.decode("utf-8", errors="replace")

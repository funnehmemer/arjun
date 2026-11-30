"""Snapshot store.

Snapshots are content-addressed: the cleaned text of a page is stored
under its SHA-256 fingerprint, and a per-target ``latest.json`` pointer
records which fingerprint is the accepted baseline. Detection is then a
fingerprint comparison — cheap, deterministic, and auditable.
"""
import hashlib
import json
import os


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _target_dir(store: str, name: str) -> str:
    path = os.path.join(store, name)
    os.makedirs(path, exist_ok=True)
    return path


def save_snapshot(store: str, name: str, text: str) -> str:
    fp = fingerprint(text)
    tdir = _target_dir(store, name)
    dest = os.path.join(tdir, fp + ".txt")
    if not os.path.exists(dest):
        with open(dest, "w", encoding="utf-8") as fh:
            fh.write(text)
    return fp


def set_baseline(store: str, name: str, fp: str, source: str) -> None:
    tdir = _target_dir(store, name)
    with open(os.path.join(tdir, "latest.json"), "w", encoding="utf-8") as fh:
        json.dump({"fingerprint": fp, "source": source}, fh, indent=2)


def get_baseline(store: str, name: str):
    path = os.path.join(store, name, "latest.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_snapshot(store: str, name: str, fp: str):
    path = os.path.join(store, name, fp + ".txt")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return fh.read()

"""Configuration for an Arjun home directory.

Layout of a home directory (created by ``arjun init``)::

    config.json     watched targets + settings
    rules.json      the user's own rules (deterministic checks)
    snapshots/      content-addressed snapshot store
    vault/          sealed evidence packs + hash chain
    pending/        packs waiting for an approval decision
    audit.log       append-only audit trail
    HALT            kill-switch file (present = halted)

Rules-only deterministic mode is the default and needs no API key and
no model. The optional local-model hook is config-gated and off by
default (privacy direction: local model only, decided by the user).
"""
import json
import os

DEFAULT_CONFIG = {
    "version": 1,
    "mode": "rules-only",            # deterministic; no model involved
    "model_hook": {
        "enabled": False,            # optional local model (e.g. Ollama)
        "provider": "ollama",
        "endpoint": "http://127.0.0.1:11434",
        "model": "llama3.1",
    },
    "telegram_halt": {
        "enabled": False,            # optional remote halt hook
    },
    "trappack": {
        "enabled": False,            # adapter stub; pack not yet delivered
    },
    "targets": [],                   # [{"name": ..., "source": url-or-path}]
}

DEFAULT_RULES = {
    "version": 1,
    "rules": [
        {
            "id": "no-data-sale",
            "severity": "block",
            "match": "sell your personal data",
            "message": "Service claims the right to sell personal data.",
        },
        {
            "id": "no-forced-arbitration",
            "severity": "block",
            "match": "binding arbitration",
            "message": "Disputes forced into binding arbitration.",
        },
        {
            "id": "warn-silent-changes",
            "severity": "warn",
            "match": "change these terms at any time",
            "message": "Service may change terms at any time.",
        },
        {
            "id": "warn-location-sharing",
            "severity": "warn",
            "match": "share your precise location",
            "message": "Precise location may be shared.",
        },
    ],
}

SUBDIRS = ("snapshots", "vault", "pending")


def home_paths(home: str) -> dict:
    return {
        "home": home,
        "config": os.path.join(home, "config.json"),
        "rules": os.path.join(home, "rules.json"),
        "snapshots": os.path.join(home, "snapshots"),
        "vault": os.path.join(home, "vault"),
        "pending": os.path.join(home, "pending"),
        "chain": os.path.join(home, "vault", "chain.jsonl"),
    }


def init_home(home: str) -> dict:
    paths = home_paths(home)
    os.makedirs(home, exist_ok=True)
    for sub in SUBDIRS:
        os.makedirs(os.path.join(home, sub), exist_ok=True)
    if not os.path.exists(paths["config"]):
        with open(paths["config"], "w", encoding="utf-8") as fh:
            json.dump(DEFAULT_CONFIG, fh, indent=2)
    if not os.path.exists(paths["rules"]):
        with open(paths["rules"], "w", encoding="utf-8") as fh:
            json.dump(DEFAULT_RULES, fh, indent=2)
    return paths


def load_json(path: str):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, sort_keys=True)

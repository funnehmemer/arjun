"""Optional local-model hook — OFF by default.

Privacy direction (user decision): if a model is ever used, it is a
LOCAL model. This hook exists so a local endpoint (e.g. Ollama) can add
an advisory summary of a diff. It is never on the verdict path: rule
verdicts stay deterministic, and with ``model_hook.enabled`` false (the
default) nothing here is imported into a run at all — the full demo
runs with no API key and no model.
"""
import json
import urllib.request


def summarize_diff(config: dict, diff_lines) -> str:
    """Ask the configured local model for an advisory summary.

    Only called when config enables the hook. Returns plain text; the
    caller stores it as advisory material, never as a verdict.
    """
    hook = config.get("model_hook", {})
    if not hook.get("enabled"):
        raise RuntimeError("model hook is disabled")
    endpoint = hook.get("endpoint", "http://127.0.0.1:11434")
    payload = {
        "model": hook.get("model", "llama3.1"),
        "prompt": ("Summarize this terms-and-conditions change in two "
                   "sentences for the account holder:\n\n"
                   + "\n".join(diff_lines)[:6000]),
        "stream": False,
    }
    req = urllib.request.Request(
        endpoint.rstrip("/") + "/api/generate",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8")).get("response", "")

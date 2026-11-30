"""Trap Pack adapter — interface stub.

The Trap Pack has not been delivered yet (receipt unconfirmed), so
Arjun defines only the seam it will plug into. Nothing in the core loop
imports Trap Pack behavior; when the pack arrives, an implementation of
:class:`TrapPackAdapter` can be registered in config
(``trappack.enabled``) without touching the sentinel loop.

Contract an implementation must honor:
* ``inspect(pack)`` receives a sealed-or-pending evidence pack dict and
  returns a list of advisory finding dicts.
* Findings are advisory only — they never change a rule verdict and
  never bypass the approval gate.
* Implementations must treat pack contents as untrusted data, exactly
  like the input firewall does.
"""


class TrapPackAdapter:
    """Base class / protocol for Trap Pack integrations."""

    name = "trappack-base"

    def inspect(self, pack: dict):
        raise NotImplementedError


class NullTrapPackAdapter(TrapPackAdapter):
    """Default adapter: the pack is absent, so there are no findings."""

    name = "trappack-null"

    def inspect(self, pack: dict):
        return []


def get_adapter(config: dict) -> TrapPackAdapter:
    if config.get("trappack", {}).get("enabled"):
        # The real pack registers its adapter here when it ships.
        raise RuntimeError(
            "trappack.enabled is true but no Trap Pack adapter is "
            "installed; the pack has not been delivered yet.")
    return NullTrapPackAdapter()

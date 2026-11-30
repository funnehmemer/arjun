"""Kill switch — judge-operable halt.

The halt is deliberately dumb and physical: a file named ``HALT`` in the
Arjun home directory. Anyone who can see the folder can trigger it
(``arjun halt``, or just ``touch HALT``). Every long-running operation
polls :func:`check_halt` — between watched targets and *inside* fetches,
between read chunks — and aborts cleanly the moment the file appears.

An optional Telegram-bot halt hook can be wired in through config
(``telegram_halt``); it is OFF by default and never required: the local
file always works with zero network and zero accounts.
"""
import os

HALT_FILENAME = "HALT"


class Halted(Exception):
    """Raised inside an operation when the kill switch fires."""


def halt_path(home: str) -> str:
    return os.path.join(home, HALT_FILENAME)


def is_halted(home: str) -> bool:
    return os.path.exists(halt_path(home))


def check_halt(home: str, where: str = "") -> None:
    if is_halted(home):
        raise Halted("kill switch active (HALT file present)%s"
                     % (" during " + where if where else ""))


def engage(home: str, reason: str = "") -> str:
    path = halt_path(home)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(reason or "halted by operator")
    return path


def release(home: str) -> bool:
    path = halt_path(home)
    if os.path.exists(path):
        os.remove(path)
        return True
    return False

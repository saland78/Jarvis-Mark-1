"""Orario di Roma condiviso fra dialogo, voce, scrivania e bozze."""
from datetime import datetime
from zoneinfo import ZoneInfo

ROMA = ZoneInfo("Europe/Rome")
FASCE = ((0, "Buonasera"), (5, "Buongiorno"), (13, "Buon pomeriggio"), (18, "Buonasera"))


def formula(ora=None):
    if ora is None:
        ora = datetime.now(ROMA)
    elif ora.tzinfo is not None:
        ora = ora.astimezone(ROMA)
    return next(saluto for inizio, saluto in reversed(FASCE) if ora.hour >= inizio)


"""Filing-cycle calendar math for the FCC semiannual data collections.

BDC availability and Form 477 subscription data share as-of dates and
deadlines: data as of June 30 is due September 1; data as of December 31 is
due March 1 of the following year.
"""

from datetime import date
from pathlib import Path

import yaml


def cycle_for(today: date) -> dict:
    """The cycle whose filing window contains (or most recently opened
    before) `today`: the latest as-of date that has already passed."""
    if today >= date(today.year, 6, 30):
        as_of = date(today.year, 6, 30)
        due = date(today.year, 9, 1)
    else:
        as_of = date(today.year - 1, 12, 31)
        due = date(today.year, 3, 1)
    return {"as_of": as_of.isoformat(), "due": due.isoformat(),
            "days_left": (due - today).days}


def next_cycles(today: date, count: int = 4) -> list:
    """Upcoming (as_of, due) pairs, starting with the current cycle."""
    cycles = []
    year = today.year - 1
    while len(cycles) < count:
        for as_of, due in ((date(year, 6, 30), date(year, 9, 1)),
                           (date(year, 12, 31), date(year + 1, 3, 1))):
            if due >= today and len(cycles) < count:
                cycles.append({"as_of": as_of.isoformat(),
                               "due": due.isoformat(),
                               "days_left": (due - today).days})
        year += 1
    return cycles


def load_obligations(path: str | Path) -> list:
    path = Path(path)
    if not path.exists():
        return []
    with open(path) as f:
        data = yaml.safe_load(f) or {}
    return data.get("obligations") or []


def obligation_deadlines(obligations: list, today: date) -> list:
    """Next due date per obligation, sorted soonest-first."""
    out = []
    current = cycle_for(today)
    upcoming_due = (current["due"] if current["days_left"] >= 0
                    else next_cycles(today, 1)[0]["due"])
    for ob in obligations:
        if ob.get("cadence") == "semiannual":
            due = upcoming_due
        elif ob.get("cadence") == "annual":
            month, day = int(ob.get("month", 12)), int(ob.get("day", 31))
            due_date = date(today.year, month, day)
            if due_date < today:
                due_date = date(today.year + 1, month, day)
            due = due_date.isoformat()
        else:
            continue
        out.append({"id": ob.get("id"), "name": ob.get("name"),
                    "due": due, "compiled": bool(ob.get("compiled")),
                    "url": ob.get("url"),
                    "days_left": (date.fromisoformat(due) - today).days})
    return sorted(out, key=lambda o: o["due"])

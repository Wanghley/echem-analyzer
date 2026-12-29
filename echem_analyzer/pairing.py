"""A folder often holds one measurement twice: PSTrace's CSV export and the session it came from (no Qt).

Two files with the same name are compared curve by curve.  When one holds everything the other does, only the fuller one
is loaded; when each holds something of its own, both are.  Files the user picks by hand never come through here.
"""
from __future__ import annotations

from typing import Optional

import numpy as np

from .dataqc import _same_numbers
from .models import Curve, DataFile

# What a session knows about a run and a CSV export does not.
_METHOD_KEYS = ("E", "dt", "scan_rate", "e_begin", "e_vtx1", "e_vtx2", "e_step", "method_id", "device", "notes")


def _starts(short: Curve, long: Curve) -> bool:
    """``short`` is the start of ``long``, allowing for the few points PSTrace smooths in one and not the other."""
    n = short.n
    if not n or n > long.n:
        return False
    return (np.allclose(short.x, long.x[:n], rtol=0, atol=1e-6)
            and float(np.mean(np.isclose(short.y, long.y[:n], rtol=1e-6, atol=1e-9))) >= 0.9)


def _holds(big: Curve, small: Curve) -> bool:
    if big.kind != small.kind:
        return False
    if _same_numbers(big, small):
        return True
    return ("recovered" in small.meta or "recovered" in big.meta) and _starts(small, big)


def _match(big: DataFile, small: DataFile) -> Optional[dict[int, Curve]]:
    """For every curve of ``small`` (by position) the curve of ``big`` that holds it, or None if one is not in ``big``."""
    found: dict[int, Curve] = {}
    free = list(big.curves)
    for k, c in enumerate(small.curves):
        other = next((o for o in free if _same_numbers(o, c)), None) or next((o for o in free if _holds(o, c)), None)
        if other is None:
            return None
        free.remove(other)
        found[k] = other
    return found


def _choose(session: DataFile, table: DataFile) -> Optional[tuple[DataFile, DataFile]]:
    """(file to load, file to leave out), or None to load both."""
    session_in_table = _match(table, session)
    table_in_session = _match(session, table)
    damaged = any("recovered" in c.meta for c in session.curves)
    if session_in_table is not None and (damaged or table_in_session is None):
        for k, holder in session_in_table.items():
            for key in _METHOD_KEYS:
                if key in session.curves[k].meta:
                    holder.meta.setdefault(key, session.curves[k].meta[key])
        return table, session
    if table_in_session is not None:
        return session, table
    return None


def choose(files: list[DataFile]) -> tuple[list[DataFile], list[str]]:
    """The files of one folder to load, and a line for each one left out."""
    groups: dict[str, list[DataFile]] = {}
    for f in files:
        if f.fmt in ("csv", "pssession"):
            groups.setdefault(f.path.stem.casefold(), []).append(f)
    skipped: list[DataFile] = []
    notes: list[str] = []
    for group in groups.values():
        if sorted(f.fmt for f in group) != ["csv", "pssession"]:
            continue
        session, table = sorted(group, key=lambda f: f.fmt != "pssession")
        picked = _choose(session, table)
        if picked is None:
            continue
        kept, left = picked
        skipped.append(left)
        why = " (the session file ends early)" if left.warnings else ""
        notes.append(f"Left out {left.name}{why}: {kept.name} holds the same measurements.")
    return [f for f in files if not any(f is s for s in skipped)], notes

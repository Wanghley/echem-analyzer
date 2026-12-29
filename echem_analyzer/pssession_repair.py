"""Recover what is left of a PSTrace session file that was cut off before its end (no Qt).

A ``.pssession`` is one long JSON document.  A copy or a cloud sync that stops early leaves it without its closing
brackets, and no JSON parser will read any of it.  :func:`salvage` cuts the text after the last value that is complete,
closes what was still open, and then completes the one run the cut went through from the raw data block PSTrace stores
beside the plotted curve.  Nothing is invented: a point is either in the file or reported as missing.

Only files that *end early* are repaired.  Damage in the middle (brackets that do not match) is refused.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

_STRING_OR_BRACKET = re.compile(r'"(?:[^"\\]|\\.)*"|["{}\[\]]', re.S)
_METHOD_BY_TITLE = (("chronoamperometry", "ad"), ("cyclic voltammetry", "cv"))
_TIME, _POTENTIAL, _CURRENT = 0, 1, 2                  # PalmSens ArrayType
_AGREE = 0.8               # PSTrace replaces a few noisy points of a plotted curve with the mean of their neighbours


class Unrepairable(ValueError):
    """The text is not a session that was merely cut short."""


@dataclass
class Salvage:
    doc: dict
    run_titles: list[str] = field(default_factory=list)          # runs with something recovered, in file order
    lost_title: str = ""                                          # a run that had started but has nothing to show
    short_title: str = ""                                         # a recovered run that is not all there


def _cut_point(text: str) -> tuple[int, str]:
    """(end of the last complete object or array, brackets still open there).  Raises if the brackets do not match."""
    stack: list[str] = []
    best: Optional[tuple[int, str]] = None
    for m in _STRING_OR_BRACKET.finditer(text):
        tok = m.group()
        if tok[0] == '"':
            if len(tok) == 1:                      # an opening quote with no end: the text stops inside a string
                break
            continue
        if tok in "{[":
            stack.append(tok)
            continue
        if not stack or (stack[-1] == "{") != (tok == "}"):
            raise Unrepairable("brackets do not match")
        stack.pop()
        if not stack:
            raise Unrepairable("the document is complete but cannot be read")
        best = (m.end(), "".join(stack))
    if best is None:
        raise Unrepairable("nothing complete before the end")
    return best


def _close(text: str) -> tuple[dict, set[int], str]:
    """The document with the open containers closed, the ids of those containers, and the text that was thrown away."""
    end, stack = _cut_point(text)
    closing = "".join("}" if c == "{" else "]" for c in reversed(stack))
    try:
        doc = json.loads(text[:end] + closing)
    except ValueError as exc:
        raise Unrepairable(str(exc)) from exc
    open_ids, node = {id(doc)}, doc
    for _ in stack[1:]:                            # the containers that were still open are the chain of last values
        node = node[-1] if isinstance(node, list) else node[next(reversed(node))]
        open_ids.add(id(node))
    return doc, open_ids, text[end:]


def salvage(text: str) -> Salvage:
    """Repair a cut-off session.  ``text`` is the decoded file without a byte-order mark."""
    text = text.rstrip("\0 \r\n\t﻿")
    if not text.startswith("{"):
        raise Unrepairable("not a JSON document")
    doc, open_ids, tail = _close(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("Measurements"), list):
        raise Unrepairable("no list of measurements")
    out = Salvage(doc)
    meas_list = doc["Measurements"]
    cut_meas = meas_list[-1] if meas_list and id(meas_list[-1]) in open_ids else None
    if cut_meas is not None:
        raw_open = id((cut_meas.get("DataSet") or {}).get("Values")) in open_ids
        _complete(cut_meas, open_ids)
        if raw_open or any(c.get("_recovered", {}).get("missing") or c.get("_recovered", {}).get("length_unknown")
                           for c in cut_meas.get("Curves") or []):
            out.short_title = str(cut_meas.get("Title", ""))
        if not cut_meas.get("Curves") and not cut_meas.get("EISDataList"):
            out.lost_title = str(cut_meas.get("Title", ""))
            meas_list.pop()
            out.short_title = ""
    started = re.search(r'\{"Title":"((?:[^"\\]|\\.)*)","TimeStamp"', tail)
    if started:                                    # a later run began but nothing of it is complete
        out.lost_title = started.group(1)
    out.run_titles = [str(m.get("Title", "")) for m in meas_list if m.get("Curves") or m.get("EISDataList")]
    if not out.run_titles:
        raise Unrepairable("no run is complete enough to read")
    return out


# --------------------------------------------------------------------------- the run that was cut

def _values(arr: Optional[dict]) -> np.ndarray:
    return np.asarray([v["V"] for v in (arr or {}).get("DataValues", []) if isinstance(v, dict) and "V" in v], float)


def _dataset(meas: dict) -> dict[tuple[int, str], dict]:
    """The raw arrays that carry a unit, keyed by (ArrayType, description)."""
    found: dict[tuple[int, str], dict] = {}
    for arr in (meas.get("DataSet") or {}).get("Values") or []:
        if arr.get("Unit") and arr.get("DataValues"):
            found[(arr.get("ArrayType"), str(arr.get("Description", "")).lower())] = arr
    return found


def _method_id(meas: dict) -> str:
    m = re.search(r"(?m)^METHOD_ID=([^\r\n]*)", meas.get("Method") or "")
    if m:
        return m.group(1).strip().lower()
    title = str(meas.get("Title", "")).lower()
    return next((mid for words, mid in _METHOD_BY_TITLE if title.startswith(words)), "")


def _array(source: dict, values: np.ndarray) -> dict:
    return {**source, "DataValues": [{"V": float(v)} for v in values]}


def _merge(plotted: np.ndarray, raw: np.ndarray) -> Optional[np.ndarray]:
    """The plotted points followed by the raw ones after them, or None when the two are not the same measurement."""
    n = len(plotted)
    if n > len(raw):
        return None
    if n and np.mean(np.isclose(plotted, raw[:n], rtol=1e-6, atol=1e-9)) < _AGREE:
        return None
    return np.r_[plotted, raw[n:]]


def _mark(curve: dict, restored: int, missing: int, expected: Optional[int], inferred: bool = False) -> None:
    if expected and not (restored or missing or inferred):
        return                                             # everything this curve should hold is there
    curve["_recovered"] = {"restored": int(restored), "missing": int(missing) if expected else 0,
                           "expected": int(expected) if expected else None, "inferred": bool(inferred),
                           "length_unknown": not expected}


def _complete(meas: dict, open_ids: set[int]) -> None:
    """Fill the cut run's curves from its raw data, or say what is missing."""
    mid, data = _method_id(meas), _dataset(meas)
    curves = meas.get("Curves") or []
    curves_open = "Curves" not in meas or id(meas.get("Curves")) in open_ids
    inferred = not meas.get("Method")
    if mid == "ad":
        built = _complete_ca(meas, curves, curves_open, data, open_ids)
    elif mid == "cv":
        built = _complete_cv(meas, curves, curves_open, data, open_ids)
    else:
        built = [c for c in curves if _usable(c)]
        for c in built:
            if id(c) in open_ids:
                _mark(c, 0, 0, None)
    meas["Curves"] = built
    if inferred and built:
        meas["Method"] = _inferred_method(mid, data)
        for c in built:
            c.setdefault("_recovered", {"restored": 0, "missing": 0, "expected": None, "length_unknown": False})
            c["_recovered"]["inferred"] = True


def _usable(curve: dict) -> bool:
    return bool(_values(curve.get("XAxisDataArray")).size and _values(curve.get("YAxisDataArray")).size)


def _complete_ca(meas, curves, curves_open, data, open_ids) -> list[dict]:
    time, current = data.get((_TIME, "time")), data.get((_CURRENT, "current"))
    expected = len(_values(time)) if time is not None and id(time.get("DataValues")) not in open_ids else None
    curve = curves[0] if curves else None
    if curve is not None and id(curve) not in open_ids:
        return curves                                      # written completely
    plotted_x = _values((curve or {}).get("XAxisDataArray"))
    plotted_y = _values((curve or {}).get("YAxisDataArray"))
    n_plot = min(len(plotted_x), len(plotted_y))
    merged = None
    if time is not None and current is not None:
        t, i = _values(time), _values(current)
        n = min(len(t), len(i))
        if n > n_plot and np.allclose(plotted_x[:n_plot], t[:n_plot], rtol=0, atol=1e-6):
            y = _merge(plotted_y[:n_plot], i[:n])
            if y is not None:
                merged = (t[:n], y)
    if merged is None:
        if not n_plot:
            return []
        _mark(curve, 0, (expected or n_plot) - n_plot, expected)
        return [curve]
    t, y = merged
    title = (curve or {}).get("Title") or f"CA i vs t{_suffix(meas)}"
    built = {"Title": title, "XAxisDataArray": _array(time, t), "YAxisDataArray": _array(current, y)}
    _mark(built, len(y) - n_plot, (expected or len(y)) - len(y), expected)
    return [built]


def _suffix(meas: dict) -> str:
    m = re.search(r"\s*\[\d+\]\s*$", str(meas.get("Title", "")))
    return " " + m.group().strip() if m else ""


def _complete_cv(meas, curves, curves_open, data, open_ids) -> list[dict]:
    time = data.get((_TIME, "time"))
    per_scan = len(_values(time)) if time is not None and id(time.get("DataValues")) not in open_ids else None
    scans = sorted((int(d[4:]), kind) for kind, d in data if kind == _CURRENT and re.fullmatch(r"scan\d+", d))
    by_scan: dict[int, dict] = {}
    for k, c in enumerate(curves, start=1):
        m = re.search(r"scan\s*(\d+)", str(c.get("Title", "")), re.I)
        by_scan[int(m.group(1)) if m else k] = c
    out: list[dict] = []
    for scan in sorted({s for s, _ in scans} | set(by_scan)):
        curve = by_scan.get(scan)
        if curve is not None and id(curve) not in open_ids:
            out.append(curve)
            continue
        if curve is None and not curves_open:
            continue                                       # the curve list is complete: PSTrace did not plot this scan
        e, i = data.get((_POTENTIAL, f"scan{scan}")), data.get((_CURRENT, f"scan{scan}"))
        plotted_x = _values((curve or {}).get("XAxisDataArray"))
        plotted_y = _values((curve or {}).get("YAxisDataArray"))
        n_plot = min(len(plotted_x), len(plotted_y))
        ev, iv = _values(e), _values(i)
        n = min(len(ev), len(iv))
        y = _merge(plotted_y[:n_plot], iv[:n]) if n > n_plot else None
        if y is None:
            if n_plot:
                _mark(curve, 0, (per_scan or n_plot) - n_plot, per_scan)
                out.append(curve)
            continue
        title = (curve or {}).get("Title") or f"CV i vs E Scan {scan}{_suffix(meas)}"
        built = {"Title": title, "XAxisDataArray": _array(e, ev[:n]), "YAxisDataArray": _array(i, y)}
        _mark(built, n - n_plot, (per_scan or n) - n, per_scan)
        out.append(built)
    return out


def _inferred_method(mid: str, data: dict) -> str:
    """The few method settings the analyses need, read off the raw data when the file lost its method text."""
    lines = [f"METHOD_ID={mid}"]
    t = _values(data.get((_TIME, "time")))
    if mid == "ad":
        e = _values(data.get((_POTENTIAL, "potential")))
        if e.size:
            lines.append(f"E={float(np.median(e)):.4g}")
        if t.size > 1:
            lines.append(f"T_INTERVAL={float(np.median(np.diff(t))):.4g}")
    elif mid == "cv":
        e = _values(data.get((_POTENTIAL, "scan1")))
        n = min(t.size, e.size)
        if n > 3:
            dt, de = np.diff(t[:n]), np.diff(e[:n])
            rates = np.abs(de[dt > 0] / dt[dt > 0])
            if rates.size and np.median(rates) > 0:
                lines.append(f"SCAN_RATE={float(np.median(rates)):.4g}")
    return "\r\n".join(lines) + "\r\n"

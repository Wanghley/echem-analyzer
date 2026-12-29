"""Synthetic measurement files in the PalmSens layouts (for techniques without real example files)."""
import json
import re
from pathlib import Path

import numpy as np

from echem_analyzer import eis


def gauss(e, e0, sigma, h):
    return h * np.exp(-0.5 * ((e - e0) / sigma) ** 2)


def dpv_trace(conc_uM: float, e=None, slope=2.0):
    """A DPV scan whose peak height is linear in concentration (0.8 µA per µM) on a sloping baseline."""
    e = np.linspace(-0.2, 0.6, 321) if e is None else e
    return e, 0.8 * conc_uM * np.exp(-0.5 * ((e - 0.2) / 0.03) ** 2) + slope * e + 0.5


def randles_spectrum(rct=1000.0, rs=100.0, q=2e-6, n=0.9, npts=50, noise=0.0, seed=1):
    f = np.logspace(5, -1, npts)
    z = eis.impedance("randles", dict(Rs=rs, Rct=rct, Q=q, n=n), f)
    if noise:
        z = z * (1 + np.random.default_rng(seed).normal(0, noise, f.size))
    return f, z


def write_pstrace_csv(path: Path, curves: list[tuple[str, np.ndarray, np.ndarray, str, str]], exported: str = "2026-11-03 10:00:00") -> None:
    """curves: (full title 'Technique: curve', x, y, x_unit, y_unit) in the UTF-16 PSTrace CSV layout."""
    n = max(len(c[1]) for c in curves)
    ncol = 2 * len(curves)
    row = lambda cells: ",".join(cells)                                        # noqa: E731
    lines = [f"Date and time:,{exported}", "Notes:", "," * (ncol - 1)]
    lines.append(row(sum(([c[0], ""] for c in curves), [])))
    lines.append(row(sum((["Date and time measurement:", "2026-11-03 09:00:00"] for _ in curves), [])))
    lines.append(row(sum(([c[3], c[4]] for c in curves), [])))
    for k in range(n):
        lines.append(row(sum(([repr(float(c[1][k])), repr(float(c[2][k]))] if k < len(c[1]) else ["", ""] for c in curves), [])))
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-16"))


def _arr(values, unit_type, symbol, quantity):
    return {"Type": "x", "ArrayType": 0, "Description": symbol, "DataValueType": "x",
            "Unit": {"Type": unit_type, "S": symbol, "Q": quantity, "A": symbol},
            "DataValues": [{"V": float(v)} for v in values]}


def write_pssession(path: Path, measurements: list[dict]) -> None:
    """measurements: {title, method_id, curves: [(title, x, y, x_unit_type, y_unit_type)], eis: (f, z) | None}."""
    out = []
    for m in measurements:
        curves = [{"Title": t, "XAxisDataArray": _arr(x, xu, "x", "Potential" if "Volt" in xu else "Time"),
                   "YAxisDataArray": _arr(y, yu, "i", "Current")} for t, x, y, xu, yu in m.get("curves", [])]
        meas = {"Title": m["title"], "Method": f"METHOD_ID={m['method_id']}\r\n" + ("" if "E" in m.get("method", {}) else "E=0\r\n") + "".join(f"{k}={v}\r\n" for k, v in m.get("method", {}).items()), "Curves": curves,
                "DataSet": {"Values": []}, "UTCTimeStamp": "639292523478891710"}
        if m.get("eis"):
            f, z = m["eis"]
            meas["EISDataList"] = [{"Title": "Impedance", "DataSet": {"Values": [
                {"Description": "freq", "DataValues": [{"V": float(v)} for v in f]},
                {"Description": "zre", "DataValues": [{"V": float(v)} for v in z.real]},
                {"Description": "zim", "DataValues": [{"V": float(v)} for v in z.imag]}]}}]
        out.append(meas)
    path.write_bytes(json.dumps({"Type": "PalmSens.DataFiles.SessionFile", "Measurements": out}).encode("utf-16"))


def cv_scan(nu: float, ip_slope: float, e0=0.2, sep=0.07):
    """One CV cycle whose anodic / cathodic peak heights are ip_slope·√ν (a diffusion-controlled couple)."""
    e_up = np.arange(-0.2, 0.6, 0.005)
    e = np.r_[e_up, e_up[::-1]]
    ip = ip_slope * np.sqrt(nu)
    up = np.r_[ip * np.exp(-0.5 * ((e_up - (e0 + sep / 2)) / 0.04) ** 2), np.zeros_like(e_up)]
    down = np.r_[np.zeros_like(e_up), -ip * np.exp(-0.5 * ((e_up[::-1] - (e0 - sep / 2)) / 0.04) ** 2)]
    return e, up + down


# --------------------------------------------------------------------------- other instruments
# Written from the vendors' file descriptions, not copied from real instrument files: they prove the readers agree with
# the layout described, not that every firmware writes exactly this.

def write_gamry_dta(path: Path, tag: str, title: str, quants: dict | None = None, tables=(), decimal: str = ".") -> None:
    """A Gamry Framework .DTA: header lines, then (NAME, columns, units, rows) tables whose lines start with a tab.

    quants maps a header key to (value, label)."""
    num = lambda v: (f"{v:.6E}" if isinstance(v, float) else str(v)).replace(".", decimal)               # noqa: E731
    lines = ["EXPLAIN\t", f"TAG\t{tag}", f"TITLE\tLABEL\t{title}\tTest &Identifier", "DATE\tLABEL\t11/5/2026\tDate",
             "TIME\tLABEL\t10:30:00\tTime", "PSTAT\tPSTAT\tREF600-12345\tPotentiostat"]
    lines += [f"{k}\tQUANT\t{v}\t{label}" for k, (v, label) in (quants or {}).items()]
    for name, cols, units, rows in tables:
        lines += [f"{name}\tTABLE\t{len(rows)}\tCurve", "\t" + "\t".join(cols), "\t" + "\t".join(units)]
        lines += ["\t" + "\t".join(num(v) for v in r) for r in rows]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))


def _chi_num(v) -> str:
    """CHI (Windows) writes three-digit exponents: 1.234e-007."""
    return re.sub(r"e([+-])(\d\d)$", r"e\g<1>0\2", f"{v:.6e}")


def write_chi_txt(path: Path, technique: str, columns: list[str], rows, params: dict | None = None,
                  model: str = "CHI660E") -> None:
    """A CH Instruments text export: date, technique, parameters, a column line, then comma-separated rows."""
    lines = ["Nov. 5, 2026   10:30:11", technique, "File: C:\\data\\test", "Data Source:  Experiment",
             f"Instrument Model:  {model}", "Header:  ", "Note:  ", ""]
    lines += [f"{k} = {v}" for k, v in (params or {}).items()]
    lines += ["", ", ".join(columns), ""]
    lines += [", ".join(_chi_num(v) for v in r) for r in rows]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))


def write_biologic_mpt(path: Path, technique: str, columns: list[str], rows, settings: dict | None = None,
                       decimal: str = ".", header_count_error: int = 0) -> None:
    """A BioLogic EC-Lab .mpt: magic line, header count, settings, then tab-separated columns and rows.

    header_count_error shifts the declared "Nb header lines" to check that the reader does not depend on it blindly."""
    head = ["EC-Lab ASCII FILE", "", "", "Device : SP-150 (SN 1234)", "Acquisition started on : 11/05/2026 10:30:11", technique]
    head += [f"{k}\t{v}" for k, v in (settings or {}).items()]
    head[1] = f"Nb header lines : {len(head) + 1 + header_count_error}"
    num = lambda v: (f"{v:.6e}" if isinstance(v, float) else str(v)).replace(".", decimal)                  # noqa: E731
    lines = head + ["\t".join(columns)] + ["\t".join(num(v) for v in r) for r in rows]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))


def write_autolab_txt(path: Path, columns: list[str], rows, delimiter: str = ";", decimal: str = ",") -> None:
    """A Nova data export: one line of column names, then the rows (delimiter and decimal mark follow the locale)."""
    num = lambda v: (f"{v:.6e}" if isinstance(v, float) else str(v)).replace(".", decimal)                  # noqa: E731
    lines = [delimiter.join(columns)] + [delimiter.join(num(v) for v in r) for r in rows]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("utf-8"))


_UNITS = {"t": ("PalmSens.Units.Time", "s", "Time"), "e": ("PalmSens.Units.Volt", "V", "Potential"),
          "i": ("PalmSens.Units.MicroAmpere", "A", "Current")}
_ARRAY_TYPE = {"t": 0, "e": 1, "i": 2}


def _raw(kind: str, description: str, values) -> dict:
    unit, symbol, quantity = _UNITS[kind]
    return {"Type": "PalmSens.Data.DataArray", "ArrayType": _ARRAY_TYPE[kind], "Description": description,
            "Unit": {"Type": unit, "S": symbol, "Q": quantity}, "DataValues": [{"V": float(v), "S": 0} for v in values]}


def pstrace_session(runs: list[dict], encoding: str = "utf-16") -> bytes:
    """A session laid out the way PSTrace writes one: raw data block first, then method, then the plotted curves.

    A CA run is ``{title, kind: "ca", t, i, e, plotted?, notes?}``; a CV run is ``{title, kind: "cv", t, scans: [(e, i)]}``.
    ``plotted`` is the current as drawn when it differs from the raw one (PSTrace smooths isolated noisy points).
    """
    measurements = []
    for n, run in enumerate(runs):
        suffix = run["title"][run["title"].index(" ["):] if " [" in run["title"] else ""
        t = np.asarray(run["t"], float)
        if run["kind"] == "ca":
            method = f"METHOD_ID=ad\r\nE={run['e']}\r\nT_INTERVAL={t[1] - t[0]:.6g}\r\n"
            values = [_raw("t", "time", t), _raw("e", "potential", np.full(t.size, run["e"])), _raw("i", "current", run["i"])]
            curves = [("CA i vs t" + suffix, _raw("t", "time", t), _raw("i", "current", run.get("plotted", run["i"])))]
        else:
            method = "METHOD_ID=cv\r\nSCAN_RATE=0.05\r\n"
            values, curves = [_raw("t", "time", t)], []
            for k, (e, i) in enumerate(run["scans"], start=1):
                values += [_raw("e", f"scan{k}", e), _raw("i", f"scan{k}", i)]
                curves.append((f"CV i vs E Scan {k}{suffix}", _raw("e", f"scan{k}", e), _raw("i", f"scan{k}", i)))
        if run.get("notes"):
            method += f"NOTES={run['notes']}\r\n"
        measurements.append({
            "Title": run["title"], "TimeStamp": 1000 + n, "DataSet": {"Type": "x", "Values": values}, "Method": method,
            "Curves": [{"Appearance": {"Color": "red"}, "Title": title, "Hash": [1, 2], "XAxisDataArray": x,
                        "YAxisDataArray": y} for title, x, y in curves], "EISDataList": []})
    doc = {"Type": "PalmSens.DataFiles.SessionFile", "CoreVersion": "5.13", "Measurements": measurements}
    return (json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\ufeff").encode(encoding)

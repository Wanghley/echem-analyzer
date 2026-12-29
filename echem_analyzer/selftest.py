"""``python -m echem_analyzer --selftest [FILE]``: exercise the installed app end to end without a display.

Run by the packaging build against the *frozen* application, so a missing library, plugin or data file fails the build instead of
reaching users. It imports every module, analyses a synthetic DPV series, builds the sensor study, writes a PDF report, an Excel
workbook and a project file and reads the project back, then opens the main window and draws every tab. The outcome goes to FILE
(or the console) because a windowed Windows program has no console. The exit code is 0 only if every step passed.
"""
from __future__ import annotations

import importlib
import json
import os
import pkgutil
import sys
import tempfile
import time
import traceback
from pathlib import Path

import numpy as np

STEPS: list[tuple[str, "callable"]] = []


def step(name: str):
    def register(fn):
        STEPS.append((name, fn))
        return fn
    return register


def _synthetic_project():
    """A DPV calibration (0.8 µA per µM) as a ready-to-analyse project."""
    from .analyzers import ANALYZERS, upsert_responses
    from .models import Curve, DataFile, ProjectData, ProjectMeta
    e = np.linspace(-0.2, 0.6, 321)
    curves, responses = [], []
    for k, conc in enumerate((1, 2, 5, 10, 20, 50)):
        y = 0.8 * conc * np.exp(-0.5 * ((e - 0.2) / 0.03) ** 2) + 2.0 * e + 0.5
        curves.append(Curve(kind="DPV", title="DPV i vs E", x=e, y=y, x_unit="V", y_unit="µA", meta={"run_title": f"DPV {conc} µM"},
                            source="selftest.csv", uid=f"selftest#{k}"))
    an = ANALYZERS["peak"]
    for c in curves:
        res = an.run(c, an.defaults())
        assert res.ok, "peak analysis failed"
        upsert_responses(responses, c, "peak", [s for s in res.responses if s.quantity == "Peak height"])
    return ProjectData(meta=ProjectMeta(name="Self-test"), files=[DataFile(path=Path("selftest.csv"), fmt="csv", curves=curves)],
                       responses=responses)


@step("import every module")
def _imports(ctx):
    import echem_analyzer
    names = [m.name for m in pkgutil.walk_packages(echem_analyzer.__path__, "echem_analyzer.")]
    if len(names) < 20:                                  # a frozen app may not list its modules: fall back to the known ones
        names = ["echem_analyzer." + n for n in ("ca_analysis", "cv_analysis", "calibration", "peaks", "eis", "electrode", "transients",
                                                  "studies", "study_analysis", "standard_addition", "analyzers", "plots", "report",
                                                  "report_pdf", "workbook", "project", "presets", "prefs", "help_content",
                                                  "gui.main_window", "gui.ca_tab", "gui.study_tab", "gui.settings_dialog")]
    for n in names:
        importlib.import_module(n)
    return f"{len(names)} modules"


@step("bundled app icon")
def _app_icon(ctx):
    from PySide6.QtGui import QImage
    from . import theme
    img = QImage(str(theme.ICON_FILE))
    assert not img.isNull() and img.width() == 256, f"the app icon picture is missing or unreadable ({theme.ICON_FILE})"
    return f"{theme.ICON_FILE.name}, {img.width()}×{img.height()}"


@step("write a log and the diagnostics for a bug report")
def _diagnostics(ctx):
    """A windowed app has no console: its log, crash file and 'copy diagnostics' must work from the frozen build."""
    import faulthandler
    import logging
    from . import diagnostics
    was_enabled = faulthandler.is_enabled()
    diagnostics.use_dir(Path(ctx["tmp"]) / "logs")
    try:
        diagnostics.setup()
        diagnostics.enable_faulthandler()
        logging.getLogger("echem_analyzer.selftest").error("selftest line")
        text = diagnostics.diagnostics_text()
        assert "selftest line" in text and diagnostics.version() in text, "the log or the version is missing from the diagnostics"
        assert (diagnostics.log_dir() / diagnostics.CRASH_NAME).exists(), "no crash file"
        return f"{len(text.splitlines())} lines"
    finally:
        diagnostics.shutdown()
        diagnostics.use_dir(None)
        faulthandler.disable()
        if was_enabled:
            faulthandler.enable()


@step("trusted certificates for HTTPS")
def _trust_store(ctx):
    from . import updater
    cafile = updater.ca_bundle()
    assert cafile and Path(cafile).is_file(), "no list of trusted certificates: the app could not verify GitHub (the update check would fail)"
    n = updater.ssl_context().cert_store_stats()["x509_ca"]
    assert n >= 50, f"only {n} trusted CA certificates"
    return f"{n} trusted CA certificates (list: {Path(cafile).name})"


def _instrument_files(folder: Path, t: np.ndarray, i_amp: np.ndarray) -> dict[str, Path]:
    """The same chronoamperogram in each vendor's layout (tiny files: the readers' import chain is what is being proved)."""
    rows = list(zip(t, i_amp))
    layouts = {
        "gamry": ("run.dta", "EXPLAIN\t\nTAG\tCHRONOA\nTITLE\tLABEL\tselftest\tTest &Identifier\n"
                  f"CURVE\tTABLE\t{len(rows)}\tCurve\n\tPt\tT\tVf\tIm\n\t#\ts\tV\tA\n"
                  + "".join(f"\t{k}\t{a}\t0.3\t{b}\n" for k, (a, b) in enumerate(rows))),
        "chi": ("run.txt", "Nov. 5, 2026   10:30:11\nAmperometric i-t Curve\nInstrument Model:  CHI660E\n\nTime/sec, Current/A\n\n"
                + "".join(f"{a}, {b}\n" for a, b in rows)),
        "biologic": ("run.mpt", "EC-Lab ASCII FILE\nNb header lines : 5\n\nChronoamperometry / Chronocoulometry\ntime/s\tEwe/V\t<I>/mA\n"
                     + "".join(f"{a}\t0.3\t{b * 1e3}\n" for a, b in rows)),
        "autolab": ("nova.txt", "Time (s);WE(1).Current (A);WE(1).Potential (V)\n" + "".join(f"{a};{b};0.3\n" for a, b in rows)),
    }
    out = {}
    for key, (name, text) in layouts.items():
        out[key] = folder / name
        out[key].write_text(text, encoding="utf-8")
    return out


@step("read instrument files and check them")
def _readers_and_checks(ctx):
    from . import dataqc, readers
    t = np.linspace(0, 20, 101)
    i_amp = 2e-6 + 1e-7 * np.sin(t)
    i_amp[-1] += 5e-6                                          # the end-of-run spike the checks must find
    folder = Path(ctx["tmp"]) / "instruments"
    folder.mkdir()
    files = _instrument_files(folder, t, i_amp)
    loaded = {}
    for key, path in files.items():
        assert readers.pick(path) is not None and readers.pick(path).key == key, f"{path.name} is not recognised as {key}"
        loaded[key] = readers.load(path)
        c = loaded[key].curves[0]
        assert c.kind == "CA" and c.n == len(t) and abs(c.y[0] - 2.0) < 1e-6, f"{key}: read as {c.kind}, {c.n} points, y[0] = {c.y[0]}"
    flags = dataqc.check_files(loaded.values())
    spiky = sum(any(f.code == "spike" for f in v) for v in flags.values())
    assert spiky == 4, f"the spike was found in {spiky} of 4 files"
    return f"{len(loaded)} instrument layouts read; the checks found the injected spike in each"


@step("compare variants, write a datasheet and a data package")
def _prototypes(ctx):
    from . import acceptance, cli, datasheet, devices, package, readers, variants
    from .models import ProjectData, ProjectMeta, Response
    from .report_pdf import write_pdf
    rs, devs = [], {}
    for variant, sens, ids in (("thin", 0.5, ("T1", "T2", "T3")), ("thick", 1.0, ("K1", "K2", "K3"))):
        for k, dev in enumerate(ids):
            devs[dev] = devices.Device(dev, variant, "L1", params={"ink volume (µL)": 2.0 if variant == "thin" else 5.0 + 0.1 * k})
            for c in (1, 2, 5, 10, 20):
                rs.append(Response(id=f"{dev}|{c}", group=dev, quantity="Peak", unit="µA", value=0.2 + sens * (1 + 0.05 * (k - 1)) * c,
                                   conc=float(c), conc_unit="µM", role="standard"))
    data = ProjectData(meta=ProjectMeta(name="Self-test"), responses=rs)
    devices.save(data.extras, devs)
    acceptance.save(data.extras, [acceptance.Rule("Peak", minimum=3.0)])
    cmp_ = variants.compare_variants(rs, devs, "Peak", rules=acceptance.load(data.extras))
    assert [r.variant for r in cmp_.rows] == ["thick", "thin"] and cmp_.rows[0].sens_mean > cmp_.rows[1].sens_mean
    trend = variants.trend(cmp_, devs, "ink volume (µL)")
    assert trend.ok and trend.slope > 0
    tmp = Path(ctx["tmp"])
    pages = write_pdf(datasheet.build(data, "Peak"), tmp / "datasheet.pdf")
    info = package.build_package(data, tmp / "package.zip")
    assert pages == 2 and info["responses"] == len(rs), f"datasheet of 2 variants is {pages} pages; package holds {info['responses']} of {len(rs)} responses"
    csv_path = tmp / "instrument.csv"
    t = np.linspace(0, 10, 51)
    csv_path.write_bytes(("Date and time:,2026-11-03\r\nNotes:\r\n,\r\nCA: i vs t,\r\nDate and time measurement:,2026-11-03\r\ns,µA\r\n"
                          + "".join(f"{a},{1 + 0.01 * a}\r\n" for a in t)).encode("utf-16"))
    assert readers.pick(csv_path) is not None and cli.run(["qc", str(csv_path)]) == 0
    return f"{len(cmp_.rows)} variants compared, datasheet {pages} pages, package with {info['curves']} curves, command line ran"


@step("analyse, calibrate, report")
def _analysis(ctx):
    from .report import build_report
    from .study_report import compute_study
    data = _synthetic_project()
    ctx["data"] = data
    study = compute_study(data.responses, data.extras)
    cs = study.calibrations[0]
    assert abs(cs.sensitivity - 0.8) < 0.05, f"sensitivity {cs.sensitivity}"
    report = build_report(data)
    ctx["report"] = report
    assert len(report.figures()) >= 5
    return f"sensitivity {cs.sensitivity:.3f} µA/µM, {len(report.figures())} figures"


@step("write PDF, Excel and project file")
def _outputs(ctx):
    from .project import load_project, save_project
    from .report_pdf import write_pdf
    from .workbook import export_workbook
    tmp = Path(ctx["tmp"])
    pages = write_pdf(ctx["report"], tmp / "report.pdf")
    sheets = export_workbook(ctx["data"], ctx["report"], tmp / "workbook.xlsx")
    save_project(tmp / "p.echemproj", ctx["data"])
    back = load_project(tmp / "p.echemproj")
    assert len(back.responses) == len(ctx["data"].responses)
    assert (tmp / "report.pdf").stat().st_size > 10_000 and (tmp / "workbook.xlsx").stat().st_size > 5_000
    return f"PDF {pages} pages, workbook {len(sheets)} sheets, project round trip"


@step("open the window and draw every tab")
def _window(ctx):
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    from .gui.main_window import MainWindow
    from .gui.session import Session
    app = QApplication.instance()
    qs = QSettings(str(Path(ctx["tmp"]) / "settings.ini"), QSettings.IniFormat)
    win = MainWindow(Session(qs))
    win.resize(1400, 900)
    win.show()
    win.session.add_datafile(ctx["data"].files[0])
    for r in ctx["data"].responses:
        win.session.responses.append(r)
    win.session.responses_changed.emit()
    for i in range(win.tabs.count()):
        win.tabs.setCurrentIndex(i)
        app.processEvents()
        assert not win.grab().isNull(), f"tab {win.tabs.tabText(i)} did not draw"
    win.show_help()
    win.show_settings()
    app.processEvents()
    win.session.dirty = False                           # nothing to save: close without asking
    win.close()
    return f"{win.tabs.count()} tabs"


def run(out: str | None = None) -> int:
    """Run every step; write a JSON outcome to ``out`` (or print it); return the exit code."""
    from PySide6.QtWidgets import QApplication
    from . import __version__
    from .headless import use_system_fonts
    use_system_fonts()
    app = QApplication.instance() or QApplication(sys.argv[:1])          # noqa: F841
    results, ok = [], True
    ctx: dict = {}
    with tempfile.TemporaryDirectory(prefix="echem-selftest-") as tmp:
        ctx["tmp"] = tmp
        for name, fn in STEPS:
            t0 = time.time()
            try:
                detail = fn(ctx)
                results.append({"step": name, "ok": True, "detail": detail, "seconds": round(time.time() - t0, 2)})
            except Exception:                                              # noqa: BLE001 - report every failure, then stop
                ok = False
                results.append({"step": name, "ok": False, "error": traceback.format_exc(), "seconds": round(time.time() - t0, 2)})
                break
    doc = {"version": __version__, "python": sys.version.split()[0], "platform": sys.platform, "frozen": bool(getattr(sys, "frozen", False)),
           "qpa": os.environ.get("QT_QPA_PLATFORM", ""), "ok": ok, "steps": results}
    text = json.dumps(doc, indent=2, ensure_ascii=False)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    elif sys.stdout is not None:
        print(text)
    return 0 if ok else 1

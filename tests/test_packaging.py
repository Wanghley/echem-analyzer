"""Packaging: the build driver, the Debian and Windows templates, icons, the workflows and the entry point.

What cannot be tested here (building the Windows installer, running dpkg-deb, the GitHub runners) is covered by the checks CI runs on
the real packages; these tests make sure everything those steps consume is consistent."""
import configparser
import importlib.util
import json
import math
import re
import shutil
import stat
import struct
import sys
import tomllib
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml

import echem_analyzer

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("echem_build", ROOT / "packaging" / "build.py")
build = importlib.util.module_from_spec(spec)
sys.modules["echem_build"] = build
spec.loader.exec_module(build)


# ===================================================================== version, tag, notes, names

def test_build_reads_the_package_version_and_checks_tags():
    assert build.read_version() == echem_analyzer.__version__
    assert build.tag_matches(f"v{echem_analyzer.__version__}", echem_analyzer.__version__)
    assert not build.tag_matches("v9.9.9", echem_analyzer.__version__) and not build.tag_matches(echem_analyzer.__version__, echem_analyzer.__version__)
    assert build.main(["--check-tag", f"v{echem_analyzer.__version__}"]) == 0
    assert build.main(["--check-tag", "v0.0.1"]) == 1


def test_release_notes_come_from_the_changelog(capsys):
    notes = build.release_notes("0.4.0")
    assert "First tagged release" in notes and "### Added" in notes and "## [" not in notes and "[0.4.0]: https" not in notes
    assert build.main(["--release-notes", "0.4.0"]) == 0 and "First tagged release" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no section"):
        build.release_notes("9.9.9")


def test_artifact_names_are_stable_and_unique():
    v = "1.2.3"
    assert build.artifact_names("macos", v, "arm64") == ["Echem-Analyzer-1.2.3-macos-arm64.dmg"]
    assert build.artifact_names("macos", v, "x86_64") == ["Echem-Analyzer-1.2.3-macos-x86_64.dmg"]
    assert build.artifact_names("windows", v) == ["Echem-Analyzer-1.2.3-windows-x64-setup.exe", "Echem-Analyzer-1.2.3-windows-x64-portable.zip"]
    assert build.artifact_names("linux", v, "x86_64") == ["echem-analyzer_1.2.3_amd64.deb"]
    assert build.artifact_names("linux", v, "arm64") == ["echem-analyzer_1.2.3_arm64.deb"]
    with pytest.raises(ValueError):
        build.artifact_names("beos", v)


def test_cannot_build_for_another_operating_system():
    other = next(t for t in ("macos", "windows", "linux") if t != build.current_target())
    with pytest.raises(SystemExit, match="cannot cross-compile"):
        build.main(["--target", other])


# ===================================================================== Debian package

def test_deb_control_file():
    c = build.deb_control("0.4.0", "amd64", 123456, "2.35")
    fields = dict(line.split(": ", 1) for line in c.splitlines() if re.match(r"^[A-Z][A-Za-z-]+: ", line))
    assert fields["Package"] == "echem-analyzer" and fields["Version"] == "0.4.0" and fields["Architecture"] == "amd64"
    assert fields["Installed-Size"] == "123456" and fields["Section"] == "science" and "@" in fields["Maintainer"]
    deps = [d.strip() for d in fields["Depends"].split(",")]
    assert deps[0] == "libc6 (>= 2.35)" and {"libxcb-cursor0", "libgl1", "libegl1", "libxkbcommon-x11-0"} <= set(deps)
    assert c.endswith("\n") and "\n\n" not in c                                        # a blank line would end the stanza
    desc = c.split("Description: ", 1)[1].splitlines()[1:]
    assert desc and all(line.startswith(" ") for line in desc)                         # continuation lines start with a space


def test_desktop_entry_and_mime_type_are_valid():
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    cp.read_string(build.desktop_entry())
    d = cp["Desktop Entry"]
    assert d["Type"] == "Application" and d["Exec"] == "echem-analyzer %F" and d["Icon"] == "echem-analyzer" and d["Terminal"] == "false"
    assert d["Categories"].endswith(";") and d["MimeType"] == "application/x-echemproj;"
    ns = {"m": "http://www.freedesktop.org/standards/shared-mime-info"}
    root = ET.fromstring(build.mime_xml())
    t = root.find("m:mime-type", ns)
    assert t.get("type") == "application/x-echemproj" and t.find("m:glob", ns).get("pattern") == "*.echemproj"


def fake_app(tmp_path: Path) -> Path:
    app = tmp_path / "echem-analyzer"
    (app / "_internal" / "lib").mkdir(parents=True)
    exe = app / "echem-analyzer"
    exe.write_bytes(b"#!/bin/sh\n")
    exe.chmod(0o755)
    (app / "_internal" / "lib" / "libfoo.so").write_bytes(b"x" * 5000)
    (app / "_internal" / "lib" / "libfoo.so").chmod(0o600)                              # too restrictive: must become 0644
    (app / "_internal" / "data.txt").write_text("hello")
    return app


@pytest.mark.skipif(sys.platform == "win32", reason="no Unix permissions on Windows; a .deb is only built on Linux")
def test_deb_tree_layout_and_permissions(tmp_path):
    tree = build.make_deb_tree(tmp_path / "pkg", fake_app(tmp_path), "0.4.0", "amd64", glibc="2.35")
    exe = tree / "opt/echem-analyzer/echem-analyzer"
    assert exe.exists() and stat.S_IMODE(exe.stat().st_mode) == 0o755
    link = tree / "usr/bin/echem-analyzer"
    assert link.is_symlink() and str(link.readlink()) == "/opt/echem-analyzer/echem-analyzer"
    for rel in ("usr/share/applications/echem-analyzer.desktop", "usr/share/mime/packages/echem-analyzer.xml",
                "usr/share/icons/hicolor/512x512/apps/echem-analyzer.png", "usr/share/icons/hicolor/256x256/apps/echem-analyzer.png"):
        assert (tree / rel).is_file(), rel
    for p in tree.rglob("*"):
        if p.is_symlink():
            continue
        mode = stat.S_IMODE(p.stat().st_mode)
        assert mode in (0o755, 0o644), (p, oct(mode))
        assert mode == 0o755 if p.is_dir() else mode in (0o755, 0o644)                  # directories are traversable
        assert not mode & 0o022                                                        # nothing writable by group or others
    assert stat.S_IMODE((tree / "opt/echem-analyzer/_internal/lib/libfoo.so").stat().st_mode) == 0o644
    control = (tree / "DEBIAN/control").read_text()
    assert "Version: 0.4.0" in control and "libc6 (>= 2.35)" in control
    size = int(re.search(r"Installed-Size: (\d+)", control).group(1))
    copyright_file = tree / "usr/share/doc/echem-analyzer/copyright"                   # the license travels in the package
    assert copyright_file.read_text(encoding="utf-8").startswith("Echem Analyzer License") and stat.S_IMODE(copyright_file.stat().st_mode) == 0o644
    shutil.rmtree(tree / "DEBIAN")                                                     # dpkg's size leaves out the control files
    assert size >= 5 and size == math.ceil(build.dir_size(tree) / 1024)                 # KiB: what is in the tree, icons included, no more and no less


# ===================================================================== Windows installer and the spec

def test_inno_script_matches_the_build():
    iss = (ROOT / "packaging/windows/echem-analyzer.iss").read_text()
    guid = re.search(r"AppId=\{\{([0-9A-F-]{36})\}", iss).group(1)
    assert str(uuid.UUID(guid)).upper() == guid                                          # a real GUID, fixed forever
    out = re.search(r"OutputBaseFilename=(.+)", iss).group(1).replace("{#AppVersion}", "1.2.3")
    assert out + ".exe" == build.artifact_names("windows", "1.2.3")[0]
    assert '#define AppExe "EchemAnalyzer.exe"' in iss and 'ValueData: "EchemAnalyzer.Project"' in iss and ".echemproj" in iss
    assert "PrivilegesRequired=lowest" in iss and "ChangesAssociations=yes" in iss
    assert (ROOT / "packaging/windows" / re.search(r"SetupIconFile=(.+)", iss).group(1).replace("\\", "/")).resolve().is_file()
    assert "/DAppVersion" in iss.splitlines()[0]


def test_spec_and_driver_agree_on_names():
    text = (ROOT / "packaging/echem-analyzer.spec").read_text()
    assert 'EXE_NAME = "echem-analyzer" if sys.platform.startswith("linux") else "EchemAnalyzer"' in text
    assert f'APP_NAME = "{build.APP_NAME}"' in text and "echemproj" in text and "collect_submodules(\"echem_analyzer\")" in text
    assert build.frozen_executable("linux").parts[-2:] == ("echem-analyzer", "echem-analyzer")
    assert build.frozen_executable("windows").name == "EchemAnalyzer.exe"
    assert build.frozen_executable("macos").parts[-4:] == ("Echem Analyzer.app", "Contents", "MacOS", "EchemAnalyzer")
    assert (ROOT / "packaging/entry.py").is_file()


def test_icons_are_complete_and_well_formed():
    png = (ROOT / "assets/icon.png").read_bytes()
    assert png[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", png[16:24]) == (512, 512)
    ico = (ROOT / "assets/icon.ico").read_bytes()
    reserved, kind, n = struct.unpack("<HHH", ico[:6])
    assert (reserved, kind, n) == (0, 1, 7)
    sizes = []
    for k in range(n):
        w, h, _c, _r, _planes, _bpp, length, offset = struct.unpack("<BBBBHHII", ico[6 + 16 * k:22 + 16 * k])
        assert ico[offset:offset + 8] == b"\x89PNG\r\n\x1a\n" and offset + length <= len(ico)
        sizes.append(w or 256)
    assert sizes == [16, 24, 32, 48, 64, 128, 256]
    icns = (ROOT / "assets/icon.icns").read_bytes()
    assert icns[:4] == b"icns" and struct.unpack(">I", icns[4:8])[0] == len(icns)
    pos, kinds = 8, []
    while pos < len(icns):
        kinds.append(icns[pos:pos + 4])
        length = struct.unpack(">I", icns[pos + 4:pos + 8])[0]
        assert icns[pos + 8:pos + 16] == b"\x89PNG\r\n\x1a\n"
        pos += length
    assert pos == len(icns) and kinds == [b"icp4", b"icp5", b"icp6", b"ic07", b"ic08", b"ic09", b"ic10"]
    master = (ROOT / "assets/icon-source.png").read_bytes()                                # what the others are generated from
    assert master[:8] == b"\x89PNG\r\n\x1a\n" and min(struct.unpack(">II", master[16:24])) >= 1024
    app_icon = (ROOT / "echem_analyzer/resources/app-icon.png").read_bytes()               # what the running app draws; it must ship in the package
    assert app_icon[:8] == b"\x89PNG\r\n\x1a\n" and struct.unpack(">II", app_icon[16:24]) == (256, 256)
    assert "echem_analyzer/resources" in (ROOT / "packaging/echem-analyzer.spec").read_text()        # and in the built app


# ===================================================================== workflows

def workflow(name: str) -> dict:
    doc = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
    doc["on"] = doc.pop(True, doc.get("on"))                                             # YAML reads the key `on:` as True
    return doc


def all_steps(wf: dict):
    return [s for j in wf["jobs"].values() for s in j.get("steps", [])]


def test_release_workflow_builds_every_platform_and_publishes_only_on_tags():
    wf = workflow("release.yml")
    assert wf["on"]["push"]["tags"] == ["v[0-9]+.[0-9]+.[0-9]+"] and "workflow_dispatch" in wf["on"]
    assert wf["permissions"] == {"contents": "read"}
    jobs = wf["jobs"]
    assert set(jobs) == {"verify", "build", "release"} and jobs["build"]["needs"] == "verify" and jobs["release"]["needs"] == "build"
    oses = {m["os"] for m in jobs["build"]["strategy"]["matrix"]["include"]}
    assert {"windows-latest", "ubuntu-22.04"} <= oses and sum(o.startswith("macos") for o in oses) == 2     # Apple silicon and Intel
    assert jobs["build"]["strategy"]["fail-fast"] is False
    assert jobs["release"]["if"] == "github.ref_type == 'tag'" and jobs["release"]["permissions"] == {"contents": "write"}
    assert "permissions" not in jobs["build"] and "permissions" not in jobs["verify"]       # only the release job may write
    run_text = "\n".join(s.get("run", "") for s in all_steps(wf))
    assert "packaging/build.py --check-tag" in run_text and "uv run python packaging/build.py" in run_text
    assert "--selftest" in run_text and "apt-get install -y ./dist/release/echem-analyzer_" in run_text and "/VERYSILENT" in run_text
    assert "--locked" in run_text                                                          # the lock file is what gets built


def test_every_action_is_pinned_to_a_major_version():
    for name in ("ci.yml", "release.yml", "audit.yml"):
        for s in all_steps(workflow(name)):
            if "uses" in s:
                assert re.fullmatch(r"[\w.-]+/[\w.-]+@v\d+", s["uses"]), s["uses"]
    dep = yaml.safe_load((ROOT / ".github/dependabot.yml").read_text())
    assert [u["package-ecosystem"] for u in dep["updates"]] == ["github-actions", "uv"]      # the Python packages in uv.lock too: the installers bundle them


def test_ci_workflow_runs_the_tests_headless():
    wf = workflow("ci.yml")
    assert "pull_request" in wf["on"] and wf["on"]["push"]["branches"] == ["main", "fix/**"] and wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["test"]
    assert job["env"]["QT_QPA_PLATFORM"] == "offscreen"
    assert "uv sync --locked" in "\n".join(s.get("run", "") for s in job["steps"])


def test_ci_runs_the_tests_on_every_platform_and_python_the_project_claims_and_lints():
    wf = workflow("ci.yml")
    job = wf["jobs"]["test"]
    include = job["strategy"]["matrix"]["include"]
    assert job["strategy"]["fail-fast"] is False
    assert {m["os"] for m in include} == {"ubuntu-22.04", "macos-15", "windows-latest"}                  # the three desktops the installers target
    assert {m["python"] for m in include} >= {"3.11", "3.12", "3.13"}                                     # requires-python is >=3.11,<3.14
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert meta["project"]["requires-python"] == ">=3.11,<3.14"
    assert (ROOT / ".python-version").read_text().strip() in {m["python"] for m in include}
    steps = job["steps"]
    assert any(s.get("with", {}).get("python-version") == "${{ matrix.python }}" for s in steps if str(s.get("uses", "")).startswith("astral-sh/setup-uv"))
    assert any("apt-get" in s.get("run", "") and s.get("if") == "runner.os == 'Linux'" for s in steps)      # Qt libraries only where they are needed
    assert "--cov" in "\n".join(s.get("run", "") for s in steps)                                           # coverage is reported
    assert "uv run ruff check" in "\n".join(s.get("run", "") for s in wf["jobs"]["lint"]["steps"])
    assert {"ruff", "pytest-cov"} <= {re.split(r"[<>=~! ]", d)[0] for d in meta["dependency-groups"]["dev"]}


def test_the_dependencies_are_audited_every_month():
    wf = workflow("audit.yml")
    assert "schedule" in wf["on"] and "workflow_dispatch" in wf["on"] and wf["permissions"] == {"contents": "read"}
    run_text = "\n".join(s.get("run", "") for s in all_steps(wf))
    assert "uv export --locked --no-dev" in run_text and "pip-audit" in run_text                           # what is audited is what is locked and shipped


# ===================================================================== the program itself

def test_the_selftest_runs_the_whole_app_and_reports_json(qapp, tmp_path):
    from echem_analyzer.__main__ import main
    out = tmp_path / "selftest.json"
    code = main(["echem-analyzer", "--selftest", str(out)])
    assert code == 0, out.read_text(encoding="utf-8")          # say which step failed
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["ok"] and doc["version"] == echem_analyzer.__version__ and doc["frozen"] is False
    assert [s["step"] for s in doc["steps"]] == ["import every module", "bundled app icon", "write a log and the diagnostics for a bug report",
                                                 "trusted certificates for HTTPS",
                                                 "read instrument files and check them",
                                                 "compare variants, write a datasheet and a data package", "analyse, calibrate, report",
                                                 "write PDF, Excel and project file", "open the window and draw every tab"] and all(s["ok"] for s in doc["steps"])


def test_a_failing_step_fails_the_selftest(qapp, tmp_path, monkeypatch):
    from echem_analyzer import selftest
    monkeypatch.setattr(selftest, "STEPS", [("fine", lambda ctx: "ok"), ("broken", lambda ctx: 1 / 0), ("never reached", lambda ctx: "x")])
    out = tmp_path / "r.json"
    assert selftest.run(str(out)) == 1
    doc = json.loads(out.read_text(encoding="utf-8"))
    assert doc["ok"] is False and [s["ok"] for s in doc["steps"]] == [True, False] and "ZeroDivisionError" in doc["steps"][1]["error"]


def test_double_clicking_a_file_on_macos_opens_it(qapp):
    """macOS delivers a double-clicked file as an event, before or after the window exists."""
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QFileOpenEvent
    from types import SimpleNamespace
    from echem_analyzer.__main__ import _application_class
    cls = _application_class()
    opened = []
    early = SimpleNamespace(window=None, pending=[])
    assert cls.event(early, QFileOpenEvent("/tmp/a.echemproj")) is True and early.pending == ["/tmp/a.echemproj"]   # app still starting
    late = SimpleNamespace(window=SimpleNamespace(load_paths=lambda p: opened.append(p)), pending=[])
    assert cls.event(late, QFileOpenEvent("/tmp/b.echemproj")) is True and opened == [["/tmp/b.echemproj"]] and late.pending == []
    assert QFileOpenEvent("/x").type() == QEvent.FileOpen


# ===================================================================== checksums

def test_checksum_files_use_unix_line_endings_whatever_the_system(tmp_path, monkeypatch):
    """Windows' default text mode wrote CRLF into v0.5.0's SHA256SUMS.txt, so `shasum -c SHA256SUMS.txt` failed for the Windows files elsewhere."""
    f = tmp_path / "a.bin"
    f.write_bytes(b"x")
    seen = []
    real = Path.write_text

    def spy(self, data, encoding=None, errors=None, newline=None):
        seen.append(newline)
        return real(self, data, encoding=encoding, errors=errors, newline=newline)

    monkeypatch.setattr(Path, "write_text", spy)
    build.write_checksum(f)
    assert seen == ["\n"]                                                       # asked for LF explicitly: no system default can turn it into CRLF
    raw = (tmp_path / "a.bin.sha256").read_bytes()
    assert raw.endswith(b"  a.bin\n") and b"\r" not in raw
    workflow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert "tr -d '\\r' > artifacts/SHA256SUMS.txt" in workflow                  # and the release job strips any that a runner still wrote


# ===================================================================== runner images

RETIRED_RUNNERS = ("macos-12", "macos-13", "macos-14", "ubuntu-20.04", "windows-2019")


def test_workflows_do_not_ask_for_retired_runner_images():
    """GitHub retired the macos-14 images on 2 November 2026: a job that asks for one never starts (v0.5.1's first release build died on it)."""
    for wf in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = wf.read_text(encoding="utf-8")
        for label in RETIRED_RUNNERS:
            assert not re.search(rf"(?<![\w-]){re.escape(label)}(?![\w-])", text), f"{wf.name} asks for the retired runner {label}"
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    assert sorted(re.findall(r"os: (macos-[\w-]+)", release)) == ["macos-15", "macos-15-intel"]     # one Apple-silicon and one Intel build


def test_the_license_goes_into_the_windows_zip_the_macos_disk_image_and_the_installer(tmp_path, monkeypatch):
    import zipfile
    license_text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    dist, release = tmp_path / "dist", tmp_path / "dist" / "release"
    (dist / "EchemAnalyzer").mkdir(parents=True)
    (dist / "EchemAnalyzer" / "EchemAnalyzer.exe").write_bytes(b"MZ")
    (dist / f"{build.APP_NAME}.app" / "Contents").mkdir(parents=True)
    release.mkdir()
    monkeypatch.setattr(build, "DIST", dist)
    monkeypatch.setattr(build, "RELEASE", release)
    monkeypatch.setattr(build, "find_iscc", lambda: None)                              # the installer itself is made on Windows only
    (zip_path,) = build.package_windows("9.9.9")
    with zipfile.ZipFile(zip_path) as z:
        assert z.read("Echem-Analyzer/LICENSE.txt").decode("utf-8").replace("\r\n", "\n") == license_text and "Echem-Analyzer/EchemAnalyzer.exe" in z.namelist()
    staged = {}
    monkeypatch.setattr(build, "run", lambda cmd, **kw: staged.update(files=sorted(p.name for p in Path(cmd[cmd.index("-srcfolder") + 1]).iterdir()),
                                                                   text=(Path(cmd[cmd.index("-srcfolder") + 1]) / "LICENSE.txt").read_text(encoding="utf-8")))
    build.package_macos("9.9.9")
    assert staged["files"] == ["Applications", "Echem Analyzer.app", "LICENSE.txt"] and staged["text"] == license_text
    iss = (ROOT / "packaging/windows/echem-analyzer.iss").read_text(encoding="utf-8")
    assert "LicenseFile=..\\..\\LICENSE" in iss                                         # shown to the user during setup

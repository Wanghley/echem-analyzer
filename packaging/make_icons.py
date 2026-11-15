"""Render the app icon from its master picture into the files each platform wants (needs PySide6; run when the master changes).

    uv run python packaging/make_icons.py

The master is assets/icon-source.png (a large square-ish picture of the icon, transparent outside its rounded tile).  Writes
assets/icon.png (512 px: Linux and the README), assets/icon.ico (Windows, 16-256 px), assets/icon.icns (macOS, 16-1024 px, with the
transparent margin macOS icons have) and echem_analyzer/resources/app-icon.png (256 px: what the running app draws as its logo and
window icon, so it must travel inside the package).  The ICO and ICNS containers are written here directly (PNG payloads), so no
platform tools are needed.

assets/icon.svg is a bitmap trace of the master (VTracer).  It is kept as a vector reference but is not used: it flattens the gradients and
some renderers (Qt's included) reject parts of its path data, so nothing is rendered from it.
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
RESOURCES = ROOT / "echem_analyzer" / "resources"


def render(master: QImage, size: int, margin: float = 0.0) -> bytes:
    """PNG bytes of the master at ``size`` px, centred on a square canvas with a transparent ``margin`` (fraction of the size) all round.

    The master need not be exactly square: it is fitted inside the canvas keeping its proportions, never stretched."""
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    inner = size * (1 - 2 * margin)
    scale = inner / max(master.width(), master.height())
    w, h = master.width() * scale, master.height() * scale
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.drawImage(QRectF((size - w) / 2, (size - h) / 2, w, h), master)
    p.end()
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QIODevice.WriteOnly)
    img.save(buf, "PNG")
    return bytes(ba)


def write_ico(path: Path, pngs: dict[int, bytes]) -> None:
    """ICO with PNG-compressed entries (Windows Vista and later)."""
    sizes = sorted(pngs)
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    body = b""
    for n in sizes:
        data = pngs[n]
        out += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(data), offset + len(body))   # 256 is stored as 0
        body += data
    path.write_bytes(out + body)


def write_icns(path: Path, pngs: dict[int, bytes]) -> None:
    """ICNS with PNG chunks: icp4/5/6 (16, 32, 64) and ic07-ic10 (128, 256, 512, 1024)."""
    types = {16: b"icp4", 32: b"icp5", 64: b"icp6", 128: b"ic07", 256: b"ic08", 512: b"ic09", 1024: b"ic10"}
    chunks = b"".join(types[n] + struct.pack(">I", 8 + len(pngs[n])) + pngs[n] for n in sorted(types))
    path.write_bytes(b"icns" + struct.pack(">I", 8 + len(chunks)) + chunks)


def main() -> int:
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)         # noqa: F841 (painting needs an application)
    master = QImage(str(ASSETS / "icon-source.png"))
    if master.isNull():
        print("assets/icon-source.png is missing or unreadable", file=sys.stderr)
        return 1
    RESOURCES.mkdir(parents=True, exist_ok=True)
    (ASSETS / "icon.png").write_bytes(render(master, 512))
    (RESOURCES / "app-icon.png").write_bytes(render(master, 256))
    write_ico(ASSETS / "icon.ico", {n: render(master, n) for n in (16, 24, 32, 48, 64, 128, 256)})
    write_icns(ASSETS / "icon.icns", {n: render(master, n, margin=0.1) for n in (16, 32, 64, 128, 256, 512, 1024)})
    for f in ("icon.png", "icon.ico", "icon.icns"):
        print(f"assets/{f}: {(ASSETS / f).stat().st_size:,} bytes")
    print(f"echem_analyzer/resources/app-icon.png: {(RESOURCES / 'app-icon.png').stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Icone PNG di Shifter da docs/consegne/logo.svg.    python3 tools/consegne_icone.py"""
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

DEST = Path(__file__).resolve().parent.parent / "docs" / "consegne"
app = QGuiApplication(sys.argv[:1])
logo = QSvgRenderer(str(DEST / "logo.svg"))
# «pieno»: Android (maskable) e iOS ritagliano da soli la forma, quindi fondo fino ai bordi e disegno più piccolo
for name, size, full in (("icon-192.png", 192, False), ("icon-512.png", 512, False),
                         ("icon-maskable-512.png", 512, True), ("apple-touch-icon.png", 180, True)):
    img = QImage(size, size, QImage.Format_ARGB32)
    img.fill(QColor("#101411") if full else Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    m = size * 0.08 if full else 0
    logo.render(p, QRectF(m, m, size - 2 * m, size - 2 * m))
    p.end()
    img.save(str(DEST / name))
print("icone scritte in", DEST)

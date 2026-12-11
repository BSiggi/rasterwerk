"""SB Rasterwerk – Programmfenster (PySide6)."""
from __future__ import annotations

import json
import math
import os
import sys
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PySide6.QtCore import QLocale, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QBrush, QColor, QIcon, QImage, QKeySequence, QLinearGradient,
                           QPainter, QPainterPath, QPalette, QPen, QPixmap, QShortcut)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QDialog, QHeaderView, QPlainTextEdit, QTableWidget, QTableWidgetItem, QColorDialog, QComboBox, QDoubleSpinBox,
                               QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
                               QMainWindow, QMessageBox, QProgressDialog, QPushButton, QScrollArea,
                               QSizePolicy, QSlider, QVBoxLayout, QWidget)

from . import core
from .hotfolder import HotFolder

ACC = "#d4006f"
CFG_DIR = os.path.join(os.path.expanduser("~"), ".rasterwerk")
CFG = os.path.join(CFG_DIR, "einstellungen.json")

SLIDERS = {
    "raster": [("lpi", "Raster (LPI)", 15, 85, 1, ""), ("angle", "Winkel", 0, 90, 0.5, "°")],
    "knock": [("tol", "Toleranz", 0, 60, 1, ""), ("soft", "Übergang", 1, 80, 1, "")],
    "comp": [("comp", "Abdunklung ausgleichen", 0, 50, 1, ""), ("lift", "Farben aufhellen", 0, 50, 1, "")],
    "fade": [("fade", "Rand ausblenden", 0, 45, 1, " %")],
    "tone": [("den", "Dichte", -50, 50, 1, ""), ("con", "Kontrast", -50, 50, 1, ""),
             ("mid", "Mitteltöne", -50, 50, 1, ""), ("grain", "Körnung", 0, 60, 1, ""),
             ("min", "Kleinster Punkt", 0, 30, 1, " %"), ("max", "Ab hier voll", 70, 100, 1, " %"),
             ("gain", "Punktzuwachs beim Pressen ausgleichen", 0, 25, 1, " %"),
             ("detail", "Details schützen bis (Linien/Schrift)", 0, 2, 0.1, " mm")],
}

STYLE = f"""
* {{ font-size: 13px; }}
QMainWindow, QWidget#panel, QScrollArea {{ background: #17181b; color: #ecebe7; }}
QWidget#bar, QWidget#top {{ background: #1e1f23; }}
QLabel {{ color: #ecebe7; }}
QLabel.h {{ color: #9b9ca3; font-weight: 700; margin-top: 14px; }}
QLabel.hint {{ color: #9b9ca3; font-size: 12px; }}
QPushButton {{ background: #26282d; color: #ecebe7; border: 1px solid #34363c; border-radius: 8px; padding: 7px 12px; }}
QPushButton:hover {{ border-color: #6b6d74; }}
QPushButton:checked {{ background: {ACC}; border-color: {ACC}; color: white; }}
QPushButton#pri {{ background: {ACC}; border-color: {ACC}; color: white; font-weight: 700; padding: 8px 18px; }}
QPushButton.pre {{ text-align: left; padding: 8px 10px; }}
QPushButton.sw {{ border-radius: 13px; min-width: 26px; max-width: 26px; min-height: 26px; max-height: 26px; padding: 0; border: 2px solid #34363c; }}
QPushButton.sw:checked {{ border: 3px solid {ACC}; }}
QComboBox, QLineEdit, QDoubleSpinBox {{ background: #0f1012; color: #ecebe7; border: 1px solid #34363c; border-radius: 6px; padding: 5px 8px; min-height: 22px; }}
QSlider::groove:horizontal {{ height: 4px; background: #34363c; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACC}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: white; width: 16px; margin: -7px 0; border-radius: 8px; }}
QProgressDialog QLabel {{ color: #ecebe7; }}
"""


def app_icon() -> QIcon:
    pm = QPixmap(256, 256)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor("#15161a"))
    p.setPen(Qt.NoPen)
    p.drawEllipse(4, 4, 248, 248)
    p.setBrush(QColor(ACC))
    for j in range(3):
        for i in range(3):
            r = 10 + (i + j) * 6
            p.drawEllipse(QPointF(76 + i * 52, 76 + j * 52), r, r)
    p.end()
    return QIcon(pm)


def np_to_qimage(arr: np.ndarray) -> QImage:
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    return QImage(arr.data, w, h, w * 4, QImage.Format_RGBA8888).copy()


_wm_cache = {}


def white_mask(img: QImage) -> QImage:
    """Zeigt, wo der RIP Weiß unterlegt: jedes deckende Pixel in Weiß."""
    key = img.cacheKey()
    if key not in _wm_cache:
        m = img.convertToFormat(QImage.Format_ARGB32_Premultiplied)
        p = QPainter(m); p.setCompositionMode(QPainter.CompositionMode_SourceIn); p.fillRect(m.rect(), QColor("white")); p.end()
        _wm_cache.clear(); _wm_cache[key] = m
    return _wm_cache[key]


def checker_brush() -> QBrush:
    pm = QPixmap(16, 16)
    pm.fill(QColor("#d9d9d9"))
    p = QPainter(pm)
    p.fillRect(0, 0, 8, 8, QColor("#f4f4f4"))
    p.fillRect(8, 8, 8, 8, QColor("#f4f4f4"))
    p.end()
    return QBrush(pm)


def shirt_path() -> tuple[QPainterPath, QPainterPath]:
    s = QPainterPath()
    s.moveTo(36, 6); s.quadTo(50, 14, 64, 6); s.lineTo(80, 10); s.lineTo(97, 28); s.lineTo(86, 40)
    s.lineTo(77, 34); s.lineTo(77, 96); s.quadTo(50, 98, 23, 96); s.lineTo(23, 34); s.lineTo(14, 40)
    s.lineTo(3, 28); s.lineTo(20, 10); s.closeSubpath()
    n = QPainterPath()
    n.moveTo(36, 6); n.quadTo(50, 18, 64, 6); n.quadTo(50, 10, 36, 6); n.closeSubpath()
    return s, n


def paint_shirt(p, W, H, color, img, out_cm, out_size, shirt, neck, noise, rect):
    k = min(W, H) / 100 * 0.96
    p.save()
    p.translate((W - 100 * k) / 2, (H - 100 * k) / 2)
    p.scale(k, k)
    p.setPen(Qt.NoPen)
    p.fillPath(shirt, QColor(color))
    p.save()
    p.setClipPath(shirt)
    uw = out_cm / 1.05
    uh = uw * out_size[1] / out_size[0]
    p.setRenderHint(QPainter.SmoothPixmapTransform, True)
    p.drawImage(QRectF(50 - uw / 2, 20, uw, uh), img)
    p.setCompositionMode(QPainter.CompositionMode_Overlay)
    p.setOpacity(0.35)
    p.save(); p.resetTransform(); p.fillRect(rect, noise); p.restore()
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)
    p.setOpacity(1)
    g = QLinearGradient(0, 0, 100, 0)
    for pos, col in ((0, QColor(0, 0, 0, 14)), (0.23, QColor(0, 0, 0, 40)), (0.36, QColor(0, 0, 0, 0)),
                     (0.5, QColor(255, 255, 255, 6)), (0.64, QColor(0, 0, 0, 0)), (0.77, QColor(0, 0, 0, 40)),
                     (1, QColor(0, 0, 0, 14))):
        g.setColorAt(pos, col)
    p.fillRect(QRectF(0, 0, 100, 100), g)
    p.fillPath(neck, QColor(0, 0, 0, 90))
    p.restore()
    pen = QPen(QColor(0, 0, 0, 64)); pen.setWidthF(0.4)
    p.setPen(pen); p.setBrush(Qt.NoBrush); p.drawPath(shirt)
    p.drawLine(QPointF(23, 34), QPointF(20, 10)); p.drawLine(QPointF(77, 34), QPointF(80, 10))
    p.restore()


class Bus(QObject):
    preview_done = Signal(int, object, bool)
    lupe_done = Signal(int, object)
    loaded = Signal(object, object, float)
    failed = Signal(str)
    progress = Signal(float)
    exported = Signal(str, float)
    hot_event = Signal(str)


# ------------------------------------------------------------------ Vorschau
class Preview(QWidget):
    clicked_at = Signal(float, float)
    need_lupe = Signal()

    def __init__(self):
        super().__init__()
        self.setMinimumSize(320, 320)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.mode = "cut"; self.bg = "chk"; self.shirt = "#141414"; self.show_orig = False
        self.zoom = 2; self.pan = [0.0, 0.0]
        self.out_size = (1, 1); self.out_cm = 25.0
        self.proc = None; self.orig = None; self.simulated = False
        self.lupe = None          # (QImage verarbeitet, QImage original, x, y)
        self.lupe_busy = False
        self.message = "Bild öffnen oder hierher ziehen"
        self._chk = checker_brush()
        self._shirt, self._neck = shirt_path()
        self._drag = None
        noise = (np.random.default_rng(1).random((96, 96)) * 64 + 96).astype(np.uint8)
        rgba = np.dstack([noise, noise, noise, np.full_like(noise, 255)])
        self._noise = QBrush(QPixmap.fromImage(np_to_qimage(rgba)))
        self.setMouseTracking(False)

    # Geometrie
    def fit_rect(self) -> QRectF:
        W, H = self.width(), self.height()
        ow, oh = self.out_size
        f = min(W / ow, H / oh) * 0.92
        w, h = ow * f, oh * f
        return QRectF((W - w) / 2, (H - h) / 2, w, h)

    def view_region(self):
        vw, vh = self.width() / self.zoom, self.height() / self.zoom
        return self.pan[0], self.pan[1], vw, vh

    def clamp_pan(self):
        ow, oh = self.out_size
        vw, vh = self.width() / self.zoom, self.height() / self.zoom
        for i, (o, v) in enumerate(((ow, vw), (oh, vh))):
            self.pan[i] = (o - v) / 2 if v >= o else max(0, min(self.pan[i], o - v))

    def center_on(self, fx, fy):
        ow, oh = self.out_size
        self.pan = [ow * fx - self.width() / self.zoom / 2, oh * fy - self.height() / self.zoom / 2]
        self.clamp_pan()

    def lupe_covers(self):
        if not self.lupe:
            return False
        img, _, x, y = self.lupe
        px, py, vw, vh = self.view_region()
        ow, oh = self.out_size
        return (x <= max(0, px) and y <= max(0, py) and x + img.width() >= min(ow, px + vw)
                and y + img.height() >= min(oh, py + vh))

    # Zeichnen
    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#0b0b0d") if self.mode != "shirt" else QColor("#d9d6cf"))
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.setRenderHint(QPainter.Antialiasing, True)
        if self.proc is None:
            p.setPen(QColor("#9b9ca3"))
            p.drawText(self.rect(), Qt.AlignCenter, self.message)
            return
        if self.mode == "cut":
            r = self.fit_rect()
            p.fillRect(r, QColor(self.shirt) if self.bg != "chk" else self._chk)
            p.drawImage(r, self.orig if self.show_orig else (white_mask(self.proc) if self.bg == "white" else self.proc))
        elif self.mode == "zoom":
            self.paint_zoom(p)
        else:
            self.paint_shirt(p)
        if self.lupe_busy and self.mode == "zoom":
            p.setPen(QColor("#ffffff"))
            p.fillRect(QRectF(self.width() - 190, 10, 180, 28), QColor(0, 0, 0, 170))
            p.drawText(QRectF(self.width() - 190, 10, 180, 28), Qt.AlignCenter, "Lupe lädt Originaldaten …")
        if self.simulated and self.mode != "zoom":
            p.setPen(QColor("#9b9ca3") if self.mode == "cut" else QColor("#55575d"))
            p.drawText(QRectF(10, self.height() - 28, self.width() - 20, 24), Qt.AlignLeft,
                       "Übersicht zeigt die Tonwerte. Echte Punkte siehst du in der Lupe.")

    def paint_zoom(self, p: QPainter):
        ow, oh = self.out_size
        z = self.zoom
        px, py, vw, vh = self.view_region()
        area = QRectF(-px * z, -py * z, ow * z, oh * z).intersected(QRectF(self.rect()))
        p.fillRect(area, QColor(self.shirt) if self.bg != "chk" else self._chk)
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        if self.lupe:
            img, orig, x, y = self.lupe
            src = orig if self.show_orig else (white_mask(img) if self.bg == "white" else img)
            p.drawImage(QRectF((x - px) * z, (y - py) * z, img.width() * z, img.height() * z), src)
        else:
            # Platzhalter aus der Übersicht, bis die echten Daten da sind
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            p.drawImage(QRectF(-px * z, -py * z, ow * z, oh * z), self.orig if self.show_orig else self.proc)

    def paint_shirt(self, p: QPainter):
        paint_shirt(p, self.width(), self.height(), self.shirt, self.orig if self.show_orig else self.proc,
                    self.out_cm, self.out_size, self._shirt, self._neck, self._noise, self.rect())

    # Maus
    def mousePressEvent(self, e):
        if self.proc is None:
            return
        if self.mode == "zoom":
            self._drag = (e.position().x(), e.position().y(), *self.pan)
        elif self.mode == "cut":
            r = self.fit_rect()
            fx = (e.position().x() - r.x()) / r.width()
            fy = (e.position().y() - r.y()) / r.height()
            if 0 <= fx <= 1 and 0 <= fy <= 1:
                self.clicked_at.emit(fx, fy)

    def mouseMoveEvent(self, e):
        if self._drag:
            x0, y0, px, py = self._drag
            self.pan = [px - (e.position().x() - x0) / self.zoom, py - (e.position().y() - y0) / self.zoom]
            self.clamp_pan()
            self.update()

    def mouseReleaseEvent(self, e):
        if self._drag:
            self._drag = None
            if not self.lupe_covers():
                self.need_lupe.emit()

    def resizeEvent(self, e):
        if self.mode == "zoom":
            self.clamp_pan()
            if not self.lupe_covers():
                self.need_lupe.emit()


# ------------------------------------------------------------------ Regler
class SliderRow(QWidget):
    changed = Signal(str, float)

    def __init__(self, key, label, lo, hi, step, unit):
        super().__init__()
        self.key, self.step, self.unit = key, step, unit
        lay = QVBoxLayout(self); lay.setContentsMargins(0, 4, 0, 0); lay.setSpacing(2)
        top = QHBoxLayout(); self.lab = QLabel(label); self.val = QLabel()
        self.val.setProperty("class", "hint")
        top.addWidget(self.lab); top.addStretch(); top.addWidget(self.val); lay.addLayout(top)
        self.s = QSlider(Qt.Horizontal)
        self.s.setRange(round(lo / step), round(hi / step))
        self.s.valueChanged.connect(self._ch)
        lay.addWidget(self.s)

    def set(self, v):
        self.s.blockSignals(True); self.s.setValue(round(v / self.step)); self.s.blockSignals(False)
        self._label(v)

    def _label(self, v):
        txt = f"{v:g}".replace(".", ",")
        self.val.setText(txt + self.unit)

    def _ch(self, iv):
        v = iv * self.step
        self._label(v)
        self.changed.emit(self.key, v)


# ------------------------------------------------------------------ Hot-Folder-Fenster
class HotDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Hot-Folder – automatische Ordner")
        self.resize(900, 520)
        lay = QVBoxLayout(self)
        info = QLabel("Jede Zeile ist ein überwachter Ordner. Lege Bilder in den Eingang, SB Rasterwerk rastert sie mit den "
                      "gespeicherten Einstellungen in Originalgröße und legt sie im Ausgang ab. Originale wandern nach "
                      "„erledigt“. Das Programm muss dafür geöffnet bleiben.")
        info.setWordWrap(True); lay.addWidget(info)
        self.tab = QTableWidget(0, 4); self.tab.setHorizontalHeaderLabels(["Eingang", "Ausgang", "Einstellungen", "Shirt"])
        self.tab.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch); self.tab.setSelectionBehavior(QTableWidget.SelectRows)
        lay.addWidget(self.tab, 1)
        row = QHBoxLayout()
        self.src_box = QComboBox(); self.src_box.addItem("Aktuelle Einstellungen", None)
        for i, (n, _, _) in enumerate(core.PRESETS):
            self.src_box.addItem(f"Preset: {n}", ("pre", i))
        for o in main.own:
            self.src_box.addItem(f"Eigenes: {o['n']}", ("own", o["n"]))
        b_add = QPushButton("Ordner hinzufügen …"); b_add.clicked.connect(self.add)
        b_del = QPushButton("Entfernen"); b_del.clicked.connect(self.remove)
        row.addWidget(QLabel("Mit:")); row.addWidget(self.src_box, 1); row.addWidget(b_add); row.addWidget(b_del)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.b_run = QPushButton("Starten"); self.b_run.setObjectName("pri"); self.b_run.clicked.connect(self.toggle)
        row.addStretch(); row.addWidget(self.b_run); lay.addLayout(row)
        self.log = QPlainTextEdit(readOnly=True); self.log.setMaximumHeight(150); lay.addWidget(self.log)
        self.hf = None
        main.bus.hot_event.connect(self.on_event)
        self.fill()

    def rules(self):
        return self.main.cfg.setdefault("hot", [])

    def fill(self):
        self.tab.setRowCount(0)
        for r in self.rules():
            i = self.tab.rowCount(); self.tab.insertRow(i)
            for j, v in enumerate((r["inp"], r["out"], r.get("name", ""), r.get("shirt", ""))):
                it = QTableWidgetItem(v); it.setFlags(it.flags() & ~Qt.ItemIsEditable); self.tab.setItem(i, j, it)

    def add(self):
        inp = QFileDialog.getExistingDirectory(self, "Eingangsordner wählen")
        if not inp:
            return
        out = QFileDialog.getExistingDirectory(self, "Ausgangsordner wählen", inp)
        if not out:
            return
        if os.path.abspath(out) == os.path.abspath(inp):
            QMessageBox.warning(self, core.APP_NAME, "Eingang und Ausgang müssen verschiedene Ordner sein."); return
        d = self.src_box.currentData()
        if d is None:
            P, name = dict(self.main.P), "Aktuelle Einstellungen"
        elif d[0] == "pre":
            P, name = core.preset_params(d[1]), core.PRESETS[d[1]][0]
        else:
            o = next(o for o in self.main.own if o["n"] == d[1]); P, name = dict(o["p"]), o["n"]
        self.rules().append(dict(inp=inp, out=out, P=P, name=name, shirt=self.main.shirt, fmt="png"))
        self.main.save_cfg(); self.fill()

    def remove(self):
        rows = sorted({i.row() for i in self.tab.selectedIndexes()}, reverse=True)
        for r in rows:
            del self.rules()[r]
        self.main.save_cfg(); self.fill()

    def toggle(self):
        if self.hf and self.hf.running:
            self.hf.stop(); self.b_run.setText("Starten"); return
        if not self.rules():
            QMessageBox.information(self, core.APP_NAME, "Bitte zuerst einen Ordner hinzufügen."); return
        self.hf = HotFolder(self.rules(), on_event=self.main.bus.hot_event.emit)
        self.hf.start(); self.b_run.setText("Anhalten")

    def on_event(self, t):
        self.log.appendPlainText(time.strftime("%H:%M:%S ") + t)
        self.main.statusBar().showMessage("Hot-Folder: " + t, 5000)


# ------------------------------------------------------------------ Hauptfenster
class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{core.APP_NAME} {core.VERSION} – Halbton für DTF")
        self.setWindowIcon(app_icon())
        self.resize(1400, 900)
        self.setAcceptDrops(True)
        self.bus = Bus()
        self.pool = ThreadPoolExecutor(1)       # Vorschau
        self.lpool = ThreadPoolExecutor(1)      # Lupe
        self.gen = 0; self.lgen = 0
        self.src: core.Source | None = None
        self.proxy = None; self.proxy_scale = 1.0
        self.band = None                        # (numpy rgba, x, y) Originaldaten Lupe
        self.cfg = self.load_cfg()
        self.P = dict(core.DEFAULTS); self.P.update(self.cfg.get("params", {}))
        self.shirt = self.cfg.get("shirt", "#141414")
        self.own = self.cfg.get("presets", [])
        self.out_w = 0; self.dpi = 300.0
        self.active_pre = -1
        self.exporting = False; self.cancel_flag = False

        self.timer = QTimer(self, singleShot=True, interval=90, timeout=self.refresh)
        self.bus.preview_done.connect(self.on_preview)
        self.bus.lupe_done.connect(self.on_lupe)
        self.bus.loaded.connect(self.on_loaded)
        self.bus.failed.connect(self.on_failed)

        self.build()
        self.sync()

    # Einstellungen
    def load_cfg(self):
        try:
            with open(CFG, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def save_cfg(self):
        try:
            os.makedirs(CFG_DIR, exist_ok=True)
            with open(CFG, "w", encoding="utf-8") as f:
                json.dump({"params": self.P, "shirt": self.shirt, "presets": self.own,
                       "film_w": self.film_w.value() if hasattr(self, "film_w") else 60,
                       "price_m": self.price_m.value() if hasattr(self, "price_m") else 0,
                       "auto_apply": self.cfg.get("auto_apply", False), "hot": self.cfg.get("hot", []),
                           "lastdir": self.cfg.get("lastdir", "")}, f, ensure_ascii=False, indent=1)
        except OSError:
            pass

    # Aufbau
    def build(self):
        root = QWidget(); self.setCentralWidget(root)
        v = QVBoxLayout(root); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(0)

        top = QWidget(objectName="top"); th = QHBoxLayout(top); th.setContentsMargins(14, 8, 14, 8)
        logo = QLabel(); logo.setPixmap(app_icon().pixmap(32, 32))
        name = QLabel(f"<b style='font-size:20px'>{core.APP_NAME}</b>  <span style='color:#9b9ca3'>Halbton für DTF · Version {core.VERSION}</span>")
        th.addWidget(logo); th.addWidget(name); th.addStretch()
        b_open = QPushButton("Bild öffnen …"); b_open.clicked.connect(self.open_dialog)
        self.b_exp = QPushButton("Exportieren …", objectName="pri"); self.b_exp.clicked.connect(self.export_dialog)
        b_batch = QPushButton("Mehrere Dateien …"); b_batch.setToolTip("Viele Dateien mit den aktuellen Einstellungen in Originalgröße exportieren")
        b_batch.clicked.connect(self.batch_dialog)
        b_hot = QPushButton("Hot-Folder …"); b_hot.setToolTip("Ordner überwachen und neue Dateien automatisch rastern")
        b_hot.clicked.connect(self.hot_dialog)
        b_mock = QPushButton("Kunden-Mockup …"); b_mock.setToolTip("Motiv auf mehreren Shirtfarben als JPG speichern")
        b_mock.clicked.connect(self.mockup_dialog)
        b_gang = QPushButton("Gang-Sheet …"); b_gang.setToolTip("Viele Motive platzsparend auf einen Filmbogen setzen")
        b_gang.clicked.connect(self.gang_dialog)
        th.addWidget(b_open); th.addWidget(b_batch); th.addWidget(b_hot); th.addWidget(b_gang); th.addWidget(b_mock); th.addWidget(self.b_exp)
        v.addWidget(top)
        self.sug = QWidget(); self.sug.setStyleSheet("background:#2a1f2a;")
        sl_ = QHBoxLayout(self.sug); sl_.setContentsMargins(14, 6, 14, 6)
        self.sug_text = QLabel(); self.sug_text.setWordWrap(True)
        self.sug_apply = QPushButton("Übernehmen"); self.sug_apply.setObjectName("pri"); self.sug_apply.clicked.connect(self.apply_suggestion)
        b_ign = QPushButton("Ignorieren"); b_ign.clicked.connect(lambda: self.sug.hide())
        self.auto_cb = QCheckBox("Vorschläge immer automatisch übernehmen"); self.auto_cb.setChecked(self.cfg.get("auto_apply", False))
        self.auto_cb.toggled.connect(lambda v: (self.cfg.__setitem__("auto_apply", v), self.save_cfg()))
        sl_.addWidget(self.sug_text, 1); sl_.addWidget(self.auto_cb); sl_.addWidget(self.sug_apply); sl_.addWidget(b_ign)
        self.sug.hide(); self.suggestion = None
        v.addWidget(self.sug)

        body = QHBoxLayout(); body.setSpacing(0); v.addLayout(body, 1)

        # Bedienfeld
        panel = QWidget(objectName="panel"); pl = QVBoxLayout(panel); pl.setContentsMargins(14, 6, 14, 20)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(panel); sc.setFixedWidth(400); sc.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        sc.setFrameShape(QFrame.NoFrame)
        body.addWidget(sc)

        def head(t):
            l = QLabel(t); l.setProperty("class", "h"); pl.addWidget(l)

        def hint(t):
            l = QLabel(t); l.setProperty("class", "hint"); l.setWordWrap(True); pl.addWidget(l); return l

        head("1. Preset wählen")
        grid = QGridLayout(); grid.setSpacing(6)
        self.pre_btns = []
        for i, (n, d, _) in enumerate(core.PRESETS):
            b = QPushButton(f"{n}\n{d}"); b.setProperty("class", "pre"); b.setCheckable(True)
            b.setMinimumHeight(52); b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed); b.setToolTip(d)
            b.clicked.connect(lambda _=False, i=i: self.apply_preset(i))
            grid.addWidget(b, i // 2, i % 2); self.pre_btns.append(b)
        pl.addLayout(grid)
        row = QHBoxLayout()
        self.own_box = QComboBox(); self.own_box.setPlaceholderText("Eigene Presets")
        self.own_box.activated.connect(self.load_own)
        b_del = QPushButton("Löschen"); b_del.clicked.connect(self.del_own)
        row.addWidget(self.own_box, 1); row.addWidget(b_del); pl.addLayout(row)
        row = QHBoxLayout()
        self.own_name = QLineEdit(placeholderText="Name für eigenes Preset", maxLength=30)
        b_save = QPushButton("Speichern"); b_save.clicked.connect(self.save_own)
        row.addWidget(self.own_name, 1); row.addWidget(b_save); pl.addLayout(row)

        head("2. Druckgröße")
        row = QHBoxLayout()
        self.w_cm = QDoubleSpinBox(decimals=1, minimum=1, maximum=5000, singleStep=0.5, suffix=" cm")
        self.w_cm.valueChanged.connect(self.on_size)
        self.dpi_box = QComboBox(); self.dpi_box.addItems(["300", "360", "600"]); self.dpi_box.setEditable(True)
        self.dpi_box.currentTextChanged.connect(self.on_size)
        row.addWidget(QLabel("Breite")); row.addWidget(self.w_cm, 1); row.addWidget(QLabel("DPI")); row.addWidget(self.dpi_box)
        pl.addLayout(row)
        self.size_hint = hint("")
        b_orig = QPushButton("Originalgröße der Datei"); b_orig.clicked.connect(self.orig_size); pl.addWidget(b_orig)

        head("3. Feinschliff")
        hint("Punktform")
        sg = QGridLayout(); sg.setSpacing(4); self.shape_grp = QButtonGroup(self)
        for i, (k, (n, _)) in enumerate(core.SHAPES.items()):
            b = QPushButton(n); b.setCheckable(True); b.setProperty("key", k)
            b.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed); b.setMinimumHeight(34)
            self.shape_grp.addButton(b); sg.addWidget(b, i // 4, i % 4)
        self.shape_grp.buttonClicked.connect(lambda b: self.set_p(shape=b.property("key")))
        pl.addLayout(sg)
        self.sl = {}
        for k, l, lo, hi, st, u in SLIDERS["raster"]:
            self.add_slider(pl, k, l, lo, hi, st, u)
        hint("Hintergrund aussparen (wird transparent)")
        self.knock = QComboBox()
        for k, t in (("off", "Nichts aussparen"), ("black", "Schwarz aussparen"), ("white", "Weiß aussparen"), ("shirt", "Shirtfarbe aussparen")):
            self.knock.addItem(t, k)
        self.knock.currentIndexChanged.connect(lambda _: self.set_p(knock=self.knock.currentData()))
        pl.addWidget(self.knock)
        self.knock_box = QWidget(); kl = QVBoxLayout(self.knock_box); kl.setContentsMargins(0, 0, 0, 0)
        for k, l, lo, hi, st, u in SLIDERS["knock"]:
            self.add_slider(kl, k, l, lo, hi, st, u)
        pl.addWidget(self.knock_box)
        hint("Ausgleich (Raster und ausgesparte Flächen lassen das Motiv dunkler wirken)")
        for k, l, lo, hi, st, u in SLIDERS["comp"]:
            self.add_slider(pl, k, l, lo, hi, st, u)
        b_auto = QPushButton("Automatisch für Shirtfarbe ausgleichen")
        b_auto.clicked.connect(lambda: self.set_p(**core.auto_comp(self.shirt)))
        pl.addWidget(b_auto)
        for k, l, lo, hi, st, u in SLIDERS["fade"]:
            self.add_slider(pl, k, l, lo, hi, st, u)
        self.fshape = QComboBox(); self.fshape.addItem("Oval auslaufen", "oval"); self.fshape.addItem("Rechteckig auslaufen", "rect")
        self.fshape.currentIndexChanged.connect(lambda _: self.set_p(fshape=self.fshape.currentData()))
        pl.addWidget(self.fshape)
        for k, l, lo, hi, st, u in SLIDERS["tone"]:
            self.add_slider(pl, k, l, lo, hi, st, u)
        hint("Druckfarbe")
        row = QHBoxLayout()
        self.cmode = QComboBox(); self.cmode.addItem("Originalfarben behalten", "orig"); self.cmode.addItem("Einfarbig", "mono")
        self.cmode.currentIndexChanged.connect(lambda _: self.set_p(cmode=self.cmode.currentData()))
        self.mono_btn = QPushButton("Farbe …"); self.mono_btn.clicked.connect(self.pick_mono)
        row.addWidget(self.cmode, 1); row.addWidget(self.mono_btn); pl.addLayout(row)
        head("4. Materialkosten (optional)")
        row = QHBoxLayout()
        self.film_w = QDoubleSpinBox(decimals=0, minimum=10, maximum=200, suffix=" cm"); self.film_w.setValue(self.cfg.get("film_w", 60))
        self.price_m = QDoubleSpinBox(decimals=2, minimum=0, maximum=999, suffix=" €/m"); self.price_m.setValue(self.cfg.get("price_m", 0))
        self.film_w.setToolTip("Breite deiner Filmrolle"); self.price_m.setToolTip("Was dich ein laufender Meter fertig gedruckter Film kostet (0 = aus)")
        self.film_w.valueChanged.connect(self.sync); self.price_m.valueChanged.connect(self.sync)
        row.addWidget(QLabel("Film")); row.addWidget(self.film_w); row.addWidget(QLabel("Preis")); row.addWidget(self.price_m)
        pl.addLayout(row)
        b_reset = QPushButton("Alles zurücksetzen"); b_reset.clicked.connect(lambda: self.apply_preset(0))
        pl.addSpacing(10); pl.addWidget(b_reset)
        tip = hint("Tipp: Weiß-Unterbau und Choke stellst du im RIP ein (Start: 0,1 mm Choke). "
                   "Die Datei enthält nur ganz deckende oder ganz transparente Pixel, damit keine milchigen Ränder entstehen. "
                   "Leertaste gedrückt halten zeigt das Original.")
        tip.setContentsMargins(0, 14, 0, 0)
        pl.addStretch()

        # Arbeitsfläche
        work = QWidget(); wl = QVBoxLayout(work); wl.setContentsMargins(0, 0, 0, 0); wl.setSpacing(0)
        bar = QWidget(objectName="bar"); bl = QHBoxLayout(bar); bl.setContentsMargins(10, 6, 10, 6)
        self.view_grp = QButtonGroup(self)
        for k, t in (("cut", "Freigestellt"), ("zoom", "Lupe"), ("shirt", "Auf Shirt")):
            b = QPushButton(t); b.setCheckable(True); b.setProperty("key", k); self.view_grp.addButton(b); bl.addWidget(b)
            if k == "cut":
                b.setChecked(True)
        self.view_grp.buttonClicked.connect(lambda b: self.set_view(b.property("key")))
        self.zoom_box = QComboBox(); self.zoom_box.addItems(["100 %", "200 %", "400 %", "800 %"]); self.zoom_box.setCurrentIndex(1)
        self.zoom_box.currentIndexChanged.connect(self.on_zoom); bl.addWidget(self.zoom_box)
        bl.addSpacing(10)
        self.sw_grp = QButtonGroup(self)
        for n, c in core.SHIRTS:
            b = QPushButton(); b.setProperty("class", "sw"); b.setCheckable(True); b.setToolTip(n)
            b.setStyleSheet(f"background:{c}"); b.setProperty("col", c); self.sw_grp.addButton(b); bl.addWidget(b)
        self.sw_grp.buttonClicked.connect(lambda b: self.set_shirt(b.property("col")))
        b_cs = QPushButton("Eigene …"); b_cs.clicked.connect(self.pick_shirt); bl.addWidget(b_cs)
        self.bg_box = QComboBox(); self.bg_box.addItem("Karo dahinter", "chk"); self.bg_box.addItem("Shirtfarbe dahinter", "shirt"); self.bg_box.addItem("Weiß-Unterbau zeigen", "white")
        self.bg_box.currentIndexChanged.connect(self.on_bg); bl.addWidget(self.bg_box)
        bl.addStretch()
        self.b_orig = QPushButton("Original zeigen"); self.b_orig.setToolTip("Gedrückt halten (oder Leertaste)")
        self.b_orig.pressed.connect(lambda: self.hold(True)); self.b_orig.released.connect(lambda: self.hold(False))
        bl.addWidget(self.b_orig)
        wl.addWidget(bar)
        self.pv = Preview(); wl.addWidget(self.pv, 1)
        self.pv.clicked_at.connect(self.lupe_at); self.pv.need_lupe.connect(self.request_lupe)
        self.info = QLabel(); self.info.setObjectName("info"); self.info.setWordWrap(True)
        self.info.setStyleSheet("background:#1e1f23;padding:7px 12px;")
        wl.addWidget(self.info)
        body.addWidget(work, 1)

    def add_slider(self, lay, k, l, lo, hi, st, u):
        s = SliderRow(k, l, lo, hi, st, u); s.changed.connect(lambda key, val: self.set_p(**{key: val}))
        lay.addWidget(s); self.sl[k] = s

    # Zustand
    def sync(self):
        for k, s in self.sl.items():
            s.set(self.P[k])
        for b in self.shape_grp.buttons():
            b.setChecked(b.property("key") == self.P["shape"])
        for i, b in enumerate(self.pre_btns):
            b.setChecked(i == self.active_pre)
        for b in self.sw_grp.buttons():
            b.setChecked(b.property("col") == self.shirt)
        self.knock.blockSignals(True); self.knock.setCurrentIndex(self.knock.findData(self.P["knock"])); self.knock.blockSignals(False)
        self.knock_box.setVisible(self.P["knock"] != "off")
        self.fshape.blockSignals(True); self.fshape.setCurrentIndex(self.fshape.findData(self.P.get("fshape", "oval"))); self.fshape.blockSignals(False)
        self.fshape.setVisible(self.P.get("fade", 0) > 0)
        self.cmode.blockSignals(True); self.cmode.setCurrentIndex(self.cmode.findData(self.P["cmode"])); self.cmode.blockSignals(False)
        self.mono_btn.setVisible(self.P["cmode"] == "mono")
        self.mono_btn.setStyleSheet(f"border-left: 14px solid {self.P['mono']}")
        self.zoom_box.setVisible(self.pv.mode == "zoom")
        self.bg_box.setVisible(self.pv.mode != "shirt")
        self.own_box.blockSignals(True); self.own_box.clear()
        for o in self.own:
            self.own_box.addItem(o["n"])
        self.own_box.setCurrentIndex(-1); self.own_box.blockSignals(False)
        self.update_info()
        self.save_cfg()

    def set_p(self, keep_pre=False, **kw):
        self.P.update(kw)
        if not keep_pre:
            self.active_pre = -1
        self.sync()
        self.schedule()

    def apply_preset(self, i):
        self.active_pre = i
        self.P = core.preset_params(i)
        self.sync(); self.schedule()

    def save_own(self):
        n = self.own_name.text().strip()
        if not n:
            self.own_name.setFocus(); return
        self.own = [o for o in self.own if o["n"] != n] + [{"n": n, "p": dict(self.P)}]
        self.own_name.clear(); self.sync()
        self.statusBar().showMessage(f"Preset „{n}“ gespeichert", 3000)

    def load_own(self, i):
        if 0 <= i < len(self.own):
            p = dict(core.DEFAULTS); p.update(self.own[i]["p"]); self.P = p
            self.active_pre = -1; self.sync(); self.schedule()

    def del_own(self):
        i = self.own_box.currentIndex()
        if 0 <= i < len(self.own):
            del self.own[i]; self.sync()

    def pick_mono(self):
        c = QColorDialog.getColor(QColor(self.P["mono"]), self, "Druckfarbe")
        if c.isValid():
            self.set_p(mono=c.name())

    def set_shirt(self, c):
        self.shirt = c; self.pv.shirt = c; self.sync()
        if self.P["knock"] == "shirt":
            self.schedule()
        self.pv.update()

    def pick_shirt(self):
        c = QColorDialog.getColor(QColor(self.shirt), self, "Shirtfarbe")
        if c.isValid():
            self.set_shirt(c.name())

    def on_bg(self):
        self.pv.bg = self.bg_box.currentData(); self.pv.update()

    def hold(self, on):
        self.pv.show_orig = on; self.pv.update()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat() and not isinstance(self.focusWidget(), (QLineEdit, QDoubleSpinBox, QComboBox)):
            self.hold(True); return
        super().keyPressEvent(e)

    def keyReleaseEvent(self, e):
        if e.key() == Qt.Key_Space and not e.isAutoRepeat():
            self.hold(False); return
        super().keyReleaseEvent(e)

    def set_view(self, m):
        if m == "zoom" and self.pv.mode != "zoom":
            self.pv.mode = m; self.pv.center_on(0.5, 0.5)
        self.pv.mode = m
        self.sync(); self.pv.update()
        if m == "zoom":
            self.request_lupe()

    def on_zoom(self, i):
        px, py, vw, vh = self.pv.view_region()
        cx, cy = px + vw / 2, py + vh / 2
        self.pv.zoom = [1, 2, 4, 8][i]
        self.pv.pan = [cx - self.pv.width() / self.pv.zoom / 2, cy - self.pv.height() / self.pv.zoom / 2]
        self.pv.clamp_pan(); self.pv.update()
        if not self.pv.lupe_covers():
            self.request_lupe()

    def lupe_at(self, fx, fy):
        self.pv.mode = "zoom"
        for b in self.view_grp.buttons():
            b.setChecked(b.property("key") == "zoom")
        self.pv.center_on(fx, fy); self.sync(); self.pv.update(); self.request_lupe()

    # Größe
    def out_h(self):
        return max(1, round(self.out_w * self.src.height / self.src.width)) if self.src else 1

    def on_size(self, *_):
        if not self.src:
            return
        try:
            dpi = float(self.dpi_box.currentText().replace(",", "."))
        except ValueError:
            return
        if not 50 <= dpi <= 2400:
            return
        self.dpi = dpi
        self.out_w = max(1, round(self.w_cm.value() / 2.54 * dpi))
        orig_cm = self.src.width / self.src.dpi * 2.54
        if abs(dpi - self.src.dpi) < 0.01 and abs(self.w_cm.value() - orig_cm) < 0.051:
            self.out_w = self.src.width          # Originalgröße: Pixel exakt behalten
        self.pv.out_size = (self.out_w, self.out_h()); self.pv.out_cm = self.w_cm.value()
        self.band = None; self.pv.lupe = None
        self.update_info(); self.schedule()

    def orig_size(self):
        if not self.src:
            return
        self.dpi_box.blockSignals(True); self.dpi_box.setCurrentText(f"{self.src.dpi:g}"); self.dpi_box.blockSignals(False)
        self.w_cm.setValue(round(self.src.width / self.src.dpi * 2.54, 1))
        self.on_size()

    def update_info(self):
        if not self.src:
            self.info.setText("Kein Bild geladen. Unterstützt: PNG, TIFF (auch BigTIFF), JPG, WEBP, HEIC.")
            return
        P = self.P; f = lambda n, d=2: f"{n:,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
        ow, oh = self.out_w, self.out_h()
        hcm = self.w_cm.value() * oh / ow
        self.size_hint.setText(f"Höhe {f(hcm, 1)} cm · {ow:,} × {oh:,} Pixel".replace(",", "."))
        parts = [f"<b>{os.path.basename(self.src.path)}</b> ({f(self.src.filesize / 1e9)} GB)",
                 f"Ausgabe {ow:,} × {oh:,} px bei {self.dpi:g} DPI".replace(",", ".")]
        warn = lambda t: f"<span style='color:#ffb15c'>{t}</span>"
        good = lambda t: f"<span style='color:#4fd08a'>{t}</span>"
        if core.SHAPES[P["shape"]][1]:
            cell, dmin = core.dot_info(P, self.dpi)
            parts.append(f"Punktabstand {f(cell)} mm")
            parts.append(warn(f"Kleinster Punkt ≈ {f(dmin)} mm, evtl. zu fein") if dmin < 0.12 else good(f"Kleinster Punkt ≈ {f(dmin)} mm"))
        if self.src.bands in (1, 3) and P["knock"] == "off":
            parts.append(warn("Bild hat keinen transparenten Hintergrund: wähle „Weiß aussparen“ oder ein Shirt-Preset"))
        up = ow / self.src.width
        if up > 1.6:
            parts.append(warn(f"Vorlage wird {f(up, 1)}-fach hochgerechnet"))
        if self.dpi / P["lpi"] < 3:
            parts.append(warn("Raster zu fein für diese Auflösung"))
        cost = core.material_cost(self.w_cm.value(), hcm, self.film_w.value(), self.price_m.value())
        if cost is not None:
            parts.append(f"Material ≈ {f(cost)} €")
        est = core.estimate_bytes(ow, oh, "png")
        parts.append(f"Export ca. {f(est / 1e9)} GB")
        self.info.setText(" · ".join(parts))

    # Laden
    def open_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Bild öffnen", self.cfg.get("lastdir", ""),
                                              "Bilder (*.png *.tif *.tiff *.jpg *.jpeg *.webp *.heic *.avif);;Alle Dateien (*)")
        if path:
            self.load(path)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if urls:
            self.load(urls[0].toLocalFile())

    def load(self, path):
        self.cfg["lastdir"] = os.path.dirname(path)
        self.pv.proc = None
        self.pv.message = f"Lade {os.path.basename(path)} …\nGroße Dateien werden einmal komplett gelesen, das kann etwas dauern."
        self.pv.update()
        self.b_exp.setEnabled(False)

        def job():
            try:
                t = time.time()
                src = core.open_source(path)
                arr, sc = core.proxy(src)
                self.bus.loaded.emit(src, arr, sc)
            except Exception as ex:  # noqa: BLE001
                self.bus.failed.emit(f"Datei konnte nicht geöffnet werden:\n{ex}")
        threading.Thread(target=job, daemon=True).start()

    def on_failed(self, msg):
        self.pv.message = "Bild öffnen oder hierher ziehen"; self.pv.update()
        self.b_exp.setEnabled(True)
        QMessageBox.warning(self, core.APP_NAME, msg)

    def on_loaded(self, src, arr, sc):
        self.src, self.proxy, self.proxy_scale = src, arr, sc
        self.pv.orig = np_to_qimage(arr)
        self.band = None; self.pv.lupe = None
        self.b_exp.setEnabled(True)
        self.dpi_box.blockSignals(True); self.dpi_box.setCurrentText(f"{src.dpi:g}"); self.dpi_box.blockSignals(False)
        self.w_cm.blockSignals(True); self.w_cm.setValue(round(src.width / src.dpi * 2.54, 1)); self.w_cm.blockSignals(False)
        self.on_size()
        self.pv.center_on(0.5, 0.5)
        self.suggestion = core.analyze(arr)
        if self.suggestion["params"] or self.suggestion.get("shirt"):
            if self.cfg.get("auto_apply"):
                self.apply_suggestion()
                self.statusBar().showMessage("Automatisch übernommen: " + self.suggestion["text"], 8000)
            else:
                self.sug_text.setText(self.suggestion["text"] + "  Deine Regler bleiben frei einstellbar.")
                self.sug_apply.show(); self.sug.show()
        elif self.suggestion["kind"] == "photo":
            self.sug_text.setText(self.suggestion["text"]); self.sug_apply.hide(); self.sug.show()
        else:
            self.sug.hide()
        self.refresh()

    def apply_suggestion(self):
        s = self.suggestion or {}
        if s.get("shirt"):
            self.set_shirt(s["shirt"])
        if s.get("params"):
            self.set_p(**s["params"])
        self.sug.hide()

    # Hot-Folder
    def hot_dialog(self):
        if not hasattr(self, "hot_dlg"):
            self.hot_dlg = HotDialog(self)
        self.hot_dlg.show(); self.hot_dlg.raise_()

    def gang_dialog(self):
        from .gang_ui import GangDialog
        if not hasattr(self, "gang_dlg"):
            self.gang_dlg = GangDialog(self)
        self.gang_dlg.show(); self.gang_dlg.raise_()

    # Kunden-Mockup
    def render_mockup(self, colors, size=900) -> QImage:
        n = len(colors)
        img = QImage(size * n, size + 70, QImage.Format_RGB32)
        img.fill(QColor("#ecebe6"))
        p = QPainter(img); p.setRenderHint(QPainter.Antialiasing)
        for i, c in enumerate(colors):
            p.save(); p.translate(i * size, 0)
            paint_shirt(p, size, size, c, self.pv.proc, self.pv.out_cm, self.pv.out_size,
                        self.pv._shirt, self.pv._neck, self.pv._noise, QRectF(0, 0, size, size).toRect())
            p.restore()
        p.setPen(QColor("#55575d"))
        f = p.font(); f.setPixelSize(22); p.setFont(f)
        name = os.path.basename(self.src.path) if self.src else ""
        p.drawText(QRectF(20, size + 10, size * n - 40, 50), Qt.AlignVCenter | Qt.AlignLeft,
                   f"{name}  ·  Druckbreite {self.w_cm.value():.1f} cm".replace(f"{self.w_cm.value():.1f}", f"{self.w_cm.value():.1f}".replace(".", ",")))
        p.end()
        return img

    def mockup_dialog(self):
        if self.pv.proc is None:
            return
        base = os.path.splitext(os.path.basename(self.src.path))[0]
        path, _ = QFileDialog.getSaveFileName(self, "Kunden-Mockup speichern",
                                              os.path.join(os.path.dirname(self.src.path), f"{base}_mockup.jpg"), "JPG (*.jpg)")
        if not path:
            return
        cols = [self.shirt] + [c for _, c in core.SHIRTS if c != self.shirt][:3]
        self.render_mockup(cols).save(path, "JPG", 90)
        self.statusBar().showMessage(f"Mockup gespeichert: {path}", 6000)

    # Vorschau berechnen
    def schedule(self):
        self.timer.start()

    def refresh(self):
        if self.proxy is None:
            return
        self.gen += 1; g = self.gen
        P, shirt, arr = dict(self.P), self.shirt, self.proxy
        pso = arr.shape[1] / self.out_w              # Vorschau-Pixel je Ausgabe-Pixel
        cell = self.dpi / P["lpi"] * pso
        simulate = cell < 3

        def job():
            try:
                out = core.process(core.from_numpy(arr), P, cell, shirt, simulate=simulate)  # volle Größe = Vorschau
                self.bus.preview_done.emit(g, core.to_numpy(out), simulate)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.pool.submit(job)
        if self.pv.mode == "zoom":
            self.request_lupe(reprocess_only=self.band is not None)

    def on_preview(self, g, arr, simulated):
        if g != self.gen:
            return
        self.pv.proc = np_to_qimage(arr); self.pv.simulated = simulated
        self.pv.update()

    # Lupe: echte Daten in voller Auflösung
    def request_lupe(self, reprocess_only=False):
        if not self.src or self.pv.mode != "zoom":
            return
        self.lgen += 1; g = self.lgen
        P, shirt, dpi = dict(self.P), self.shirt, self.dpi
        ow, oh = self.out_w, self.out_h()
        px, py, vw, vh = self.pv.view_region()
        band = self.band
        need_new = band is None or not self._band_covers(band, px, py, vw, vh)
        if need_new:
            mw, mh = vw, vh                       # Rand: eine Bildschirmbreite rundum
            x0 = int(max(0, px - mw)); y0 = int(max(0, py - mh))
            x1 = int(min(ow, px + vw + mw)); y1 = int(min(oh, py + vh + mh))
        src, scale = self.src, self.out_w / self.src.width
        self.pv.lupe_busy = need_new; self.pv.update()

        def job():
            try:
                b = band
                if need_new:
                    b = (core.read_band(src, scale, y0, y1, x0, x1), x0, y0)
                arr, bx, by = b
                out = core.process(core.from_numpy(arr), P, dpi / P["lpi"], shirt, ox=bx, oy=by, full=(ow, oh))
                self.bus.lupe_done.emit(g, (b, core.to_numpy(out)))
            except Exception:  # noqa: BLE001
                traceback.print_exc()
        self.lpool.submit(job)

    @staticmethod
    def _band_covers(band, px, py, vw, vh):
        arr, x, y = band
        h, w = arr.shape[:2]
        return x <= max(0, px) and y <= max(0, py) and x + w >= px + vw - 1 and y + h >= py + vh - 1

    def on_lupe(self, g, res):
        if g != self.lgen:
            return
        band, out = res
        self.band = band
        arr, x, y = band
        self.pv.lupe = (np_to_qimage(out), np_to_qimage(arr), x, y)
        self.pv.lupe_busy = False
        self.pv.update()

    # Export
    def export_dialog(self):
        if not self.src or self.exporting:
            return
        base = os.path.splitext(os.path.basename(self.src.path))[0]
        sugg = os.path.join(os.path.dirname(self.src.path), f"{base}_raster_{self.P['lpi']:g}lpi_{self.dpi:g}dpi.png")
        path, flt = QFileDialog.getSaveFileName(self, "Exportieren", sugg, "PNG transparent (*.png);;TIFF transparent, für sehr große Dateien (*.tif)")
        if not path:
            return
        fmt = "tif" if path.lower().endswith((".tif", ".tiff")) or flt.startswith("TIFF") else "png"
        if fmt == "tif" and not path.lower().endswith((".tif", ".tiff")):
            path += ".tif"
        if fmt == "png" and not path.lower().endswith(".png"):
            path += ".png"
        if os.path.abspath(path) == os.path.abspath(self.src.path):
            QMessageBox.warning(self, core.APP_NAME, "Bitte einen anderen Dateinamen wählen, das Original wird nicht überschrieben.")
            return
        ow, oh = self.out_w, self.out_h()
        if fmt == "png" and (ow > 2**31 - 1 or oh > 2**31 - 1):
            fmt = "tif"
        need, free = core.estimate_bytes(ow, oh, fmt), core.free_space(path)
        if 0 <= free < need * 1.2:
            r = QMessageBox.question(self, core.APP_NAME,
                                     f"Auf dem Ziellaufwerk sind nur {free / 1e9:.1f} GB frei, die Datei wird etwa {need / 1e9:.1f} GB groß. Trotzdem versuchen?")
            if r != QMessageBox.Yes:
                return
        self.run_export(path, fmt)

    def run_export(self, path, fmt):
        self.exporting = True; self.cancel_flag = False
        dlg = QProgressDialog("Exportiere …", "Abbrechen", 0, 100, self)
        dlg.setWindowTitle(core.APP_NAME); dlg.setWindowModality(Qt.WindowModal); dlg.setMinimumDuration(0); dlg.setValue(0)
        dlg.canceled.connect(lambda: setattr(self, "cancel_flag", True))
        t0 = time.time()

        def prog(pc):
            self.bus.progress.emit(pc)

        def upd(pc):
            el = time.time() - t0
            rest = el / pc * (100 - pc) if pc > 1 else 0
            dlg.setLabelText(f"Exportiere … {pc:.0f} %" + (f"\nnoch etwa {rest / 60:.0f} min" if rest > 90 else (f"\nnoch etwa {rest:.0f} s" if rest else "")))
            dlg.setValue(int(pc))

        def done(msg, secs):
            self.bus.progress.disconnect(upd); self.bus.exported.disconnect(done)
            dlg.close(); self.exporting = False
            if msg == "ok":
                QMessageBox.information(self, core.APP_NAME, f"Fertig in {secs:.0f} s:\n{path}")
            elif msg != "cancel":
                QMessageBox.warning(self, core.APP_NAME, f"Export fehlgeschlagen:\n{msg}")

        self.bus.progress.connect(upd); self.bus.exported.connect(done)
        P, shirt, ow, dpi, src = dict(self.P), self.shirt, self.out_w, self.dpi, self.src

        def job():
            try:
                core.export(src, path, P, ow, dpi, shirt, fmt, progress=prog, cancel=lambda: self.cancel_flag)
                self.bus.exported.emit("ok", time.time() - t0)
            except core.Cancelled:
                self.bus.exported.emit("cancel", 0)
            except Exception as ex:  # noqa: BLE001
                self.bus.exported.emit(str(ex), 0)
        threading.Thread(target=job, daemon=True).start()

    def batch_dialog(self):
        if self.exporting:
            return
        files, _ = QFileDialog.getOpenFileNames(self, "Dateien für Stapel-Export wählen", self.cfg.get("lastdir", ""),
                                                "Bilder (*.png *.tif *.tiff *.jpg *.jpeg *.webp *.heic *.avif)")
        if not files:
            return
        outdir = QFileDialog.getExistingDirectory(self, "Zielordner wählen", os.path.dirname(files[0]))
        if not outdir:
            return
        self.exporting = True; self.cancel_flag = False
        n = len(files)
        dlg = QProgressDialog("Stapel-Export …", "Abbrechen", 0, n * 100, self)
        dlg.setWindowTitle(core.APP_NAME); dlg.setWindowModality(Qt.WindowModal); dlg.setMinimumDuration(0)
        dlg.canceled.connect(lambda: setattr(self, "cancel_flag", True))
        state = {"i": 0, "errors": []}
        t0 = time.time()

        def upd(pc):
            dlg.setLabelText(f"Datei {state['i'] + 1} von {n}: {os.path.basename(files[state['i']])}\n{pc:.0f} %")
            dlg.setValue(int(state["i"] * 100 + pc))

        def done(msg, secs):
            self.bus.progress.disconnect(upd); self.bus.exported.disconnect(done)
            dlg.close(); self.exporting = False
            if msg == "cancel":
                return
            txt = f"{n - len(state['errors'])} von {n} Dateien fertig in {secs:.0f} s.\nZielordner: {outdir}"
            if state["errors"]:
                txt += "\n\nProbleme:\n" + "\n".join(state["errors"][:10])
            QMessageBox.information(self, core.APP_NAME, txt)

        self.bus.progress.connect(upd); self.bus.exported.connect(done)
        P, shirt = dict(self.P), self.shirt

        used = set()

        def job():
            for i, f in enumerate(files):
                state["i"] = i
                if self.cancel_flag:
                    self.bus.exported.emit("cancel", 0); return
                try:
                    src = core.open_source(f)
                    base = os.path.splitext(os.path.basename(f))[0]
                    out = os.path.join(outdir, f"{base}_raster_{P['lpi']:g}lpi.png")
                    k = 2
                    while out in used or os.path.abspath(out) == os.path.abspath(f):
                        out = os.path.join(outdir, f"{base}_raster_{P['lpi']:g}lpi_{k}.png"); k += 1
                    used.add(out)
                    core.export(src, out, P, src.width, src.dpi, shirt, "png",
                                progress=lambda pc: self.bus.progress.emit(pc), cancel=lambda: self.cancel_flag)
                except core.Cancelled:
                    self.bus.exported.emit("cancel", 0); return
                except Exception as ex:  # noqa: BLE001
                    state["errors"].append(f"{os.path.basename(f)}: {ex}")
            self.bus.exported.emit("ok", time.time() - t0)
        threading.Thread(target=job, daemon=True).start()

    def closeEvent(self, e):
        if self.exporting:
            if QMessageBox.question(self, core.APP_NAME, "Export läuft noch. Wirklich beenden?") != QMessageBox.Yes:
                e.ignore(); return
            self.cancel_flag = True
        self.save_cfg()
        e.accept()


def run(argv=None, path=None):
    app = QApplication.instance() or QApplication(argv or sys.argv)
    app.setStyle("Fusion")
    QLocale.setDefault(QLocale(QLocale.German, QLocale.Germany))
    pal = QPalette()
    for role, col in ((QPalette.Window, "#17181b"), (QPalette.WindowText, "#ecebe7"), (QPalette.Base, "#0f1012"),
                      (QPalette.Text, "#ecebe7"), (QPalette.Button, "#26282d"), (QPalette.ButtonText, "#ecebe7"),
                      (QPalette.Highlight, ACC), (QPalette.HighlightedText, "#ffffff"), (QPalette.ToolTipBase, "#26282d"),
                      (QPalette.ToolTipText, "#ecebe7"), (QPalette.AlternateBase, "#1e1f23")):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)
    app.setWindowIcon(app_icon())
    w = Main(); w.show()
    if path:
        w.load(path)
    return app, w

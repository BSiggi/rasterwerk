"""Fenster für das Gang-Sheet-Studio."""
from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout,
                               QHeaderView, QLabel, QMessageBox, QProgressDialog, QPushButton, QScrollArea,
                               QSpinBox, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

from . import core
from . import gangsheet as gs


def de(n, d=1):
    return f"{n:.{d}f}".replace(".", ",")


class SheetView(QWidget):
    """Zeigt den Bogen. Motive lassen sich mit der Maus verschieben, Doppelklick dreht."""
    changed = Signal()

    def __init__(self, dlg):
        super().__init__()
        self.dlg = dlg
        self.drag = None
        self.sel = -1
        self.setMinimumWidth(420)

    def scale(self):
        return (self.width() - 20) / max(1, self.dlg.sheet.width_mm)

    def sizeHint(self):
        return self.minimumSizeHint()

    def update_height(self):
        L = max(self.dlg.sheet.length_mm(self.dlg.items), 100)
        self.setMinimumHeight(int(L * self.scale()) + 60)
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self); p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("#0b0b0d"))
        s = self.scale(); sh = self.dlg.sheet; items = self.dlg.items
        L = max(sh.length_mm(items), 100)
        film = QRectF(10, 10, sh.width_mm * s, L * s)
        p.fillRect(film, QColor("#e9e7e2"))
        bad = gs.overlaps(items, sh)
        for i, pl in enumerate(sh.placements):
            w, h = pl.size(items)
            r = QRectF(10 + pl.x * s, 10 + pl.y * s, w * s, h * s)
            th = self.dlg.thumbs.get(items[pl.item].path)
            if th is not None:
                if pl.rot:
                    p.save(); p.translate(r.center()); p.rotate(90)
                    p.drawImage(QRectF(-r.height() / 2, -r.width() / 2, r.height(), r.width()), th); p.restore()
                else:
                    p.drawImage(r, th)
            pen = QPen(QColor("#ff3b3b") if i in bad else (QColor("#d4006f") if i == self.sel else QColor(0, 0, 0, 60)))
            pen.setWidthF(2 if (i in bad or i == self.sel) else 1)
            p.setPen(pen); p.setBrush(Qt.NoBrush); p.drawRect(r)
        p.setPen(QColor("#9b9ca3"))
        p.drawText(QRectF(10, film.bottom() + 6, film.width(), 20), Qt.AlignLeft,
                   f"Filmbreite {sh.width_mm / 10:.1f} cm · Länge {sh.length_mm(items) / 10:.1f} cm".replace(".", ","))

    def hit(self, pos):
        s = self.scale(); items = self.dlg.items
        x, y = (pos.x() - 10) / s, (pos.y() - 10) / s
        for i in reversed(range(len(self.dlg.sheet.placements))):
            pl = self.dlg.sheet.placements[i]; w, h = pl.size(items)
            if pl.x <= x <= pl.x + w and pl.y <= y <= pl.y + h:
                return i, x, y
        return -1, x, y

    def mousePressEvent(self, e):
        i, x, y = self.hit(e.position())
        self.sel = i
        if i >= 0:
            pl = self.dlg.sheet.placements[i]
            self.drag = (i, x - pl.x, y - pl.y)
        self.update()

    def mouseMoveEvent(self, e):
        if not self.drag:
            return
        i, dx, dy = self.drag
        s = self.scale()
        pl = self.dlg.sheet.placements[i]
        pl.x = max(0.0, round(((e.position().x() - 10) / s - dx)))     # auf 1 mm einrasten
        pl.y = max(0.0, round(((e.position().y() - 10) / s - dy)))
        self.update()

    def mouseReleaseEvent(self, e):
        if self.drag:
            self.drag = None
            self.changed.emit()

    def mouseDoubleClickEvent(self, e):
        i, _, _ = self.hit(e.position())
        if i >= 0:
            pl = self.dlg.sheet.placements[i]
            pl.rot = not pl.rot
            self.changed.emit()


class GangDialog(QDialog):
    progress = Signal(float)
    done = Signal(str, float)

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.setWindowTitle("Gang-Sheet-Studio")
        self.resize(1300, 850)
        self.items: list[gs.Item] = []
        self.thumbs = {}
        self.sheet = gs.Sheet(width_mm=main.film_w.value() * 10)
        self.busy = False

        root = QHBoxLayout(self)
        left = QVBoxLayout(); root.addLayout(left, 5)
        info = QLabel("Motive hinzufügen, Stückzahl und Breite einstellen, dann „Automatisch anordnen“. "
                      "Im Bogen kannst du Motive mit der Maus verschieben, Doppelklick dreht. Rot = überlappt.")
        info.setWordWrap(True); left.addWidget(info)
        row = QHBoxLayout()
        b_add = QPushButton("Motive hinzufügen …"); b_add.clicked.connect(self.add_files)
        b_cur = QPushButton("Aktuelles Bild"); b_cur.setToolTip("Das im Hauptfenster geöffnete Bild hinzufügen")
        b_cur.clicked.connect(self.add_current)
        b_del = QPushButton("Entfernen"); b_del.clicked.connect(self.remove)
        row.addWidget(b_add); row.addWidget(b_cur); row.addWidget(b_del); row.addStretch(); left.addLayout(row)
        self.tab = QTableWidget(0, 5)
        self.tab.setHorizontalHeaderLabels(["Motiv", "Breite cm", "Höhe cm", "Anzahl", "Drehen"])
        self.tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        left.addWidget(self.tab, 1)

        row = QHBoxLayout()
        self.w = QDoubleSpinBox(decimals=1, minimum=5, maximum=500, suffix=" cm"); self.w.setValue(self.sheet.width_mm / 10)
        self.gap = QDoubleSpinBox(decimals=1, minimum=0, maximum=50, suffix=" mm"); self.gap.setValue(self.sheet.gap_mm)
        self.margin = QDoubleSpinBox(decimals=1, minimum=0, maximum=50, suffix=" mm"); self.margin.setValue(self.sheet.margin_mm)
        self.dpi = QComboBox(); self.dpi.addItems(["300", "360", "600"])
        for lab, wdg in (("Filmbreite", self.w), ("Abstand", self.gap), ("Rand", self.margin), ("DPI", self.dpi)):
            row.addWidget(QLabel(lab)); row.addWidget(wdg)
        left.addLayout(row)
        row = QHBoxLayout()
        self.rot = QCheckBox("Drehen erlauben"); self.rot.setChecked(True)
        self.raster = QCheckBox("Beim Export mit aktuellen Rasterwerk-Einstellungen rastern")
        self.raster.setToolTip("Aus lassen, wenn die Motive schon gerastert sind")
        row.addWidget(self.rot); row.addWidget(self.raster); row.addStretch(); left.addLayout(row)
        row = QHBoxLayout()
        b_pack = QPushButton("Automatisch anordnen"); b_pack.setObjectName("pri"); b_pack.clicked.connect(self.do_pack)
        b_exp = QPushButton("Bogen exportieren …"); b_exp.setObjectName("pri"); b_exp.clicked.connect(self.export_dialog)
        row.addWidget(b_pack); row.addStretch(); row.addWidget(b_exp); left.addLayout(row)
        self.stats = QLabel(); self.stats.setWordWrap(True); self.stats.setStyleSheet("background:#1e1f23;padding:8px;")
        left.addWidget(self.stats)

        self.view = SheetView(self); self.view.changed.connect(self.after_change)
        sc = QScrollArea(); sc.setWidgetResizable(True); sc.setWidget(self.view)
        root.addWidget(sc, 6)
        self.tab.itemChanged.connect(self.table_edit)
        for wdg in (self.w, self.gap, self.margin):
            wdg.valueChanged.connect(self.do_pack)
        self.dpi.currentIndexChanged.connect(self.read_settings)
        self.rot.toggled.connect(self.do_pack)
        self.progress.connect(self.on_progress); self.done.connect(self.on_done)
        self.update_stats()

    # Motive
    def add_paths(self, paths):
        for p in paths:
            try:
                it = gs.item_from_file(p)
            except Exception as ex:  # noqa: BLE001
                QMessageBox.warning(self, core.APP_NAME, f"{os.path.basename(p)}: {ex}"); continue
            self.items.append(it)
            try:
                from .app import np_to_qimage
                self.thumbs[p] = np_to_qimage(gs.thumb(p))
            except Exception:  # noqa: BLE001
                pass
        self.fill(); self.do_pack()

    def add_files(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Motive wählen", self.main.cfg.get("lastdir", ""),
                                                "Bilder (*.png *.tif *.tiff *.jpg *.jpeg *.webp)")
        if paths:
            self.add_paths(paths)

    def add_current(self):
        if self.main.src:
            self.add_paths([self.main.src.path])

    def remove(self):
        rows = sorted({i.row() for i in self.tab.selectedIndexes()}, reverse=True)
        for r in rows:
            del self.items[r]
        self.fill(); self.do_pack()

    def fill(self):
        self.tab.blockSignals(True); self.tab.setRowCount(0)
        for it in self.items:
            r = self.tab.rowCount(); self.tab.insertRow(r)
            a = QTableWidgetItem(it.name); a.setFlags(a.flags() & ~Qt.ItemIsEditable)
            self.tab.setItem(r, 0, a)
            self.tab.setItem(r, 1, QTableWidgetItem(f"{it.w_mm / 10:.1f}".replace(".", ",")))
            h = QTableWidgetItem(f"{it.h_mm / 10:.1f}".replace(".", ",")); h.setFlags(h.flags() & ~Qt.ItemIsEditable)
            self.tab.setItem(r, 2, h)
            self.tab.setItem(r, 3, QTableWidgetItem(str(it.copies)))
            c = QTableWidgetItem(); c.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            c.setCheckState(Qt.Checked if it.can_rotate else Qt.Unchecked); self.tab.setItem(r, 4, c)
        self.tab.blockSignals(False)

    def table_edit(self, cell):
        r, c = cell.row(), cell.column()
        it = self.items[r]
        try:
            if c == 1:
                w = float(cell.text().replace(",", ".")) * 10
                if w > 0:
                    it.h_mm *= w / it.w_mm; it.w_mm = w
            elif c == 3:
                it.copies = max(0, int(cell.text()))
            elif c == 4:
                it.can_rotate = cell.checkState() == Qt.Checked
        except ValueError:
            pass
        self.fill(); self.do_pack()

    # Anordnen
    def read_settings(self):
        self.sheet.width_mm = self.w.value() * 10
        self.sheet.gap_mm = self.gap.value(); self.sheet.margin_mm = self.margin.value()
        self.sheet.dpi = float(self.dpi.currentText()); self.sheet.rotate = self.rot.isChecked()

    def do_pack(self):
        self.read_settings()
        try:
            self.sheet.placements = gs.pack(self.items, self.sheet)
        except ValueError as ex:
            QMessageBox.warning(self, core.APP_NAME, str(ex)); self.sheet.placements = []
        self.after_change()

    def after_change(self):
        self.view.update_height(); self.update_stats()

    def update_stats(self):
        L = self.sheet.length_mm(self.items)
        n = len(self.sheet.placements)
        txt = f"{n} Motive · Bogenlänge {de(L / 10)} cm · Ausnutzung {gs.usage(self.items, self.sheet) * 100:.0f} %"
        price = self.main.price_m.value()
        if price > 0 and L > 0:
            cost = L / 1000 * price
            txt += f" · Kosten ca. {de(cost, 2)} € pro Bogen, {de(cost / max(1, n), 2)} € pro Motiv"
        elif L > 0:
            txt += " · Meterpreis im Hauptfenster eintragen, dann stehen hier die Kosten"
        bad = gs.overlaps(self.items, self.sheet)
        if bad:
            txt += f" · <span style='color:#ff6b6b'>{len(bad)} Motive überlappen oder stehen über</span>"
        self.stats.setText(txt)

    # Export
    def export_dialog(self):
        if not self.sheet.placements or self.busy:
            return
        if gs.overlaps(self.items, self.sheet):
            if QMessageBox.question(self, core.APP_NAME, "Einige Motive überlappen. Trotzdem exportieren?") != QMessageBox.Yes:
                return
        path, flt = QFileDialog.getSaveFileName(self, "Bogen exportieren", os.path.join(self.main.cfg.get("lastdir", ""), "gangsheet.png"),
                                                "PNG transparent (*.png);;TIFF transparent (*.tif);;PDF (*.pdf)")
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        fmt = {".tif": "tif", ".tiff": "tif", ".pdf": "pdf"}.get(ext) or ("tif" if flt.startswith("TIFF") else "pdf" if flt.startswith("PDF") else "png")
        if not ext:
            path += "." + fmt
        self.run_export(path, fmt)

    def run_export(self, path, fmt):
        self.busy = True; self.cancel = False; self.t0 = time.time(); self.out = path
        self.dlg = QProgressDialog("Bogen wird erzeugt …", "Abbrechen", 0, 100, self)
        self.dlg.setWindowModality(Qt.WindowModal); self.dlg.setMinimumDuration(0)
        self.dlg.canceled.connect(lambda: setattr(self, "cancel", True))
        raster = dict(self.main.P) if self.raster.isChecked() else None
        items, sheet, shirt = list(self.items), self.sheet, self.main.shirt

        def job():
            try:
                gs.export(items, sheet, path, fmt, raster, shirt, progress=self.progress.emit, cancel=lambda: self.cancel)
                self.done.emit("ok", time.time() - self.t0)
            except core.Cancelled:
                self.done.emit("cancel", 0)
            except Exception as ex:  # noqa: BLE001
                self.done.emit(str(ex), 0)
        threading.Thread(target=job, daemon=True).start()

    def on_progress(self, pc):
        self.dlg.setValue(int(pc)); self.dlg.setLabelText(f"Bogen wird erzeugt … {pc:.0f} %")

    def on_done(self, msg, secs):
        self.dlg.close(); self.busy = False
        if msg == "ok":
            QMessageBox.information(self, core.APP_NAME, f"Bogen fertig in {secs:.0f} s:\n{self.out}")
        elif msg != "cancel":
            QMessageBox.warning(self, core.APP_NAME, f"Export fehlgeschlagen:\n{msg}")

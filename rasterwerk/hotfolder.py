"""Hot-Folder: überwachte Ordner, die neue Bilder automatisch rastern.

Jede Regel: Eingangsordner, Ausgangsordner, Einstellungen (Preset), Shirtfarbe, Format.
Fertige Originale wandern nach <Eingang>/erledigt, fehlerhafte nach <Eingang>/fehler.
"""
from __future__ import annotations

import os
import shutil
import threading
import time
import traceback

from . import core


class HotFolder:
    def __init__(self, rules, on_event=print, interval=3.0):
        self.rules = rules
        self.on_event = on_event
        self.interval = interval
        self._stop = threading.Event()
        self._thread = None
        self._sizes: dict = {}
        self.busy = False

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    def start(self):
        if self.running:
            return
        for r in self.rules:
            for d in (r["inp"], r["out"]):
                os.makedirs(d, exist_ok=True)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.on_event(f"Hot-Folder gestartet ({len(self.rules)} Ordner)")

    def stop(self):
        self._stop.set()
        self.on_event("Hot-Folder wird angehalten …")

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.scan_once()
            except Exception:  # noqa: BLE001
                self.on_event("Fehler: " + traceback.format_exc(limit=1))
            self._stop.wait(self.interval)
        self.on_event("Hot-Folder angehalten")

    def scan_once(self, wait_stable=True):
        for r in self.rules:
            try:
                names = sorted(os.listdir(r["inp"]))
            except OSError:
                continue
            for n in names:
                if self._stop.is_set() and wait_stable:
                    return
                p = os.path.join(r["inp"], n)
                if not os.path.isfile(p) or not n.lower().endswith(core.READ_EXT):
                    continue
                size = os.path.getsize(p)
                if wait_stable and self._sizes.get(p) != size:
                    self._sizes[p] = size          # erst verarbeiten, wenn die Datei fertig kopiert ist
                    continue
                self._sizes.pop(p, None)
                self.process(r, p)

    def process(self, r, p):
        n = os.path.basename(p)
        base = os.path.splitext(n)[0]
        P = dict(core.DEFAULTS); P.update(r["P"])
        fmt = r.get("fmt", "png")
        out = os.path.join(r["out"], f"{base}_raster.{fmt}")
        k = 2
        while os.path.exists(out):
            out = os.path.join(r["out"], f"{base}_raster_{k}.{fmt}"); k += 1
        self.busy = True
        t = time.time()
        self.on_event(f"Verarbeite {n} ({r.get('name', '')}) …")
        try:
            src = core.open_source(p)
            core.export(src, out, P, src.width, src.dpi, r.get("shirt", "#141414"), fmt,
                        cancel=self._stop.is_set)
            dest = os.path.join(r["inp"], "erledigt")
            self.on_event(f"Fertig: {os.path.basename(out)} in {time.time() - t:.0f} s")
        except core.Cancelled:
            self.busy = False
            return
        except Exception as ex:  # noqa: BLE001
            dest = os.path.join(r["inp"], "fehler")
            self.on_event(f"Fehler bei {n}: {ex}")
        os.makedirs(dest, exist_ok=True)
        target = os.path.join(dest, n)
        if os.path.exists(target):
            target = os.path.join(dest, f"{base}_{int(time.time())}{os.path.splitext(n)[1]}")
        try:
            shutil.move(p, target)
        except OSError as ex:
            self.on_event(f"Konnte {n} nicht verschieben: {ex}")
        self.busy = False

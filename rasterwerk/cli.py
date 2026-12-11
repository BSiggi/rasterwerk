"""Start: ohne Argumente das Programmfenster, mit --export die Kommandozeile.

Beispiel (Stapelverarbeitung):
  Rasterwerk --export motiv.tif ziel.png --preset "Vintage grob" --breite-cm 30 --dpi 300
"""
import argparse
import os
import sys
import time


def main():
    from . import core as _core
    ap = argparse.ArgumentParser(prog="SB Rasterwerk", description="Halbton für DTF")
    ap.add_argument("--version", action="version", version=f"{_core.APP_NAME} {_core.VERSION}")
    ap.add_argument("datei", nargs="?", help="Bild direkt öffnen")
    ap.add_argument("--export", nargs=2, metavar=("EIN", "AUS"), help="ohne Fenster exportieren")
    ap.add_argument("--preset", default="Standard DTF")
    ap.add_argument("--breite-cm", type=float, help="Druckbreite (Standard: Originalgröße)")
    ap.add_argument("--dpi", type=float)
    ap.add_argument("--shirt", default="#141414")
    ap.add_argument("--hotfolder", action="store_true", help="Hot-Folder aus den gespeicherten Einstellungen ohne Fenster laufen lassen")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=WERT", help="z. B. lpi=40 shape=line")
    a = ap.parse_args()

    if a.hotfolder:
        import json, time as _t
        from .hotfolder import HotFolder
        cfg = os.path.join(os.path.expanduser("~"), ".rasterwerk", "einstellungen.json")
        rules = json.load(open(cfg, encoding="utf-8")).get("hot", []) if os.path.exists(cfg) else []
        if not rules:
            sys.exit("Keine Hot-Folder eingerichtet (im Programm unter „Hot-Folder …“).")
        hf = HotFolder(rules); hf.start()
        try:
            while True:
                _t.sleep(1)
        except KeyboardInterrupt:
            hf.stop()
        return

    if not a.export:
        from PySide6.QtCore import QTimer  # noqa: F401
        from .app import run
        app, _w = run(sys.argv[:1], a.datei)
        sys.exit(app.exec())

    from . import core
    names = [p[0].lower() for p in core.PRESETS]
    if a.preset.lower() not in names:
        sys.exit("Unbekanntes Preset. Verfügbar: " + ", ".join(p[0] for p in core.PRESETS))
    P = core.preset_params(names.index(a.preset.lower()))
    for kv in a.set:
        k, v = kv.split("=", 1)
        P[k] = v if k in ("shape", "knock", "cmode", "mono") else float(v)
    src = core.open_source(a.export[0])
    dpi = a.dpi or src.dpi
    out_w = round(a.breite_cm / 2.54 * dpi) if a.breite_cm else round(src.width * dpi / src.dpi)
    fmt = "tif" if a.export[1].lower().endswith((".tif", ".tiff")) else "png"
    t = time.time()
    last = [-10]

    def prog(p):
        if p - last[0] >= 10 or (p == 100 and last[0] != 100):
            last[0] = p
            print(f"{p:3d} %", flush=True)
    core.export(src, a.export[1], P, out_w, dpi, a.shirt, fmt, progress=prog)
    print(f"fertig in {time.time() - t:.1f} s: {os.path.abspath(a.export[1])}")


if __name__ == "__main__":
    main()

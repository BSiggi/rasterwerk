"""Selbsttest: prüft Rechenkern, Export und (optional) das Fenster.

  python tests/selbsttest.py            schneller Test
  python tests/selbsttest.py --gross 5  zusätzlich ~5 GB Testdatei
  python tests/selbsttest.py --fenster  Bildschirmfotos vom Fenster
"""
import argparse, os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np
import pyvips
from rasterwerk import core

ok = True
results = []
def check(cond, msg):
    global ok
    results.append({"pruefung": msg, "ok": bool(cond)})
    print(("OK   " if cond else "FEHLER ") + msg, flush=True)
    ok &= bool(cond)

def motif(path, w=1200, h=900, bits=8):
    xyz = pyvips.Image.xyz(w, h); x = xyz[0] - w / 2; y = xyz[1] - h / 2
    r = (x * x + y * y) ** 0.5
    a = (1 - (r - w * 0.25) / (w * 0.2)) * 255
    a = (a < 0).ifthenelse(0, (a > 255).ifthenelse(255, a))
    img = (pyvips.Image.black(w, h) + [255, 120, 60]).bandjoin(a)
    if bits == 16:
        img = (img * 257).cast("ushort").copy(interpretation="rgb16")
    else:
        img = img.cast("uchar").copy(interpretation="srgb")
    img.copy(xres=300 / 25.4, yres=300 / 25.4).write_to_file(path)

def verify(path, w, h, dpi):
    o = pyvips.Image.new_from_file(path, access="sequential", unlimited=True)
    hist = np.frombuffer(o[3].hist_find().write_to_memory(), dtype=np.uint32)
    vals = [i for i in range(256) if hist[i]]
    return o.width == w and o.height == h and abs(o.xres * 25.4 - dpi) < 0.5 and set(vals) <= {0, 255}, vals

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--gross", type=float, default=0); ap.add_argument("--fenster", action="store_true")
    ap.add_argument("--json", help="Ergebnis zusätzlich als JSON-Datei (Prüfprotokoll)")
    ap.add_argument("--ordner", default=tempfile.mkdtemp(prefix="rasterwerk_test_"))
    a = ap.parse_args(); d = a.ordner; os.makedirs(d, exist_ok=True)
    print(core.APP_NAME, core.VERSION)
    print("libvips", pyvips.version(0), pyvips.version(1), "Testordner", d)
    for bits, ext in ((8, "png"), (16, "tif"), (8, "jpg"), (8, "webp")):
        src_path = os.path.join(d, f"motiv_{bits}.{ext}")
        motif(src_path, bits=bits if ext == "tif" else 8)
        src = core.open_source(src_path)
        for i, (name, _, _) in enumerate(core.PRESETS):
            P = core.preset_params(i)
            for fmt in ("png", "tif"):
                out = os.path.join(d, f"aus_{ext}_{i}.{fmt}")
                core.export(src, out, P, src.width, 300, fmt=fmt)
                good, vals = verify(out, src.width, src.height, 300)
                if not good:
                    check(False, f"{ext} {name} {fmt}: Alpha {vals}")
        check(True, f"{ext.upper()} ({bits} Bit): alle {len(core.PRESETS)} Presets als PNG und TIFF, nur 0/255-Alpha, 300 DPI")
    # Größe ändern
    src = core.open_source(os.path.join(d, "motiv_8.png"))
    out = os.path.join(d, "gross.png")
    core.export(src, out, core.preset_params(0), 2400, 360)
    check(verify(out, 2400, 1800, 360)[0], "Hochrechnen auf 2400 px bei 360 DPI")
    # Abbrechen
    big = os.path.join(d, "abbruch.tif"); motif(big, 6000, 6000)
    try:
        core.export(core.open_source(big), os.path.join(d, "abbruch.png"), core.preset_params(0), 6000, 300, cancel=lambda: True)
        check(False, "Abbrechen")
    except core.Cancelled:
        check(not os.path.exists(os.path.join(d, "abbruch.png")) and not os.path.exists(os.path.join(d, "abbruch.png.teil")), "Abbrechen räumt auf")
    # Detailschutz: 3-px-Linie bleibt voll, Fläche wird gerastert
    w, h = 1200, 400
    m = pyvips.Image.black(w, h).draw_rect(255, 100, 100, 400, 200, fill=True).draw_rect(255, 600, 190, 500, 3, fill=True)
    rgba = (pyvips.Image.black(w, h) + [200, 50, 50]).cast("uchar").bandjoin(m.cast("uchar")).copy(interpretation="srgb")
    P = core.preset_params(0); P["den"] = -30; P["detail"] = 0.5
    o = core.to_numpy(core.process(rgba, P, 300 / 45))
    check(o[190:193, 600:1100, 3].mean() == 255 and o[150:250, 150:450, 3].mean() < 230, "Detailschutz: dünne Linie voll, Fläche gerastert")
    # Auto-Erkennung
    jpg = core.to_numpy(core.prepare(pyvips.Image.new_from_file(os.path.join(d, "motiv_8.jpg"))))
    wh = jpg.copy(); wh[...] = 255; wh[200:700, 300:900, :3] = 30
    check(core.analyze(wh)["kind"] == "white" and core.analyze(jpg)["kind"] in ("black", "color"), "Auto-Erkennung: weißer und dunkler Hintergrund")
    # Hot-Folder
    from rasterwerk.hotfolder import HotFolder
    hin, hout = os.path.join(d, "hot_ein"), os.path.join(d, "hot_aus")
    os.makedirs(hin, exist_ok=True); os.makedirs(hout, exist_ok=True)
    motif(os.path.join(hin, "auftrag.png"))
    hf = HotFolder([dict(inp=hin, out=hout, P=core.preset_params(1), name="Vintage", shirt="#141414", fmt="png")], on_event=lambda t: None)
    hf.scan_once(wait_stable=False)
    check(os.path.exists(os.path.join(hout, "auftrag_raster.png")) and os.path.exists(os.path.join(hin, "erledigt", "auftrag.png")),
          "Hot-Folder: Datei automatisch gerastert, Original nach „erledigt“")
    # Gang-Sheet
    from rasterwerk import gangsheet as gs
    items = []
    for i, (gw, gh) in enumerate(((1200, 900), (600, 600), (1800, 500), (400, 1200))):
        gp = os.path.join(d, f"gang_{i}.png")
        ((pyvips.Image.black(gw, gh) + [40 * i, 120, 200]).cast("uchar").bandjoin(255)
         .copy(interpretation="srgb", xres=300 / 25.4, yres=300 / 25.4).write_to_file(gp))
        it = gs.item_from_file(gp); it.copies = 3; items.append(it)
    sh = gs.Sheet(width_mm=580); sh.placements = gs.pack(items, sh)
    check(len(sh.placements) == 12 and not gs.overlaps(items, sh), f"Gang-Sheet: 12 Motive ohne Überlappung, {sh.length_mm(items) / 10:.0f} cm lang")
    for fmt in ("png", "tif", "pdf"):
        gp = os.path.join(d, f"bogen.{fmt}")
        gs.export(items, sh, gp, fmt)
        ok_ = os.path.getsize(gp) > 1000
        if fmt != "pdf":
            o = pyvips.Image.new_from_file(gp)
            ok_ &= o.width == round(580 / 25.4 * 300) and abs(o.xres * 25.4 - 300) < 0.5
        else:
            ok_ &= open(gp, "rb").read(5) == b"%PDF-"
        check(ok_, f"Gang-Sheet als {fmt.upper()} exportiert")
    check(not [n for n in os.listdir(d) if n.startswith("rasterwerk_bogen") or n.endswith((".teil", ".v"))], "Gang-Sheet: Zwischendateien aufgeräumt")
    if a.gross:
        side = int((a.gross * 1e9 / 8) ** 0.5)
        p = pyvips.Image.perlin(side, side, cell_size=1500, uchar=False)
        u16 = lambda x: (x < 0).ifthenelse(0, (x > 65535).ifthenelse(65535, x)).cast("ushort")
        img = u16((p + 1) * 32767).bandjoin([u16((p + 1) * 20000), u16(65535 - (p + 1) * 32767), u16((p * 1.6 + 0.3) * 65535)])
        gp = os.path.join(d, "gross16.tif"); t = time.time()
        img.copy(interpretation="rgb16", xres=300 / 25.4, yres=300 / 25.4).tiffsave(gp, bigtiff=True, compression="none")
        print(f"Testdatei {os.path.getsize(gp) / 1e9:.1f} GB in {time.time() - t:.0f} s erstellt", flush=True)
        t = time.time(); out = os.path.join(d, "gross_aus.png")
        core.export(core.open_source(gp), out, core.preset_params(1), side, 300)
        sec = time.time() - t
        check(verify(out, side, side, 300)[0], f"Große Datei ({os.path.getsize(gp) / 1e9:.1f} GB) in {sec:.0f} s exportiert, Ergebnis {os.path.getsize(out) / 1e9:.2f} GB")
        os.remove(gp); os.remove(out)
    if a.fenster:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information = lambda *x: None; QMessageBox.warning = lambda *x: print("WARN", x[2])
        from rasterwerk.app import run
        app, w = run(["x"], os.path.join(d, "motiv_8.png"))
        def until(c, mx=120):
            t = time.time()
            while not c() and time.time() - t < mx:
                app.processEvents(); time.sleep(0.03)
        until(lambda: w.pv.proc is not None); until(lambda: False, 1.5)
        w.grab().save(os.path.join(d, "fenster_freigestellt.png"))
        w.lupe_at(0.5, 0.3); until(lambda: w.pv.lupe is not None and not w.pv.lupe_busy); until(lambda: False, 0.5)
        w.grab().save(os.path.join(d, "fenster_lupe.png"))
        w.set_view("shirt"); until(lambda: False, 1.0); w.grab().save(os.path.join(d, "fenster_shirt.png"))
        w.gang_dialog(); w.gang_dlg.add_paths([os.path.join(d, f"gang_{i}.png") for i in range(4)]); until(lambda: False, 0.5)
        w.gang_dlg.grab().save(os.path.join(d, "fenster_gangsheet.png"))
        check(len(w.gang_dlg.sheet.placements) == 4, "Fenster: Gang-Sheet-Studio ordnet an")
        mk = os.path.join(d, "fenster_mockup.jpg"); w.render_mockup([w.shirt, "#f4f4f1", "#1c2541"]).save(mk, "JPG", 90)
        check(os.path.getsize(mk) > 20000, "Kunden-Mockup als JPG")
        out = os.path.join(d, "fenster_export.png"); w.run_export(out, "png"); until(lambda: not w.exporting)
        check(os.path.exists(out) and verify(out, 1200, 900, 300)[0], "Fenster: Vorschau, Lupe, Shirt und Export")
        w.close()
    print("ALLES OK" if ok else "ES GAB FEHLER")
    if a.json:
        import json, platform
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump({"produkt": core.PRODUCT_ID, "version": core.VERSION, "zeit": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                       "system": platform.platform(), "python": platform.python_version(),
                       "libvips": f"{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}",
                       "optionen": {"fenster": a.fenster, "gross_gb": a.gross}, "ergebnis": "OK" if ok else "FEHLER",
                       "anzahl": len(results), "fehler": sum(not r["ok"] for r in results), "pruefungen": results},
                      f, ensure_ascii=False, indent=2)
    sys.exit(0 if ok else 1)

main()

"""Gang-Sheet-Studio: viele Motive platzsparend auf einen Filmbogen setzen.

Maße intern in Millimetern. Der Bogen wird streifenweise mit libvips erzeugt,
deshalb gehen auch Bögen von vielen Metern Länge.
"""
from __future__ import annotations

import math
import os
import tempfile
import time
import zlib
from dataclasses import dataclass, field

import numpy as np
import pyvips

from . import core


@dataclass
class Item:
    path: str
    w_mm: float                 # Druckbreite (ungedreht)
    h_mm: float
    copies: int = 1
    can_rotate: bool = True
    name: str = ""


@dataclass
class Placement:
    item: int                   # Index in der Motivliste
    x: float                    # mm, linke obere Ecke auf dem Bogen
    y: float
    rot: bool = False

    def size(self, items):
        it = items[self.item]
        return (it.h_mm, it.w_mm) if self.rot else (it.w_mm, it.h_mm)


@dataclass
class Sheet:
    width_mm: float = 600.0
    gap_mm: float = 5.0
    margin_mm: float = 5.0
    dpi: float = 300.0
    rotate: bool = True
    placements: list = field(default_factory=list)

    def length_mm(self, items):
        if not self.placements:
            return 0.0
        return max(p.y + p.size(items)[1] for p in self.placements) + self.margin_mm


def item_from_file(path: str) -> Item:
    src = core.open_source(path)
    return Item(path, src.width / src.dpi * 25.4, src.height / src.dpi * 25.4,
                name=os.path.basename(path))


# ------------------------------------------------------------------ Anordnen (Skyline)
SORTS = [
    lambda it: (-max(it.w_mm, it.h_mm), -it.w_mm * it.h_mm),
    lambda it: (-it.h_mm, -it.w_mm),
    lambda it: (-it.w_mm, -it.h_mm),
    lambda it: (-it.w_mm * it.h_mm,),
    lambda it: (-(it.w_mm + it.h_mm),),
]


def pack(items: list[Item], sheet: Sheet) -> list[Placement]:
    """Mehrere Sortierungen probieren und die kürzeste Anordnung nehmen."""
    best = None
    for key in SORTS:
        pl = _pack(items, sheet, key)
        L = max((p.y + p.size(items)[1] for p in pl), default=0)
        if best is None or L < best[0] - 1e-6:
            best = (L, pl)
    return best[1]


def _pack(items: list[Item], sheet: Sheet, key) -> list[Placement]:
    """Skyline-Verfahren "unten links": füllt die Bogenbreite, hält die Länge kurz."""
    g, m = sheet.gap_mm, sheet.margin_mm
    W = sheet.width_mm - 2 * m + g                  # nutzbare Breite inkl. eines Abstands rechts
    rects = []
    for i, it in enumerate(items):
        for _ in range(max(0, int(it.copies))):
            rects.append(i)
    # große zuerst (nach längster Seite, dann Fläche)
    rects.sort(key=lambda i: key(items[i]))
    sky = [[0.0, 0.0, W]]                           # Knoten: x, y, breite
    out = []
    for i in rects:
        it = items[i]
        opts = [(it.w_mm + g, it.h_mm + g, False)]
        if sheet.rotate and it.can_rotate and abs(it.w_mm - it.h_mm) > 0.01:
            opts.append((it.h_mm + g, it.w_mm + g, True))
        best = None
        for w, h, rot in opts:
            if w > W + 1e-6:
                continue
            for n in range(len(sky)):
                x = sky[n][0]
                if x + w > W + 1e-6:
                    break
                # höchster Punkt unter der Breite w ab Knoten n
                y, rest, k = 0.0, w, n
                while rest > 1e-9 and k < len(sky):
                    y = max(y, sky[k][1]); rest -= sky[k][2]; k += 1
                score = (y + h, x)
                if best is None or score < best[0]:
                    best = (score, n, x, y, w, h, rot)
        if best is None:
            raise ValueError(f"„{it.name or os.path.basename(it.path)}“ ist breiter als der Film.")
        _, n, x, y, w, h, rot = best
        out.append(Placement(i, x + m, y + m, rot))
        # Skyline aktualisieren
        new = [x, y + h, w]
        res = []
        for nx, ny, nw in sky:
            a, b = nx, nx + nw
            if b <= x + 1e-9 or a >= x + w - 1e-9:
                res.append([nx, ny, nw]); continue
            if a < x:
                res.append([a, ny, x - a])
            if b > x + w:
                res.append([x + w, ny, b - (x + w)])
        res.append(new)
        res.sort(key=lambda s: s[0])
        merged = []
        for s in res:
            if merged and abs(merged[-1][1] - s[1]) < 1e-9:
                merged[-1][2] += s[2]
            else:
                merged.append(s)
        sky = merged
    return out


def overlaps(items, sheet: Sheet) -> set:
    """Indizes der Platzierungen, die sich (mit Abstand) überschneiden oder überstehen."""
    bad = set()
    P = sheet.placements
    g = sheet.gap_mm - 0.01
    for a in range(len(P)):
        wa, ha = P[a].size(items)
        if P[a].x < -0.01 or P[a].y < -0.01 or P[a].x + wa > sheet.width_mm + 0.01:
            bad.add(a)
        for b in range(a + 1, len(P)):
            wb, hb = P[b].size(items)
            if (P[a].x < P[b].x + wb + g and P[b].x < P[a].x + wa + g and
                    P[a].y < P[b].y + hb + g and P[b].y < P[a].y + ha + g):
                bad.add(a); bad.add(b)
    return bad


def usage(items, sheet: Sheet) -> float:
    L = sheet.length_mm(items)
    if L <= 0:
        return 0.0
    area = sum(items[p.item].w_mm * items[p.item].h_mm for p in sheet.placements)
    return area / (sheet.width_mm * L)


# ------------------------------------------------------------------ Bogen bauen
def build(items, sheet: Sheet, raster: dict | None = None, shirt="#141414", workdir=None,
          progress=None, cancel=lambda: False) -> pyvips.Image:
    """Jedes Motiv wird einmal fertig berechnet (auch bei vielen Kopien) und als
    Zwischendatei abgelegt; danach wird der Bogen nur noch zusammengesetzt.
    So bleibt der Arbeitsspeicher auch bei hunderten Motiven klein."""
    px = sheet.dpi / 25.4
    W = int(round(sheet.width_mm * px))
    H = max(1, int(round(sheet.length_mm(items) * px)))
    workdir = workdir or tempfile.mkdtemp(prefix="rasterwerk_bogen_")
    rendered = {}
    keys = sorted({(p.item, p.rot) for p in sheet.placements})
    for n, key in enumerate(keys):
        if cancel():
            raise core.Cancelled()
        i, rot = key
        it = items[i]
        src = core.open_source(it.path)
        tw = max(1, int(round(it.w_mm * px)))
        img = core.prepare(core.load(it.path))
        img = core.resize(img, tw / src.width)
        if raster:
            img = core.process(img, raster, sheet.dpi / raster["lpi"], shirt, full=(img.width, img.height))
        f = os.path.join(workdir, f"m{i}_{int(rot)}.v")
        img.write_to_file(f)
        if rot:
            f2 = os.path.join(workdir, f"m{i}_r.v")
            tmp = pyvips.Image.new_from_file(f)
            tmp.rot90().write_to_file(f2)
            del tmp                      # Datei bleibt bis zum Aufräumen liegen (Windows sperrt offene Dateien)
            f = f2
        rendered[key] = f
        if progress:
            progress(30 * (n + 1) / len(keys))
    canvas = (pyvips.Image.black(W, H, bands=4)).cast("uchar").copy(interpretation="srgb")
    for p in sorted(sheet.placements, key=lambda p: (p.y, p.x)):
        img = pyvips.Image.new_from_file(rendered[(p.item, p.rot)])
        x, y = int(round(p.x * px)), int(round(p.y * px))
        if x >= W or y >= H:
            continue
        img = img.crop(0, 0, min(img.width, W - x), min(img.height, H - y))
        canvas = canvas.insert(img, x, y)
    return canvas.copy(xres=px, yres=px)


def export(items, sheet: Sheet, out_path: str, fmt="png", raster=None, shirt="#141414",
           progress=None, cancel=lambda: False):
    workdir = tempfile.mkdtemp(prefix="rasterwerk_bogen_", dir=os.path.dirname(os.path.abspath(out_path)))
    try:
        img = build(items, sheet, raster, shirt, workdir, progress, cancel)
        _save(img, sheet, out_path, fmt, progress, cancel)
        del img
    finally:
        _cleanup(workdir)


def _release():
    """libvips gibt offene Zwischendateien frei (wichtig unter Windows)."""
    import gc
    gc.collect()
    pyvips.cache_set_max(0)
    pyvips.cache_set_max(100)


def _cleanup(path):
    import shutil
    for _ in range(10):
        _release()
        if os.path.isdir(path):
            shutil.rmtree(path, ignore_errors=True)
        elif os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
        if not os.path.exists(path):
            return
        time.sleep(0.3)


def _save(img, sheet, out_path, fmt, progress, cancel):
    state = {"killed": False}

    def on_eval(image, prog):
        if progress:
            progress(30 + prog.percent * (0.35 if fmt == "pdf" else 0.7))
        if cancel() and not state["killed"]:
            state["killed"] = True
            image.set_kill(True)

    img.set_progress(True)
    img.signal_connect("eval", on_eval)
    tmp = out_path + ".teil"
    try:
        if fmt == "png":
            img.pngsave(tmp, compression=3, filter="none")
        elif fmt == "tif":
            img.tiffsave(tmp, compression="deflate", predictor="horizontal", bigtiff=True, tile=True,
                         tile_width=512, tile_height=512, resunit="inch")
        else:
            raw = tempfile.NamedTemporaryFile(suffix=".v", delete=False, dir=os.path.dirname(os.path.abspath(out_path)))
            raw.close()
            try:
                img.write_to_file(raw.name)
                if cancel():
                    raise core.Cancelled()
                write_pdf(raw.name, tmp, sheet.dpi, progress, cancel)
            finally:
                _cleanup(raw.name)
        os.replace(tmp, out_path)
    except pyvips.Error:
        if state["killed"]:
            raise core.Cancelled()
        raise
    finally:
        if os.path.exists(tmp):
            _cleanup(tmp)


def write_pdf(raw_path, out_path, dpi, progress=None, cancel=lambda: False):
    """PDF mit einem Bild (RGB + Transparenzmaske), streifenweise geschrieben."""
    im = pyvips.Image.new_from_file(raw_path)
    W, H = im.width, im.height
    wpt, hpt = W / dpi * 72, H / dpi * 72
    STRIP = max(1, 16_000_000 // (W * 4))
    with open(out_path, "wb") as f:
        offs = {}

        def obj(n, body: bytes):
            offs[n] = f.tell()
            f.write(f"{n} 0 obj\n".encode() + body + b"\nendobj\n")

        f.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        obj(1, b"<< /Type /Catalog /Pages 2 0 R >>")
        obj(2, b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
        obj(3, f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {wpt:.3f} {hpt:.3f}] "
               f"/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>".encode())
        content = f"q {wpt:.3f} 0 0 {hpt:.3f} 0 0 cm /Im0 Do Q".encode()
        obj(4, f"<< /Length {len(content)} >>\nstream\n".encode() + content + b"\nendstream")

        def stream(n, len_obj, header, bands, phase):
            offs[n] = f.tell()
            f.write(f"{n} 0 obj\n{header} /Length {len_obj} 0 R /Filter /FlateDecode >>\nstream\n".encode())
            start = f.tell()
            z = zlib.compressobj(3)
            for y in range(0, H, STRIP):
                if cancel():
                    raise core.Cancelled()
                h = min(STRIP, H - y)
                a = np.ndarray(buffer=im.crop(0, y, W, h).write_to_memory(), dtype=np.uint8, shape=(h, W, 4))
                f.write(z.compress(np.ascontiguousarray(a[..., bands]).tobytes()))
                if progress:
                    progress(65 + 17.5 * phase + 17.5 * (y + h) / H)
            f.write(z.flush())
            ln = f.tell() - start
            f.write(b"\nendstream\nendobj\n")
            obj(len_obj, str(ln).encode())

        stream(5, 6, f"<< /Type /XObject /Subtype /Image /Width {W} /Height {H} /ColorSpace /DeviceRGB "
                     f"/BitsPerComponent 8 /SMask 7 0 R", slice(0, 3), 0)
        stream(7, 8, f"<< /Type /XObject /Subtype /Image /Width {W} /Height {H} /ColorSpace /DeviceGray "
                     f"/BitsPerComponent 8", 3, 1)
        xref = f.tell()
        n = max(offs) + 1
        f.write(f"xref\n0 {n}\n0000000000 65535 f \n".encode())
        for i in range(1, n):
            f.write(f"{offs[i]:010d} 00000 n \n".encode())
        f.write(f"trailer\n<< /Size {n} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    del im


def thumb(path: str, size=320) -> np.ndarray:
    img = core.load(path).thumbnail_image(size, height=size, size="down")
    return core.to_numpy(core.prepare(img))

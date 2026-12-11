"""SB Rasterwerk Rechenkern.

Alles läuft über libvips (pyvips): Bilder werden streifenweise gelesen,
berechnet und geschrieben. Dadurch bleibt der Arbeitsspeicher auch bei
Dateien mit vielen GB klein.

Erweitern:
  * neue Punktform  -> Eintrag in SHAPES (Funktion f(x, y) auf -1..1)
  * neues Preset    -> Eintrag in PRESETS
  * neuer Schritt   -> in process() einfügen (arbeitet auf der Deckung c 0..1)
"""
from __future__ import annotations

import math
import os
import shutil
from dataclasses import dataclass

import numpy as np
import pyvips

APP_NAME = "SB Rasterwerk"
PRODUCT_ID = "sb-rasterwerk"
VERSION = "1.0.0"

# ---------------------------------------------------------------- Punktformen
def _round(x, y):
    a, b = np.abs(x), np.abs(y)
    return np.where(a + b <= 1, a * a + b * b, 2 - ((1 - a) ** 2 + (1 - b) ** 2))


SHAPES = {
    "round":   ("Rund",    _round),
    "ellipse": ("Ellipse", lambda x, y: x * x + y * y / 0.4),
    "square":  ("Quadrat", lambda x, y: np.maximum(np.abs(x), np.abs(y))),
    "diamond": ("Raute",   lambda x, y: np.abs(x) + np.abs(y)),
    "line":    ("Linie",   lambda x, y: np.abs(y)),
    "cross":   ("Kreuz",   lambda x, y: np.minimum(np.abs(x), np.abs(y))),
    "grain":   ("Körnung", None),   # Zufallskorn (frequenzmoduliert)
    "none":    ("Ohne",    None),   # kein Raster, nur harte Kante bei 50 %
}

# ---------------------------------------------------------------- Presets
DEFAULTS = dict(lpi=45.0, angle=22.5, shape="round", den=0, con=0, mid=0, grain=0,
                min=6, max=94, knock="off", tol=8, soft=35, cmode="orig", mono="#ffffff",
                gain=0, comp=0, lift=0, fade=0, fshape="oval", detail=0.5)

PRESETS = [
    ("Standard DTF", "45 LPI, runde Punkte", {}),
    ("Vintage grob", "30 LPI, kräftig, leicht körnig", dict(lpi=30, min=10, max=90, con=10, grain=8)),
    ("Fein / Foto", "60 LPI, weiche Verläufe", dict(lpi=60, angle=45, min=4, max=96)),
    ("Dunkles Shirt", "Shirtfarbe raus, aufgehellt", dict(knock="shirt", tol=6, soft=40, comp=20, lift=20)),
    ("Helles Shirt", "Weiß wird ausgespart", dict(knock="white", tol=4, soft=40)),
    ("Retro Linien", "Linienraster 35 LPI", dict(shape="line", lpi=35, angle=45)),
    ("Grunge", "Zufallskorn statt Punkte", dict(shape="grain", lpi=50, grain=20)),
    ("Vintage Rand", "Grob, Rand läuft oval aus", dict(lpi=35, min=10, grain=6, fade=22, fshape="oval")),
    ("Weich auslaufen", "Ränder rechteckig ausblenden", dict(lpi=45, fade=12, fshape="rect")),
    ("Nur säubern", "Kein Raster, nur harte Kanten", dict(shape="none")),
]

SHIRTS = [("Schwarz", "#141414"), ("Weiß", "#f4f4f1"), ("Navy", "#1c2541"), ("Grau", "#8a8d91"),
          ("Rot", "#b3202a"), ("Grün", "#1f4d3a"), ("Sand", "#d8c6a3")]

READ_EXT = (".png", ".tif", ".tiff", ".jpg", ".jpeg", ".webp", ".heic", ".avif")


def preset_params(i: int) -> dict:
    p = dict(DEFAULTS)
    p.update(PRESETS[i][2])
    return p


def hex_rgb(h: str):
    h = h.lstrip("#")
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


# ---------------------------------------------------------------- Schwellwert-Kacheln
TN = 128      # Auflösung der Rasterzelle
RN = 256      # Größe der Zufallskachel
_cache: dict = {}


def _to_vips(arr: np.ndarray) -> pyvips.Image:
    arr = np.ascontiguousarray(arr, dtype=np.float32)
    h, w = arr.shape
    return pyvips.Image.new_from_memory(arr.tobytes(), w, h, 1, "float")


def _wrap(arr: np.ndarray) -> pyvips.Image:
    """Kachel plus eine Zeile/Spalte Wiederholung, damit Index N gültig ist."""
    return _to_vips(np.pad(arr, ((0, 1), (0, 1)), mode="wrap"))


def shape_table(shape: str) -> pyvips.Image:
    key = "t:" + shape
    if key not in _cache:
        f = SHAPES[shape][1]
        g = (np.arange(TN) + 0.5) / TN * 2 - 1
        x, y = np.meshgrid(g, g)
        s = f(x, y).ravel()
        order = np.lexsort((np.arange(s.size), s))   # stabile Rangfolge
        t = np.empty(s.size, np.float32)
        t[order] = (np.arange(s.size) + 0.5) / s.size
        _cache[key] = _wrap(t.reshape(TN, TN))
    return _cache[key]


def random_table(seed: int) -> pyvips.Image:
    key = f"r:{seed}"
    if key not in _cache:
        rng = np.random.default_rng(seed)
        r = rng.random((RN, RN))
        t = np.empty(r.size, np.float32)
        t[np.argsort(r.ravel(), kind="stable")] = (np.arange(r.size) + 0.5) / r.size
        _cache[key] = _wrap(t.reshape(RN, RN))
    return _cache[key]


_NEAREST = None


def _lookup(table: pyvips.Image, u: pyvips.Image, v: pyvips.Image, n: int) -> pyvips.Image:
    global _NEAREST
    if _NEAREST is None:
        _NEAREST = pyvips.Interpolate.new("nearest")
    fu = u - (u / n).floor() * n
    fv = v - (v / n).floor() * n
    return table.mapim(fu.bandjoin(fv), interpolate=_NEAREST)


def _coords(w, h, ox, oy):
    xyz = pyvips.Image.xyz(w, h)
    return xyz[0].cast("double") + ox, xyz[1].cast("double") + oy


def threshold(w, h, P, cell, ox=0, oy=0) -> pyvips.Image:
    shape = P["shape"]
    if shape == "none":
        return pyvips.Image.black(w, h).cast("float") + 0.5
    x, y = _coords(w, h, ox, oy)
    if shape == "grain":
        gc = max(1.0, cell / 5)
        return _lookup(random_table(7), (x / gc).floor(), (y / gc).floor(), RN)
    a = math.radians(P["angle"])
    co, si = math.cos(a) * TN / cell, math.sin(a) * TN / cell
    u = x * co + y * si
    v = y * co - x * si
    return _lookup(shape_table(shape), u, v, TN)


def _clamp01(x):
    return (x < 0).ifthenelse(0, (x > 1).ifthenelse(1, x))


# ---------------------------------------------------------------- Bild vorbereiten
def prepare(img: pyvips.Image) -> pyvips.Image:
    """Auf 8-Bit sRGB mit Alphakanal bringen."""
    if img.interpretation not in ("srgb", "rgb") or img.format != "uchar":
        try:
            img = img.colourspace("srgb")
        except pyvips.Error:
            img = img.cast("uchar")
    if img.format != "uchar":
        img = img.cast("uchar")
    if img.bands == 1:
        img = img.bandjoin([img, img])
    if img.bands == 2:
        img = img[0].bandjoin([img[0], img[0], img[1]])
    if img.bands == 3:
        img = img.bandjoin(255)
    if img.bands > 4:
        img = img[0:4]
    return img.copy(interpretation="srgb")


def resize(img: pyvips.Image, scale: float) -> pyvips.Image:
    if abs(scale - 1) < 1e-6:
        return img
    return img.premultiply().resize(scale, kernel="lanczos3").unpremultiply().cast("uchar")


# ---------------------------------------------------------------- Hauptschritt
def auto_comp(shirt: str) -> dict:
    """Ausgleich passend zur Shirtfarbe. Gerasterte Flächen mischen sich optisch mit
    dem Shirt: auf dunklen Shirts wirkt das Motiv dunkler, auf hellen blasser.
    Mehr Punktfläche in den Mitteltönen und (auf dunklen Shirts) hellere Farben
    gleichen das aus."""
    r, g, b = hex_rgb(shirt)
    L = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    if L < 0.3:
        return dict(comp=20, lift=20)
    if L < 0.6:
        return dict(comp=15, lift=10)
    return dict(comp=12, lift=0)


def fade_mask(w, h, P, ox, oy, full):
    """Rand ausblenden (wie eine Rahmenmaske): 0 am Rand, 1 innen, weicher Übergang."""
    W, H = full
    f = max(0.01, P["fade"] / 100)
    x, y = _coords(w, h, ox, oy)
    if P.get("fshape") == "rect":
        s = min(W, H) * f
        dx = (x < W - 1 - x).ifthenelse(x, W - 1 - x)
        dy = (y < H - 1 - y).ifthenelse(y, H - 1 - y)
        m = (dx < dy).ifthenelse(dx, dy) / s
    else:
        r = (((x - W / 2) / (W / 2)) ** 2 + ((y - H / 2) / (H / 2)) ** 2) ** 0.5
        m = (1 - r) / f
    m = _clamp01(m)
    return m * m * (3 - m * 2)


_morph_cache: dict = {}


def _line(k, vertical):
    key = (k, vertical)
    if key not in _morph_cache:
        _morph_cache[key] = pyvips.Image.new_from_array([[255]] * k if vertical else [[255] * k])
    return _morph_cache[key]


def thin_mask(solid: pyvips.Image, k: int) -> pyvips.Image:
    """Teile von 'solid' (0/255), die schmaler als k Pixel sind (Linien, Schrift).
    Morphologisches Öffnen mit Quadrat k×k, in Zeile und Spalte getrennt (schnell)."""
    h, v = _line(k, False), _line(k, True)
    opened = solid.morph(h, "erode").morph(v, "erode").morph(h, "dilate").morph(v, "dilate")
    return (solid > opened)


def process(img: pyvips.Image, P: dict, cell: float, shirt="#141414", ox=0, oy=0,
            simulate=False, full=None) -> pyvips.Image:
    """img: RGBA uchar. Gibt RGBA uchar mit Alpha 0/255 zurück.
    simulate=True gibt statt Punkten die Deckung als weiche Transparenz aus
    (für Übersichten, wenn die Punkte kleiner als ein Bildschirmpixel wären)."""
    w, h = img.width, img.height
    rgb, a = img[0:3], img[3]
    c = a.cast("float") / 255.0

    if P["knock"] != "off":
        kc = {"black": [0, 0, 0], "white": [255, 255, 255]}.get(P["knock"]) or hex_rgb(shirt)
        d = ((rgb.cast("float") - kc) ** 2).bandmean() * 3
        dist = d ** 0.5 / 441.7
        c = c * _clamp01((dist - P["tol"] / 100) / max(0.01, P["soft"] / 100))

    gam = 2 ** (-P["mid"] / 50)
    cf = 3 ** (P["con"] / 50)
    t = (c ** gam).linear(cf, 0.5 - 0.5 * cf + P["den"] / 100)
    if P["grain"]:
        x, y = _coords(w, h, ox, oy)
        t = t + (_lookup(random_table(11), x, y, RN) - 0.5) * (P["grain"] / 100)
    c = (c > 0).ifthenelse(t, 0)
    if P.get("comp"):
        # Abdunklung ausgleichen: Mitteltöne bekommen mehr Punktfläche, 0 % und 100 % bleiben
        c = _clamp01(c) ** (1 / (1 + P["comp"] / 40))
    if P.get("fade"):
        c = c * fade_mask(w, h, P, ox, oy, full or (w, h))
    g = min(0.25, P.get("gain", 0) / 100)
    if g > 0:
        # Tonwertzuwachs: Punkte wachsen beim Druck/Pressen (am stärksten bei 50 %).
        # Modell: gedruckt = c + 4g·c(1-c)  ->  hier die Umkehrung, damit das Ergebnis stimmt.
        c = _clamp01(c)
        c = ((1 + 4 * g) - (c * (-16 * g) + (1 + 4 * g) ** 2) ** 0.5) / (8 * g)
    mn, mx = P["min"] / 100, P["max"] / 100
    c = (c <= mn).ifthenelse(0, (c >= mx).ifthenelse(1, c))

    d_mm = P.get("detail", 0)
    pxmm = cell * P["lpi"] / 25.4                 # Pixel pro mm in dieser Berechnung
    if d_mm > 0 and d_mm * pxmm >= 2:
        # Detailschutz: dünne Linien und Schrift voll drucken statt rastern
        k = int(round(d_mm * pxmm)) | 1
        # Zwischenergebnis puffern, damit die Morphologie die Vorstufen nicht mehrfach rechnet
        c = c.tilecache(tile_width=256, tile_height=64, max_tiles=4 * (w // 256 + 2), access="sequential", threaded=True)
        thin = thin_mask((c >= 0.5).ifthenelse(255, 0).cast("uchar"), k)
        c = thin.ifthenelse(1, c)

    if simulate:
        alpha = (_clamp01(c) * 255).cast("uchar")
    else:
        alpha = c > threshold(w, h, P, cell, ox, oy)      # 0 oder 255

    if P["cmode"] == "mono":
        rgb = (pyvips.Image.black(w, h) + hex_rgb(P["mono"])).cast("uchar")
    elif P.get("lift"):
        e = 1 / (1 + P["lift"] / 50)
        lut = pyvips.Image.identity() / 255.0
        rgb = rgb.maplut(((lut ** e) * 255).cast("uchar"))       # Tabelle statt Rechnen je Pixel
    return rgb.bandjoin(alpha).copy(interpretation="srgb")


# ---------------------------------------------------------------- Datei-Infos
@dataclass
class Source:
    path: str
    width: int
    height: int
    dpi: float          # aus Datei, sonst 300
    bands: int
    fmt: str
    filesize: int

    @property
    def random_access(self):
        return self.path.lower().endswith((".tif", ".tiff"))


def _opts(path: str) -> dict:
    # große TIFF/PNG ohne libtiff-/libpng-Speicherlimits öffnen
    return {"unlimited": True} if path.lower().endswith((".tif", ".tiff", ".png")) else {}


def load(path: str, access="sequential") -> pyvips.Image:
    return pyvips.Image.new_from_file(path, access=access, **_opts(path))


def open_source(path: str) -> Source:
    img = load(path)
    dpi = img.xres * 25.4 if img.xres and img.xres > 1.5 else 300.0   # vips: Pixel pro mm
    return Source(path, img.width, img.height, round(dpi, 1), img.bands, img.format,
                  os.path.getsize(path))


def proxy(src: Source, max_side=4000, max_px=12_000_000) -> tuple[np.ndarray, float]:
    """Verkleinerte Vorschau-Kopie (RGBA numpy) und ihr Maßstab zur Quelle."""
    s = min(1.0, max_side / max(src.width, src.height),
            math.sqrt(max_px / (src.width * src.height)))
    w = max(1, round(src.width * s))
    img = load(src.path).thumbnail_image(w, height=10_000_000, size="down")
    img = prepare(img)
    return to_numpy(img), img.width / src.width


def to_numpy(img: pyvips.Image) -> np.ndarray:
    return np.ndarray(buffer=img.write_to_memory(), dtype=np.uint8,
                      shape=(img.height, img.width, img.bands))


def from_numpy(arr: np.ndarray) -> pyvips.Image:
    arr = np.ascontiguousarray(arr)
    h, w, b = arr.shape
    return pyvips.Image.new_from_memory(arr.tobytes(), w, h, b, "uchar").copy(interpretation="srgb")


def read_band(src: Source, scale: float, y0: int, y1: int, x0: int = 0, x1: int | None = None) -> np.ndarray:
    """Ausgabe-Zeilen y0..y1 (in Ausgabe-Pixeln) in voller Auflösung lesen."""
    # immer sequenziell: wahlfreier Zugriff würde bei Streifen-TIFF/PNG
    # eine komplette Temp-Kopie der Datei anlegen
    img = prepare(load(src.path))
    if x1 is None:
        x1 = round(src.width * scale)
    if abs(scale - 1) > 1e-6:
        sx0, sy0 = max(0, int(x0 / scale) - 4), max(0, int(y0 / scale) - 4)
        sx1 = min(src.width, int(math.ceil(x1 / scale)) + 4)
        sy1 = min(src.height, int(math.ceil(y1 / scale)) + 4)
        part = resize(img.crop(sx0, sy0, sx1 - sx0, sy1 - sy0), scale)
        left, top = max(0, x0 - round(sx0 * scale)), max(0, y0 - round(sy0 * scale))
        ww = max(1, min(part.width - left, x1 - x0))
        hh = max(1, min(part.height - top, y1 - y0))
        part = part.crop(left, top, ww, hh)
    else:
        part = img.crop(x0, y0, min(x1, src.width) - x0, min(y1, src.height) - y0)
    return to_numpy(part)


# ---------------------------------------------------------------- Export
class Cancelled(Exception):
    pass


def estimate_bytes(w, h, fmt):
    # grobe Schätzung: transparente Rasterdateien komprimieren gut
    return int(w * h * 4 * (0.35 if fmt == "png" else 0.45))


def export(src: Source, out_path: str, P: dict, out_w: int, dpi: float, shirt="#141414",
           fmt="png", progress=None, cancel=lambda: False):
    scale = out_w / src.width
    img = prepare(load(src.path))
    img = resize(img, scale)
    out = process(img, P, dpi / P["lpi"], shirt, full=(img.width, img.height))
    out = out.copy(xres=dpi / 25.4, yres=dpi / 25.4)

    state = {"killed": False}

    def on_eval(image, prog):
        if progress:
            progress(prog.percent)
        if cancel() and not state["killed"]:
            state["killed"] = True
            image.set_kill(True)

    out.set_progress(True)
    out.signal_connect("eval", on_eval)
    tmp = out_path + ".teil"
    try:
        if fmt == "png":
            out.pngsave(tmp, compression=3, filter="none")
        else:
            out.tiffsave(tmp, compression="deflate", predictor="horizontal",
                         bigtiff=True, tile=True, tile_width=512, tile_height=512,
                         resunit="inch", xres=dpi / 25.4, yres=dpi / 25.4)
        os.replace(tmp, out_path)
    except pyvips.Error:
        if os.path.exists(tmp):
            os.remove(tmp)
        if state["killed"]:
            raise Cancelled()
        raise
    finally:
        if os.path.exists(tmp) and state["killed"]:
            os.remove(tmp)


def free_space(path: str) -> int:
    try:
        return shutil.disk_usage(os.path.dirname(os.path.abspath(path)) or ".").free
    except OSError:
        return -1


def analyze(arr: np.ndarray) -> dict:
    """Vorschau-Bild untersuchen und einen Vorschlag machen (wird nie automatisch
    erzwungen, nur angeboten)."""
    a = arr[..., 3]
    transp = float((a < 250).mean())
    if transp > 0.02:
        return dict(kind="transparent", text="Transparenter Hintergrund erkannt.", params={})
    edge = np.concatenate([arr[0, :, :3], arr[-1, :, :3], arr[:, 0, :3], arr[:, -1, :3]]).astype(np.float32)
    med = np.median(edge, axis=0)
    spread = float(np.mean(np.abs(edge - med)))
    lum = float(med @ [0.2126, 0.7152, 0.0722]) / 255
    if spread < 18 and lum > 0.85:
        return dict(kind="white", text="Weißer Hintergrund erkannt. Vorschlag: Weiß aussparen.",
                    params=dict(knock="white", tol=4, soft=40))
    if spread < 18 and lum < 0.15:
        return dict(kind="black", text="Schwarzer Hintergrund erkannt. Vorschlag: Schwarz aussparen, für dunkle Shirts aufgehellt.",
                    params=dict(knock="black", tol=6, soft=40, comp=20, lift=20))
    if spread < 18:
        hx = "#%02x%02x%02x" % tuple(int(v) for v in med)
        return dict(kind="color", text=f"Einfarbiger Hintergrund ({hx}) erkannt. Vorschlag: diese Farbe aussparen.",
                    params=dict(knock="shirt", tol=8, soft=35), shirt=hx)
    return dict(kind="photo", text="Bild ohne einheitlichen Hintergrund (z. B. Foto). Tipp: Preset „Fein / Foto“ und Weiß oder Schwarz aussparen.",
                params={})


def material_cost(w_cm, h_cm, film_w_cm, price_m):
    """Materialkosten nach Fläche (Film + Tinte pauschal im Meterpreis)."""
    if price_m <= 0 or film_w_cm <= 0:
        return None
    return w_cm * h_cm / (film_w_cm * 100) * price_m


def dot_info(P, dpi):
    """Punktabstand und kleinster Punkt in mm."""
    cell_mm = 25.4 / P["lpi"]
    dmin = cell_mm * math.sqrt(4 * P["min"] / 100 / math.pi)
    return cell_mm, dmin

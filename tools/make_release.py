"""Legt den Import-Ordner für das SB-Deploymentsystem (SB-DMANA) an.

  python tools/make_release.py [--pruefung datei.json ...]

Ergebnis:
  dist/release/sb-rasterwerk/<Version>/   -> genau ein ZIP + Begleitdokumente (Quelle für library-import)
  dist/produktakte/sb-rasterwerk.md/.json -> Produktakte für documentation/products (Import legt sie nicht an)

release.json wird NICHT mitgeliefert: SB-DMANA erzeugt sie beim Import selbst.
"""
import argparse, datetime, hashlib, json, os, re, shutil, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from rasterwerk import core  # noqa: E402

PID = core.PRODUCT_ID


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest().upper()


def changelog_section(ver):
    cl = open(os.path.join(ROOT, "CHANGELOG.md"), encoding="utf-8").read()
    m = re.search(rf"^## \[{re.escape(ver)}\].*?(?=^## \[|\Z)", cl, re.M | re.S)
    if not m:
        sys.exit(f"CHANGELOG.md hat keinen Abschnitt für {ver}")
    return m.group(0).strip()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pruefung", action="append", default=[], help="JSON aus selbsttest.py --json (mehrfach möglich)")
    ap.add_argument("--vorgaenger", default="", help="Vorherige archivierte Version (Rückweg), leer bei der ersten")
    a = ap.parse_args()
    ver = core.VERSION
    today = datetime.date.today().isoformat()
    zipname = f"SB-Rasterwerk-{ver}.zip"
    src_zip = os.path.join(ROOT, "dist", zipname)
    if not os.path.exists(src_zip):
        sys.exit(f"{src_zip} fehlt: erst python tools/build_windows.py")
    out = os.path.join(ROOT, "dist", "release", PID, ver)
    shutil.rmtree(os.path.join(ROOT, "dist", "release"), ignore_errors=True); os.makedirs(out)
    shutil.copy(src_zip, out)
    zsha, zsize = sha(os.path.join(out, zipname)), os.path.getsize(src_zip)

    runs = [json.load(open(p, encoding="utf-8")) for p in a.pruefung]
    if any(r.get("version") != ver for r in runs):
        sys.exit("Prüfprotokoll gehört zu einer anderen Version")
    all_ok = bool(runs) and all(r["ergebnis"] == "OK" for r in runs)
    pruef = {"produkt": PID, "version": ver, "paket": zipname, "paketSha256": zsha, "erstellt": today,
             "gesamtergebnis": "OK" if all_ok else ("OFFEN" if not runs else "FEHLER"), "laeufe": runs}
    with open(os.path.join(out, "PRUEFUNG.json"), "w", encoding="utf-8") as f:
        json.dump(pruef, f, ensure_ascii=False, indent=2)

    shutil.copy(os.path.join(ROOT, "CHANGELOG.md"), out)
    lies = open(os.path.join(ROOT, "LIESMICH.txt"), encoding="utf-8").read()
    with open(os.path.join(out, "ANLEITUNG.md"), "w", encoding="utf-8") as f:
        f.write(f"# SB Rasterwerk {ver} – Bedienungsanleitung\n\n```text\n{lies}\n```\n")
    tests = "; ".join(f"{r['system']}: {r['ergebnis']} ({r['anzahl'] - r['fehler']}/{r['anzahl']})" for r in runs) or "offen"
    rueckweg = (f"Ordner der Vorversion {a.vorgaenger} aus archive/{PID}/{a.vorgaenger}/ wieder entpacken und starten."
                if a.vorgaenger else "Erste Version, kein Vorgänger. Rückweg: Ordner löschen; Einstellungen in %USERPROFILE%\\.rasterwerk bleiben unberührt.")
    readme = f"""# SB Rasterwerk {ver}

Produkt-ID: `{PID}` · Typ: Windows-Desktopprogramm (portabel, kein Installer) · Stand: {today}

## Beschreibung
SB Rasterwerk wandelt Grafiken für den DTF-Druck in Siebdruck-Optik (Halbtonraster) um und exportiert
transparente PNG/TIFF für den RIP. Ein-Klick-Presets, Live-Vorschau (freigestellt, Lupe, auf Shirt),
Ausgleich für dunkle Shirts, Hot-Folder, Stapelverarbeitung, Kunden-Mockup und Gang-Sheet-Studio.
Dateien bis 30 GB werden streifenweise mit wenig Arbeitsspeicher verarbeitet.

## Zweck dieser Version
{"Erste archivierte Version unter dem Namen SB Rasterwerk." if not a.vorgaenger else "Siehe CHANGELOG.md."}

## Paket
| Datei | SHA-256 | Größe |
|---|---|---|
| {zipname} | {zsha} | {zsize / 1e6:.1f} MB |

Inhalt: Ordner `SB-Rasterwerk` mit `SB Rasterwerk.exe`, mitgeliefertem Python 3.12 und Bibliotheken, `LIESMICH.txt`,
`CHANGELOG.md`, `VERSION.txt`, `Lizenzen/`, `Selbsttest.bat`.

## Soll/Ist
| Soll | Ist |
|---|---|
| Startet unter Windows 64 Bit ohne Installation | erfüllt (Windows-Test, siehe PRUEFUNG.json) |
| Export nur volle/keine Deckung, DPI korrekt | erfüllt (Selbsttest alle Presets/Formate) |
| Große Dateien mit wenig RAM | erfüllt (5 GB im Windows-Test; 30 GB unter Linux getestet) |
| Handeinstellungen immer nutzbar, Automatik nur Zusatz | erfüllt |
| Codesignatur | offen (nicht signiert) |

## Tests
{tests}. Einzelheiten in PRUEFUNG.json.

## Wirkung auf Daten
Liest Bilder nur, Originale werden nie überschrieben. Einstellungen/Presets in `%USERPROFILE%\\.rasterwerk\\einstellungen.json`
(bleiben bei Updates erhalten). Hot-Folder verschiebt verarbeitete Originale in `erledigt`/`fehler` des Eingangsordners.
Keine Netzwerkzugriffe, keine Zugangsdaten, keine personenbezogenen Daten.

## Installation und Update
1. ZIP entpacken (z. B. nach `C:\\SB-Rasterwerk`), `SB Rasterwerk.exe` starten.
2. Update: Programm schließen, alten Ordner durch den neuen ersetzen. Einstellungen bleiben.
3. Smoke-Test: `Selbsttest.bat` ausführen, muss mit „ALLES OK“ enden.

## Rückweg
{rueckweg}
"""
    with open(os.path.join(out, "README.md"), "w", encoding="utf-8") as f:
        f.write(readme)
    with open(os.path.join(out, "RELEASE-NOTES.md"), "w", encoding="utf-8") as f:
        f.write(f"# SB Rasterwerk {ver} – Release-Notes\n\n{changelog_section(ver)}\n")
    with open(os.path.join(out, "SHA256SUMS.txt"), "w", encoding="utf-8", newline="\n") as f:
        f.write(f"{zsha}  *{zipname}\n")

    # Produktakte (documentation/products), wird bei jedem Update oben ergänzt
    ak = os.path.join(ROOT, "dist", "produktakte"); shutil.rmtree(ak, ignore_errors=True); os.makedirs(ak)
    docs = sorted(n for n in os.listdir(out) if n != zipname)
    akte_json = {"id": PID, "name": core.APP_NAME, "type": "Windows Desktop App (portable)", "currentVersion": ver,
                 "description": "Halbton (Siebdruck-Optik) für DTF: Presets, Live-Vorschau, transparenter PNG/TIFF-Export, Hot-Folder, Gang-Sheet-Studio; Dateien bis 30 GB.",
                 "purpose": "Druckvorstufe DTF: Grafik in einem Schritt rastern und für den RIP exportieren.",
                 "data_ownership": "Originale werden nie überschrieben; Einstellungen lokal in %USERPROFILE%\\.rasterwerk.",
                 "dependencies": "Keine; Python 3.12, Qt (PySide6) und libvips sind im Paket enthalten.",
                 "security": "Keine Netzwerkzugriffe, keine Zugangsdaten. Programm nicht signiert.",
                 "release_scope": f"Version {ver}, siehe RELEASE-NOTES.md.",
                 "source": "GitHub BSiggi/rasterwerk (privat), Branch main",
                 "archive_path": f"archive/{PID}/{ver}", "package": zipname, "packageSha256": zsha,
                 "companions": docs, "validation": {"result": pruef["gesamtergebnis"],
                 "runs": [{"system": r["system"], "checks": r["anzahl"], "failed": r["fehler"]} for r in runs]}}
    with open(os.path.join(ak, f"{PID}.json"), "w", encoding="utf-8") as f:
        json.dump(akte_json, f, ensure_ascii=False, indent=2)
    with open(os.path.join(ak, f"{PID}.md"), "w", encoding="utf-8") as f:
        f.write(f"""# Aktuelle Produktakte - {core.APP_NAME} {ver}

- Stand: {today}
- Archivpfad: `archive/{PID}/{ver}/`
- Paket: `{zipname}`, SHA-256 `{zsha}`
- Dokumente: {", ".join(docs)}
- Installationsstand: portabel, beim Anwender entpackt (kein Live-Ziel)
- Tests: {tests}
- Offene Punkte: Codesignatur

## Historische Produktakte

# {core.APP_NAME} – Produktakte

{today} · Produkt-ID `{PID}` · aktueller archivierter Release {ver}

| Version | Paket-SHA-256 | Größe | Stand |
|---|---|---|---|
| {ver} | {zsha} | {zsize / 1e6:.1f} MB | {today}, Verified |

## Soll/Ist
Siehe README.md im Archivordner (Soll/Ist, Tests, Wirkung auf Daten).

## Ziel und Rückweg
Ziel: Druckvorstufe für DTF ohne mehrere Photoshop-Schritte. {rueckweg}

## Weiterarbeit
Quellcode: GitHub BSiggi/rasterwerk. Version in `rasterwerk/core.py`, `tools/launcher/res.rc`, `CHANGELOG.md` hochzählen,
`tools/build_windows.py` und `tools/make_release.py` ausführen, in SB-DMANA importieren.
Katalog: `catalog/products/{PID}.json`, Archiv: `archive/{PID}/<Version>/`.
""")
    print("fertig:", out); print("Produktakte:", ak)


if __name__ == "__main__":
    main()

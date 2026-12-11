# SB Rasterwerk – Halbton für DTF

Desktop-Programm, das Grafiken in Siebdruck-Optik (Halbtonraster) für den DTF-Druck umwandelt und als transparentes PNG/TIFF für den RIP exportiert. Ausgelegt für sehr große Dateien (getestet bis 30 GB) durch streifenweise Verarbeitung mit libvips.

- `rasterwerk/core.py` – Rechenkern (Punktformen, Presets, Export). Neue Punktformen/Presets dort eintragen.
- `rasterwerk/app.py` – Programmfenster (PySide6)
- `rasterwerk/cli.py` – Start und Kommandozeile (`--export EIN AUS --preset ...`)
- `tests/selbsttest.py` – Selbsttest
- `tools/build_windows.py` – baut das portable Windows-Paket

Entwickeln: `pip install "pyvips[binary]" numpy PySide6-Essentials` und `python rasterwerk_start.py`.

## Version und Ablage im SB-Deploymentsystem (SB-DMANA)

Produkt-ID `sb-rasterwerk`. Bei jedem Update:
1. `VERSION` in `rasterwerk/core.py`, `FILEVERSION`/`FileVersion`/`ProductVersion` in `tools/launcher/res.rc` hochzählen, Starter neu bauen (siehe `launcher.c`), Eintrag in `CHANGELOG.md`.
2. `python tools/build_windows.py` (prüft, dass die Version überall gleich ist).
3. `python tools/make_release.py` erzeugt `dist/release/sb-rasterwerk/<Version>/` mit ZIP, Doku, Prüfprotokoll und SHA256SUMS.
4. In SB-DMANA importieren (Vorschau, dann übernehmen, dann Integrität prüfen). Eine archivierte Version wird nie überschrieben.

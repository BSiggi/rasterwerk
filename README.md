# Rasterwerk – Halbton für DTF

Desktop-Programm, das Grafiken in Siebdruck-Optik (Halbtonraster) für den DTF-Druck umwandelt und als transparentes PNG/TIFF für den RIP exportiert. Ausgelegt für sehr große Dateien (getestet bis 30 GB) durch streifenweise Verarbeitung mit libvips.

- `rasterwerk/core.py` – Rechenkern (Punktformen, Presets, Export). Neue Punktformen/Presets dort eintragen.
- `rasterwerk/app.py` – Programmfenster (PySide6)
- `rasterwerk/cli.py` – Start und Kommandozeile (`--export EIN AUS --preset ...`)
- `tests/selbsttest.py` – Selbsttest
- `tools/build_windows.py` – baut das portable Windows-Paket

Entwickeln: `pip install "pyvips[binary]" numpy PySide6-Essentials` und `python rasterwerk_start.py`.

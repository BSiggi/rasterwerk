# Changelog – SB Rasterwerk

Versionsschema: SemVer (MAJOR.MINOR.PATCH). Die Version steht in `rasterwerk/core.py` (VERSION),
`tools/launcher/res.rc` und hier; `tools/build_windows.py` bricht ab, wenn sie nicht überall gleich ist.

## [1.0.0] – 2026-12-11

Erste Version unter dem Namen „SB Rasterwerk“.

### Hinzugefügt
- Halbton (Siebdruck-Optik) für DTF in einem Schritt: Punktformen rund, Ellipse, Quadrat, Linie, Raute, Kreuz, Körnung; Raster (LPI), Winkel, Min/Max-Punkt, Kontrast, Dichte, Mitteltöne, Körnung.
- 10 Ein-Klick-Presets und eigene Presets speichern/löschen.
- Schwarz bzw. Shirtfarbe ausstanzen (Toleranz, weicher Übergang), Druckfarbe wählbar.
- Ausgleich für dunkle Shirts: „Abdunklung ausgleichen“, „Farben aufhellen“, Auto-Ausgleich nach Shirtfarbe, Punktzuwachs beim Pressen.
- Rand ausblenden (oval/rechteckig), Detailschutz gegen zu feine Punkte.
- Vorschau: freigestellt, Lupe (100–800 %), auf Shirt; Weiß-Unterbau-Ansicht.
- Export transparentes PNG oder TIFF (nur volle/keine Deckung), DPI wählbar; große Dateien bis 30 GB streifenweise mit wenig RAM.
- Auto-Erkennung mit Vorschlagsleiste (optional automatisch übernehmen); Handeinstellungen bleiben immer nutzbar.
- Mehrere Dateien auf einmal, Hot-Folder (Fenster und `--hotfolder`), Kommandozeile `--export`.
- Kunden-Mockup als JPG (4 Shirtfarben), Materialkosten.
- Gang-Sheet-Studio: automatisch anordnen mit Drehen, von Hand verschieben, Export PNG/TIFF/PDF, Kosten pro Bogen und Motiv.
- Selbsttest (`Selbsttest.bat`), `--version`.

### Geändert
- Name „Rasterwerk“ → „SB Rasterwerk“, Versionsnummer in Fenstertitel, Kopfzeile und Programmdatei.
- Programmdatei heißt jetzt „SB Rasterwerk.exe“, Ordner „SB-Rasterwerk“.

### Behoben
- Gang-Sheet: Zwischendateien unter Windows werden sauber freigegeben und gelöscht.

### Sicherheit
- Keine Netzwerkzugriffe, keine Zugangsdaten. Einstellungen lokal in `%USERPROFILE%\.rasterwerk\einstellungen.json`.

### Bekannte Einschränkungen
- Kein PSD/PSB- und kein PDF-Import (PNG, TIFF/BigTIFF, JPG, WEBP, HEIC gehen).
- Programm ist nicht signiert (SmartScreen-Hinweis beim ersten Start).
- Nur Windows 64 Bit als fertiges Paket.

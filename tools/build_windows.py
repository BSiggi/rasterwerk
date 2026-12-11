"""Baut das portable Windows-Paket (läuft unter Windows oder Linux).

  python tools/build_windows.py            -> dist/Rasterwerk-Windows.zip
Benötigt Internet (NuGet + PyPI). Der Starter tools/launcher/Rasterwerk.exe
wird mit MinGW aus launcher.c gebaut (siehe dort).
"""
import io, os, shutil, subprocess, sys, urllib.request, zipfile

PY = "3.12.10"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(ROOT, "dist"); OUT = os.path.join(DIST, "Rasterwerk")
PKGS = ["PySide6-Essentials==6.12.1", "numpy", "pyvips-binary==8.18.8", "cffi==2.1.1"]
PYVIPS = "pyvips==3.2.0"   # nur als Quellpaket auf PyPI -> erst Wheel bauen (reines Python)
TRIM = ["Lib/test", "Lib/idlelib", "Lib/tkinter", "Lib/ensurepip", "include", "libs", "Lib/site-packages/pip"]


def main():
    shutil.rmtree(OUT, ignore_errors=True); os.makedirs(OUT)
    print("Python", PY, "von NuGet …")
    data = urllib.request.urlopen(f"https://api.nuget.org/v3-flatcontainer/python/{PY}/python.{PY}.nupkg").read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for m in z.namelist():
            if m.startswith("tools/") and not m.endswith("/"):
                dst = os.path.join(OUT, "python", m[len("tools/"):])
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as f:
                    f.write(z.read(m))
    for t in TRIM:
        shutil.rmtree(os.path.join(OUT, "python", t), ignore_errors=True)
    site = os.path.join(OUT, "python", "Lib", "site-packages")
    print("Pakete …")
    wh = os.path.join(DIST, "wheels"); shutil.rmtree(wh, ignore_errors=True)
    subprocess.check_call([sys.executable, "-m", "pip", "wheel", "-q", "--no-deps", "-w", wh, PYVIPS])
    pyvips_whl = [os.path.join(wh, n) for n in os.listdir(wh) if n.startswith("pyvips-") and n.endswith("none-any.whl")][0]
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "--target", site, "--platform", "win_amd64",
                           "--python-version", "3.12", "--implementation", "cp", "--only-binary=:all:", *PKGS, pyvips_whl])
    # nicht benötigte Qt-Teile entfernen
    q = os.path.join(site, "PySide6")
    for n in os.listdir(q):
        if n.lower().endswith(".exe") or n in ("examples", "include", "typesystems", "glue", "scripts", "qml", "doc"):
            p = os.path.join(q, n); shutil.rmtree(p, ignore_errors=True) if os.path.isdir(p) else os.remove(p)
    tr = os.path.join(q, "translations")
    if os.path.isdir(tr):
        for n in os.listdir(tr):
            if not n.endswith("_de.qm"):
                os.remove(os.path.join(tr, n))
    shutil.copytree(os.path.join(ROOT, "rasterwerk"), os.path.join(OUT, "app", "rasterwerk"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "rasterwerk_start.py"), os.path.join(OUT, "app"))
    shutil.copytree(os.path.join(ROOT, "tests"), os.path.join(OUT, "app", "tests"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(ROOT, "tools", "launcher", "Rasterwerk.exe"), OUT)
    shutil.copy(os.path.join(ROOT, "LIESMICH.txt"), OUT)
    shutil.copy(os.path.join(ROOT, "Beispielmotiv.png"), OUT)
    with open(os.path.join(OUT, "Selbsttest.bat"), "w", newline="\r\n") as f:
        f.write('@echo off\r\ncd /d "%~dp0"\r\npython\\python.exe app\\tests\\selbsttest.py --fenster %*\r\npause\r\n')
    with open(os.path.join(OUT, "Stapel-Export (Kommandozeile).bat"), "w", newline="\r\n") as f:
        f.write('@echo off\r\ncd /d "%~dp0"\r\necho Beispiel: Rasterwerk --export motiv.tif ziel.png --preset "Vintage grob"\r\n'
                'doskey Rasterwerk="%~dp0python\\python.exe" "%~dp0app\\rasterwerk_start.py" $*\r\ncmd /k\r\n')
    zp = os.path.join(DIST, "Rasterwerk-Windows.zip")
    if os.path.exists(zp):
        os.remove(zp)
    print("ZIP …")
    shutil.make_archive(zp[:-4], "zip", DIST, "Rasterwerk")
    print("fertig:", zp, f"{os.path.getsize(zp) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()

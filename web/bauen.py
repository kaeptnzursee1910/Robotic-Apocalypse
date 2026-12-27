"""Browser-Fassung nach docs/ bauen (GitHub Pages). Aufruf mit einem Python, in dem pygbag steckt:  python web/bauen.py"""
import os
import shutil
import subprocess
import sys
import tempfile

WURZEL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

with tempfile.TemporaryDirectory() as t:
    bau = os.path.join(t, "robofight")
    shutil.copytree(os.path.join(WURZEL, "src"), os.path.join(bau, "src"), ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(os.path.join(WURZEL, "web", "main.py"), bau)
    subprocess.run([sys.executable, "-m", "pygbag", "--build", "--title", "Robotic Apocalypse", bau], check=True,
                   env={**os.environ, "PYTHONUTF8": "1"})
    ziel = os.path.join(WURZEL, "docs")
    os.makedirs(ziel, exist_ok=True)
    for name in ("index.html", "favicon.png", "robofight.apk", "robofight.tar.gz"):
        shutil.copy(os.path.join(bau, "build", "web", name), ziel)
print("fertig:", ziel)

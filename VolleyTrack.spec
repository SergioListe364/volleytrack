# -*- mode: python ; coding: utf-8 -*-
# Receta de PyInstaller para VolleyTrack.exe. Se usa desde crear-exe.bat:
#   pyinstaller --noconfirm VolleyTrack.spec
# Resultado: dist\VolleyTrack\VolleyTrack.exe (carpeta con todo lo necesario, también la IA).
import os

from PyInstaller.utils.hooks import collect_all

datas = [("volleytrack/static", "volleytrack/static")]
binaries = []
hiddenimports = []

# Pesos de la IA (YOLO): rápido y preciso. Van dentro del programa para no descargar nada.
for pesos in ("yolo11n.pt", "yolo11s.pt"):
    if os.path.exists(pesos):
        datas.append((pesos, "."))

# Motor de JavaScript que necesita YouTube (deno) y el descargador oficial (yt-dlp.exe).
try:
    from deno import find_deno_bin

    binaries.append((find_deno_bin(), "bin"))
except Exception:
    print("AVISO: no se encuentra deno; algunas descargas de YouTube pueden fallar")
if os.path.exists(os.path.join("build", "yt-dlp.exe")):
    binaries.append((os.path.join("build", "yt-dlp.exe"), "bin"))

# torchvision carga sus operaciones en C++ (nms, que usa YOLO) de _C_stable.pyd; el hook de
# PyInstaller solo busca _C, así que se añaden a mano todas sus librerías.
try:
    import glob

    import torchvision

    tv_dir = os.path.dirname(torchvision.__file__)
    for lib in glob.glob(os.path.join(tv_dir, "*.pyd")) + glob.glob(os.path.join(tv_dir, "*.dll")) \
            + glob.glob(os.path.join(tv_dir, "*.so")):
        binaries.append((lib, "torchvision"))
except ImportError:
    print("AVISO: no está torchvision; la IA no funcionará dentro del programa")

for pkg in ("ultralytics", "torchvision", "onnxruntime", "imageio_ffmpeg", "webview", "uvicorn", "clr_loader", "pythonnet"):
    try:
        d, b, h = collect_all(pkg)
    except Exception:
        continue
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    ["VolleyTrack.pyw"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports + ["volleytrack.escritorio"],
    excludes=["yt_dlp", "tkinter", "pytest", "IPython", "notebook", "tensorboard"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="VolleyTrack",
    icon="volleytrack/static/icons/volleytrack.ico",
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="VolleyTrack", upx=False)

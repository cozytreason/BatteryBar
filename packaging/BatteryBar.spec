# PyInstaller spec for BatteryBar.exe (one-folder build, windowed).
# Build with build.bat from the project root.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

a = Analysis(
    [os.path.join(SPECPATH, "batterybar_app.py")],
    pathex=[os.path.join(ROOT, "src")],
    hiddenimports=["hid"],
    excludes=["tkinter", "unittest", "pytest", "pydoc", "PySide6.QtQml", "PySide6.QtQuick",
              "PySide6.QtPdf", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtConcurrent"],
    noarchive=False,
)
# Drop Qt parts this app never uses (keeps the Windows build small).
_DROP = ("/translations/", "opengl32sw.dll", "qt6pdf", "qt6qml", "qt6quick", "qt6virtualkeyboard",
         "qt6opengl", "d3dcompiler", "/qtvirtualkeyboard", "/imageformats/qpdf", "/imageformats/qwebp",
         "/imageformats/qtiff", "/imageformats/qicns", "/imageformats/qtga", "/imageformats/qwbmp",
         "/imageformats/qjpeg", "/imageformats/qgif")


def _keep(entry):
    name = "/" + entry[0].replace("\\", "/").lower()
    return not any(d in name for d in _DROP)


a.binaries = [b for b in a.binaries if _keep(b)]
a.datas = [d for d in a.datas if _keep(d)]

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="BatteryBar",
    console=False,
    icon=os.path.join(ROOT, "assets", "batterybar.ico"),
    version=os.path.join(SPECPATH, "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="BatteryBar")

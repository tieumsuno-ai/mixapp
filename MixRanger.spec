# Recette PyInstaller : construit MixRanger.app
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
datas, binaries = [("mixranger/fonts", "mixranger/fonts")], []
for pkg in ("librosa", "soundfile", "soxr", "certifi"):
    datas += collect_data_files(pkg)
    binaries += collect_dynamic_libs(pkg)
hidden = collect_submodules("librosa") + collect_submodules("scipy.signal") + ["sklearn.utils._typedefs", "keyring.backends.macOS", "keyring.backends.macOS.api"]
a = Analysis(["MixRanger.pyw"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=["matplotlib", "tkinter", "IPython", "PyQt5", "PyQt6", "pandas", "PIL", "pytest",
                       "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtNetwork", "PySide6.QtOpenGL"])
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="MixRanger", console=False, argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name="MixRanger")
app = BUNDLE(coll, name="MixRanger.app", icon="assets/icon.icns", bundle_identifier="fr.mixapp.ranger",
             info_plist={"CFBundleDisplayName": "MixRanger", "CFBundleDevelopmentRegion": "fr", "CFBundleLocalizations": ["fr"],
                         "CFBundleShortVersionString": "1.1.0", "NSHighResolutionCapable": True, "NSAppSleepDisabled": True,
                         "LSApplicationCategoryType": "public.app-category.music"})

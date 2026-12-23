# PyInstaller recipe for the notes engine. Build from the engine folder:
#   pyinstaller packaging/lecturenotes.spec --noconfirm
# Output: dist/lecturenotes/ (a folder with the lecturenotes program and its libraries)
import os

from PyInstaller.utils.hooks import collect_all

# On a Mac with a certificate the engine is signed too, because Apple checks every program inside the app.
identity = os.environ.get("MAC_SIGN_IDENTITY") or None
entitlements = os.path.join(SPECPATH, "..", "..", "app", "packaging", "entitlements.mac.plist") if identity else None

datas, binaries, hiddenimports = [], [], ["lecturenotes"]
for pkg in ("yt_dlp", "yt_dlp_ejs", "faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "pptx", "docx", "pymupdf",
            "mdit_py_plugins", "markdown_it", "ziamath", "ziafont", "latex2mathml"):
    try:
        d, b, h = collect_all(pkg)
        datas += d
        binaries += b
        hiddenimports += h
    except Exception:
        pass

a = Analysis(
    ["entry.py"],
    pathex=[".."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "torch", "tensorflow", "IPython", "pytest", "pymupdf4llm", "pymupdf_layout"],
    noarchive=False,
)
# python-docx ships an unpacked copy of its template that it never reads. One file in it is named
# [Content_Types].xml, a name that a Microsoft Store package cannot hold. PyInstaller adds it by
# itself, so it is taken out here, after the analysis.
a.datas = [d for d in a.datas if "default-docx-template" not in d[0]]
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lecturenotes", console=True, upx=False,
          codesign_identity=identity, entitlements_file=entitlements)
coll = COLLECT(exe, a.binaries, a.datas, name="lecturenotes", upx=False)
